from pathlib import Path
import unittest
from qualify_remaining_candidate import SPECS,historical_controls,historical_lane,validate_receipt
HERE=Path(__file__).resolve().parent
CANDIDATE=HERE.parent/'employee-net11-candidate-0934'
class RemainingReviewControls(unittest.TestCase):
    def test_all_original_historical_parser_control_suites_unchanged(self):
        for lane,expected in [('metadata',120),('address',33),('signature',33)]:
            with self.subTest(lane=lane):self.assertEqual(expected,historical_controls(CANDIDATE,lane)['historicalParserControls'])
    def example(self):
        return {'phase':'candidate','selected':614,'passed':614,'failed':0,'measured':True,'categories':{},'baselineFailureNoticesJoined':0,'executionGranted':False,'sdkGranted':False,'runtimeQualified':False,'trxSha256':'f'*64}
    def test_fresh_shape_and_closed_counts(self):
        self.assertEqual(614,validate_receipt('address','candidate',self.example(),'f'*64)['passed'])
        self.assertEqual([119,442,614,481],[n for s in SPECS.values() for n,_ in s['phases'].values()])
    def test_reused_historical_receipt_refused(self):
        old=historical_lane('address')['historicalPhases'][-1]['trx'];r=self.example();r['trxSha256']=old
        with self.assertRaisesRegex(ValueError,'historical receipt reused'):validate_receipt('address','candidate',r,old)
    def test_short_roster_and_grant_drift_refused(self):
        r=self.example();r['passed']=613
        with self.assertRaises(ValueError):validate_receipt('address','candidate',r,'f'*64)
        r=self.example();r['runtimeQualified']=True
        with self.assertRaises(ValueError):validate_receipt('address','candidate',r,'f'*64)
    def test_baseline_or_ambiguous_digest_refused(self):
        with self.assertRaises(ValueError):validate_receipt('address','baseline',self.example(),'f'*64)
        with self.assertRaises(ValueError):validate_receipt('address','candidate',self.example(),'e'*64)
if __name__=='__main__':unittest.main()
