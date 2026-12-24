import copy,unittest
from unittest.mock import patch
from verify_employee_admission_policy_v1_draft import *
class Controls(unittest.TestCase):
    def test_exact_draft(self):
        p=load_policy();self.assertEqual(p['scope']['historicalGateRows'],58);self.assertFalse(any(p['authority'].values()))
    def test_policy_digest_reseal_refused(self):
        with patch.object(v3,'read',return_value=b'{}'):
            with self.assertRaisesRegex(ValueError,'unreviewed policy digest'):load_policy()
    def test_no_authority(self):
        p=load_policy()
        for key in GRANTS:
            q=copy.deepcopy(p);q['authority'][key]=True
            with self.assertRaisesRegex(ValueError,'cannot grant'):inspect_policy(q)
    def test_no_forged_owner_or_review(self):
        p=load_policy()
        for key in p['approval']:
            q=copy.deepcopy(p);q['approval'][key]='simulated-approval'
            with self.assertRaisesRegex(ValueError,'genuinely absent'):inspect_policy(q)
    def test_scope_drift(self):
        p=load_policy();p['scope']['candidate']=v3.HEAD
        with self.assertRaisesRegex(ValueError,'scope mismatch'):inspect_policy(p)
    def test_original_gate_removed(self):
        p=load_policy();p['frozenOriginalGateRows'].pop()
        with self.assertRaisesRegex(ValueError,'exact original gate inventory'):inspect_policy(p)
    def test_scanner_policy_broadened(self):
        p=load_policy();p['scanner']['newExceptionsAllowed']=True
        with self.assertRaisesRegex(ValueError,'exact scanner'):inspect_policy(p)
    def test_unknown_process_allowed(self):
        p=load_policy();p['mandatoryControls']['unknownProcessRefuses']=False
        with self.assertRaisesRegex(ValueError,'no omitted'):inspect_policy(p)
    def test_duplicated_receipt(self):
        p=load_policy();p['freshCurrentArtifacts']['pagination']['phases']['candidate'][0]=p['freshCurrentArtifacts']['address']['phases']['candidate'][0]
        with self.assertRaisesRegex(ValueError,'distinct raw TRX'):inspect_policy(p)
    def test_run_identity_drift(self):
        p=load_policy();r=p['runs'][0];good={'id':r['id'],'workflow_id':r['workflowId'],'head_sha':r['head'],'run_attempt':1,'name':r['name'],'path':r['path'],'event':'pull_request','status':'completed','conclusion':'success'}
        verify_run(r,good)
        for k in good:
            changed=dict(good);changed[k]='other'
            with self.assertRaisesRegex(ValueError,'exact successful workflow'):verify_run(r,changed)
if __name__=='__main__':unittest.main()
