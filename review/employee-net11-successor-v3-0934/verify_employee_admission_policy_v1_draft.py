"""Admission policy v1 draft verifier: read-only evidence and refusal.

There is deliberately no approve/admit/merge mode. A future separate,
explicit owner-approved policy digest and final candidate are required.
"""
from pathlib import Path, PurePosixPath
import hashlib,json,os,re,subprocess,sys,tempfile
from urllib.request import Request,build_opener
from urllib.error import HTTPError,URLError
import employee_net11_successor_v3 as v3
import employee_net11_successor_v4 as v4
import employee_v4_dispatcher as evidence
import qualify_fresh_v4_native as fresh
HERE=Path(__file__).resolve().parent
POLICY_SHA='3b95367e168c681d8aa1f5a9a42ce0df057c96d963cbdcd67eff448154f3a3e2'
POLICY_FILE='employee-admission-policy-v1-draft.json'
GRANTS={**v3.GRANTS,'originalFocusedGateSatisfied':False,'admissionGranted':False,'mergeGranted':False,'deploymentGranted':False}
def need(value,message):v3.require(value,message)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def inspect_policy(data):
    need(data['schemaVersion']==1 and data['policyId']=='employee-net11-exact-admission-v1' and data['state']=='draft-review-only','only unapproved draft policy accepted')
    need(data['authority']==GRANTS,'draft cannot grant authority')
    a=data['approval']
    need(a=={'draftPreparationOnly':True,'independentTechnicalReviewOfThisExactPolicy':None,'finalOwnerApprovalOfExactPolicyDigestAndFinalHead':None,'finalMainTargetIntegrationHead':None,'repositoryRulesReadback':None,'repositoryRequiredChecksSatisfied':False,'genuineHumanGitHubApprovalRecorded':False,'allowFakeHumanApproval':False,'allowRulesetBypassOrChange':False},'approval must remain genuinely absent')
    s=data['scope'];need(s['candidate']==v4.CANDIDATE and s['predecessor']==v3.BASE and s['candidateRows']==225 and s['targetBranch']=='main' and s['repository']==evidence.REPO,'scope mismatch')
    rows=data['frozenOriginalGateRows'];need(len(rows)==len({r['path'] for r in rows})==s['historicalGateRows']==58,'exact original gate inventory')
    c=data['mandatoryControls'];need(c['physicalMemFreeKiBMinimum']==4194304 and all(v is True for k,v in c.items() if k!='physicalMemFreeKiBMinimum') and set(c)=={'allOriginalNamedRawTrxParsers','allRequiredChecksAndRulesReadback','exactSourceAndHistoricalFrozenRows','freshCurrentNoHistoricalReplay','fullHistoryAndMaterializedScanner','historicalClassifiedRedNoticeJoin','perPhaseAndFinalPhysicalMemoryAndAuthoritativeCensus','physicalMemFreeKiBMinimum','separateToolchains','strictBuildAndAudit','unknownProcessRefuses'},'no omitted acceptance controls')
    sc=data['scanner'];need(sc=={'approvedCount':13,'preScanCount':13,'postScanCount':0,'fileBlob':v4.EXCEPTION['blob'],'fileSha256':v4.EXCEPTION['sha256'],'fullHistory':True,'materializedWithoutExceptions':True,'newExceptionsAllowed':False},'exact scanner policy required')
    need(data['toolchains']['current']['sdk']=='11.0.100' and data['toolchains']['historical']['sdk']=='10.0.403' and data['toolchains']['current']['dependencyRoot']!=data['toolchains']['historical']['dependencyRoot'],'separate toolchain required')
    need(set(data['freshCurrentArtifacts'])=={'pagination','metadata','address','signature'} and set(data['historicalArtifacts'])=={'metadata','address','signature'},'exact lane scope required')
    phases=[p for key in ('freshCurrentArtifacts','historicalArtifacts') for lane in data[key].values() for p in lane['phases'].values()]
    need(len(phases)==len({p[0] for p in phases})==10,'ten distinct raw TRX receipts required')
    need(sum(p[1] for lane in data['freshCurrentArtifacts'].values() for p in lane['phases'].values())==1705 and all(p[2]==0 for lane in data['freshCurrentArtifacts'].values() for p in lane['phases'].values()),'exact clean current roster required')
    need(sum(p[2] for lane in data['historicalArtifacts'].values() for p in lane['phases'].values())==194,'exact classified historical red roster required')
    need([r['role'] for r in data['runs']]==['ordinary','source-review','evidence-review','historical','current'],'exact run role roster')
    return data
def load_policy():
    raw=v3.read(HERE,POLICY_FILE)
    need(sha(raw)==POLICY_SHA,'unreviewed policy digest')
    return inspect_policy(v3.parse(raw))
def verify_source(policy,current,historical):
    need(fresh.old.git(current,'rev-parse','HEAD')==v4.CANDIDATE and fresh.old.git(historical,'rev-parse','HEAD')==v3.BASE,'exact source checkout identity required')
    need(all(fresh.old.git(r,'status','--porcelain','--untracked-files=all')=='' for r in (current,historical)),'source checkout drift')
    result=v4.validate(current);need(result['candidateRows']==225 and result['grants']==v3.GRANTS,'v4 source refused')
    for row in policy['frozenOriginalGateRows']:
        for root in (current,historical):
            raw=v3.read(root,row['path'])
            mode='100755' if (root/row['path']).stat().st_mode & 0o100 else '100644'
            need(v3.identity(row['path'],raw,mode)==row,'original frozen gate drift: '+row['path'])
    for path,digest in policy['reviewedProofImplementation'].items():need(sha(v3.read(HERE,path))==digest,'verified proof implementation drift: '+path)
    return result
def run_api(run):
    need(type(run) is int and run>0,'closed Actions run ID')
    token=os.environ.get('GH_TOKEN','');need(bool(token),'read-only Actions token required')
    req=Request(f'https://api.github.com/repos/{evidence.REPO}/actions/runs/{run}',headers={'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28','User-Agent':'EmployeeAdmissionPolicyDraft'})
    try:return v3.parse(evidence.bounded_get(build_opener(evidence.NoRedirect()),req))
    except HTTPError as error:raise ValueError('Actions run API refused with HTTP '+str(error.code)) from None
    except (URLError,TimeoutError):raise ValueError('Actions run API connection failed') from None
def verify_run(expected,actual):
    need(actual['id']==expected['id'] and actual['workflow_id']==expected['workflowId'] and actual['head_sha']==expected['head'] and actual['run_attempt']==expected['attempt'] and actual['name']==expected['name'] and actual['path']==expected['path'] and actual['event']=='pull_request' and actual['status']=='completed' and actual['conclusion']=='success','exact successful workflow/head/attempt identity required')
def phase_replay(root,lane,phase,expected,raw,row):
    evidence.check_phase(row,phase,expected,raw)
    if lane=='pagination':
        need(phase=='candidate' and expected[1:3]==[49,0],'exact native pagination scope')
        manifest=v3.parse(v3.read(root,'scripts/employee-pagination-focused-manifest.json'))
        actual=fresh.old.import_original(root).validate_trx(raw,manifest)
        need(actual==row['strictTrxStructure'],'original named pagination roster replay refused')
        return
    script={'metadata':'metadata','address':'address_input','signature':'signature_input'}[lane]
    with tempfile.TemporaryDirectory(prefix='employee-policy-original-trx-replay-') as td:
        p=Path(td);(p/'phase.trx').write_bytes(raw)
        env=dict(os.environ);env.pop('PYTHONPATH',None);env['PYTHONDONTWRITEBYTECODE']='1'
        exe=subprocess.run([sys.executable,'-B',f'scripts/verify_employee_{script}_proof.py','verify',phase,str(p),'1' if expected[2] else '0'],cwd=root,env=env,capture_output=True,text=True,timeout=30,check=False)
        need(exe.returncode==0,'original named TRX parser refused '+lane+'/'+phase)
        need(v3.parse(exe.stdout)==row,'original named roster or classified red notice replay drift')
def item(entries,name):
    matches=[raw for path,raw in entries.items() if PurePosixPath(path).name==name]
    need(len(matches)==1,'one exact evidence member required: '+name);return matches[0]
def zip_checks(entries,policy,role,lane,artifact):
    sdk=policy['toolchains'][role]['sdk'];need(item(entries,'sdk-version.txt').decode().strip()==sdk,'exact artifact SDK mismatch')
    log=item(entries,'build.log').decode()
    need('Build succeeded.' in log and re.search(r'0 Warning\(s\)',log) and re.search(r'0 Error\(s\)',log) and not re.search(r'\b[1-9]\d* (?:Warning|Error)\(s\)',log),'strict artifact build failed')
    need(item(entries,'audit.log').decode().count('has no vulnerable packages given the current sources')==5,'strict artifact audit failed')
    scan=v3.parse(item(entries,'secret-scan-scope.json'))
    need(scan['beforeFindingCount']==13 and scan['afterFindingCount']==0 and scan['ownerApprovedExactCount']==13 and scan['originalFocusedGateSatisfied'] is False,'full-history exact scanner evidence drift')
    for stage in ['pre-sdk','restore','build','audit',*['test-'+p for p in artifact['phases']],'final']:
        filename=('sdk' if stage=='pre-sdk' and role=='historical' else stage)+'-guard.jsonl'
        lines=item(entries,filename).decode().splitlines();need(bool(lines),'missing stage proof')
        row=v3.parse(lines[-1])
        if role=='current':fresh.validate_guard(row,stage,lane)
        else:
            need(row['stage']==stage and row['sdk']==sdk and row['lane']==lane and row['sealedGrants']==v3.GRANTS,'historical stage custody drift')
            c=row['census'];need(c['physicalMemFreeKiB']>=4194304 and c['nativeProcesses']==[] and c['unknownProcesses']==[],'historical authoritative process census failed')
def replay_artifact(policy,role,lane,root,run):
    artifact=policy['freshCurrentArtifacts' if role=='current' else 'historicalArtifacts'][lane]
    identity=(run['id'],artifact['job'],artifact['artifact'],run['head'],artifact['digest'])
    evidence.validate_metadata(v3.parse(evidence.api(f"artifacts/{artifact['artifact']}")),v3.parse(evidence.api(f"jobs/{artifact['job']}")),identity)
    rawzip=evidence.api(f"artifacts/{artifact['artifact']}/zip")
    entries=evidence.unpack(rawzip,artifact['digest'])
    zip_checks(entries,policy,role,lane,artifact)
    if role=='historical':
        # The prior exact historical receipt and servicing checker is
        # unchanged, in addition to re-running the original named parser.
        evidence.verify_archive(rawzip,role,lane)
        proof=v3.parse(item(entries,'supplemental-historical-proof.json')); rows=proof['historicalReceipts']
    else:
        proof=v3.parse(item(entries,'fresh-v4-current-proof.json'));rows=proof['currentReceipts']
        need(proof['result']=='fresh-v4-current-focused-proof-review-only' and proof['candidate']==v4.CANDIDATE and proof['sourceRows']==225 and proof['freshV4NativeProof'] is True and proof['tfm']=='net11.0','fresh exact-v4 evidence required')
    need(proof['lane']==lane and proof['sdk']==policy['toolchains'][role]['sdk'] and str(proof['runId'])==str(run['id']) and str(proof['runAttempt'])==str(run['attempt']) and proof['sealedGrants']==v3.GRANTS and proof['originalFocusedGateSatisfied'] is False,'role/receipt/grant mismatch')
    found={sha(data):data for name,data in entries.items() if name.endswith('.trx')}
    need(len(found)==sum(name.endswith('.trx') for name in entries) and set(found)=={r[0] for r in artifact['phases'].values()} and set(rows)==set(artifact['phases']),'exact native phase roster required')
    for phase,expected in artifact['phases'].items():phase_replay(root,lane,phase,expected,found[expected[0]],rows[phase])
    return {'role':role,'lane':lane,'artifact':artifact['artifact'],'phases':len(rows),'passed':sum(r[1] for r in artifact['phases'].values()),'classifiedFailures':sum(r[2] for r in artifact['phases'].values()),'originalRawReplay':True}
def verify(current,historical):
    need(os.environ.get('GITHUB_REPOSITORY')==evidence.REPO,'exact hosted project required')
    policy=load_policy();source=verify_source(policy,current,historical)
    for expected in policy['runs']:verify_run(expected,run_api(expected['id']))
    run={r['role']:r for r in policy['runs']}
    results=[replay_artifact(policy,role,lane,current if role=='current' else historical,run[role]) for role,key in [('current','freshCurrentArtifacts'),('historical','historicalArtifacts')] for lane in policy[key]]
    return {'result':'employee-admission-policy-v1-draft-review-only','policySha256':POLICY_SHA,'sourceRows':source['candidateRows'],'frozenOriginalGateRows':len(policy['frozenOriginalGateRows']),'verifiedRuns':len(policy['runs']),'verifiedArtifacts':len(results),'verifiedPhases':sum(r['phases'] for r in results),'rawOriginalReplay':results,'authority':GRANTS,'ownerApproval':None,'independentReviewOfThisExactPolicy':None}
if __name__=='__main__':
    need(len(sys.argv)==3,'this draft has no approval or admission command')
    print(json.dumps(verify(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve()),sort_keys=True))
