"""Manual owner approval policy draft. No grants or real approval verification.
Actual root is the human/AI coordination trust boundary, not a synthetic fixture.
"""
from pathlib import Path
from datetime import datetime,timezone,timedelta
import hashlib,json,os,re,sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'employee-admission-controller-v2'))
import admission_controller_v2 as prior
from admission_controller_v2 import v3,old,policy,integ,NO_GRANTS
POLICY_SHA='8f64856392d9774ba514df9c78a32a232b51dd42da083f7b1f3e739d7d7aa5df'
POLICY_FILE='manual-policy-v3-draft.json'
ROOT='review/employee-manual-admission-v3'
WORKFLOW='.github/workflows/employee-manual-policy-v3-draft-review.yml'
ADDED={ROOT+'/'+name for name in (POLICY_FILE,'manual_admission_v3.py','test_manual_admission_v3.py','MANUAL-OWNER-APPROVAL-V3.md')}|{WORKFLOW}
def need(v,m):v3.require(v,m)
def sha(x):return hashlib.sha256(x).hexdigest()
def digest(x):return sha(json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode())
def validsha(x):return isinstance(x,str) and re.fullmatch(r'[0-9a-f]{64}',x) is not None
def time(s):
    need(isinstance(s,str) and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ',s),'canonical UTC timestamp required')
    return datetime.strptime(s,'%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
def config():
    raw=v3.read(HERE,POLICY_FILE);need(sha(raw)==POLICY_SHA,'immutable manual draft digest required')
    p=v3.parse(raw)
    need(p['schemaVersion']==3 and p['state']=='review-only-owner-selected-manual-route' and p['authority']==NO_GRANTS,'unapproved policy cannot grant authority')
    need(p['stageA']['ownerComment'] is None and p['stageA']['ownerChatConfirmation'] is None and p['stageA']['privateRootReviewDigest'] is None and p['stageA']['actualValidationRerunAuthorized'] is False,'Stage A is not authorized in this draft')
    need(p['stageB']['ownerComment'] is None and p['stageB']['ownerChatConfirmation'] is None and p['stageB']['freshRawNativeEvidenceDigest'] is None and p['stageB']['liveSecurityReadbackDigest'] is None and p['stageB']['finalIndependentReviewDigest'] is None and p['stageB']['actualMergeAuthorized'] is False,'Stage B is not authorized in this draft')
    q=prior.config();need(p['candidateHead']==q['candidateHead'] and p['candidateTree']==q['candidateTree'] and p['owner']==q['owner'] and p['adoptedPolicySha256']==q['adoptedPolicySha256'] and p['integratedManifestSha256']==q['integratedManifestSha256'],'exact previous integrated scope required')
    return p
def inspect_draft(root,head):
    root=Path(root).resolve();p=config()
    need(re.fullmatch(r'[0-9a-f]{40}',head) and old.git(root,'rev-parse','HEAD')==head,'exact manual controller head required')
    need(old.git(root,'status','--porcelain','--untracked-files=all')=='','manual controller source drift')
    need(old.git(root,'rev-list','--parents','-n','1','HEAD').split()==[head,p['priorControllerHead']],'exact single draft addition required')
    need(old.git(root,'rev-parse',p['priorControllerHead']+'^{tree}')==p['priorControllerTree'],'frozen prior controller tree required')
    need(set(old.git(root,'diff','--name-only',p['priorControllerHead'],'HEAD').splitlines())==ADDED,'only closed manual review additions permitted')
    return {'manualControllerHead':head,'manualControllerTree':old.git(root,'rev-parse','HEAD^{tree}'),'manualPolicySha256':POLICY_SHA,'manualWorkflowSha256':sha(v3.read(root,WORKFLOW)),'manualControllerSha256':sha(v3.read(root,ROOT+'/manual_admission_v3.py'))}
def base_fields(p,pins):
    need(re.fullmatch(r'[0-9a-f]{40}',pins['manualControllerHead']) and re.fullmatch(r'[0-9a-f]{40}',pins['manualControllerTree']) and pins['manualPolicySha256']==POLICY_SHA and validsha(pins['manualWorkflowSha256']) and validsha(pins['manualControllerSha256']),'exact independent controller byte pins required')
    return {'repository':p['repository'],'candidate-pr':str(p['candidatePR']),'candidate-head':p['candidateHead'],'candidate-tree':p['candidateTree'],'adopted-policy-sha256':p['adoptedPolicySha256'],'integration-manifest-sha256':p['integratedManifestSha256'],'manual-controller-head':pins['manualControllerHead'],'manual-controller-tree':pins['manualControllerTree'],'manual-policy-sha256':pins['manualPolicySha256'],'manual-workflow-sha256':pins['manualWorkflowSha256'],'manual-controller-sha256':pins['manualControllerSha256']}
def comment_body(stage,p,pins,root_review,previous=None):
    need(validsha(root_review),'independently verified private root review digest required')
    fields=base_fields(p,pins)
    if stage=='A':
        fields.update({'private-root-technical-review-sha256':root_review,'scope':p['stageA']['scope']})
        title='MALIEV EMPLOYEE MANUAL STAGE A V3'
    elif stage=='B':
        need(previous is not None and type(previous['stageACommentId']) is int and previous['stageACommentId']>0 and type(previous['validationRunId']) is int and type(previous['validationAttempt']) is int and validsha(previous['freshRawEvidenceDigest']) and validsha(previous['liveSecurityReadbackDigest']),'fresh exact Stage A validation and readback required')
        fields.update({'stage-a-comment-id':str(previous['stageACommentId']),'validation-run-id':str(previous['validationRunId']),'validation-attempt':str(previous['validationAttempt']),'fresh-raw-evidence-sha256':previous['freshRawEvidenceDigest'],'live-security-readback-sha256':previous['liveSecurityReadbackDigest'],'private-root-final-review-sha256':root_review,'scope':p['stageB']['scope']})
        title='MALIEV EMPLOYEE MANUAL STAGE B V3'
    else:raise ValueError('closed owner approval stage')
    return '\n'.join([title,*[f'{k}={v}' for k,v in fields.items()]])
def verify_owner_comment(p,comment_id,rest,graph,expected,root,stage,now):
    """Pure verifier. Actual REST/GraphQL/ChatGPT/root provenance is external.
    The draft may only test this function on clearly synthetic fixtures.
    """
    owner=p['owner'];repo=p['repository'];pr=p['candidatePR']
    need(type(comment_id) is int and comment_id>0 and rest['id']==comment_id and root['confirmedChatCommentId']==comment_id,'exact owner-confirmed comment ID required')
    need(root['chatConfirmationVerifiedByRoot'] is True and root['nativeTechnicalReviewVerifiedByRoot'] is True and root['independentAIIdentityClaim'] is False,'root independently verified private review and actual owner chat confirmation required')
    need(rest['user']['id']==owner['githubActorId'] and rest['user']['login']==owner['githubLogin'] and rest['author_association'] in ('OWNER','MEMBER'),'authenticated numeric GitHub owner required')
    need(rest['issue_url']==f'https://api.github.com/repos/{repo}/issues/{pr}' and rest['html_url']==f'https://github.com/{repo}/pull/{pr}#issuecomment-{comment_id}','owner comment attached to exact candidate PR required')
    need(rest['body']==expected and graph['body']==expected and graph['id']==rest['node_id'] and graph['url']==rest['html_url'] and graph['author']['login']==owner['githubLogin'],'unaltered exact owner comment body/node required')
    need(rest['created_at']==rest['updated_at']==graph['createdAt']==graph['updatedAt'] and graph['lastEditedAt'] is None,'edited owner comment refused')
    created=time(rest['created_at']);reviewed=time(root['reviewedAtUtc']);confirmed=time(root['chatConfirmedAtUtc'])
    need(reviewed<=created<=confirmed<=now and now-created<=timedelta(hours=24),'owner comment must follow independent review and be freshly confirmed')
    return {'stage':stage,'commentId':comment_id,'ownerActorId':owner['githubActorId'],'commentBodySha256':sha(expected.encode()),'createdAtUtc':rest['created_at'],'rootVerifiedExternally':True}
def verify_live(p,live,rules,now):
    need(live['pr']==p['candidatePR'] and live['head']==p['candidateHead'] and live['baseHead']==live['mainHead']==p['baseHead'] and live['baseRef']=='main' and live['openDraft'] is True and live['checkName']==p['requiredCheck'] and live['checkConclusion']=='success' and live['allReviewThreadsResolved'] is True,'exact current candidate/base/check/conversation readback required')
    q=prior.config();need(rules['rule']==q['expectedRuleReadback'] and rules['rule']['ruleId']==p['ruleId'] and now-timedelta(minutes=15)<=time(rules['observedAtUtc'])<=now,'fresh unchanged authenticated repository rule readback required')
def verify_stage_a(p,pins,comment_id,rest,graph,root,live,rules,now):
    verify_live(p,live,rules,now)
    expected=comment_body('A',p,pins,root['privateReviewDigest'])
    receipt=verify_owner_comment(p,comment_id,rest,graph,expected,root,'A',now)
    return {'result':'synthetic-stage-a-validation-only-eligible','receipt':receipt,'pins':pins,'validationRoute':p['validationRoute'],'actualValidationRerunAuthorized':False,'authority':NO_GRANTS}
def verify_fresh_validation(p,validation):
    route=p['validationRoute']
    need(validation['workflowId']==route['workflowId'] and validation['workflowPath']==route['workflowPath'] and validation['runId']==route['runId'] and type(validation['attempt']) is int and validation['attempt']>=route['minimumNewAttempt'] and validation['head']==p['candidateHead'] and validation['tree']==p['candidateTree'] and validation['manifestSha256']==p['integratedManifestSha256'],'exact fresh validation-only workflow and candidate required')
    need(validation['noDeploy'] is True and validation['originalGatesPreserved'] is True and validation['allJobsSuccess'] is True and validation['passed']==route['nativePassCount'] and validation['failed']==0 and validation['originalPolicyReplayPhases']==route['originalPolicyReplayPhaseCount'] and validation['sourceRows']==268 and validation['applicationRows']==225 and validation['allNamedRawParsersReplayed'] is True and validation['rootAuthenticatedArtifactReadback'] is True,'fresh exact native proof missing')
    trxs=validation['rawTrxSha256'];arts=validation['artifactSha256']
    old_hashes={r[0] for a in prior.config()['nativeArtifacts'].values() for r in a['phases'].values()}|{r[0] for pmap in policy.load_policy()['freshCurrentArtifacts'].values() for r in pmap['phases'].values()}|{r[0] for pmap in policy.load_policy()['historicalArtifacts'].values() for r in pmap['phases'].values()}
    need(len(trxs)==len(set(trxs))==route['rawPhaseCount'] and all(validsha(x) for x in trxs) and not set(trxs)&old_hashes,'prior/historical TRX reuse or missing fresh identity')
    need(len(arts)==len(set(arts))==4 and all(validsha(x) for x in arts) and not set(arts)&{a['digest'] for a in prior.config()['nativeArtifacts'].values()},'fresh immutable artifact roster required')
    need(validation['authority']==NO_GRANTS,'validation-only receipt must have no grants')
    return digest(validation)
def verify_security(security,p,now):
    need(security['head']==p['candidateHead'] and security['requiredCheck']==p['requiredCheck'] and security['requiredCheckGreen'] is True and security['fullAllRefScannerBefore']==13 and security['fullAllRefScannerAfter']==0 and security['materializedCandidateUnexceptedClean'] is True and security['historicalIncidentDisposition']=='approved-exact-13-only-no-new-unresolved' and security['rootAuthenticatedReadback'] is True,'exact current scanner and security incident readback required')
    need(security['gitGuardianDisposition'] in ('not-present-verified','present-clear-verified'),'actual exact-head GitGuardian status if present must be clear')
    need(now-timedelta(minutes=15)<=time(security['observedAtUtc'])<=now,'fresh security checks required')
    return digest(security)
def verify_stage_b(p,pins,stage_a,validation,security,comment_id,rest,graph,root,live,rules,now):
    verify_live(p,live,rules,now)
    need(stage_a['receipt']['stage']=='A' and stage_a['pins']==pins and stage_a['receipt']['commentId']!=comment_id and stage_a['receipt']['rootVerifiedExternally'] is True and stage_a['authority']==NO_GRANTS,'separate exact Stage A approval receipt required')
    fresh=verify_fresh_validation(p,validation);sr=verify_security(security,p,now)
    need(time(stage_a['receipt']['createdAtUtc'])<time(validation['completedAtUtc'])<=time(root['reviewedAtUtc'])<=time(rest['created_at']),'final action must follow actual fresh native validation and independent final review')
    previous={'stageACommentId':stage_a['receipt']['commentId'],'validationRunId':validation['runId'],'validationAttempt':validation['attempt'],'freshRawEvidenceDigest':fresh,'liveSecurityReadbackDigest':sr}
    expected=comment_body('B',p,pins,root['privateReviewDigest'],previous)
    receipt=verify_owner_comment(p,comment_id,rest,graph,expected,root,'B',now)
    return {'result':'synthetic-stage-b-final-review-eligible-no-merge','receipt':receipt,'freshRawEvidenceDigest':fresh,'liveSecurityReadbackDigest':sr,'actualMergeAuthorized':False,'authority':NO_GRANTS}
def review(control,candidate,reviewed,application,historical):
    need(os.environ.get('GITHUB_EVENT_NAME')=='pull_request','manual draft review PR only; no live stage execution')
    p=config();pins=inspect_draft(control,os.environ['CONTROL_HEAD'])
    live=prior.live_readback(prior.config());raw=prior.integrated_replay(prior.config(),candidate,reviewed,application,historical)
    return {'result':'employee-manual-admission-v3-review-only','pins':pins,'liveCandidateReadback':live,'priorEvidenceReplay':raw,'actualStageACommentId':None,'actualStageBCommentId':None,'actualValidationRerunAuthorized':False,'actualMergeAuthorized':False,'actualAdmissionDenied':True,'reviewerIdentityMachineVerifiable':False,'authority':NO_GRANTS}
if __name__=='__main__':
    need(len(sys.argv)==6,'manual policy has no live approval, rerun, admission or merge command')
    print(json.dumps(review(*(Path(p).resolve() for p in sys.argv[1:])),sort_keys=True))
