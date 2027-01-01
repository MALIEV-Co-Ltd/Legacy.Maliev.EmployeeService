"""Temporary, visibly synthetic byte fixtures for the handoff. No native or parser invocation."""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from uuid import UUID
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.EmployeeExecutionV1 import pagination as handoff
from tools.EmployeeProtectedReceiptV2 import preflight as p


# This document deliberately has a synthetic host, impossible future observation and sequential IDs.
# It is generated in memory, copied only into temporary test views, and never exported as evidence.
def synthetic_report(manifest):
    ns = '{http://microsoft.com/schemas/VisualStudio/TeamTest/2010}'
    def add(element, tag, **attributes):
        return ET.SubElement(element, ns + tag, attributes)
    clock = '2099-01-01T00:00:00.0000000Z'
    assembly = ('/synthetic.invalid/Legacy.Maliev.EmployeeService.Tests/bin/Release/net11.0/'
                'Legacy.Maliev.EmployeeService.Tests.dll')
    root = ET.Element(ns + 'TestRun', id=str(UUID(int=1000)), name='SYNTHETIC-NO-EXECUTION')
    add(root, 'Times', creation=clock, queuing=clock, start=clock, finish=clock)
    results = add(root, 'Results')
    definitions = add(root, 'TestDefinitions')
    entries = add(root, 'TestEntries')
    for i, row in enumerate(manifest['selected'], 1):
        identity = row['testId']
        execution = str(UUID(int=i))
        name = row['name']
        class_name, method = name.split('(', 1)[0].rsplit('.', 1)
        add(results, 'UnitTestResult', testId=identity, testName=name, executionId=execution,
            relativeResultsDirectory=execution, outcome='Passed', startTime=clock, endTime=clock,
            computerName='synthetic.invalid')
        definition = add(definitions, 'UnitTest', id=identity, name=name, storage=assembly)
        add(definition, 'Execution', id=execution)
        add(definition, 'TestMethod', className=class_name, name=method, codeBase=assembly,
            adapterTypeName='executor://xunit/VsTestRunner3/netcore/')
        add(entries, 'TestEntry', testId=identity, executionId=execution)
    summary = add(root, 'ResultSummary', outcome='Completed')
    zeros = ('failed error timeout aborted inconclusive passedButRunAborted notRunnable notExecuted '
             'disconnected warning completed inProgress pending').split()
    add(summary, 'Counters', total='49', executed='49', passed='49', **dict.fromkeys(zeros, '0'))
    add(add(summary, 'Output'), 'StdOut').text = (
        '[xUnit.net 00:00:00.00] xUnit.net VSTest Adapter v3.1.4+50e68bbb8b (64-bit .NET 11.0.0)\n'
        'SYNTHETIC STRUCTURE ONLY, NO HOST OR PARSER PROCESS\n')
    return ET.tostring(root)


def write_reply(view, values):
    raw = json.dumps(values, indent=2).encode()
    (view.cwd / 'runner-focused/focused-proof.json').write_bytes(raw)
    return raw, json.dumps(values).encode() + b'\n'


class IsolatedParser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        packet, hold, retired, later, pristine = INPUTS
        manifest = p.decode((pristine / 'scripts/employee-pagination-focused-manifest.json').read_bytes())
        trx = synthetic_report(manifest)
        event = dict(run=1, attempt=1, job=2, event='pull_request', githubSha='1' * 40,
                     head='2' * 40, contextSha256='3' * 64)
        cls.inputs = dict(packet=packet, hold=hold.read_bytes(), retired=retired.read_bytes(), event=event,
                          later_exclusions=later.read_bytes(), pristine=pristine, trx=trx,
                          trx_name='synthetic.invalid_2099-01-01.trx',
                          build_log=b'SYNTHETIC ONLY\nBuild succeeded.\n0 Warning(s)\n0 Error(s)\n')
        cls.reply = dict(actualFocusedPassed=49, failed=0, skipped=0, trxSha256=p.sha(trx),
                         original49IdentitiesExact=True,
                         strictTrxStructure=dict(selectedCount=49, summaryOutcome='Completed',
                                                 executionBijection=True, all13NonpassingCountersZero=True),
                         behaviorHead=manifest['behaviorHead'], githubSha=event['githubSha'], runId='1',
                         strictRelease0WE=True, full437AcceptedByThisFocusedRun=False, consumerAccepted=False,
                         mutantsExecuted=False)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.owner = self.base / 'owned'
        self.owner.mkdir(mode=0o700)

    def start(self, **changes):
        return handoff.pagination_handoff(**(self.inputs | {'owner':self.owner} | changes))

    def test_original_command_receives_the_separate_view(self):
        with self.start() as view:
            self.assertEqual(view.argv, ('python3', '-B', 'scripts/verify_employee_pagination_focused.py', 'verify'))
            self.assertEqual(view.cwd.parent, self.owner)
            self.assertNotEqual(view.cwd, self.inputs['pristine'])
            self.assertEqual(len([p for p in view.cwd.rglob('*') if p.is_file()]), 226)
            with tempfile.TemporaryDirectory(dir=view.cwd.parent) as sibling:
                self.assertNotEqual(Path(sibling), view.cwd)
                self.assertEqual((view.cwd / 'Directory.Build.props').read_bytes().count(b'10.0.13'), 3)
            proof = view.cwd / 'runner-focused'
            self.assertEqual((proof / 'build.log').read_bytes(), self.inputs['build_log'])
            self.assertEqual([path.name for path in (proof / 'native').iterdir()], [self.inputs['trx_name']])
            self.assertEqual((proof / 'native' / self.inputs['trx_name']).read_bytes(), self.inputs['trx'])
            raw, stdout = write_reply(view, self.reply)
            self.assertEqual(view.receive(stdout, b''), raw)
        self.assertEqual(list(self.owner.iterdir()), [])
        self.assertFalse((self.inputs['pristine'] / 'runner-focused').exists())
        with self.assertRaises(ValueError):
            view.receive(stdout, b'')

    def test_no_missing_or_duplicate_receipts(self):
        with self.assertRaises(ValueError):
            with self.start():
                pass
        with self.assertRaises(ValueError):
            with self.start() as view:
                _, stdout = write_reply(view, self.reply)
                view.receive(stdout, b'')
                with self.assertRaises(ValueError):
                    view.receive(stdout, b'')
        self.assertEqual(list(self.owner.iterdir()), [])

    def test_event_run_digest_and_all_fields_are_bound(self):
        alterations = [{'runId':'2'}, {'githubSha':self.inputs['event']['head']}, {'behaviorHead':'4'*40},
                       {'trxSha256':'9'*64}, {'consumerAccepted':True}, {'unexpected':False},
                       {'actualFocusedPassed':True}, {'strictTrxStructure':{}}]
        for delta in alterations:
            with self.subTest(key=next(iter(delta))), self.assertRaises(ValueError):
                with self.start() as view:
                    _, stdout = write_reply(view, self.reply | delta)
                    view.receive(stdout, b'')
            self.assertEqual(list(self.owner.iterdir()), [])

    def test_stdout_stderr_and_output_file_are_independent(self):
        for role in ('stdout', 'stderr', 'rewrite'):
            with self.subTest(role=role), self.assertRaises(ValueError):
                with self.start() as view:
                    raw, stdout = write_reply(view, self.reply)
                    view.receive(stdout if role != 'stdout' else b'{}\n', b'error' if role == 'stderr' else b'')
                    if role == 'rewrite':
                        (view.cwd / 'runner-focused/focused-proof.json').write_bytes(raw)
            self.assertEqual(list(self.owner.iterdir()), [])

    def test_untouched_non_pagination_files_are_required(self):
        source = self.inputs['pristine']
        folder = self.base / 'missing'
        shutil.copytree(source, folder)
        folder.chmod(0o700)
        (folder / '.dockerignore').unlink()
        folder.chmod(0o500)
        with self.assertRaises(ValueError):
            with self.start(pristine=folder):
                self.fail('incomplete source')
        self.assertEqual(list(self.owner.iterdir()), [])

    def test_changed_or_added_evidence_is_refused(self):
        for name in ('build.log', 'another.trx', 'native/another.trx', 'native/' + self.inputs['trx_name']):
            with self.subTest(name=name), self.assertRaises(ValueError):
                with self.start() as view:
                    _, stdout = write_reply(view, self.reply)
                    path = view.cwd / 'runner-focused' / name
                    path.parent.chmod(0o700)
                    if path.exists():
                        path.chmod(0o600)
                    path.write_bytes(b'changed')
                    view.receive(stdout, b'')
            self.assertEqual(list(self.owner.iterdir()), [])

    def test_pinned_file_identity_cannot_be_replaced(self):
        with self.assertRaises(ValueError):
            with self.start() as view:
                path = view.cwd / 'Directory.Build.props'
                before = path.read_bytes()
                path.parent.chmod(0o700)
                path.unlink()
                path.write_bytes(before)
                path.chmod(0o400)
                _, stdout = write_reply(view, self.reply)
                view.receive(stdout, b'')
        self.assertEqual(list(self.owner.iterdir()), [])

    def test_link_or_exception_never_removes_an_external_target(self):
        outside = self.base / 'external'
        outside.write_bytes(b'external')
        with self.assertRaises(ValueError):
            with self.start() as view:
                (view.cwd / 'runner-focused/focused-proof.json').symlink_to(outside)
                view.receive(b'{}\n', b'')
        with self.assertRaises(InterruptedError):
            with self.start():
                raise InterruptedError('synthetic interruption')
        self.assertEqual(outside.read_bytes(), b'external')
        self.assertEqual(list(self.owner.iterdir()), [])

    def test_unowned_sibling_is_reported_and_preserved(self):
        sibling = self.owner / 'unowned'
        with self.assertRaises(ValueError):
            with self.start() as view:
                sibling.mkdir()
                _, stdout = write_reply(view, self.reply)
                view.receive(stdout, b'')
        self.assertEqual(list(self.owner.iterdir()), [sibling])
        with self.assertRaises(ValueError):
            with self.start():
                self.fail('owner not empty')

    def test_transport_and_filename_are_not_normalized(self):
        event = self.inputs['event']
        for change in ({'event':event | {'event':'push'}}, {'event':event | {'attempt':True}},
                       {'event':event | {'approval':True}}, {'trx_name':'../other.trx'},
                       {'trx_name':'a\\b.trx'}, {'trx_name':'a.TRX'}, {'build_log':b'Build failed.'}):
            with self.subTest(key=next(iter(change))), self.assertRaises(ValueError):
                with self.start(**change):
                    self.fail('invalid input')
        self.assertEqual(list(self.owner.iterdir()), [])

    def test_replay_session_identity_and_runtime_are_refused(self):
        trx = self.inputs['trx']
        for change in ({'additional_exclusions':frozenset([p.sha(trx)])},
                       {'additional_exclusions':frozenset([p.sha(str(UUID(int=1)).encode())])},
                       {'trx':trx.replace(b'.NET 11.0.0', b'.NET 11.0.1')},
                       {'later_exclusions':b'[]'}, {'retired':b'old\n'}):
            with self.subTest(key=next(iter(change))), self.assertRaises(ValueError):
                with self.start(**change):
                    self.fail('unusable input')
        self.assertEqual(list(self.owner.iterdir()), [])


if __name__ == '__main__':
    INPUTS = tuple(map(Path, sys.argv[1:]))
    unittest.main(argv=[sys.argv[0]], verbosity=2)
