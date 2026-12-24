import copy, io, unittest, zipfile
from employee_v4_dispatcher import *
class DispatcherControls(unittest.TestCase):
    def fixture(self,passed=1,failed=0):
        return (f'<TestRun xmlns="{NS["t"]}"><ResultSummary><Counters total="{passed+failed}" executed="{passed+failed}" passed="{passed}" failed="{failed}"/></ResultSummary></TestRun>').encode()
    def zip(self,name='evidence.trx',raw=b'abc'):
        b=io.BytesIO()
        with zipfile.ZipFile(b,'w') as z:z.writestr(name,raw)
        return b.getvalue()
    def test_closed_current_and_historical_routes(self):
        self.assertEqual((len(ARTIFACTS),sum(len(p) for p in PHASES.values())),(7,10))
        self.assertEqual(len({x[0] for p in PHASES.values() for x in p.values()}),10)
        self.assertNotEqual(SDK['current'],SDK['historical'])
    def test_unknown_role(self):
        with self.assertRaisesRegex(ValueError,'closed'):dispatch('production','metadata')
    def test_unknown_phase_lane(self):
        with self.assertRaisesRegex(ValueError,'closed'):dispatch('historical','pagination')
    def test_exact_zip(self):
        data=self.zip();self.assertEqual(unpack(data,sha(data)),{'evidence.trx':b'abc'})
    def test_wrong_digest(self):
        data=self.zip()
        with self.assertRaisesRegex(ValueError,'archive digest'):unpack(data,'0'*64)
    def test_zip_traversal(self):
        data=self.zip('../evidence.trx')
        with self.assertRaisesRegex(ValueError,'unsafe ZIP'):unpack(data,sha(data))
    def test_wrong_artifact_identity(self):
        iden,_=dispatch('current','pagination');run,jid,aid,head,digest=iden
        meta={'id':aid,'expired':False,'digest':'sha256:'+digest,'workflow_run':{'id':run,'head_sha':head}}
        job={'id':jid,'run_id':run,'head_sha':head,'status':'completed','conclusion':'success'}
        validate_metadata(meta,job,iden)
        for key in ('id','head_sha','run_id','status','conclusion'):
            bad=copy.deepcopy(job);bad[key]='unknown'
            with self.assertRaisesRegex(ValueError,'exact successful job'):validate_metadata(meta,bad,iden)
        meta['expired']=True
        with self.assertRaisesRegex(ValueError,'artifact identity'):validate_metadata(meta,job,iden)
    def test_synthetic_phase_integrity_only(self):
        raw=self.fixture(2,1)
        expected=(sha(raw),2,1,{'classified':1})
        row={'phase':'baseline','selected':3,'passed':2,'failed':1,'measured':True,'categories':{'classified':1},'baselineFailureNoticesJoined':1,'trxSha256':sha(raw),**GRANTS}
        check_phase(row,'baseline',expected,raw)
        for key,value in [('sdkGranted',True),('executionGranted',True),('runtimeQualified',True),('baselineFailureNoticesJoined',0),('categories',{}),('passed',3),('phase','candidate')]:
            bad=dict(row);bad[key]=value
            with self.assertRaises(ValueError):check_phase(bad,'baseline',expected,raw)
        with self.assertRaisesRegex(ValueError,'raw TRX'):check_phase(row,'baseline',expected,self.fixture())
    def test_unsafe_xml(self):
        with self.assertRaisesRegex(ValueError,'unsafe'):counts(b'<!DOCTYPE root>',1,0)
    def test_redirect_origin_and_credentials(self):
        allowed_artifact_redirect('https://a.blob.core.windows.net/signed')
        for url in ('http://a.blob.core.windows.net/signed','https://evil.example/signed','https://me:pass@a.blob.core.windows.net/signed'):
            with self.assertRaises(ValueError):allowed_artifact_redirect(url)
    def test_counter_drift(self):
        with self.assertRaisesRegex(ValueError,'counter drift'):counts(self.fixture(1,0),2,0)
if __name__=='__main__':unittest.main()
