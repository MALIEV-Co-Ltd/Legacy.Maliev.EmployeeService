"""No native or hosted execution: replay original immutable TRX parsers on downloaded evidence."""
import os,sys,json,subprocess,hashlib,re
from pathlib import Path
P=Path(__file__).resolve().parent
CURRENT=Path(os.environ['EMPLOYEE_EXACT_INTEGRATED_ROOT']).resolve(); HIST=Path(os.environ['EMPLOYEE_EXACT_HISTORICAL_ROOT']).resolve()
sys.path.insert(0,str(CURRENT/'review/employee-net11-successor-v3-0934'))
sys.path.insert(0,str(CURRENT/'review/employee-adopted-policy-v1'))
import verify_employee_admission_policy_v1_draft as v1
import qualify_integrated_native_v1 as integ
R='MALIEV-Co-Ltd/Legacy.Maliev.EmployeeService'
def api(path):return subprocess.check_output(['gh','api','--method','GET',f'repos/{R}/{path}'])
def obj(path):return json.loads(api(path))
def digest(b):return hashlib.sha256(b).hexdigest()
def need(p,msg):
    if not p:raise ValueError(msg)
def base_check(root,head,policy):
    git=lambda *a:subprocess.check_output(['git','-C',str(root),*a],text=True).strip()
    need(git('rev-parse','HEAD')==head and not git('status','--porcelain','--untracked-files=all'),'dirty/wrong parser checkout')
    for r in policy['frozenOriginalGateRows']:
        # Git object bytes, independent of platform checkout conversion.
        raw=subprocess.check_output(['git','-C',str(root),'show',f'{head}:{r["path"]}'])
        need(len(raw)==r['bytes'] and digest(raw)==r['sha256'],'immutable original parser source drift')
def fetch(run,job,artifact,head,sha):
    v1.evidence.validate_metadata(obj(f'actions/artifacts/{artifact}'),obj(f'actions/jobs/{job}'),(run,job,artifact,head,sha))
    return v1.evidence.unpack(api(f'actions/artifacts/{artifact}/zip'),sha)
def replays(root,lane,role,entries,phase_specs,rows):
    trxs={digest(raw):raw for n,raw in entries.items() if n.endswith('.trx')}
    need(len(trxs)==sum(n.endswith('.trx') for n in entries) and set(trxs)=={e[0] for e in phase_specs.values()} and set(rows)==set(phase_specs),'exact fresh TRX inventory')
    result=[]
    for phase,e in phase_specs.items():
        v1.phase_replay(root,lane,phase,e,trxs[e[0]],rows[phase])
        result.append({'role':role,'lane':lane,'phase':phase,'rawSha256':e[0],'passed':e[1],'classifiedFailures':e[2],'originalNamedParserReplayed':True})
    return result
def main():
    need(sys.platform=='linux','Linux-only immutable path controls')
    p=v1.load_policy()
    candidate=Path(os.environ['EMPLOYEE_EXACT_CANDIDATE_ROOT']).resolve()
    reviewed=Path(os.environ['EMPLOYEE_EXACT_REVIEWED_ROOT']).resolve()
    v1.verify_source(p,candidate,HIST)
    src=integ.integration.validate(CURRENT,reviewed,'58d817aa6c0ab56ca97e17f50c7246281fdb8f8b')
    need(src['applicationRows']==225 and src['integratedRows']==268 and src['grants']==v1.GRANTS and src['finalApproval'] is None,'integrated sealed source refused')
    for expected in p['runs']:
        v1.verify_run(expected,obj(f'actions/runs/{expected["id"]}'))
    base_check(CURRENT,'58d817aa6c0ab56ca97e17f50c7246281fdb8f8b',p)
    base_check(HIST,p['scope']['predecessor'],p)
    result=[]; all_hashes={e[0] for a in p['freshCurrentArtifacts'].values() for e in a['phases'].values()}
    hr=next(r for r in p['runs'] if r['role']=='historical')
    v1.verify_run(hr,obj(f'actions/runs/{hr["id"]}'))
    for lane,a in p['historicalArtifacts'].items():
        es=fetch(hr['id'],a['job'],a['artifact'],hr['head'],a['digest'])
        v1.zip_checks(es,p,'historical',lane,a)
        rows=json.loads(v1.item(es,'supplemental-historical-proof.json'))['historicalReceipts']
        result+=replays(HIST,lane,'historical',es,a['phases'],rows)
        all_hashes|={e[0] for e in a['phases'].values()}
        print('Historical original parser + phase guards replayed:',lane,flush=True)
    live=json.loads((P/'fresh-integrated-observed.json').read_text())
    expected_run=live['run'];actual=obj(f'actions/runs/{expected_run["id"]}')
    need(all(actual[k]==expected_run[k] for k in expected_run),'integrated run identity drift')
    jobs={j['name'].split('(')[-1].rstrip(')'):j['id'] for j in live['jobs'] if '(' in j['name']}
    for a in live['artifacts']:
        r=a['receipt'];lane=r['lane']
        es=fetch(expected_run['id'],jobs[lane],a['id'],expected_run['head_sha'],a['digest'].removeprefix('sha256:'))
        actual_receipt=json.loads(v1.item(es,'fresh-v4-current-proof.json'));need(actual_receipt==r,'integrated immutable receipt drift')
        need(v1.item(es,'sdk-version.txt').decode().strip()=='11.0.100','current SDK drift')
        build=v1.item(es,'build.log').decode();need('Build succeeded.' in build and '0 Warning(s)' in build and '0 Error(s)' in build and not re.search(r'\b[1-9]\d* (?:Warning|Error)\(s\)',build),'current build refused')
        need(v1.item(es,'audit.log').decode().count('has no vulnerable packages given the current sources')==5,'audit drift')
        scan=json.loads(v1.item(es,'secret-scan-scope.json'));need(scan=={'scope':'full-all-ref-exact-approved-fingerprint-set-and-unexcepted-materialized-scan','beforeFindingCount':13,'afterFindingCount':0,'ownerApprovedExactCount':13,'originalFocusedGateSatisfied':False},'scanner custody drift')
        src={'integrationHead':r['integratedHead'],'integratedRows':r['sourceRows'],'integrationManifestSha256':r['integrationManifestSha256']}
        rows=r['currentReceipts']
        for stage in ['pre-sdk','restore','build','audit',*['test-'+ph for ph in rows],'final']:
            lines=v1.item(es,stage+'-guard.jsonl').decode().splitlines()
            need(bool(lines),'stage missing')
            integ.validate_guard(json.loads(lines[-1]),stage,lane,src)
        specs={ph:[row['trxSha256'],row['passed'],0,row['categories']] for ph,row in rows.items()}
        need(not {e[0] for e in specs.values()}&all_hashes,'historical or duplicate raw replay')
        all_hashes|={e[0] for e in specs.values()}
        result+=replays(CURRENT,lane,'fresh-integrated',es,specs,rows)
        print('Fresh integrated original parser + phase guards replayed:',lane,flush=True)
    need(len(result)==10 and sum(r['passed'] for r in result if r['role']=='fresh-integrated')==1705 and sum(r['classifiedFailures'] for r in result if r['role']=='historical')==194,'full phase roster refused')
    base_check(CURRENT,'58d817aa6c0ab56ca97e17f50c7246281fdb8f8b',p)
    base_check(HIST,p['scope']['predecessor'],p)
    out={'result':'private-original-parser-replay-only','sourceCheckouts':[p['scope']['predecessor'],'58d817aa6c0ab56ca97e17f50c7246281fdb8f8b'],'phaseResults':result,'allOriginalGateRows':58,'grants':v1.GRANTS,'ownerApproval':None}
    (Path(os.environ['EMPLOYEE_DENY_ONLY_RESULT_ROOT'])/'private-original-parser-replay.json').write_text(json.dumps(out,sort_keys=True,indent=2))
    print('PASS 10/10 exact native phase parser replays; authority false.',flush=True)
if __name__=='__main__':main()
