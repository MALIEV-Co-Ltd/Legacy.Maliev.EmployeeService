"""Direct behavior checks for the offline qualification request compiler."""
from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.EmployeeQualificationV1 import request as r
from tools.EmployeeProtectedReceiptV2 import preflight as p


def replace(args, key, value):
    changed = list(args)
    changed[changed.index(key) + 1] = value
    return changed


class QualificationRequest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.options = r.arguments(ARGUMENTS)
        cls.inputs = r.read_inputs(cls.options)
        cls.hold, cls.packet, cls.main, cls.binding, cls.retired, cls.later = cls.inputs
        cls.data = p.decode(cls.hold)['executionProjection']
        cls.review = p.decode(cls.packet['method.json'])

    def test_reference_selection_and_canonical_binding(self):
        for event, branch in sorted(r.TARGETS):
            with self.subTest(event=event, branch=branch):
                args = replace(replace(ARGUMENTS, '--event', event), '--branch', branch)
                raw = r.generate(args)
                envelope = p.decode(raw)
                self.assertEqual(raw, p.canonical(envelope) + b'\n')
                proposal = envelope['request']
                self.assertEqual(envelope['requestSha256'], p.sha(p.canonical(proposal)))
                self.assertEqual(proposal['status'], 'HOLD')
                self.assertEqual(proposal['controller'], self.binding)
                p.closed(proposal['authority'])
                for key in ('executionEvent', 'validationAuthorization', 'approvedRunner', 'workflowIdentity',
                            'runtimeEvidence', 'independentAcceptance', 'finalOwnerApproval', 'acceptedPolicyDigest'):
                    self.assertIsNone(proposal[key])
                plan = proposal['selectedPlan']
                self.assertNotIn('references', plan)
                self.assertEqual(proposal['selectedPlanSha256'], p.sha(p.canonical(plan)))
                self.assertEqual((plan['reference']['event'], plan['reference']['branch']), (event, branch))
                self.assertEqual(plan['reference']['originalInvocations'], 238 if event == 'push' else 290)
                self.assertEqual(len(plan['jobs']), 7)
                self.assertEqual(sum(len(job['phases']) for job in plan['jobs'].values()), 10)

    def test_exact_original_failures_and_protected_delta(self):
        source = r.source_contract(self.packet, self.data, self.review, self.main)
        failures = r.refused_jobs(self.packet, self.review, self.data)
        self.assertEqual([failures[lane]['failedStepNumbers'] for lane in ('metadata', 'address', 'signature')],
                         [[6, 15, 16], [5, 13, 14], [5, 13, 14]])
        self.assertEqual(source['subject']['tree'], source['originalIntegration']['tree'])
        self.assertNotEqual(source['subject']['commit'], source['originalIntegration']['commit'])
        self.assertEqual((len(source['edited']), len(source['added']), source['frozenControls']), (14, 44, 58))
        delta = source['dependency']
        self.assertEqual((len(delta['rows']), len(delta['conflicts'])), (10, 5))
        self.assertEqual(delta['firstRefusal'], 'Directory.Build.props')
        parser = source['paginationParser']
        self.assertEqual((parser['parentFiles'], len(parser['inputs'])), (224, 88))
        self.assertEqual(parser['subject']['commit'], source['subject']['parent'])
        self.assertFalse(parser['splitViewEquivalenceApproved'])

    def test_using_the_old_props_to_hide_the_refusal_fails(self):
        old = p.unpack(self.packet['source-historical.zip'], source=True)
        name = 'Directory.Build.props'
        with self.assertRaises(p.Invalid):
            r.source_contract(self.packet, self.data, self.review, self.main | {name:old[name]})

    def test_parser_scope_cannot_be_truncated_or_duplicated(self):
        key = p.DRAFT + 'pagination-v3.json'
        page = p.decode(self.main[key])
        for scope in (page['historicalScope'][:-1], page['historicalScope'][:-1] + page['historicalScope'][:1]):
            changed = self.main | {key:p.canonical(page | {'historicalScope':scope})}
            with self.assertRaises(p.Invalid):
                r.source_contract(self.packet, self.data, self.review, changed)

    def test_sdk_selector_exact_bytes_and_distinct_prior_material(self):
        deps = r.build_contract(self.packet, self.data, self.main)
        for role, sdk, runtime in [('historical', '10.0.403', '10.0.14'), ('current', '11.0.100', '11.0.0')]:
            item = deps['profiles'][role]
            self.assertEqual(item['selectorSha256'], p.sha(item['selectorLine'].encode()))
            self.assertEqual(item['globalJson']['sdk'], dict(version=sdk, rollForward='disable', allowPrerelease=False))
            self.assertEqual(item['toolchain']['runtime'], runtime)
        refs = deps['packageReferences']
        self.assertFalse(refs['freshRestoreObserved'])
        self.assertEqual((len(refs['historicalReconstruction']), len(refs['currentLocalObservation']),
                          refs['commonIdenticalArchives']), (140, 155, 72))

    def test_historical_peer_cannot_replace_current_peer(self):
        key = 'source-graph.json'
        graph = p.decode(self.packet[key])
        graph['sourceInputs']['currentDefaults'] = graph['sourceInputs']['historicalDefaults']
        with self.assertRaises(p.Invalid):
            r.build_contract(self.packet | {key:p.canonical(graph)}, self.data, self.main)

    def test_all_prior_identities_are_excluded(self):
        prior = self.data['retained']['excludedPriorTrxSha256']
        self.assertEqual(r.exclusions(self.retired, self.later, prior)['combinedCount'], 36111)
        for inputs in ((self.retired[65:], self.later, prior), (self.retired, b'[]', prior),
                       (self.retired, self.later, prior[1:]), (self.retired, self.later, prior[:1] + prior)):
            with self.assertRaises(p.Invalid):
                r.exclusions(*inputs)

    def test_unknown_duplicate_or_ambiguous_inputs_fail(self):
        for extra in (['--event', 'push'], ['--branch', 'main'], ['--approval', 'prior'], ['--execute'],
                      ['--controller-object', '/controller.commit'], ['--authorization', 'expired']):
            with self.assertRaises(p.Invalid):
                r.arguments(ARGUMENTS + extra)
        for event, branch in [('push', 'staging'), ('workflow_dispatch', 'main'), ('pull_request', 'refs/heads/main')]:
            with self.assertRaises(p.Invalid):
                r.arguments(replace(replace(ARGUMENTS, '--event', event), '--branch', branch))

    def test_altered_hold_and_earlier_approval_cannot_be_reused(self):
        held = p.decode(self.hold)
        for altered in (held | {'ownerApproval':'prior'}, held | {'status':'READY'},
                        held | {'authority':held['authority'] | {'executionGranted':True}}):
            with self.assertRaises(p.Invalid):
                r.compile_request(self.options, (p.canonical(altered) + b'\n', *self.inputs[1:]))

    def test_wrong_controller_tree_or_protected_commit_refused(self):
        wrong = self.options | {'--controller-tree':r.BASE_TREE}
        rows = p.decode(self.packet['tree-main.json'])['files']
        with self.assertRaises(p.Invalid):
            r.controller(wrong, self.main, rows)
        with self.assertRaises(p.Invalid):
            r.literal_commit(self.options['--controller-tree'], self.data['subject']['commit'],
                             self.packet['protected.commit'])

    def test_second_snapshot_must_agree(self):
        changed = (*self.inputs[:-1], self.later + b'\n')
        with mock.patch.object(r, 'read_inputs', side_effect=(self.inputs, changed)):
            with self.assertRaises(p.Invalid):
                r.generate(ARGUMENTS)


if __name__ == '__main__':
    ARGUMENTS = sys.argv[1:]
    unittest.main(argv=[sys.argv[0]], verbosity=2)
