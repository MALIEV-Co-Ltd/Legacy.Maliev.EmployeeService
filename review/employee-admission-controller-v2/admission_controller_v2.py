"""Versioned current-admission controller, draft review transport.

A PR event can never activate admission. Owner-authenticated manual activation
is separately staged as an inactive workflow template. Historical gate remains
unchanged; current admission never grants merge/deploy/SDK/runtime authority.
"""
from pathlib import Path
from datetime import datetime,timezone,timedelta
import base64,hashlib,json,os,re,subprocess,sys,tempfile
from urllib.request import Request,build_opener
from urllib.error import HTTPError,URLError
HERE=Path(__file__).resolve().parent
INTEGRATED=HERE.parent/'employee-adopted-policy-v1'
sys.path.insert(0,str(INTEGRATED))
import verify_integrated_source_v1 as integ
import qualify_integrated_native_v1 as native
from verify_integrated_source_v1 import v3,v4,policy,old
import employee_v4_dispatcher as evidence
CONFIG_SHA='b69dad21a73580d336e0aeeb13751dfe11f44c643151fd76827b0461c69bdcfa'
ROOT='review/employee-admission-controller-v2'
CONTROLLER=ROOT+'/admission_controller_v2.py'
TEMPLATE=ROOT+'/employee-admission-controller-v2-activation.yml.template'
ACTIVE_WORKFLOW='.github/workflows/employee-admission-controller-v2-activation.yml'
REVIEW_WORKFLOW='.github/workflows/employee-admission-controller-v2-draft-review.yml'
DRAFT_PATHS={CONTROLLER,TEMPLATE,ROOT+'/control-policy-v2-draft.json',ROOT+'/test_admission_controller_v2.py',ROOT+'/CONTROLLER-V2-REVIEW.md',REVIEW_WORKFLOW}
NO_GRANTS=policy.GRANTS
def need(v,msg):v3.require(v,msg)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
def digest(value):return sha(canonical(value))
def config():
    raw=v3.read(HERE,'control-policy-v2-draft.json');need(sha(raw)==CONFIG_SHA,'unreviewed controller policy')
    p=v3.parse(raw)
    need(p['schemaVersion']==2 and p['state']=='review-only-not-activated' and p['authority']==NO_GRANTS,'draft cannot grant authority')
    need(p['repository']==old.REPOSITORY and p['candidateApplicationRows']==225 and p['candidateIntegratedRows']==268 and p['adoptedPolicySha256']==policy.POLICY_SHA,'exact adopted policy scope required')
    need(set(p['nativeArtifacts'])=={'pagination','metadata','address','signature'} and sum(x[1] for r in p['nativeArtifacts'].values() for x in r['phases'].values())==1705,'exact integrated named roster required')
    need(len({x[0] for r in p['nativeArtifacts'].values() for x in r['phases'].values()})==5,'distinct fresh integrated receipts required')
    need(p['externalTrust']=={'trustedLauncher':None,'reviewerPublicKey':None,'rulesReadbackPublicKey':None,'trustManifestSha256':None,'actualActivationAllowed':False,'requireDistinctExternallyTrustedEd25519Signers':True,'requireAuthenticatedLivePullRequestMainAndRequiredCheckReadback':True},'draft trust anchors must remain unprovisioned')
    return p
def inspect_control(root,head,active=False):
    p=config();root=Path(root).resolve()
    need(re.fullmatch(r'[0-9a-f]{40}',head) and old.git(root,'rev-parse','HEAD')==head,'exact control head required')
    need(old.git(root,'status','--porcelain','--untracked-files=all')=='','control source drift')
    need(old.git(root,'rev-parse',p['candidateHead']+'^{tree}')==p['candidateTree'],'exact frozen candidate tree required')
    old.git(root,'merge-base','--is-ancestor',p['candidateHead'],'HEAD')
    actual=set(old.git(root,'diff','--name-only',p['candidateHead'],'HEAD').splitlines())
    expected=DRAFT_PATHS|({ACTIVE_WORKFLOW} if active else set())
    need(actual==expected,'closed external controller file roster required')
    if active:
        need(v3.read(root,ACTIVE_WORKFLOW)==v3.read(root,TEMPLATE),'activation workflow bytes differ from independently reviewed template')
    else:need(not (root/ACTIVE_WORKFLOW).exists(),'draft must not enable activation workflow')
    return {'controlHead':head,'controlTree':old.git(root,'rev-parse','HEAD^{tree}'),'controllerSha256':sha(v3.read(root,CONTROLLER)),'activationWorkflowSha256':sha(v3.read(root,TEMPLATE)),'controlPolicySha256':CONFIG_SHA,'activationFilePresent':active}
def integrated_replay(p,candidate,reviewed,application,historical):
    src=integ.validate(candidate,reviewed,p['candidateHead'])
    need(old.git(candidate,'rev-parse','HEAD^{tree}')==p['candidateTree'] and src['integratedRows']==268 and src['applicationRows']==225 and src['integrationManifestSha256']==p['integratedManifestSha256'] and src['grants']==NO_GRANTS,'exact integrated source binding refused')
    old_proof=policy.verify(application,historical)
    need(old_proof['authority']==NO_GRANTS and old_proof['verifiedPhases']==10 and old_proof['frozenOriginalGateRows']==58,'original policy replay refused')
    for role in ('ordinaryRun','currentNativeRun'):
        expected=p[role];policy.verify_run(expected,policy.run_api(expected['id']))
    result=[];run=p['currentNativeRun']
    for lane,a in p['nativeArtifacts'].items():
        identity=(run['id'],a['job'],a['artifact'],run['head'],a['digest'])
        evidence.validate_metadata(v3.parse(evidence.api(f"artifacts/{a['artifact']}")),v3.parse(evidence.api(f"jobs/{a['job']}")),identity)
        entries=evidence.unpack(evidence.api(f"artifacts/{a['artifact']}/zip"),a['digest'])
        need(policy.item(entries,'sdk-version.txt').decode().strip()==old.SDK,'integrated native SDK mismatch')
        log=policy.item(entries,'build.log').decode()
        need('Build succeeded.' in log and re.search(r'0 Warning\(s\)',log) and re.search(r'0 Error\(s\)',log) and not re.search(r'\b[1-9]\d* (?:Warning|Error)\(s\)',log),'strict integrated build failed')
        need(policy.item(entries,'audit.log').decode().count('has no vulnerable packages given the current sources')==5,'strict integrated audit failed')
        scan=v3.parse(policy.item(entries,'secret-scan-scope.json'))
        need(scan=={'scope':'full-all-ref-exact-approved-fingerprint-set-and-unexcepted-materialized-scan','beforeFindingCount':13,'afterFindingCount':0,'ownerApprovedExactCount':13,'originalFocusedGateSatisfied':False},'exact integrated scanner proof required')
        for stage in ['pre-sdk','restore','build','audit',*['test-'+x for x in a['phases']],'final']:
            lines=policy.item(entries,stage+'-guard.jsonl').decode().splitlines()
            need(bool(lines),'integrated stage receipt missing');native.validate_guard(v3.parse(lines[-1]),stage,lane,src)
        proof=v3.parse(policy.item(entries,'fresh-v4-current-proof.json'))
        need(proof['result']=='fresh-adopted-policy-v1-current-native-review-only' and proof['integratedHead']==p['candidateHead'] and proof['policySha256']==p['adoptedPolicySha256'] and proof['integrationManifestSha256']==p['integratedManifestSha256'] and proof['sourceRows']==268 and proof['freshIntegratedNativeProof'] is True and proof['finalOwnerApproval'] is None and proof['sealedGrants']==NO_GRANTS and str(proof['runId'])==str(run['id']) and str(proof['runAttempt'])=='1','exact integrated current receipt refused')
        trxs={sha(raw):raw for name,raw in entries.items() if name.endswith('.trx')}
        rows=proof['currentReceipts']
        need(len(trxs)==sum(name.endswith('.trx') for name in entries) and set(trxs)=={v[0] for v in a['phases'].values()} and set(rows)==set(a['phases']),'exact integrated TRX roster drift')
        for phase,expected in a['phases'].items():policy.phase_replay(candidate,lane,phase,expected,trxs[expected[0]],rows[phase])
        result.append({'lane':lane,'artifact':a['artifact'],'passed':sum(r[1] for r in a['phases'].values()),'phases':len(rows),'originalRawReplay':True})
    return {'candidateHead':src['integrationHead'],'candidateTree':p['candidateTree'],'sourceRows':src['integratedRows'],'originalApplicationRows':225,'policySha256':p['adoptedPolicySha256'],'manifestSha256':p['integratedManifestSha256'],'integratedNativePassed':sum(r['passed'] for r in result),'originalPolicyReplayPhases':old_proof['verifiedPhases'],'nativeLanes':result,'exactEvidenceVerified':True,'authority':NO_GRANTS}
def authenticate_owner_context(p,ctx,pins):
    owner=p['owner']
    need(ctx=={'eventName':'workflow_dispatch','actor':owner['githubLogin'],'actorId':str(owner['githubActorId']),'triggeringActor':owner['githubLogin'],'senderId':owner['githubActorId'],'repository':p['repository'],'runAttempt':'1','workflowSha':pins['controlHead'],'workflowRef':p['repository']+'/'+ACTIVE_WORKFLOW+'@'+ctx.get('ref',''),'ref':ctx.get('ref','')},'authenticated exact owner manual activation required')
    need(ctx['ref'].startswith('refs/heads/') and pins['activationFilePresent'] is True,'review draft event cannot activate')
def verify_signature(public_pem,message,signature):
    need(isinstance(public_pem,str) and public_pem.startswith('-----BEGIN PUBLIC KEY-----') and len(public_pem)<4096,'trusted public key required')
    try:raw=base64.b64decode(signature,validate=True)
    except Exception:raise ValueError('invalid external signature encoding') from None
    need(len(raw)==64,'exact Ed25519 detached signature required')
    with tempfile.TemporaryDirectory(prefix='employee-external-review-signature-') as td:
        d=Path(td);(d/'public.pem').write_text(public_pem);(d/'message').write_bytes(canonical(message));(d/'signature').write_bytes(raw)
        key=subprocess.run(['openssl','pkey','-pubin','-in',str(d/'public.pem'),'-outform','DER'],capture_output=True,timeout=10,check=False)
        need(key.returncode==0 and len(key.stdout)==44 and key.stdout[:12]==bytes.fromhex('302a300506032b6570032100'),'trusted key must be canonical Ed25519')
        proc=subprocess.run(['openssl','pkeyutl','-verify','-pubin','-inkey',str(d/'public.pem'),'-rawin','-in',str(d/'message'),'-sigfile',str(d/'signature')],capture_output=True,timeout=10,check=False)
        need(proc.returncode==0,'independently signed external receipt refused')
        return sha(key.stdout)
def verify_external_signed_receipts(trust,envelope,base,ctx):
    expected=set(base)|{'reviewerPublicKey','rulesReadbackPublicKey','reviewerIdentity','rulesSignerIdentity','launcher'}
    need(set(trust)==expected and all(trust[k]==v for k,v in base.items()),'externally pinned trusted launcher manifest mismatch')
    need(trust['launcher']=={'repository':ctx['repository'],'workflowRef':ctx['workflowRef'],'workflowSha':ctx['workflowSha']},'externally trusted launcher identity mismatch')
    need(trust['reviewerPublicKey']!=trust['rulesReadbackPublicKey'] and trust['reviewerIdentity']!=trust['rulesSignerIdentity'],'distinct independent trusted receipt signers required')
    need(envelope['independentAttestation']['reviewerIdentity']==trust['reviewerIdentity'] and envelope['repositoryRuleReadback']['signerIdentity']==trust['rulesSignerIdentity'],'external receipt signer identity drift')
    reviewer_key=verify_signature(trust['reviewerPublicKey'],envelope['independentAttestation'],envelope['independentAttestationSignature'])
    rules_key=verify_signature(trust['rulesReadbackPublicKey'],envelope['repositoryRuleReadback'],envelope['repositoryRuleReadbackSignature'])
    need(reviewer_key!=rules_key,'distinct canonical external signer keys required')
def verify_owner_envelope(p,ctx,envelope,pins,proof,now,trust,live):
    """Pure external authorization contract. Not a source of trusted actor identity."""
    authenticate_owner_context(p,ctx,pins)
    owner=p['owner']
    base={'candidateHead':p['candidateHead'],'candidateTree':p['candidateTree'],'adoptedPolicySha256':p['adoptedPolicySha256'],'integratedManifestSha256':p['integratedManifestSha256'],'controlHead':pins['controlHead'],'controlRef':ctx['ref'],'controlTree':pins['controlTree'],'controllerSha256':pins['controllerSha256'],'activationWorkflowSha256':pins['activationWorkflowSha256'],'controlPolicySha256':pins['controlPolicySha256']}
    required=set(base)|{'independentAttestation','independentAttestationSha256','independentAttestationSignature','repositoryRuleReadback','repositoryRuleReadbackSha256','repositoryRuleReadbackSignature','ownerDecisionScope','ownerFinalApprovalPhrase','ownerAuthenticatesIndependentTechnicalAttestation'}
    need(set(envelope)==required and all(envelope[k]==v for k,v in base.items()),'external exact-head/code/policy pin mismatch')
    need(proof['exactEvidenceVerified'] is True and proof['authority']==NO_GRANTS and proof['candidateHead']==base['candidateHead'] and proof['candidateTree']==base['candidateTree'] and proof['policySha256']==base['adoptedPolicySha256'] and proof['manifestSha256']==base['integratedManifestSha256'] and proof['integratedNativePassed']==1705 and proof['originalPolicyReplayPhases']==10,'actual exact proof required')
    att=envelope['independentAttestation'];rules=envelope['repositoryRuleReadback']
    need(digest(att)==envelope['independentAttestationSha256'] and digest(rules)==envelope['repositoryRuleReadbackSha256'],'externally pinned attestation/readback digest required')
    expected_att={**base,'reviewerIdentity':att.get('reviewerIdentity'),'reviewerKind':'independent-technical-review','reviewedExactHead':True,'criticalFindings':[],'namedOriginalProofReviewed':True,'notHumanGitHubApproval':True,'reviewedAtUtc':att.get('reviewedAtUtc')}
    need(att==expected_att and isinstance(att['reviewerIdentity'],str) and bool(att['reviewerIdentity'].strip()) and att['reviewerIdentity']!=owner['githubLogin'],'independent exact-control technical attestation required')
    need(rules=={'observedAtUtc':rules.get('observedAtUtc'),'signerIdentity':rules.get('signerIdentity'),'rule':p['expectedRuleReadback'],'liveCandidate':live},'external protection-rule and live-candidate readback drift')
    verify_external_signed_receipts(trust,envelope,base,ctx)
    def time(s):
        need(isinstance(s,str) and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ',s),'bounded UTC timestamp required')
        return datetime.strptime(s,'%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
    read=time(rules['observedAtUtc']);review=time(att['reviewedAtUtc'])
    need(now-timedelta(minutes=15)<=read<=now and review<=now,'fresh existing repository protections readback and genuine prior review required')
    need(envelope['ownerDecisionScope']==p['ownerDecisionScope'] and envelope['ownerAuthenticatesIndependentTechnicalAttestation'] is True,'explicit final owner decision and genuine external attestation confirmation required')
    need(envelope['ownerFinalApprovalPhrase']=='Authorize exact Employee current admission '+base['candidateHead']+' '+base['controlHead']+' '+base['adoptedPolicySha256']+' '+base['controlPolicySha256'],'exact owner approval phrase required')
    return True
def trusted_context(event):
    return {'eventName':os.environ.get('GITHUB_EVENT_NAME'),'actor':os.environ.get('GITHUB_ACTOR'),'actorId':os.environ.get('GITHUB_ACTOR_ID'),'triggeringActor':os.environ.get('GITHUB_TRIGGERING_ACTOR'),'senderId':event.get('sender',{}).get('id'),'repository':os.environ.get('GITHUB_REPOSITORY'),'runAttempt':os.environ.get('GITHUB_RUN_ATTEMPT'),'workflowSha':os.environ.get('GITHUB_WORKFLOW_SHA'),'workflowRef':os.environ.get('GITHUB_WORKFLOW_REF'),'ref':os.environ.get('GITHUB_REF')}
def live_api(path):
    # Closed GitHub REST and read-only GraphQL requests.
    p=config();repo=p['repository'];head=p['candidateHead']
    allowed={f'repos/{repo}/pulls/118',f'repos/{repo}/git/ref/heads/main',f'repos/{repo}/commits/{head}/check-runs?per_page=100','graphql'}
    need(path in allowed,'closed live repository readback endpoint')
    token=os.environ.get('GH_TOKEN','');need(bool(token),'read-only GitHub token required')
    headers={'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28','User-Agent':'EmployeeAdmissionControllerDraft'}
    if path=='graphql':
        query='query { repository(owner:"MALIEV-Co-Ltd",name:"Legacy.Maliev.EmployeeService") { pullRequest(number:118) { headRefOid baseRefOid reviewThreads(first:100) { pageInfo { hasNextPage } nodes { isResolved } } } } }'
        raw=json.dumps({'query':query}).encode();headers['Content-Type']='application/json'
        req=Request('https://api.github.com/graphql',data=raw,headers=headers,method='POST')
    else:req=Request('https://api.github.com/'+path,headers=headers)
    try:return v3.parse(evidence.bounded_get(build_opener(evidence.NoRedirect()),req))
    except HTTPError as error:raise ValueError('GitHub readback refused with HTTP '+str(error.code)) from None
    except (URLError,TimeoutError):raise ValueError('GitHub readback connection failed') from None
def validate_live_candidate(p,pr,main,checks,threads):
    c=p['liveCandidate'];head=p['candidateHead'];base=c['baseHead']
    need(pr['number']==c['pr'] and pr['head']['sha']==head and pr['base']['sha']==base and pr['base']['ref']==c['baseRef'] and pr['state']=='open' and pr['draft'] is True and pr['merged'] is False,'live PR head/base/draft state mismatch')
    need(main['ref']=='refs/heads/main' and main['object']['sha']==base,'live main base advanced')
    need('errors' not in threads,'live review thread query refused')
    t=threads['data']['repository']['pullRequest'];need(t['headRefOid']==head and t['baseRefOid']==base and t['reviewThreads']['pageInfo']['hasNextPage'] is False and all(r['isResolved'] is True for r in t['reviewThreads']['nodes']),'unresolved or incomplete live review conversations')
    need(checks['total_count']<=100,'incomplete live required check roster')
    matched=[r for r in checks['check_runs'] if r['name']==c['requiredCheck'] and r['head_sha']==head and r['app']['slug']=='github-actions']
    need(len(matched)==1 and matched[0]['status']=='completed' and matched[0]['conclusion']=='success','actual required current-head check not uniquely green')
    return {'pr':118,'head':head,'baseHead':base,'baseRef':'main','openDraft':True,'mainHead':base,'checkName':c['requiredCheck'],'checkId':matched[0]['id'],'checkConclusion':'success','allReviewThreadsResolved':True}
def live_readback(p):
    repo=p['repository'];head=p['candidateHead']
    return validate_live_candidate(p,live_api(f'repos/{repo}/pulls/118'),live_api(f'repos/{repo}/git/ref/heads/main'),live_api(f'repos/{repo}/commits/{head}/check-runs?per_page=100'),live_api('graphql'))
def review(control,candidate,reviewed,application,historical):
    p=config();pins=inspect_control(control,os.environ['CONTROL_HEAD'],False)
    live=live_readback(p)
    proof=integrated_replay(p,candidate,reviewed,application,historical)
    need(os.environ.get('GITHUB_EVENT_NAME')=='pull_request','draft verification is PR review only')
    return {'result':'employee-admission-controller-v2-draft-review-only','pins':pins,'proof':proof,'liveCandidateReadback':live,'externalTrustProvisioned':False,'actualActivationDenied':True,'reason':'draft PR event is not authenticated owner final-head activation','authority':NO_GRANTS,'finalOwnerApproval':None}
def activate(control,candidate,reviewed,application,historical):
    # Draft cannot activate even on a manual event with caller-controlled JSON.
    need(os.environ.get('GITHUB_EVENT_NAME')=='workflow_dispatch','actual draft event denied')
    p=config()
    need(p['externalTrust']['actualActivationAllowed'] is True and p['externalTrust']['trustManifestSha256'] is not None,'external trusted launcher and independently controlled signing keys unprovisioned; actual activation denied')
    raise ValueError('draft cannot install or provision external trust; separately reviewed activated version required')
if __name__=='__main__':
    need(len(sys.argv)==7 and sys.argv[1] in {'review','activate'},'closed versioned controller mode')
    fn=review if sys.argv[1]=='review' else activate
    print(json.dumps(fn(*(Path(p).resolve() for p in sys.argv[2:])),sort_keys=True))
