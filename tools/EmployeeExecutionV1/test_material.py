"""Exercise reversible source operations on exact retained data with synthetic output files only."""
from pathlib import Path
import os
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.EmployeeProtectedReceiptV2 import preflight as p
from tools.EmployeeExecutionV1.material import SourceMaterial
from tools.EmployeeExecutionV1.material_inputs import PROJECT, BCL, DOC, CRYPTO, YAML_NEW, YAML_OLD

TRIGGER = dict(run=1, attempt=2, job=3, event='push', head='1' * 40, githubSha='1' * 40,
               contextSha256='2' * 64)


def window(seconds=4):
    start = monotonic_ns()
    deadline = start + seconds * 1_000_000_000
    return SimpleNamespace(start=start, term=deadline, stop=deadline)


def layout(root, role, lane):
    review = root / 'review'
    temp = root / 'temporary'
    for path in (review, temp, temp / 'private-tmp'):
        path.mkdir(mode=0o700)
    old = review / 'employee-net10-predecessor'
    address = temp / 'employee-address-input-native-1-2'
    signature = temp / 'employee-signature-input-native-1-2'
    build = review / 'employee-net11-candidate-v4'
    if role == 'historical':
        build = dict(metadata=old / '.metadata-baseline', address=address, signature=signature)[lane]
    return SimpleNamespace(predecessor=old, build=build, temp=temp, scratch=temp / 'private-tmp',
                           selector=temp if role == 'historical' and lane != 'metadata' else review,
                           controls=review / 'employee-net11-successor-v3-0934', parser=review / 'parser-source',
                           dependency=review / ('candidate-dependencies' if role == 'current'
                                                else 'historical-dependencies'),
                           baseline_address=address, baseline_signature=signature)


def output(root):
    child = root / p.GENERATED[1] / 'Release' / 'synthetic.txt'
    child.parent.mkdir(parents=True)
    child.write_bytes(b'SYNTHETIC NO SDK\n')
    return child


def names(root):
    return {f.relative_to(root).as_posix() for f in root.rglob('*') if f.is_file()}


class MaterialLifecycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        proposal, packet, hold, retained = INPUTS
        cls.request = p.decode(proposal.read_bytes())['request']
        cls.source = dict(packet=packet, hold=hold.read_bytes(), public=retained / 'public',
                          peers=retained / 'peers', profile=(retained / 'profile.json').read_bytes())
        cls.original = p.unpack((packet / 'source-historical.zip').read_bytes(), source=True)
        cls.current = p.unpack((packet / 'source-main.zip').read_bytes(), source=True)

    def acquire(self, role='current', lane='pagination'):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.paths = layout(self.root, role, lane)
        self.key = role + '/' + lane
        self.job = self.request['selectedPlan']['jobs'][self.key]
        self.material = SourceMaterial(key=self.key, layout=self.paths, event=TRIGGER, request=self.request,
                                       **self.source)
        self.material.verify_pristine(window(25))

    def current_ready(self):
        self.acquire()
        self.material.verify_action('recheck-predecessor-and-dependencies', window(20))
        self.material.verify_guard('pre-sdk', window())
        self.material.verify_guard('restore', window())

    def finish_actions(self):
        for item in self.job['timedCommands']:
            operation = item['operation']
            if operation != 'restore':
                guard = 'test-' + operation.split('/')[-1] if '/' in operation else operation
                self.material.verify_guard(guard, window())
            self.material.verify_action('inspect/' + operation, window())
        self.material.verify_guard('final', window(9))

    def check_empty(self):
        self.assertEqual(list(self.paths.predecessor.parent.iterdir()), [])
        self.assertEqual(list(self.paths.temp.iterdir()), [self.paths.scratch])

    def settle(self, role):
        self.material.verify_guard('pre-sdk', window())
        self.material.verify_guard('restore', window())
        marker = output(self.paths.build)
        peer = self.paths.dependency / Path(BCL).parent / 'obj' / 'empty.synthetic'
        peer.parent.mkdir()
        peer.write_bytes(b'')
        self.finish_actions()
        self.assertTrue(marker.exists() and peer.exists())
        self.material.seal_invert_and_clean(window(75))
        self.check_empty()
        result = self.material.verify_release_and_source(window(45))
        stream = self.material.observations
        self.assertEqual(result, p.sha(stream[-1]))
        for i, record in enumerate(stream):
            row = p.decode(record)
            self.assertEqual(row['status'], 'HOLD')
            self.assertFalse(row['executionGranted'] or row['gitCustodyVerified'] or row['originalGatesSatisfied'])
            self.assertEqual(row['previousSha256'], p.sha(stream[i-1]) if i else None)
        guard = p.decode(stream[-3])
        self.assertEqual(guard['operation'], 'guard/final')
        self.assertEqual(sum(row[0] == 'file' for group in guard['generated'].values() for row in group.values()), 2)
        reverse = p.decode(stream[-2])['details']['inverse']
        ops = [entry['operation'] for entry in reverse]
        if role == 'historical':
            self.assertEqual(ops[:3], ['bclCryptography', 'testYamlDotNet', 'external-selector'])
            self.assertEqual([item['restoredRows'] for item in reverse if item['operation'].endswith('-tests')],
                             [183, 173, 161])
        else:
            self.assertEqual(ops[:2], ['external-selector', 'protected-delta'])
            self.assertEqual(reverse[1]['restoredRows'], 224)
        self.assertTrue(p.decode(stream[-1])['details']['retainedInputsMatch'])

    def test_protected_jobs_restore_every_original_and_checkout_byte(self):
        for lane in ('metadata', 'address', 'signature', 'pagination'):
            with self.subTest(lane=lane):
                self.acquire('current', lane)
                paths = self.paths
                self.assertEqual(names(paths.predecessor), set(self.original))
                self.assertEqual(names(paths.build), set(self.current))
                self.assertEqual(len(names(paths.dependency)), 227)
                self.assertEqual({n:(paths.build / n).read_bytes() for n in self.current}, self.current)
                self.assertEqual((paths.build / 'Directory.Build.props').read_bytes(),
                                 self.original['Directory.Build.props'].replace(b'10.0.13', b'10.0.16'))
                self.assertEqual(len(names(paths.parser)), 224 if lane == 'pagination' else 268)
                self.material.verify_action('recheck-predecessor-and-dependencies', window(20))
                self.assertEqual((paths.selector / 'global.json').read_bytes(),
                                 b'{"sdk":{"version":"11.0.100","rollForward":"disable","allowPrerelease":false}}\n')
                self.settle('current')

    def test_every_historical_job_prepares_all_three_and_inverts_both_edits(self):
        for lane in ('metadata', 'address', 'signature'):
            with self.subTest(lane=lane):
                self.acquire('historical', lane)
                paths = self.paths
                self.assertEqual(len(names(paths.dependency)), 151)
                self.assertEqual(len(names(paths.controls)), 8)
                self.material.verify_action('prepare-and-verify-three', window(8))
                metadata = paths.predecessor / '.metadata-baseline'
                all_roots = (metadata, paths.baseline_address, paths.baseline_signature)
                self.assertEqual([len(names(root)) for root in all_roots], [166, 177, 187])
                self.assertEqual((metadata / PROJECT).read_bytes(), self.original[PROJECT].replace(DOC, b'', 1))
                initial = [(root / PROJECT).read_bytes() for root in all_roots]
                before = (paths.dependency / BCL).read_bytes()
                self.material.verify_action('apply-test-overlay', window(6))
                self.assertEqual((paths.selector / 'global.json').read_bytes(),
                                 b'{"sdk":{"version":"10.0.403","rollForward":"disable","allowPrerelease":false}}\n')
                self.assertEqual((paths.dependency / BCL).read_bytes(), before)
                for root, value in zip(all_roots, initial, strict=True):
                    expected = value.replace(YAML_OLD, YAML_NEW, 1) if root == paths.build else value
                    self.assertEqual((root / PROJECT).read_bytes(), expected)
                self.material.verify_action('apply-dependency-overlay', window(6))
                changed = (paths.dependency / BCL).read_bytes()
                self.assertEqual(changed.count(CRYPTO), 1)
                self.assertEqual(changed.replace(CRYPTO, b''), before)
                self.settle('historical')

    def test_earlier_refusal_cannot_be_retried_but_unchanged_material_can_be_released(self):
        self.acquire('historical', 'metadata')
        with self.assertRaises(ValueError):
            self.material.verify_action('apply-dependency-overlay', window())
        with self.assertRaises(ValueError):
            self.material.verify_action('prepare-and-verify-three', window())
        self.material.abort(window(75))
        self.check_empty()
        self.assertEqual(p.decode(self.material.observations[-1])['operation'], 'aborted')
        with self.assertRaises(ValueError):
            self.material.verify_release_and_source(window())

    def test_modified_servicing_target_is_never_overwritten(self):
        self.acquire('historical', 'address')
        self.material.verify_action('prepare-and-verify-three', window(8))
        self.material.verify_action('apply-test-overlay', window(6))
        target = self.paths.dependency / BCL
        changed = target.read_bytes() + b'\n'
        target.write_bytes(changed)
        with self.assertRaises(ValueError):
            self.material.verify_action('apply-dependency-overlay', window(6))
        with self.assertRaises(ValueError):
            self.material.abort(window(75))
        self.assertEqual(target.read_bytes(), changed)

    def test_unexpected_directory_or_output_before_restore_prevents_handoff(self):
        for suffix in ('obj', 'a/b/.git', p.GENERATED[0]):
            with self.subTest(suffix=suffix):
                self.acquire()
                (self.paths.build / suffix).mkdir(parents=True)
                with self.assertRaises(ValueError):
                    self.material.verify_action('recheck-predecessor-and-dependencies', window())

    def test_output_links_never_touch_an_external_target(self):
        for attack in ('symbolic', 'hard', 'directory'):
            with self.subTest(kind=attack):
                self.current_ready()
                payload = output(self.paths.build)
                external = self.root / 'external'
                external.write_bytes(b'synthetic')
                extra = payload.parent / 'other'
                if attack == 'hard':
                    os.link(external, extra)
                else:
                    extra.symlink_to(external if attack == 'symbolic' else self.root)
                with self.assertRaises(ValueError):
                    self.material.verify_action('inspect/restore', window())
                self.assertEqual(external.read_bytes(), b'synthetic')

    def test_replaced_generated_output_after_final_guard_is_not_removed(self):
        self.current_ready()
        marker = output(self.paths.build)
        self.finish_actions()
        other = marker.with_name('replacement')
        other.write_bytes(marker.read_bytes())
        os.replace(other, marker)
        with self.assertRaises(ValueError):
            self.material.seal_invert_and_clean(window(75))
        self.assertTrue(marker.exists())

    def test_cancellation_after_both_overlays_restores_pristine_inputs(self):
        self.acquire('historical', 'signature')
        for label in ('prepare-and-verify-three', 'apply-test-overlay', 'apply-dependency-overlay'):
            self.material.verify_action(label, window(8))
        self.material.abort(window(75))
        self.check_empty()

    def test_expired_window_and_reordered_guard_cannot_progress(self):
        self.acquire()
        with self.assertRaises(ValueError):
            self.material.verify_action('recheck-predecessor-and-dependencies', window(0))
        with self.assertRaises(ValueError):
            self.material.verify_action('recheck-predecessor-and-dependencies', window())
        self.material.abort(window(75))
        self.current_ready()
        with self.assertRaises(ValueError):
            self.material.verify_guard('audit', window())


if __name__ == '__main__':
    INPUTS = tuple(map(Path, sys.argv[1:]))
    unittest.main(argv=[sys.argv[0]], verbosity=2)
