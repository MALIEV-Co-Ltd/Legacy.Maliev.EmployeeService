import copy,os,unittest
from unittest.mock import patch
from datetime import datetime,timezone
from admission_controller_v2 import *
class Controls(unittest.TestCase):
    def setUp(self):
        self.p=config();p=self.p
        self.pins={'controlHead':'a'*40,'controlTree':'b'*40,'controllerSha256':'c'*64,'activationWorkflowSha256':'d'*64,'controlPolicySha256':CONFIG_SHA,'activationFilePresent':True}
        self.ctx={'eventName':'workflow_dispatch','actor':p['owner']['githubLogin'],'actorId':str(p['owner']['githubActorId']),'triggeringActor':p['owner']['githubLogin'],'senderId':p['owner']['githubActorId'],'repository':p['repository'],'runAttempt':'1','workflowSha':self.pins['controlHead'],'workflowRef':p['repository']+'/'+ACTIVE_WORKFLOW+'@refs/heads/test-external-control','ref':'refs/heads/test-external-control'}
        self.proof={'candidateHead':p['candidateHead'],'candidateTree':p['candidateTree'],'policySha256':p['adoptedPolicySha256'],'manifestSha256':p['integratedManifestSha256'],'integratedNativePassed':1705,'originalPolicyReplayPhases':10,'exactEvidenceVerified':True,'authority':NO_GRANTS}
        base={'candidateHead':p['candidateHead'],'candidateTree':p['candidateTree'],'adoptedPolicySha256':p['adoptedPolicySha256'],'integratedManifestSha256':p['integratedManifestSha256'],'controlRef':self.ctx['ref'],**{k:v for k,v in self.pins.items() if k!='activationFilePresent'}}
        att={**base,'reviewerIdentity':'SYNTHETIC-independent-technical-reviewer','reviewerKind':'independent-technical-review','reviewedExactHead':True,'criticalFindings':[],'namedOriginalProofReviewed':True,'notHumanGitHubApproval':True,'reviewedAtUtc':'2026-12-23T06:00:00Z'}
        rules={'observedAtUtc':'2026-12-23T06:10:00Z','rule':copy.deepcopy(p['expectedRuleReadback'])}
        phrase='Authorize exact Employee current admission '+base['candidateHead']+' '+base['controlHead']+' '+base['adoptedPolicySha256']+' '+base['controlPolicySha256']
        self.env={**base,'independentAttestation':att,'independentAttestationSha256':digest(att),'repositoryRuleReadback':rules,'repositoryRuleReadbackSha256':digest(rules),'ownerDecisionScope':p['ownerDecisionScope'],'ownerFinalApprovalPhrase':phrase,'ownerAuthenticatesIndependentTechnicalAttestation':True}
        self.now=datetime(2026,12,23,6,15,tzinfo=timezone.utc)
    def check(self):
        return verify_owner_envelope(self.p,self.ctx,self.env,self.pins,self.proof,self.now)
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
        self.env['repositoryRuleReadback']['observedAtUtc']='2026-12-23T05:00:00Z';self.env['repositoryRuleReadbackSha256']=digest(self.env['repositoryRuleReadback']);self.reject('fresh existing repository')
    def test_branch_rule_drift_denied(self):
        self.env['repositoryRuleReadback']['rule']['adminBypass']=True;self.env['repositoryRuleReadbackSha256']=digest(self.env['repositoryRuleReadback']);self.reject('protection-rule readback drift')
    def test_no_owner_attestation_confirmation(self):
        self.env['ownerAuthenticatesIndependentTechnicalAttestation']=False;self.reject('explicit final owner')
    def test_owner_scope_not_merge(self):
        self.env['ownerDecisionScope']='Merge and deploy';self.reject('explicit final owner')
    def test_wrong_final_owner_approval_phrase(self):
        self.env['ownerFinalApprovalPhrase']='approve all';self.reject('exact owner approval phrase')
if __name__=='__main__':unittest.main()
