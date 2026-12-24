import copy,unittest
from pathlib import Path
import employee_v2_private_proposal as v
class PrivateControls(unittest.TestCase):
    def setUp(self): self.args=v.load(Path(__file__).resolve().parent)
    def refuse(self, mutate):
        a=copy.deepcopy(self.args);mutate(a)
        with self.assertRaises((ValueError,KeyError,TypeError)):v.verify(*a)
    def test_positive_no_grant(self):
        result=v.verify(*self.args);self.assertEqual(result['currentIntegratedTests'],1705);self.assertTrue(all(x is False for x in result['authority'].values()));self.assertIsNone(result['finalOwnerApproval'])
    def test_scope_changed(self):self.refuse(lambda a:a[0]['scope'].update(candidate='wrong'))
    def test_frozen_guard_missing(self):self.refuse(lambda a:a[1]['commits'][v.BASE]['rows'].pop())
    def test_original_gate_mutated(self):self.refuse(lambda a:a[1]['commits'][v.INTEGRATED]['rows'][0].update(sha='wrong'))
    def test_historical_run_attempt(self):self.refuse(lambda a:a[1]['runs'][0].update(run_attempt=2))
    def test_historical_missing(self):self.refuse(lambda a:a[2]['rawOriginalReplay'].pop())
    def test_historical_classification_drift(self):self.refuse(lambda a:a[2]['rawOriginalReplay'][-1].update(classifiedFailures=0))
    def test_historical_parser_not_replayed(self):self.refuse(lambda a:a[2]['rawOriginalReplay'][0].update(originalRawReplay=False))
    def test_integrated_source_wrong(self):self.refuse(lambda a:a[3]['artifacts'][0]['receipt'].update(integratedHead='wrong'))
    def test_integrated_old_receipt(self):self.refuse(lambda a:a[3]['artifacts'][0]['receipt'].update(runId='51262639494'))
    def test_integrated_wrong_sdk(self):self.refuse(lambda a:a[3]['artifacts'][0]['receipt'].update(sdk='10.0.403'))
    def test_integrated_bad_job(self):self.refuse(lambda a:a[3]['jobs'][0].update(conclusion='failure'))
    def test_integrated_missing_lane(self):self.refuse(lambda a:a[3]['artifacts'].pop())
    def test_integrated_duplicate_lane(self):self.refuse(lambda a:a[3]['artifacts'].append(a[3]['artifacts'][0]))
    def test_integrated_trx_missing(self):self.refuse(lambda a:a[3]['artifacts'][0]['rawTrx'].clear())
    def test_forged_final_owner(self):self.refuse(lambda a:a[4].update(finalOwnerApproval='synthetic must never grant'))
    def test_prior_authority_change(self):self.refuse(lambda a:a[0]['authority'].update(mergeGranted=True))
    def test_forged_grant(self):self.refuse(lambda a:a[3]['artifacts'][0]['receipt']['sealedGrants'].update(originalFocusedGateSatisfied=True))
    def test_original_gate_false_success(self):self.refuse(lambda a:a[3]['artifacts'][0]['receipt'].update(originalFocusedGateSatisfied=True))
if __name__=='__main__':unittest.main(verbosity=2)
