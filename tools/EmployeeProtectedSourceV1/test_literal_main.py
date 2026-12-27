"""Offline behavior under genuine retained subjects and disposable file changes."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, '/review')
import literal_main as source

ROOT = Path('/subject')
PROFILE = json.loads(source.bound(Path('/review/profile.json'), source.PROFILE))


class LiteralMain(unittest.TestCase):
    def setUp(self):
        # The pinned helper resolves data next to its module. Match one isolated
        # invocation per checkout so no test imports code from a deleted copy.
        self.enterContext(patch.object(sys, 'path', sys.path.copy()))
        self.enterContext(patch.dict(sys.modules))

    def denied(self, root):
        code, report = source.report(root)
        self.assertEqual((1, 'INVALID'), (code, report['status']))
        self.assertTrue(all(v is False for v in report['authority'].values()))
        self.assertIsNone(report['ownerApproval'])
        self.assertNotIn('sourceComparison', report)

    def working_copy(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return shutil.copytree(ROOT, Path(tmp.name)/'source')

    def test_protected_only_holds_and_keeps_projection_identity_separate(self):
        code, report = source.report(ROOT)
        self.assertEqual((2, 'HOLD'), (code, report['status']))
        self.assertEqual(7, len(report['authority']))
        self.assertTrue(all(v is False for v in report['authority'].values()))
        self.assertIsNone(report['ownerApproval'])
        self.assertIs(report['nativeExecution'], False)
        self.assertIs(report['actualRulesChecked'], False)
        checks = report['sourceComparison']
        self.assertTrue(checks['initialAndFinalInventoryMatch'])
        self.assertEqual(checks['subject'], PROFILE['subject'])
        self.assertEqual((268, 58, 37, 6, 14, 44), tuple(checks[k] for k in
                         ('files', 'frozenControls', 'policyPaths', 'additions',
                          'modifiedSinceParent', 'addedSinceParent')))
        other = checks['applicationComparisonOnly']
        self.assertEqual((225, 26), (other['candidateRows'], other['exactV3']['historicalControls']))
        self.assertEqual('a3e1f2f25e04a642784bc8d914aea3cd680fbfda', other['candidateCommit'])
        self.assertEqual('58d817aa6c0ab56ca97e17f50c7246281fdb8f8b', checks['sameTreeDifferentHead'])
        self.assertEqual('e37f7fae012edb0e6c9fce8cfc0da945c44746a9', checks['subject']['commit'])

    def test_identical_tree_pr_is_a_different_subject(self):
        self.denied(Path('/prior-pr'))

    def test_application_subset_cannot_be_submitted_as_main(self):
        self.denied(Path('/application'))

    def test_raw_parent_tree_and_commit_bytes_are_exact(self):
        subject = PROFILE['subject']
        raw = subprocess.check_output(['git', '--no-replace-objects', 'cat-file', 'commit', 'HEAD'], cwd=ROOT)
        source.commit_subject(raw, subject)
        parent = b'parent ' + subject['parent'].encode() + b'\n'
        for edited in (raw.replace(parent, b''), raw.replace(parent, parent*2),
                       raw.replace(parent, b'parent ' + subject['commit'].encode() + b'\n'),
                       raw.replace(subject['tree'].encode(), subject['commit'].encode()), raw+b'\n'):
            with self.subTest(change=source.sha(edited)), self.assertRaises(ValueError):
                source.commit_subject(edited, subject)

    def test_missing_frozen_parser_and_mutated_frozen_workflow(self):
        root = self.working_copy()
        parser = root/'scripts/verify_employee_signature_input_proof.py'
        parser.unlink()
        self.denied(root)
        shutil.copy2(ROOT/parser.relative_to(root), parser)
        path = root/'.github/workflows/employee-metadata-focused.yml'
        path.write_bytes(path.read_bytes()+b'\n')
        self.denied(root)

    def stage_restored_readme(self, root):
        def git(*args):
            return subprocess.check_output(['git', '--no-replace-objects', *args], cwd=root)
        path = root/'README.md'
        raw = path.read_bytes()
        self.assertEqual(git('status', '--porcelain'), b'')
        path.write_bytes(raw + b'\nlocal staged edit\n')
        git('add', '--', 'README.md')
        path.write_bytes(raw)
        self.assertEqual(git('status', '--porcelain'), b'MM README.md\n')
        self.assertEqual(path.read_bytes(), (ROOT/'README.md').read_bytes())

    def test_changed_index_with_restored_working_bytes_is_refused(self):
        root = self.working_copy()
        self.stage_restored_readme(root)
        self.denied(root)

    def test_index_changed_during_comparison_is_refused(self):
        root = self.working_copy()
        inspect = source.inventory

        changed = False

        def before_projection(reader, checkout, subject, expected):
            nonlocal changed
            files = inspect(reader, checkout, subject, expected)
            if not changed:
                self.stage_restored_readme(checkout)
                changed = True
            return files

        # Introduce a real staged change just after the initial comparison.
        # Both inventory passes still inspect the actual disposable checkout.
        with patch.object(source, 'inventory', before_projection):
            self.denied(root)
        self.assertTrue(changed)

    def test_assume_unchanged_index_flag_is_refused(self):
        root = self.working_copy()
        subprocess.check_call(['git', 'update-index', '--assume-unchanged', 'README.md'], cwd=root)
        self.denied(root)

    def test_unchanged_git_index_cannot_hide_application_drift(self):
        root = self.working_copy()
        props = root/'Directory.Build.props'
        props.write_bytes(props.read_bytes().replace(b'10.0.16', b'10.0.13', 1))
        self.denied(root)

    def test_mode_link_and_extra_source_are_refused(self):
        root = self.working_copy()
        props = root/'Directory.Build.props'
        props.chmod(0o755)
        self.denied(root)
        props.chmod(0o644)
        (root/'global.json').write_text('{}')
        self.denied(root)
        (root/'global.json').unlink()
        props.unlink()
        props.symlink_to(ROOT/'Directory.Build.props')
        self.denied(root)

    def test_proposed_policy_or_integrator_drift_invalidates_source(self):
        root = self.working_copy()
        for path in ('review/employee-net11-successor-v3-0934/employee-admission-policy-v1-draft.json',
                     'review/employee-adopted-policy-v1/verify_integrated_source_v1.py'):
            with self.subTest(path=path):
                (root/path).write_bytes((root/path).read_bytes()+b'\n')
                self.denied(root)
                shutil.copy2(ROOT/path, root/path)

    def test_numeric_false_and_new_authority_are_not_the_pinned_envelope(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'profile.json'
            original = Path('/review/profile.json').read_bytes()
            for altered in (b'0', b'true'):
                path.write_bytes(original.replace(b'"executionGranted": false',
                                                  b'"executionGranted": ' + altered, 1))
                with self.assertRaises(ValueError):
                    source.bound(path, source.PROFILE)


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(LiteralMain)
    names = [test.id() for test in suite]
    result = unittest.TestResult()
    suite.run(result)
    print(json.dumps(dict(scope='offline-source-tests', cases=names, run=result.testsRun, skipped=len(result.skipped),
                          failures=[t.id() for t, _ in result.failures], errors=[t.id() for t, _ in result.errors],
                          authority=source.DENIED), sort_keys=True))
    sys.exit(0 if result.wasSuccessful() and not result.skipped and result.testsRun else 1)
