"""Direct behavior tests against retained observations. No manufactured execution evidence."""
from pathlib import Path
import lzma
import sys
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.EmployeeProtectedJoinV4 import compare as review


def read_packet(path):
    """Read an offline test fixture in memory only. Every member is a regular tracked byte string."""
    inputs = dict(product={}, tools={}, documents={})
    with ZipFile(path) as packet:
        total = 0
        for entry in packet.infolist():
            section, _, name = entry.filename.partition('/')
            total += entry.file_size
            review.require(section in inputs and name not in inputs[section] and entry.external_attr >> 16 == 0o100644
                           and all(s not in ('', '.', '..') for s in name.split('/'))
                           and total <= 32 * 1024 * 1024, 'fixture membership')
            inputs[section][name] = packet.read(entry)
    return inputs


class SuccessorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packet = read_packet(Path(sys.argv[1]))

    def test_matching_receipts_carry_no_authority(self):
        actual = review.compare(**self.packet)
        self.assertEqual(actual['status'], 'HOLD')
        self.assertIsNone(actual['qualification'])
        self.assertIs(actual['equivalenceApproved'], False)
        self.assertIs(actual['executionGranted'], False)
        self.assertTrue(all(value is False for value in actual['authority'].values()))

        self.assertEqual(len(actual['authority']), 7)
        self.assertEqual(len(actual['preservedMainFailures']), 3)
        self.assertEqual(set(actual['preservedPrFailures']), {'address', 'signature', 'metadata', 'pagination'})
        self.assertEqual(actual['excludedIdentities'], 49266)
        self.assertEqual(actual['control'], 'c0b3ae0a8eb91cdfa35173934cd26b18f6c22420')
        self.assertEqual(actual['protected'], 'e37f7fae012edb0e6c9fce8cfc0da945c44746a9')
        self.assertEqual(actual['product'], '171216e3da31fdc552d749108272ff3c39440574')
        self.assertEqual(len({actual[k] for k in ('control', 'protected', 'controllerBase',
                                                    'product', 'testMerge')}), 5)

    def setUp(self):
        self.docs = self.packet['documents']

    def rejected(self, key, replacement=None, section='documents'):
        update = self.packet[section].copy()
        if replacement is None:
            del update[key]
        else:
            update[key] = replacement
        with self.assertRaises(review.Invalid):
            review.compare(**(self.packet | {section: update}))

    def test_control_parent_product_merge_and_controller_are_not_interchangeable(self):
        for role, other in [('parent', 'control'), ('control', 'parent'), ('product', 'merge'),
                            ('merge', 'product'), ('controller', 'product')]:
            with self.subTest(role=role):
                self.rejected(role + '.commit', self.docs[other + '.commit'])

    def test_controller_is_the_preceding_revision(self):
        self.rejected('tools/EmployeeExecutionV1/native_receipts.py', b'', 'tools')
        self.rejected('tools/EmployeeProtectedJoinV4/compare.py', b'', 'tools')

    def test_membership_and_stage_zero(self):
        self.rejected('tools/check-employee-fixture-cleanup.cs', section='product')
        self.rejected('untracked.txt', b'additional input', 'product')
        self.rejected('stage-zero', self.docs['stage-zero'].replace(b' 0\t', b' 1\t', 1))

    def test_checkout_representations_remain_distinct(self):
        self.rejected('source-main.zip', self.docs['source-historical.zip'])
        path = 'Legacy.Maliev.EmployeeService.Data/ScaffoldContext.ps1'
        self.rejected(path, self.packet['product'][path].replace(b'\n', b'\r\n'), 'product')

    def test_source_filters_and_workflows_cannot_change(self):
        method = review.decode(self.docs['method.json'])
        for path in (method['source']['frozen'][0]['path'], method['workflows']['metadata']['entry'],
                     '.github/workflows/employee-pagination-focused.yml'):
            with self.subTest(path=path):
                self.rejected(path, self.packet['product'][path] + b'\n', 'product')

    def test_event_must_still_record_failed_focused_jobs(self):
        changed = review.decode(self.docs['observed.json'])
        failed = next(j for r in changed['runs'] for j in r['jobs'] if j['conclusion'] == 'failure')
        failed['conclusion'] = 'success'
        self.rejected('observed.json', review.canonical(changed))

    def test_exporter_identity_and_per_target_retention(self):
        self.rejected('exporter.nupkg', self.docs['exporter.nupkg'] + b'\0')
        request = review.decode(self.docs['pull_request.json'])['request']
        for name in ('Legacy.Maliev.EmployeeService.Api', 'Legacy.Maliev.EmployeeService.Tests',
                     'Legacy.Maliev.ServiceDefaults'):
            graph = review.decode(lzma.decompress(self.docs['graphs.json.xz']))
            target = graph['comparison']['source']['targets'][name + ' / net11.0']
            target['actual'].append(review.NEW if name.endswith('Defaults') else review.OLD)
            with self.subTest(project=name), self.assertRaises(review.Invalid):
                review.packages(request, self.docs['source-graph.json'], graph, self.docs['exporter.nupkg'])

    def test_original_negative_categories_and_exits_remain_required(self):
        retained = review.decode(lzma.decompress(self.docs['cases.json.xz']))['retainedPhases']
        for lane in ('address', 'metadata', 'signature'):
            for key, replacement in [('exit', 0), ('categories', {})]:
                _, method, phases, _ = review.projection(self.docs['hold'], self.docs['method.json'])
                phases['historical/' + lane + '/baseline'][key] = replacement
                with self.subTest(lane=lane, field=key), self.assertRaises(review.Invalid):
                    review.historical_reports(self.docs, method, phases, retained)

    def test_prior_reports_remain_required_even_after_ordinary_success(self):
        self.rejected('17630410883.zip')
        self.rejected('17630305750.zip', self.docs['17630765313.zip'])
        self.rejected('attempt-01.json', self.docs['attempt-02.json'])

    def test_stale_or_repeated_identities(self):
        identities = review.decode(self.docs['all-exclusions.json'])
        self.rejected('all-exclusions.json', review.canonical(identities[:-1]))
        identities[-1] = identities[0]
        self.rejected('all-exclusions.json', review.canonical(identities))

    def test_no_document_or_extra_field_can_supply_an_approval(self):
        altered = review.decode(self.docs['hold'])
        altered['authority']['executionGranted'] = True
        self.rejected('hold', review.canonical(altered))
        self.rejected('approval.json', b'{"executionGranted":true}')


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]], verbosity=2)
