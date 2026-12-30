"""Exercise the supervised historical write boundary on exact source data, without starting a process."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.EmployeeExecutionV1 import test_material as source
from tools.EmployeeExecutionV1.material_inputs import LANES, PROJECT
from tools.EmployeeProtectedReceiptV2 import preflight as p


class Overlay:
    """Synthetic test-only write set. A fixture has no execution or approval effect."""
    def __init__(self, *, alter=None, receipt=None):
        self.order = []
        self.alter = alter
        self.receipt = receipt

    def apply(self, current, lane, window):
        root, folder = current._baselines[lane]
        dst = current._trees[root].root / folder
        prior, complete = current._source.historical[lane]
        for name, data in complete.items():
            if prior.get(name) == data:
                continue
            output = dst / name
            output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if name in prior:
                output.write_bytes(data)
            else:
                with output.open('xb') as stream:
                    stream.write(data)
                output.chmod(0o600)
        self.order.append(lane)
        if self.alter:
            self.alter(dst, lane)
        return self.receipt(lane) if self.receipt else p.sha(lane.encode())


class PreparedSources(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source.MaterialLifecycle.setUpClass()

    def acquire(self, role='historical', lane='metadata'):
        sample = source.MaterialLifecycle()
        self.addCleanup(sample.doCleanups)
        sample.acquire(role, lane)
        return sample

    def test_three_original_receipts_and_inverse_are_bound_to_each_job(self):
        for job in LANES:
            with self.subTest(job=job):
                sample = self.acquire(lane=job)
                material = sample.material
                supervisor = Overlay()
                value = material.prepare_originals(supervisor, source.window(8))
                self.assertEqual(tuple(supervisor.order), LANES)
                self.assertEqual(value, p.sha(material.observations[-1]))
                row = p.decode(material.observations[-1])
                self.assertFalse(row['executionGranted'])
                self.assertFalse(row['originalGatesSatisfied'])
                self.assertEqual([row['details'][key]['preparedFiles'] for key in LANES], [166, 177, 187])
                for key in LANES:
                    self.assertEqual(row['details'][key]['originalProcessSha256'], p.sha(key.encode()))
                material.abort(source.window(75))
                sample.check_empty()

    def test_source_only_inventory_has_no_original_receipts(self):
        sample = self.acquire()
        material = sample.material
        material.verify_action('prepare-and-verify-three', source.window(8))
        details = p.decode(material.observations[-1])['details']
        for entry in details.values():
            self.assertNotIn('originalProcessSha256', entry)
        material.abort(source.window(75))
        sample.check_empty()

    def test_missing_zero_and_reused_process_receipts_cannot_complete_preparation(self):
        for receipt in (lambda lane: None, lambda lane: '0' * 64, lambda lane: p.sha(b'same')):
            with self.subTest(receipt=receipt('metadata')):
                sample = self.acquire()
                material = sample.material
                with self.assertRaises(ValueError):
                    material.prepare_originals(Overlay(receipt=receipt), source.window(8))
                self.assertEqual(len(material.observations), 1)
                with self.assertRaises(ValueError):
                    material.verify_action('apply-test-overlay', source.window(6))
                material.abort(source.window(75))
                sample.check_empty()

    def test_other_writes_are_never_claimed_or_deleted(self):
        def write_extra(dst, lane):
            (dst / 'unowned').write_bytes(b'external')
        sample = self.acquire()
        material = sample.material
        with self.assertRaises(ValueError):
            material.prepare_originals(Overlay(alter=write_extra), source.window(8))
        with self.assertRaises(ValueError):
            material.abort(source.window(75))
        self.assertEqual((sample.paths.build / 'unowned').read_bytes(), b'external')
        self.assertEqual(len(material.observations), 1)

    def test_identical_replacement_of_existing_project_and_application_is_refused(self):
        for name in (PROJECT, 'Directory.Build.props'):
            with self.subTest(path=name):
                def change(dst, lane):
                    old = dst / name
                    copy = old.with_name('second-copy')
                    copy.write_bytes(old.read_bytes())
                    copy.chmod(0o600)
                    copy.replace(old)
                sample = self.acquire()
                with self.assertRaisesRegex(ValueError, 'replaced'):
                    sample.material.prepare_originals(Overlay(alter=change), source.window(8))
                self.assertEqual(len(sample.material.observations), 1)

    def test_preparation_preserves_scratch_and_unrelated_directories(self):
        for change in ('scratch-file', 'scratch-directory', 'parent', 'mode', 'moved-back'):
            with self.subTest(change=change):
                sample = self.acquire()

                def alter(dst, lane):
                    if lane != 'metadata':
                        return
                    peer = sample.paths.dependency
                    if change == 'scratch-file':
                        (sample.paths.scratch / 'unowned').write_bytes(b'external')
                    elif change == 'scratch-directory':
                        (sample.paths.scratch / 'empty').mkdir()
                    elif change == 'mode':
                        peer.chmod(0o755)
                    else:
                        moved = peer.rename(peer.with_name('moved'))
                        if change == 'moved-back':
                            moved.rename(peer)
                        else:
                            peer.mkdir(mode=0o700)
                            for child in moved.iterdir():
                                child.rename(peer / child.name)
                            moved.rmdir()

                with self.assertRaises(ValueError):
                    sample.material.prepare_originals(Overlay(alter=alter), source.window(8))
                with self.assertRaises(ValueError):
                    sample.material.abort(source.window(75))
                self.assertEqual(len(sample.material.observations), 1)
                self.assertTrue(sample.paths.dependency.is_dir())
                sample.doCleanups()

    def test_preparation_cannot_redefine_the_expected_test_bytes(self):
        class ChangedTests(Overlay):
            def apply(self, current, lane, window):
                before, after = current._source.historical[lane]
                name = next(n for n in after if n not in before and n.endswith('.cs'))
                after[name] = b'unreviewed synthetic output'
                return super().apply(current, lane, window)

        sample = self.acquire()
        with self.assertRaises(ValueError):
            sample.material.prepare_originals(ChangedTests(), source.window(8))
        self.assertEqual(len(sample.material.observations), 1)

    def test_current_source_cannot_run_historical_preparations(self):
        sample = self.acquire('current')
        supervisor = Overlay()
        with self.assertRaises(ValueError):
            sample.material.prepare_originals(supervisor, source.window(8))
        self.assertFalse(supervisor.order)
        sample.material.abort(source.window(75))
        sample.check_empty()


if __name__ == '__main__':
    source.INPUTS = tuple(map(Path, sys.argv[1:]))
    unittest.main(argv=[sys.argv[0]], verbosity=2)
