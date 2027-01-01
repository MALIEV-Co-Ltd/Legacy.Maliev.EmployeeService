"""Exercise the inert plan against the exact retained HOLD and packet."""
import copy
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.EmployeeProtectedReceiptV2 import preflight as reader
from tools.EmployeeProtectedJoinV3 import trigger_equivalence_v1 as trigger
from tools.EmployeeQualificationV1 import runner


class RunnerRequest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        config = reader.read_file(Path(reader.__file__).with_name('contract.json'), 32768)
        reader.require(reader.sha(config) == reader.CONTRACT, 'prior contract')
        root = reader.directory(PACKET)
        try:
            cls.method = reader.read_packet(root, reader.decode(config))['method.json']
        finally:
            os.close(root)
        cls.hold = reader.read_file(Path(HOLD), 128*1024)
        cls.data, cls.review, cls.specs, cls.exclusions = trigger.projection(cls.hold, cls.method)
        cls.plan = runner.job_plan(cls.hold, cls.method)

    def test_only_four_original_reference_shapes(self):
        pairs = [('push', 'main')] + [('pull_request', b) for b in ('main', 'develop', 'staging')]
        self.assertEqual(set(self.plan['references']), {e+'/'+b for e, b in pairs})
        digests = set()
        for event, branch in pairs:
            plan = runner.select_plan(self.plan, event, branch)
            self.assertNotIn('references', plan)
            self.assertEqual('HOLD', plan['status'])
            self.assertIs(False, plan['executionGranted'])
            self.assertIs(False, plan['approvalAccepted'])
            target = plan['reference']
            self.assertEqual((event, branch), (target['event'], target['branch']))
            self.assertEqual(238 if event == 'push' else 290, target['originalInvocations'])
            self.assertEqual(212, target['originalDeclarationCount'])
            self.assertEqual(26 + 3*(4+2), target['additionalInvocations'])
            digests.add(runner.plan_sha256(plan))
        self.assertEqual(4, len(digests))

    def test_trigger_specific_pagination_and_original_control_order(self):
        for target in self.plan['references'].values():
            first, repeated = 'metadata/63/pagination', 'pagination/51/pagination'
            push = target['event'] == 'push'
            order = target['sequence']
            self.assertEqual(['metadata/62/metadata'] + ([] if push else [first]), order['current/metadata'])
            self.assertEqual(['dependency', first if push else repeated], order['current/pagination'])
            self.assertEqual(not push, repeated in target['calls'])
            for lane in ('metadata', 'address', 'signature'):
                job = 'historical/' + lane
                self.assertEqual([job+'/79', job+'/90'], order[job])
                self.assertEqual([4, 2], [target['calls'][key]['declarationCount'] for key in order[job]])

    def test_distinct_original_and_companion_obligations(self):
        for target in self.plan['references'].values():
            entries = target['calls']
            pairs = {key for key, v in entries.items() if len(v['invocations']) == 2}
            self.assertEqual({'dependency', 'metadata/62/metadata', 'address/54/address', 'signature/172/signature'}, pairs)
            for key, call in entries.items():
                self.assertEqual('stdout' if key.endswith('/pagination') else 'stderr', call['stream'])
                if key not in pairs:
                    self.assertEqual(['named-original'], [p['role'] for p in call['invocations']])
                    continue
                first, second = call['invocations']
                self.assertEqual(('count-only', 'verbose-companion'), (first['role'], second['role']))
                self.assertEqual(first['argv'] + ['-v'], second['argv'])
            self.assertNotEqual(entries['address/54/address']['modules'], entries['signature/172/signature']['modules'])

    def test_ordered_native_filter_and_unmodified_parser_identity(self):
        seen = set()
        for key, job in self.plan['jobs'].items():
            track, lane = key.split('/')
            reference = self.data['tracks'][track]['jobs'][lane]
            self.assertEqual([x['identity'] for x in reference['phases']], [p['identity'] for p in job['phases']])
            self.assertEqual(reference['parserChain'], job['parserChain'])
            previous = 8
            for phase in job['phases']:
                name = phase['identity']
                expected = self.specs[name]
                self.assertNotIn(name, seen)
                seen.add(name)
                self.assertLess(previous, phase['step'])
                self.assertLess(phase['step'], phase['parserStep'])
                self.assertLess(phase['parserStep'], job['uploadStep'])
                previous = phase['parserStep']
                argv = phase['requested']['argv']
                self.assertEqual(expected['filter'], argv[argv.index('--filter')+1])
                self.assertEqual(['timeout', '--signal=TERM', '--kill-after=15s',
                                  str(min(600, expected['nativeTimeoutSeconds']))+'s', 'dotnet', 'test'], argv[:6])
                parser = phase['parser']
                self.assertEqual(['python3', '-B', expected['parser'], 'verify'], parser['argv'][:4])
                self.assertEqual(expected['parserSha256'], parser['sha256'])
                self.assertEqual(expected['rosterSha256'], parser['rosterSha256'])
                self.assertTrue(parser['separateCleanProcess'])
                self.assertIsNone(expected['measuredResult'])
        self.assertEqual(set(self.specs), seen)

    def test_proposed_release_restore_and_distinct_audits(self):
        for name, job in self.plan['jobs'].items():
            restore, build, audit = job['build']['actions']
            self.assertEqual(['restore', 'build', 'list'], [v['argv'][5] for v in (restore, build, audit)])
            self.assertEqual(['180s', '300s', '120s'], [v['argv'][3] for v in (restore, build, audit)])
            self.assertIn('Release', build['argv'])
            self.assertIn('--warnaserror', build['argv'])
            self.assertIn('--include-transitive', audit['argv'])
            self.assertIn('--vulnerable', audit['argv'])
            self.assertEqual(5, job['build']['distinctAuditedProjects'])
            if name.startswith('current/'):
                self.assertEqual(self.data['subject']['commit'], job['build']['sourceCommit'])
                self.assertNotEqual(job['build']['templateCommit'], job['build']['sourceCommit'])

    def test_disjoint_pagination_parser_and_build(self):
        job = self.plan['jobs']['current/pagination']
        phase, = job['phases']
        parser = phase['parser']
        extra = parser['focused']
        self.assertEqual(self.data['subject']['parent'], parser['sourceCommit'])
        self.assertEqual(self.data['subject']['commit'], extra['candidateSource'])
        self.assertEqual((224, 88), (extra['predecessorRows'], extra['comparatorPaths']))
        self.assertEqual('runner-focused/native', phase['requested']['resultsDirectory'])
        self.assertEqual('runner-focused/build.log', job['build']['actions'][1]['output'])
        self.assertEqual(13, len(set(extra['originalFields'])))
        self.assertEqual(49, phase['result']['selected'])
        self.assertEqual(4, len(parser['argv']))

    def test_historical_failures_and_guards_remain_required(self):
        totals = {'historical': [0, 0, 0], 'current': [0, 0, 0]}
        for key, job in self.plan['jobs'].items():
            role = key.split('/')[0]
            counts = totals[role]
            counts[2] += len(job['guardMembers'])
            if role == 'historical':
                self.assertEqual('sdk-guard.jsonl', job['guardMembers']['pre-sdk'])
                self.assertEqual([166, 177, 187], [p['rows'] for p in job['historical']['prepareInOrder']])
            else:
                self.assertEqual('pre-sdk-guard.jsonl', job['guardMembers']['pre-sdk'])
            for test in job['phases']:
                expected = test['result']
                counts[0] += expected['passed']
                counts[1] += expected['failed']
                self.assertEqual(int(test['identity'].endswith('/baseline')), expected['exit'])
                self.assertEqual(expected['failed'], expected['baselineFailureNoticesJoined'])
                self.assertEqual(expected['failed'], sum(expected['categories'].values()))
        self.assertEqual({'historical': [834, 194, 20], 'current': [1705, 0, 25]}, totals)
        self.assertEqual(30, len(set(self.plan['custody']['previousRawDigests'])))
        self.assertIn('cancellation', self.plan['recovery']['on'])

    def test_metadata_splits_the_two_turns_and_reserves_settlement(self):
        group = self.plan['jobs']['current/metadata']
        first, last = group['phases']
        self.assertEqual([180, 540], [x['timing']['seconds'] for x in (first, last)])
        self.assertEqual([4, 10], [x['timing']['stepMinutes'] for x in (first, last)])
        self.assertLess(first['parserStep'], last['step'])
        self.assertEqual(100, group['timing']['remainingBeforeSupportAndCleanupSeconds'])
        self.assertEqual(0, runner.deadline_margin(group, elapsed_seconds=0, completed=(),
                                                  support_seconds=60, cleanup_seconds=40))
        self.assertEqual(10, runner.deadline_margin(group, elapsed_seconds=185, completed=('restore',),
                                                   support_seconds=60, cleanup_seconds=40))

    def test_deadline_deficit_missing_reserve_and_out_of_order_progress_refused(self):
        group = self.plan['jobs']['current/metadata']
        for elapsed, prefix, support, cleanup in [(1, (), 60, 40), (0, (), 60, 0), (0, (), 0, 40),
                                                 (0, ('build',), 60, 40), (0, (), True, 40), (1500, (), 1, 1)]:
            with self.subTest(elapsed=elapsed, prefix=prefix, support=support, cleanup=cleanup):
                with self.assertRaises(ValueError):
                    runner.deadline_margin(group, elapsed_seconds=elapsed, completed=prefix,
                                           support_seconds=support, cleanup_seconds=cleanup)

    def test_original_bytes_and_reference_required(self):
        for hold, method in [(self.hold + b'\n', self.method), (self.hold, self.method[:-1])]:
            with self.assertRaises(ValueError):
                runner.job_plan(hold, method)
        for event, branch in [('push', 'staging'), ('workflow_dispatch', 'main'),
                              ('pull_request', 'refs/heads/main'), ('push', None)]:
            with self.assertRaises(ValueError):
                runner.select_plan(self.plan, event, branch)

    def test_selected_copy_cannot_change_another_request(self):
        selected = runner.select_plan(self.plan, 'push', 'main')
        selected['jobs']['current/metadata']['phases'].clear()
        self.assertEqual(2, len(self.plan['jobs']['current/metadata']['phases']))
        altered = copy.deepcopy(self.plan)
        del altered['references']['pull_request/main']['calls']['metadata/63/pagination']
        with self.assertRaises(ValueError):
            runner.select_plan(altered, 'push', 'main')
        altered = copy.deepcopy(self.plan)
        altered['jobs']['historical/metadata']['phases'][0]['result']['failed'] = 0
        with self.assertRaises(ValueError):
            runner.select_plan(altered, 'push', 'main')


if __name__ == '__main__':
    PACKET, HOLD = sys.argv[1:]
    unittest.main(argv=[sys.argv[0]], verbosity=2)
