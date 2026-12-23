from pathlib import Path
import copy,json,unittest
from verify_focused_native_review_plan import inspect,verify
HERE=Path(__file__).resolve().parent
CANDIDATE=HERE.parent/'employee-net11-candidate-0934'
class ReviewControls(unittest.TestCase):
    def setUp(self):
        self.plan=json.loads((HERE/'focused-native-review-plan.json').read_bytes())
    def test_review_only_exact_source_and_separated_plan(self):
        result=verify(CANDIDATE)
        self.assertEqual(14,result['source']['transforms'])
        self.assertEqual(10,result['plan']['plannedPhases'])
        self.assertFalse(result['plan']['nativeGranted'])
    def test_reusing_ordinary_success_as_focused_is_refused(self):
        self.plan['ordinaryCurrentEvidence']['focusedAccepted']=True
        with self.assertRaises(ValueError):inspect(self.plan)
    def test_cross_old_new_dependency_roots_is_refused(self):
        self.plan['toolchains']['candidate']['dependencyRoot']='historical-dependencies'
        with self.assertRaises(ValueError):inspect(self.plan)
    def test_cross_old_new_sdk_is_refused(self):
        self.plan['toolchains']['historical']['sdk']='11.0.100'
        with self.assertRaises(ValueError):inspect(self.plan)
    def test_reusing_historical_receipt_as_current_is_refused(self):
        lane=self.plan['lanes'][0];lane['proposedNativePhases'][0]['actualResult']=copy.deepcopy(lane['historicalPhases'][0])
        with self.assertRaises(ValueError):inspect(self.plan)
    def test_removing_failures_or_case_is_refused(self):
        self.plan['lanes'][1]['proposedNativePhases'][0]['expectedClassifiedFailures']=0
        with self.assertRaises(ValueError):inspect(self.plan)
    def test_removing_memory_or_unknown_process_guard_refused(self):
        del self.plan['mandatoryControls']['unknownProcessRefusesAdmission']
        with self.assertRaises(ValueError):inspect(self.plan)
    def test_new_native_grant_refused(self):
        self.plan['grants']['sdkGranted']=True
        with self.assertRaises(ValueError):inspect(self.plan)
if __name__=='__main__':unittest.main()
