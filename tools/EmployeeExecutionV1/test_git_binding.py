"""Direct Git and checkout lifecycle behavior. No subject process, SDK or held operation is invoked."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.EmployeeProtectedReceiptV2 import preflight as p
from tools.EmployeeExecutionV1.git_binding import GitBinding
from tools.EmployeeExecutionV1.git_mirror import ENV, GIT, PATH
from tools.EmployeeExecutionV1.material import ACTIONS, RECHECK, SourceMaterial
from tools.EmployeeExecutionV1.material_inputs import DEFAULTS

EVENT = dict(run=1, attempt=2, job=3, event='push', head='1'*40, githubSha='1'*40, contextSha256='2'*64)


def window(seconds=4):
    begin = monotonic_ns()
    end = begin + seconds*1_000_000_000
    return SimpleNamespace(start=begin, term=end, stop=end)


def folders(root, historical):
    review, temp = root/'review', root/'temp'
    old = review/'employee-net10-predecessor'
    for path in (review, temp, temp/'private-tmp'):
        path.mkdir(mode=0o700)
    return SimpleNamespace(predecessor=old, temp=temp, scratch=temp/'private-tmp', selector=review,
        baseline_address=temp/'employee-address-input-native-1-2',
        baseline_signature=temp/'employee-signature-input-native-1-2',
        controls=review/'employee-net11-successor-v3-0934', parser=review/'parser-source',
        dependency=review/('historical-dependencies' if historical else 'candidate-dependencies'),
        build=old/'.metadata-baseline' if historical else review/'employee-net11-candidate-v4')


def setup(root, historical):
    proposal, packet, hold, retained, vault = INPUTS
    layout = folders(root, historical)
    key = 'historical/metadata' if historical else 'current/pagination'
    r = p.decode(proposal.read_bytes())['request']
    material = SourceMaterial(key=key, layout=layout, event=EVENT, request=r, packet=packet,
        hold=hold.read_bytes(), public=retained/'public', peers=retained/'peers',
        profile=(retained/'profile.json').read_bytes())
    owner = root/'owner'
    owner.mkdir(mode=0o700)
    binding = GitBinding(material=material, layout=layout, event=EVENT, owner=owner, vault=vault)
    return layout, material, binding, r['selectedPlan']['jobs'][key]


class GitLifecycle(unittest.TestCase):
    def begin(self, historical=True):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.layout, self.source, self.git, self.job = setup(self.root, historical)
        self.after(self.source.verify_pristine, seconds=25)

    def after(self, fn, *args, seconds=4):
        w = window(seconds)
        receipt = fn(*args, w)
        value = self.git.checkpoint(w)
        note = p.decode(self.git.observations[-1])
        self.assertEqual(note['sourceSha256'], receipt)
        self.assertEqual(p.sha(self.git.observations[-1]), value)
        self.assertIs(note['executionGranted'], False)
        return note['details']

    def check(self, key, seconds=4):
        self.git.observe(key, window(seconds))
        entry = p.decode(self.git.observations[-1])
        self.assertEqual(entry['status'], 'HOLD')
        self.assertIs(entry['originalGatesSatisfied'], False)
        self.assertFalse(any(self.layout.predecessor.parent.rglob('.git')))
        return entry['details']

    def settle(self):
        self.after(self.source.verify_guard, 'pre-sdk')
        for row in self.job['timedCommands']:
            op = row['operation']
            guard = 'test-' + op.split('/')[-1] if '/' in op else op
            self.after(self.source.verify_guard, guard)
            if op == 'restore':
                output = self.layout.dependency/DEFAULTS/'src'/DEFAULTS/'obj'/'synthetic.txt'
                output.parent.mkdir()
                output.write_text('Synthetic output, no SDK.')
            self.after(self.source.verify_action, 'inspect/' + op)
            if op == 'restore':
                key = 'historicalDefaults' if self.layout.build.name == '.metadata-baseline' else 'currentDefaults'
                self.assertEqual(self.check(key)['generated'], 1)
        self.after(self.source.verify_guard, 'final', seconds=9)
        result = self.after(self.source.seal_invert_and_clean, seconds=75)
        self.assertTrue(result['ownedMirrorsRemoved'])
        self.after(self.source.verify_release_and_source, seconds=45)
        self.assertEqual(list((self.root/'owner').iterdir()), [])
        self.assertEqual(list(self.layout.predecessor.parent.iterdir()), [])
        return result

    def test_unstaged_servicing_and_inverse_preserve_the_genuine_index(self):
        self.begin()
        self.after(self.source.verify_action, ACTIONS[0], seconds=8)
        self.after(self.source.verify_action, ACTIONS[1], seconds=6)
        before = self.check('historicalDefaults')
        self.assertEqual(before['unstaged'], [])
        self.assertEqual(self.check('historicalContracts')['indexed'], 19)
        self.assertEqual(self.check('predecessor')['declaredExtras'], 166)
        self.after(self.source.verify_action, ACTIONS[2], seconds=6)
        serviced = self.check('historicalDefaults')
        self.assertEqual(serviced['unstaged'], [PATH])
        self.assertEqual(serviced['rawIndexSha256'], before['rawIndexSha256'])
        inverse = self.settle()['inverse']
        self.assertEqual(inverse['unstaged'], [])
        self.assertEqual(inverse['rawIndexSha256'], before['rawIndexSha256'])
        self.assertEqual(inverse['statusSha256'], p.sha(b''))

    def test_equal_trees_retain_both_histories_and_protected_worktree(self):
        self.begin(False)
        ancestry = p.decode(self.git.observations[0])['details']['ancestry']
        self.assertEqual(ancestry['protectedRevisions'], ['e37f7fae012edb0e6c9fce8cfc0da945c44746a9',
                                                         'c0b3ae0a8eb91cdfa35173934cd26b18f6c22420'])
        self.assertEqual(ancestry['integrationRevisions'], ['58d817aa6c0ab56ca97e17f50c7246281fdb8f8b',
                                                           'a3e1f2f25e04a642784bc8d914aea3cd680fbfda'])
        self.assertIs(ancestry['originalHeadAdmitted'], False)
        self.assertEqual(ancestry['policyFiles'], 37)
        self.assertEqual(self.check('predecessor')['indexed'], 224)
        self.assertEqual(self.check('current')['revisions'], ancestry['protectedRevisions'])
        self.assertEqual(self.check('currentDefaults')['indexed'], 194)
        self.assertEqual(self.check('currentContracts')['indexed'], 33)
        self.after(self.source.verify_action, RECHECK, seconds=20)
        self.settle()

    def test_a_staged_servicing_edit_is_rejected(self):
        self.begin()
        for name in ACTIONS:
            self.after(self.source.verify_action, name, seconds=8)
        copy = self.root/'owner'/'historicalDefaults'
        subprocess.run([GIT, '-C', str(copy), 'add', '--', PATH], env=ENV, timeout=5, check=True)
        with self.assertRaises(p.Invalid):
            self.git.observe('historicalDefaults', window())
        with self.assertRaises(p.Invalid):
            self.git.observe('historicalContracts', window())

    def test_physical_git_in_the_export_remains_refused(self):
        self.begin()
        target = self.layout.dependency/DEFAULTS/'.git'
        target.mkdir()
        with self.assertRaises(p.Invalid):
            self.git.observe('historicalDefaults', window())
        self.assertTrue(target.is_dir())

    def test_readonly_mirrors_cannot_hide_ignored_extras(self):
        self.begin(False)
        extra = self.root/'owner'/'current'/'obj'
        extra.mkdir()
        (extra/'unrelated').write_bytes(b'Synthetic')
        with self.assertRaises(p.Invalid):
            self.git.observe('current', window())
        self.assertEqual((extra/'unrelated').read_bytes(), b'Synthetic')

    def test_changed_or_skipped_material_state_prevents_projection(self):
        self.begin()
        self.source.verify_action(ACTIONS[0], window(8))
        self.source.verify_action(ACTIONS[1], window(6))
        with self.assertRaises(p.Invalid):
            self.git.checkpoint(window())

    def test_wrong_head_cannot_be_projected_as_current(self):
        self.begin(False)
        with self.assertRaises(p.Invalid):
            self.git.observe('PR118', window())

    def test_aborted_servicing_restores_known_mirrors_and_stays_held(self):
        self.begin()
        for name in ACTIONS:
            self.after(self.source.verify_action, name, seconds=8)
        seal = self.check('historicalDefaults')['rawIndexSha256']
        w = window(75)
        self.source.abort(w)
        self.git.abort(w)
        last = p.decode(self.git.observations[-1])
        self.assertEqual(last['status'], 'HOLD')
        self.assertTrue(last['details']['incomplete'])
        self.assertEqual(last['details']['inverse']['rawIndexSha256'], seal)
        self.assertEqual(list((self.root/'owner').iterdir()), [])
        with self.assertRaises(p.Invalid):
            self.git.observe('historicalDefaults', window())

    def test_same_bytes_at_a_different_path_identity_between_observations_are_refused(self):
        self.begin(False)
        self.check('predecessor')
        source = self.layout.predecessor / 'Directory.Build.props'
        substitute = self.root / 'replacement'
        substitute.write_bytes(source.read_bytes())
        substitute.replace(source)
        before = self.git.observations
        with self.assertRaises(p.Invalid):
            self.git.observe('predecessor', window())
        self.assertEqual(self.git.observations, before)
        with self.assertRaises(p.Invalid):
            self.git.observe('current', window())

    def replace_between_reads(self, role, *, after_first=False):
        from tools.EmployeeExecutionV1.git_binding import _view
        self.begin(False)
        targets = self.git._targets
        mirrors = self.git._mirrors
        namespace = _view(self.layout.predecessor.parent, {v:mirrors[k] for k,v in targets.items()},
                          self.layout.predecessor)
        source = targets[role] / 'Directory.Build.props'
        replacement = self.root / 'replacement'
        replacement.write_bytes(source.read_bytes())
        initial = source.stat().st_ino

        view = targets['predecessor']

        class TopLevel(type(view)):
            def __fspath__(self):
                # Compare the first genuine top-level answer while the host path is replaced.
                replacement.replace(source)
                return str(self)

        class Extras(set):
            def __iter__(self):
                # The original status was just read. Change only the file identity before the
                # ignored-path query. Both the original data and Git responses remain genuine.
                replacement.replace(source)
                return super().__iter__()

        with self.assertRaises(p.Invalid):
            mirrors['predecessor'].verify(window(), view=TopLevel(view) if after_first else view,
                                          namespace=namespace, extra=() if after_first else Extras())
        self.assertNotEqual(source.stat().st_ino, initial)
        with self.assertRaises(p.Invalid):
            self.git.observe('predecessor', window())

    def test_replacing_a_worktree_input_after_the_first_git_read_invalidates_the_view(self):
        self.replace_between_reads('predecessor', after_first=True)

    def test_replacing_the_worktree_input_between_two_git_reads_invalidates_the_view(self):
        self.replace_between_reads('predecessor')

    def test_replacing_a_mounted_sibling_between_two_git_reads_invalidates_the_view(self):
        self.replace_between_reads('current')

    def test_missing_or_reordered_git_reads_cannot_complete_a_role(self):
        from tools.EmployeeExecutionV1.git_binding import _view
        from tools.EmployeeExecutionV1.git_mirror import _queries
        self.begin(False)
        target = self.layout.predecessor
        mounts = {v:self.git._mirrors[k] for k,v in self.git._targets.items()}
        view = _view(target.parent, mounts, target)
        for name in ('missing', 'reordered', 'expired'):
            with self.subTest(name=name):
                interval = window()
                with self.assertRaises(p.Invalid):
                    with _queries(interval, target, view, 'predecessor', False) as query:
                        if name == 'reordered':
                            query('rev-parse', 'HEAD')
                        else:
                            self.assertEqual(query('rev-parse', '--show-toplevel'), str(target).encode() + b'\n')
                            if name == 'expired':
                                interval.term = monotonic_ns()
                                query('rev-parse', 'HEAD')

    def test_unavailable_worker_does_not_fall_back_to_mirror_only(self):
        self.begin()
        import tools.EmployeeExecutionV1.git_binding as binding
        prior = binding.BOX
        try:
            binding.BOX = '/tmp/worker-unavailable'
            with self.assertRaises(p.Invalid):
                self.git.observe('historicalDefaults', window())
        finally:
            binding.BOX = prior


if __name__ == '__main__':
    INPUTS = tuple(map(Path, sys.argv[1:6]))
    unittest.main(argv=[sys.argv[0], *sys.argv[6:]], verbosity=2)
