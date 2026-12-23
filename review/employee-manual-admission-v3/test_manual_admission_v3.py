import copy,unittest
from unittest.mock import patch
from manual_admission_v3 import *
class Controls(unittest.TestCase):
    def setUp(self):
        self.p=config();p=self.p
        self.pins={'manualControllerHead':'a'*40,'manualControllerTree':'b'*40,'manualPolicySha256':POLICY_SHA,'manualWorkflowSha256':'c'*64,'manualControllerSha256':'d'*64}
        self.live={'pr':118,'head':p['candidateHead'],'baseHead':p['baseHead'],'baseRef':'main','openDraft':True,'mainHead':p['baseHead'],'checkName':'validate / validate','checkId':158372998110,'checkConclusion':'success','allReviewThreadsResolved':True}
        self.rules={'observedAtUtc':'2026-12-23T06:10:00Z','rule':copy.deepcopy(prior.config()['expectedRuleReadback'])}
        self.root={'confirmedChatCommentId':900001,'chatConfirmationVerifiedByRoot':True,'nativeTechnicalReviewVerifiedByRoot':True,'independentAIIdentityClaim':False,'privateReviewDigest':'e'*64,'reviewedAtUtc':'2026-12-23T06:00:00Z','chatConfirmedAtUtc':'2026-12-23T06:12:00Z'}
        self.now=datetime(2026,12,23,6,15,tzinfo=timezone.utc)
        self.body=comment_body('A',p,self.pins,self.root['privateReviewDigest'])
        self.rest,self.graph=self.fixture(self.root['confirmedChatCommentId'],self.body,'2026-12-23T06:11:00Z')
    def fixture(self,i,body,when):
        repo=self.p['repository'];owner=self.p['owner']
        rest={'id':i,'user':{'id':owner['githubActorId'],'login':owner['githubLogin']},'author_association':'MEMBER','issue_url':f'https://api.github.com/repos/{repo}/issues/118','html_url':f'https://github.com/{repo}/pull/118#issuecomment-{i}','body':body,'node_id':'synthetic-node-'+str(i),'created_at':when,'updated_at':when}
        graph={'id':rest['node_id'],'body':body,'url':rest['html_url'],'author':{'login':owner['githubLogin']},'createdAt':when,'updatedAt':when,'lastEditedAt':None}
        return rest,graph
    def stage_a(self):
        return verify_stage_a(self.p,self.pins,self.root['confirmedChatCommentId'],self.rest,self.graph,self.root,self.live,self.rules,self.now)
    def reject_a(self,msg):
        with self.assertRaisesRegex(ValueError,msg):self.stage_a()
    def final_fixture(self):
        a=self.stage_a()
        f={'workflowId':465037752,'workflowPath':'.github/workflows/employee-adopted-policy-v1-draft-integration.yml','runId':51270230442,'attempt':2,'head':self.p['candidateHead'],'tree':self.p['candidateTree'],'manifestSha256':self.p['integratedManifestSha256'],'noDeploy':True,'originalGatesPreserved':True,'allJobsSuccess':True,'passed':1705,'failed':0,'originalPolicyReplayPhases':10,'sourceRows':268,'applicationRows':225,'allNamedRawParsersReplayed':True,'rootAuthenticatedArtifactReadback':True,'rawTrxSha256':[hex(i)[2:]*64 for i in (1,2,3,4,5)],'artifactSha256':[hex(i)[2:]*64 for i in (6,7,8,9)],'authority':NO_GRANTS,'completedAtUtc':'2026-12-23T06:40:00Z'}
        sec={'head':self.p['candidateHead'],'requiredCheck':'validate / validate','requiredCheckGreen':True,'fullAllRefScannerBefore':13,'fullAllRefScannerAfter':0,'materializedCandidateUnexceptedClean':True,'historicalIncidentDisposition':'approved-exact-13-only-no-new-unresolved','rootAuthenticatedReadback':True,'gitGuardianDisposition':'not-present-verified','observedAtUtc':'2026-12-23T06:43:00Z'}
        root={'confirmedChatCommentId':900002,'chatConfirmationVerifiedByRoot':True,'nativeTechnicalReviewVerifiedByRoot':True,'independentAIIdentityClaim':False,'privateReviewDigest':'f'*64,'reviewedAtUtc':'2026-12-23T06:41:00Z','chatConfirmedAtUtc':'2026-12-23T06:45:00Z'}
        previous={'stageACommentId':900001,'validationRunId':f['runId'],'validationAttempt':f['attempt'],'freshRawEvidenceDigest':digest(f),'liveSecurityReadbackDigest':digest(sec)}
        body=comment_body('B',self.p,self.pins,root['privateReviewDigest'],previous)
        rest,graph=self.fixture(900002,body,'2026-12-23T06:44:00Z')
        rules={'observedAtUtc':'2026-12-23T06:43:00Z','rule':copy.deepcopy(prior.config()['expectedRuleReadback'])}
        now=datetime(2026,12,23,6,46,tzinfo=timezone.utc)
        return [self.p,self.pins,a,f,sec,900002,rest,graph,root,self.live,rules,now]
    def test_synthetic_stage_a_only(self):
        r=self.stage_a();self.assertFalse(r['actualValidationRerunAuthorized']);self.assertFalse(any(r['authority'].values()))
    def test_synthetic_stage_b_only(self):
        r=verify_stage_b(*self.final_fixture());self.assertFalse(r['actualMergeAuthorized']);self.assertFalse(any(r['authority'].values()))
    def test_actual_invocation_denied(self):
        with patch.dict(os.environ,{'GITHUB_EVENT_NAME':'workflow_dispatch'},clear=True):
            with self.assertRaisesRegex(ValueError,'draft review PR only'):review(Path('.'),Path('.'),Path('.'),Path('.'),Path('.'))
    def test_wrong_numeric_owner(self):
        self.rest['user']['id']=999;self.reject_a('authenticated numeric')
    def test_wrong_comment_pr(self):
        self.rest['issue_url']=self.rest['issue_url'].replace('118','117');self.reject_a('exact candidate PR')
    def test_wrong_confirmation_id(self):
        self.rest['id']+=1;self.reject_a('exact owner-confirmed comment ID')
    def test_root_unverified(self):
        self.root['chatConfirmationVerifiedByRoot']=False;self.reject_a('root independently verified')
    def test_false_machine_identity_claim(self):
        self.root['independentAIIdentityClaim']=True;self.reject_a('root independently verified')
    def test_body_mutation(self):
        self.rest['body']+='\nmerge now';self.reject_a('unaltered exact')
    def test_edited_even_same_created_updated(self):
        self.graph['lastEditedAt']=self.graph['createdAt'];self.reject_a('edited owner')
    def test_advanced_main(self):
        self.live['mainHead']='other';self.reject_a('exact current candidate')
    def test_stale_rule_readback(self):
        self.rules['observedAtUtc']='2026-12-22T01:00:00Z';self.reject_a('fresh unchanged')
    def test_stage_b_old_attempt_rejected(self):
        f=self.final_fixture();f[3]['attempt']=1
        with self.assertRaisesRegex(ValueError,'exact fresh'):verify_stage_b(*f)
    def test_stage_b_reused_raw_trx(self):
        f=self.final_fixture();f[3]['rawTrxSha256'][0]=prior.config()['nativeArtifacts']['pagination']['phases']['candidate'][0]
        with self.assertRaisesRegex(ValueError,'reuse or missing'):verify_stage_b(*f)
    def test_stage_b_unverified_security(self):
        f=self.final_fixture();f[4]['gitGuardianDisposition']='unknown'
        with self.assertRaisesRegex(ValueError,'GitGuardian'):verify_stage_b(*f)
    def test_stage_b_same_comment_refused(self):
        f=self.final_fixture();f[5]=900001
        with self.assertRaisesRegex(ValueError,'separate exact Stage A'):verify_stage_b(*f)
    def test_stage_b_pre_validation_comment_refused(self):
        f=self.final_fixture();f[6]['created_at']='2026-12-23T06:20:00Z'
        with self.assertRaisesRegex(ValueError,'must follow actual fresh'):verify_stage_b(*f)
if __name__=='__main__':unittest.main()
