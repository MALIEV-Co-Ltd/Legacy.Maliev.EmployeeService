"""Adopted-policy v1 integrated native review-only adapter.
Original raw named TRX validators and historical controls remain unchanged.
"""
from pathlib import Path
import hashlib,json,os,re,subprocess,sys
import verify_integrated_source_v1 as integration
from verify_integrated_source_v1 import v3,v4,old,policy
import qualify_fresh_v4_native as fresh
from qualify_fresh_v4_native import phases,LANES,PHASES,remainder
def need(v,m):v3.require(v,m)
def source_deps(root,deps):
    need(sys.platform=='linux' and os.environ.get('GITHUB_REPOSITORY')==old.REPOSITORY,'exact hosted project required')
    src=integration.validate(root,Path(os.environ['REVIEWED_POLICY_ROOT']),os.environ['INTEGRATED_HEAD'])
    need(deps.resolve()==root.parent/'candidate-dependencies','separate current dependency root required')
    for name,head in old.PINS.items():
        d=deps/name
        need(old.git(d,'rev-parse','HEAD')==head and old.git(d,'status','--porcelain','--untracked-files=all')=='','current dependency identity drift: '+name)
    return src
def controls(root,lane):
    src=integration.validate(root,Path(os.environ['REVIEWED_POLICY_ROOT']),os.environ['INTEGRATED_HEAD'])
    with integration.projected_application(root) as (target,_,_):
        value=fresh.controls(target,lane)
    return {'lane':lane,'historicalControls':value,'integrationSource':src,'grants':integration.GRANTS}
def guard(root,deps,results,stage,lane):
    allowed={'pre-sdk','restore','build','audit','final'}|{'test-'+p for p in phases(lane)}
    need(stage in allowed,'unknown native stage')
    src=source_deps(root,deps);old.plan()
    cfg=v3.parse((root.parent/'global.json').read_bytes())
    need(cfg=={'sdk':{'version':old.SDK,'rollForward':'disable','allowPrerelease':False}},'exact current SDK policy required')
    if stage!='pre-sdk':need((results/'sdk-version.txt').read_text().strip()==old.SDK,'actual version evidence required')
    census=old.memory_census(root)
    return {'stage':stage,'lane':lane,'integratedHead':src['integrationHead'],'sdk':old.SDK,'sourceRows':src['integratedRows'],'applicationRows':225,'policySha256':policy.POLICY_SHA,'integrationManifestSha256':src['integrationManifestSha256'],'dependencyPins':old.PINS,'census':census,'grants':integration.GRANTS}
def validate_guard(row,stage,lane,src):
    need(row['stage']==stage and row['lane']==lane and row['integratedHead']==src['integrationHead'] and row['sdk']==old.SDK and row['sourceRows']==src['integratedRows'] and row['applicationRows']==225 and row['policySha256']==policy.POLICY_SHA and row['integrationManifestSha256']==src['integrationManifestSha256'] and row['dependencyPins']==old.PINS and row['grants']==integration.GRANTS,'exact integrated per-stage source/SDK/grant receipt required')
    c=row['census'];need(c['physicalMemFreeKiB']>=4194304 and c['nativeProcesses']==[] and c['unknownProcesses']==[],'authoritative empty process census required')
def verify(root,deps,results,lane):
    phase_spec=phases(lane)
    src=source_deps(root,deps)
    need((results/'sdk-version.txt').read_text().strip()==old.SDK,'actual current native SDK required')
    for stage in ['pre-sdk','restore','build','audit',*['test-'+p for p in phase_spec],'final']:
        lines=(results/(stage+'-guard.jsonl')).read_text().splitlines()
        need(bool(lines),'missing per-stage proof');validate_guard(v3.parse(lines[-1]),stage,lane,src)
    build=(results/'build.log').read_text()
    need('Build succeeded.' in build and re.search(r'0 Warning\(s\)',build) and re.search(r'0 Error\(s\)',build) and not re.search(r'\b[1-9]\d* (?:Warning|Error)\(s\)',build),'strict current Release build required')
    need((results/'audit.log').read_text().count('has no vulnerable packages given the current sources')==5,'all five package vulnerability audits required')
    scan=v3.parse((results/'secret-scan-scope.json').read_bytes())
    need(scan=={'scope':'full-all-ref-exact-approved-fingerprint-set-and-unexcepted-materialized-scan','beforeFindingCount':13,'afterFindingCount':0,'ownerApprovedExactCount':13,'originalFocusedGateSatisfied':False},'exact all-ref scanner receipt required')
    previous={p[0] for roster in PHASES.values() for p in roster.values()}|{p[0] for a in policy.load_policy()['freshCurrentArtifacts'].values() for p in a['phases'].values()}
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
    result={'result':'fresh-adopted-policy-v1-current-native-review-only','lane':lane,'integratedHead':src['integrationHead'],'applicationSource':v4.CANDIDATE,'sdk':old.SDK,'tfm':'net11.0','sourceRows':src['integratedRows'],'applicationRows':225,'integrationManifestSha256':src['integrationManifestSha256'],'policySha256':policy.POLICY_SHA,'currentReceipts':receipts,'freshIntegratedNativeProof':True,'finalOwnerApproval':None,'originalFocusedGateSatisfied':False,'sealedGrants':integration.GRANTS,'runId':os.environ.get('GITHUB_RUN_ID'),'runAttempt':os.environ.get('GITHUB_RUN_ATTEMPT')}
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
