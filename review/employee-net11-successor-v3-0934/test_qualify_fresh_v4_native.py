import copy,os,unittest
from pathlib import Path
from qualify_fresh_v4_native import *
ROOT=Path(os.environ.get('EMPLOYEE_V4_CANDIDATE',HERE.parent/'employee-net11-candidate-v4'))
class Controls(unittest.TestCase):
    def test_exact_native_source_and_historical_controls(self):
        for lane in LANES:
            r=controls(ROOT,lane);self.assertEqual(r['sourceRows'],225);self.assertEqual(r['grants'],v3.GRANTS)
    def test_exact_lanes(self):
        self.assertEqual(sum(v[0] for s in LANES.values() for v in s.values()),1705)
        with self.assertRaisesRegex(ValueError,'closed'):phases('production')
    def test_preexisting_receipts_not_fresh(self):
        self.assertEqual(len({p[0] for roster in PHASES.values() for p in roster.values()}),10)
    def test_stage_rejection(self):
        row={'stage':'final','lane':'address','candidate':v4.CANDIDATE,'sdk':old.SDK,'sourceRows':225,'dependencyPins':old.PINS,'census':{'physicalMemFreeKiB':4194304,'nativeProcesses':[],'unknownProcesses':[]},'grants':v3.GRANTS}
        validate_guard(row,'final','address')
        for key,value in [('sdk','10.0.403'),('sourceRows',224),('candidate',v3.HEAD),('grants',{'runtimeQualified':True}),('stage','pre-sdk'),('lane','pagination')]:
            bad=copy.deepcopy(row);bad[key]=value
            with self.assertRaisesRegex(ValueError,'exact per-stage'):validate_guard(bad,'final','address')
        for key,value in [('physicalMemFreeKiB',4194303),('nativeProcesses',[123]),('unknownProcesses',[123])]:
            bad=copy.deepcopy(row);bad['census'][key]=value
            with self.assertRaisesRegex(ValueError,'empty process census'):validate_guard(bad,'final','address')
if __name__=='__main__':unittest.main()
