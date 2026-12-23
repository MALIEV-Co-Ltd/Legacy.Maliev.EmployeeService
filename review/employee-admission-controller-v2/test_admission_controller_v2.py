import base64,copy,os,subprocess,tempfile,unittest
from unittest.mock import patch
from datetime import datetime,timezone
from admission_controller_v2 import *
class Controls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Synthetic fixture keys are temporary; never a persistent trust anchor.
        cls.temp=tempfile.TemporaryDirectory(prefix='employee-synthetic-signers-only-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.keypaths={};cls.public={}
        for who in ('reviewer','rules'):
            path=Path(cls.temp.name)/who
            subprocess.run(['openssl','genpkey','-algorithm','ED25519','-out',str(path)],check=True,capture_output=True)
            cls.keypaths[who]=path
            cls.public[who]=subprocess.check_output(['openssl','pkey','-in',str(path),'-pubout']).decode()
    def sign(self,who,value):
        with tempfile.TemporaryDirectory(prefix='employee-synthetic-signature-only-') as td:
            p=Path(td);(p/'message').write_bytes(canonical(value))
            raw=subprocess.check_output(['openssl','pkeyutl','-sign','-inkey',str(self.keypaths[who]),'-rawin','-in',str(p/'message')])
            return base64.b64encode(raw).decode()
    def setUp(self):
        self.p=config();p=self.p
        self.pins={'controlHead':'a'*40,'controlTree':'b'*40,'controllerSha256':'c'*64,'activationWorkflowSha256':'d'*64,'controlPolicySha256':CONFIG_SHA,'activationFilePresent':True}
        self.ctx={'eventName':'workflow_dispatch','actor':p['owner']['githubLogin'],'actorId':str(p['owner']['githubActorId']),'triggeringActor':p['owner']['githubLogin'],'senderId':p['owner']['githubActorId'],'repository':p['repository'],'runAttempt':'1','workflowSha':self.pins['controlHead'],'workflowRef':p['repository']+'/'+ACTIVE_WORKFLOW+'@refs/heads/test-external-control','ref':'refs/heads/test-external-control'}
        self.proof={'candidateHead':p['candidateHead'],'candidateTree':p['candidateTree'],'policySha256':p['adoptedPolicySha256'],'manifestSha256':p['integratedManifestSha256'],'integratedNativePassed':1705,'originalPolicyReplayPhases':10,'exactEvidenceVerified':True,'authority':NO_GRANTS}
        base={'candidateHead':p['candidateHead'],'candidateTree':p['candidateTree'],'adoptedPolicySha256':p['adoptedPolicySha256'],'integratedManifestSha256':p['integratedManifestSha256'],'controlRef':self.ctx['ref'],**{k:v for k,v in self.pins.items() if k!='activationFilePresent'}}
        att={**base,'reviewerIdentity':'SYNTHETIC-independent-technical-reviewer','reviewerKind':'independent-technical-review','reviewedExactHead':True,'criticalFindings':[],'namedOriginalProofReviewed':True,'notHumanGitHubApproval':True,'reviewedAtUtc':'2026-12-23T06:00:00Z'}
        self.live={'pr':118,'head':p['candidateHead'],'baseHead':p['liveCandidate']['baseHead'],'baseRef':'main','openDraft':True,'mainHead':p['liveCandidate']['baseHead'],'checkName':'validate / validate','checkId':1234,'checkConclusion':'success','allReviewThreadsResolved':True}
        rules={'observedAtUtc':'2026-12-23T06:10:00Z','signerIdentity':'SYNTHETIC-separate-rules-readback','rule':copy.deepcopy(p['expectedRuleReadback']),'liveCandidate':copy.deepcopy(self.live)}
        self.trust={**base,'reviewerPublicKey':self.public['reviewer'],'rulesReadbackPublicKey':self.public['rules'],'reviewerIdentity':att['reviewerIdentity'],'rulesSignerIdentity':rules['signerIdentity'],'launcher':{k:self.ctx[k] for k in ('repository','workflowRef','workflowSha')}}
        phrase='Authorize exact Employee current admission '+base['candidateHead']+' '+base['controlHead']+' '+base['adoptedPolicySha256']+' '+base['controlPolicySha256']
        self.env={**base,'independentAttestation':att,'independentAttestationSha256':digest(att),'independentAttestationSignature':self.sign('reviewer',att),'repositoryRuleReadback':rules,'repositoryRuleReadbackSha256':digest(rules),'repositoryRuleReadbackSignature':self.sign('rules',rules),'ownerDecisionScope':p['ownerDecisionScope'],'ownerFinalApprovalPhrase':phrase,'ownerAuthenticatesIndependentTechnicalAttestation':True}
        self.now=datetime(2026,12,23,6,15,tzinfo=timezone.utc)
    def check(self):
        return verify_owner_envelope(self.p,self.ctx,self.env,self.pins,self.proof,self.now,self.trust,self.live)
    def reject(self,msg):
        with self.assertRaisesRegex(ValueError,msg):self.check()
    def test_synthetic_acceptance_contract_only(self):
        self.assertTrue(self.check())
        # Pure simulation only; fixture does not assert a real owner event.
        self.assertFalse(any(NO_GRANTS.values()))
    def test_actual_pr_event_denied_before_any_artifact_read(self):
        with patch.dict(os.environ,{'GITHUB_EVENT_NAME':'pull_request'},clear=True):
            with self.assertRaisesRegex(ValueError,'actual draft event denied'):activate(Path('.'),Path('.'),Path('.'),Path('.'),Path('.'))
    def test_synthetic_wrong_actor_or_event_refused(self):
        for key in ('eventName','actor','actorId','triggeringActor','senderId','repository','runAttempt','workflowSha','workflowRef'):
            old=self.ctx[key];self.ctx[key]='attacker'
            self.reject('authenticated exact owner');self.ctx[key]=old
    def test_inactive_workflow_denied(self):
        self.pins['activationFilePresent']=False;self.reject('draft event cannot activate')
    def test_exact_external_pins_required(self):
        for key in ('candidateHead','candidateTree','controlHead','controlRef','controlTree','controllerSha256','activationWorkflowSha256','controlPolicySha256','adoptedPolicySha256','integratedManifestSha256'):
            old=self.env[key];self.env[key]='other';self.reject('external exact-head');self.env[key]=old
    def test_missing_native_evidence_denied(self):
        self.proof['integratedNativePassed']=1704;self.reject('actual exact proof')
    def test_wrong_proof_grants_denied(self):
        self.proof['authority']={'admissionGranted':True};self.reject('actual exact proof')
    def test_attestation_digest_denied(self):
        self.env['independentAttestationSha256']='0'*64;self.reject('externally pinned attestation')
    def test_fake_human_or_self_attestation_denied(self):
        old=copy.deepcopy(self.env['independentAttestation'])
        for key,v in [('reviewerIdentity',self.p['owner']['githubLogin']),('notHumanGitHubApproval',False),('criticalFindings',['blocker']),('reviewedExactHead',False)]:
            q=dict(old);q[key]=v;self.env['independentAttestation']=q;self.env['independentAttestationSha256']=digest(q);self.reject('independent exact-control')
    def test_expired_readback_denied(self):
        self.env['repositoryRuleReadback']['observedAtUtc']='2026-12-23T05:00:00Z';self.env['repositoryRuleReadbackSha256']=digest(self.env['repositoryRuleReadback']);self.env['repositoryRuleReadbackSignature']=self.sign('rules',self.env['repositoryRuleReadback']);self.reject('fresh existing repository')
    def test_branch_rule_drift_denied(self):
        self.env['repositoryRuleReadback']['rule']['adminBypass']=True;self.env['repositoryRuleReadbackSha256']=digest(self.env['repositoryRuleReadback']);self.reject('protection-rule and live-candidate readback drift')
    def test_no_owner_attestation_confirmation(self):
        self.env['ownerAuthenticatesIndependentTechnicalAttestation']=False;self.reject('explicit final owner')
    def test_owner_scope_not_merge(self):
        self.env['ownerDecisionScope']='Merge and deploy';self.reject('explicit final owner')
    def test_self_hashed_unsigned_receipt_refused(self):
        self.env['independentAttestationSignature']=base64.b64encode(b'x'*64).decode()
        self.reject('independently signed external receipt refused')
    def test_same_signer_keys_refused(self):
        self.trust['rulesReadbackPublicKey']=self.trust['reviewerPublicKey'];self.reject('distinct independent')
    def test_caller_supplied_key_rejected(self):
        self.env['reviewerPublicKey']=self.public['reviewer'];self.reject('external exact-head')
    def test_external_launcher_mismatch_refused(self):
        self.trust['launcher']['workflowSha']='unknown';self.reject('externally trusted launcher')
    def test_actual_manual_event_unprovisioned(self):
        with patch.dict(os.environ,{'GITHUB_EVENT_NAME':'workflow_dispatch'},clear=True):
            with self.assertRaisesRegex(ValueError,'unprovisioned'):activate(Path('.'),Path('.'),Path('.'),Path('.'),Path('.'))
    def test_live_readback_current_exact(self):
        p=self.p;head=p['candidateHead'];base=p['liveCandidate']['baseHead']
        pr={'number':118,'head':{'sha':head},'base':{'sha':base,'ref':'main'},'state':'open','draft':True,'merged':False}
        main={'ref':'refs/heads/main','object':{'sha':base}}
        checks={'total_count':1,'check_runs':[{'name':'validate / validate','head_sha':head,'app':{'slug':'github-actions'},'status':'completed','conclusion':'success','id':1234}]}
        threads={'data':{'repository':{'pullRequest':{'headRefOid':head,'baseRefOid':base,'reviewThreads':{'pageInfo':{'hasNextPage':False},'nodes':[]}}}}}
        self.assertEqual(validate_live_candidate(p,pr,main,checks,threads),self.live)
        bad=copy.deepcopy(pr);bad['head']['sha']='other'
        with self.assertRaisesRegex(ValueError,'live PR head'):validate_live_candidate(p,bad,main,checks,threads)
        bad=copy.deepcopy(main);bad['object']['sha']='other'
        with self.assertRaisesRegex(ValueError,'main base advanced'):validate_live_candidate(p,pr,bad,checks,threads)
        bad=copy.deepcopy(checks);bad['check_runs'][0]['conclusion']='failure'
        with self.assertRaisesRegex(ValueError,'not uniquely green'):validate_live_candidate(p,pr,main,bad,threads)
        bad=copy.deepcopy(threads);bad['data']['repository']['pullRequest']['reviewThreads']['nodes']=[{'isResolved':False}]
        with self.assertRaisesRegex(ValueError,'unresolved'):validate_live_candidate(p,pr,main,checks,bad)
    def test_wrong_final_owner_approval_phrase(self):
        self.env['ownerFinalApprovalPhrase']='approve all';self.reject('exact owner approval phrase')
if __name__=='__main__':unittest.main()
