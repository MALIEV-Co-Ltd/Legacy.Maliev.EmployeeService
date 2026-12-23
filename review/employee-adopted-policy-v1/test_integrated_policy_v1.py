import copy,json,os,unittest
from pathlib import Path
from verify_integrated_source_v1 import *
import qualify_integrated_native_v1 as native
ROOT=HERE.parents[1]
class Controls(unittest.TestCase):
    def test_manifest_and_exact_draft_adoption(self):
        manifest,digest=read_manifest(ROOT)
        self.assertEqual(len(manifest['additions']),len(ADDED))
        check_adoption(v3.parse(v3.read(ROOT,ADOPTION)))
        self.assertFalse(any(manifest['grants'].values()))
    def test_no_forged_final_approval(self):
        d=v3.parse(v3.read(ROOT,ADOPTION))
        for key in ('finalOwnerApproval','finalIndependentTechnicalAttestation','genuineHumanGitHubApproval','mergeAuthorized','deploymentAuthorized','branchRuleChangeAuthorized'):
            bad=dict(d);bad[key]=True
            with self.assertRaisesRegex(ValueError,'cannot grant'):check_adoption(bad)
    def test_exact_integrated_source(self):
        root=Path(os.environ['INTEGRATED_ROOT']);review=Path(os.environ['REVIEWED_POLICY_ROOT']);head=os.environ['INTEGRATED_HEAD']
        r=validate(root,review,head);self.assertEqual(r['applicationRows'],225)
        self.assertFalse(any(r['grants'].values()))
        with self.assertRaisesRegex(ValueError,'exact integrated PR head'):validate(root,review,v4.CANDIDATE)
    def test_no_stage_grant(self):
        src={'integrationHead':'a'*40,'integratedRows':270,'integrationManifestSha256':'b'*64}
        row={'stage':'final','lane':'address','integratedHead':'a'*40,'sdk':old.SDK,'sourceRows':270,'applicationRows':225,'policySha256':policy.POLICY_SHA,'integrationManifestSha256':'b'*64,'dependencyPins':old.PINS,'census':{'physicalMemFreeKiB':4194304,'nativeProcesses':[],'unknownProcesses':[]},'grants':GRANTS}
        native.validate_guard(row,'final','address',src)
        for key,value in [('sourceRows',225),('integratedHead',v4.CANDIDATE),('grants',{'mergeGranted':True})]:
            bad=copy.deepcopy(row);bad[key]=value
            with self.assertRaisesRegex(ValueError,'exact integrated'):native.validate_guard(bad,'final','address',src)
if __name__=='__main__':unittest.main()
