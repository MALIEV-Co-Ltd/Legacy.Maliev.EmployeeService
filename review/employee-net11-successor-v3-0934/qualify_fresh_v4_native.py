"""Supplemental exact-v4 current native qualification; no authorization.

All old historical proof and parser code is retained byte-for-byte. Separate
SDK11 current build root, no historical/native evidence passed as fresh.
"""
from contextlib import contextmanager
from pathlib import Path
import hashlib,json,os,re,subprocess,sys,tempfile
import employee_net11_successor_v3 as v3
import employee_net11_successor_v4 as v4
import qualify_pagination_candidate as old
import qualify_remaining_candidate as remainder
from employee_v4_dispatcher import PHASES
HERE=Path(__file__).resolve().parent
PAGING='FullyQualifiedName~EmployeeDirectoryParityHttpTests|FullyQualifiedName~Application.EmployeeApplicationServiceTests|FullyQualifiedName~EmployeeDefaultPageHttpTests|FullyQualifiedName~EmployeeDocumentationAcceptanceTests.Documentation_ExplainsExistingDirectoryDefaultsAndQueryNames'
LANES={'pagination':{'candidate':(49,PAGING)},**{key:value['phases'] for key,value in remainder.SPECS.items()}}
def need(value,message):v3.require(value,message)
def phases(lane):need(lane in LANES,'closed current lane required');return LANES[lane]
@contextmanager
def clean_source(root):
    root=Path(root).resolve()
    rows=old.source_rows()['candidateRows']
    paths={r['path'] for r in rows}|{v4.EXCEPTION['path']}
    need(len(paths)==225 and old.observed_set(root)==paths,'exact v4 native source inventory required')
    with tempfile.TemporaryDirectory(prefix='employee-v4-fresh-current-') as td:
        target=Path(td)
        for name in sorted(paths):
            dst=target/name;dst.parent.mkdir(parents=True,exist_ok=True);dst.write_bytes(v3.read(root,name))
            dst.chmod(0o755 if (root/name).stat().st_mode & 0o100 else 0o644)
        receipt=v4.validate(target)
        need(receipt['candidateRows']==225 and receipt['grants']==v3.GRANTS,'v4 source refused')
        need(old.observed_set(root)==paths and all(v3.read(root,name)==v3.read(target,name) and bool((root/name).stat().st_mode & 0o100)==bool((target/name).stat().st_mode & 0o100) for name in paths),'source changed during native projection')
        yield target,receipt
def source_deps(root,deps):
    need(sys.platform=='linux' and os.environ.get('GITHUB_REPOSITORY')==old.REPOSITORY,'exact hosted project required')
    need(old.git(root,'rev-parse','HEAD')==v4.CANDIDATE,'exact current v4 commit required')
    need(old.git(root,'status','--porcelain','--untracked-files=all')=='','candidate tracked source drift')
    with clean_source(root) as (_,receipt):pass
    need(deps.resolve()==root.parent/'candidate-dependencies','separate current dependency root required')
    for name,head in old.PINS.items():
        d=deps/name;need(old.git(d,'rev-parse','HEAD')==head and old.git(d,'status','--porcelain','--untracked-files=all')=='','current dependency source drift: '+name)
    return receipt
def controls(root,lane):
    phases(lane)
    with clean_source(root) as (target,receipt):
        # The 225th file was validated by v4, and is expressly outside the
        # immutable historical v3 parser/root. Never edit the real candidate.
        (target/v4.EXCEPTION['path']).unlink()
        result=old.historical_controls(target) if lane=='pagination' else remainder.historical_controls(target,lane)
    return {'lane':lane,'phaseControls':result,'sourceRows':receipt['candidateRows'],'grants':v3.GRANTS}
def guard(root,deps,results,stage,lane):
    allowed={'pre-sdk','restore','build','audit','final'}|{'test-'+p for p in phases(lane)}
    need(stage in allowed,'unknown native stage')
    src=source_deps(root,deps);old.plan()
    cfg=v3.parse((root.parent/'global.json').read_bytes())
    need(cfg=={'sdk':{'version':old.SDK,'rollForward':'disable','allowPrerelease':False}},'exact current SDK policy required')
    if stage!='pre-sdk':need((results/'sdk-version.txt').read_text().strip()==old.SDK,'actual version evidence required')
    census=old.memory_census(root)
    return {'stage':stage,'lane':lane,'candidate':v4.CANDIDATE,'sdk':old.SDK,'sourceRows':src['candidateRows'],'dependencyPins':old.PINS,'census':census,'grants':v3.GRANTS}
def validate_guard(row,stage,lane):
    need(row['stage']==stage and row['lane']==lane and row['candidate']==v4.CANDIDATE and row['sdk']==old.SDK and row['sourceRows']==225 and row['dependencyPins']==old.PINS and row['grants']==v3.GRANTS,'exact per-stage source/SDK/grant receipt required')
    c=row['census'];need(c['physicalMemFreeKiB']>=4194304 and c['nativeProcesses']==[] and c['unknownProcesses']==[],'authoritative empty process census required')
def verify(root,deps,results,lane):
    phase_spec=phases(lane)
    source_deps(root,deps)
    need((results/'sdk-version.txt').read_text().strip()==old.SDK,'actual current native SDK required')
    for stage in ['pre-sdk','restore','build','audit',*['test-'+p for p in phase_spec],'final']:
        lines=(results/(stage+'-guard.jsonl')).read_text().splitlines()
        need(bool(lines),'missing per-stage proof');validate_guard(v3.parse(lines[-1]),stage,lane)
    build=(results/'build.log').read_text()
    need('Build succeeded.' in build and re.search(r'0 Warning\(s\)',build) and re.search(r'0 Error\(s\)',build) and not re.search(r'\b[1-9]\d* (?:Warning|Error)\(s\)',build),'strict current Release build required')
    need((results/'audit.log').read_text().count('has no vulnerable packages given the current sources')==5,'all five package vulnerability audits required')
    scan=v3.parse((results/'secret-scan-scope.json').read_bytes())
    need(scan=={'scope':'full-all-ref-exact-approved-fingerprint-set-and-unexcepted-materialized-scan','beforeFindingCount':13,'afterFindingCount':0,'ownerApprovedExactCount':13,'originalFocusedGateSatisfied':False},'exact all-ref scanner receipt required')
    previous={p[0] for roster in PHASES.values() for p in roster.values()}
    receipts={}
    for phase,(expected,_) in phase_spec.items():
        directory=results/phase;need(directory.is_dir() and not directory.is_symlink(),'bounded native phase directory required')
        files=list(directory.iterdir());need(len(files)==1 and files[0].suffix=='.trx' and not files[0].is_symlink(),'exactly one fresh phase TRX required')
        size=files[0].stat();need(0<size.st_size<=4*1024*1024 and size.st_nlink==1,'bounded fresh TRX bytes required')
        raw=files[0].read_bytes();digest=hashlib.sha256(raw).hexdigest()
        need(digest not in previous and digest not in {r['trxSha256'] for r in receipts.values()},'historical or old candidate replay refused')
        if lane=='pagination':
            manifest=v3.parse(v3.read(root,'scripts/employee-pagination-focused-manifest.json'))
            structure=old.import_original(root).validate_trx(raw,manifest)
            row={'phase':phase,'selected':49,'passed':49,'failed':0,'measured':True,'categories':{},'baselineFailureNoticesJoined':0,'trxSha256':digest,'strictTrxStructure':structure,**v3.GRANTS}
        else:
            env=dict(os.environ);env.pop('PYTHONPATH',None);env['PYTHONDONTWRITEBYTECODE']='1'
            script=remainder.spec(lane)['script']
            p=subprocess.run([sys.executable,'-B',f'scripts/verify_employee_{script}_proof.py','verify',phase,str(directory),'0'],cwd=root,env=env,capture_output=True,text=True,timeout=30,check=False)
            need(p.returncode==0,'immutable original parser refused '+lane+'/'+phase+': '+p.stderr[-2000:])
            row=remainder.validate_receipt(lane,phase,v3.parse(p.stdout),digest)
        need(row['passed']==row['selected']==expected and row['failed']==0,'exact current native phase roster required')
        receipts[phase]=row
    result={'result':'fresh-v4-current-focused-proof-review-only','lane':lane,'candidate':v4.CANDIDATE,'sdk':old.SDK,'tfm':'net11.0','sourceRows':225,'currentReceipts':receipts,'freshV4NativeProof':True,'originalFocusedGateSatisfied':False,'sealedGrants':v3.GRANTS,'runId':os.environ.get('GITHUB_RUN_ID'),'runAttempt':os.environ.get('GITHUB_RUN_ATTEMPT')}
    (results/'fresh-v4-current-proof.json').write_text(json.dumps(result,indent=2)+'\n')
    return result
if __name__=='__main__':
    mode,lane=sys.argv[1:3];spec=phases(lane)
    if mode=='phases':print(' '.join(spec));sys.exit(0)
    if mode=='filter':print(spec[sys.argv[3]][1]);sys.exit(0)
    root=Path(sys.argv[3]).resolve()
    if mode=='controls':value=controls(root,lane)
    elif mode in {'guard','verify'}:
        deps=Path(sys.argv[4]).resolve();results=Path(sys.argv[5]).resolve()
        value=guard(root,deps,results,sys.argv[6],lane) if mode=='guard' else verify(root,deps,results,lane)
    else:raise ValueError('closed qualification mode required')
    print(json.dumps(value,sort_keys=True))
