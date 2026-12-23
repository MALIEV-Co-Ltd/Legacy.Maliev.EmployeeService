"""Supplemental hosted pagination qualification, never a sealed admission/grant.

Reuses the original immutable TRX and process-identity controls, with an exact
v3 source projection and separate current dependency roots. Historical TRX is
not current evidence. Existing focused workflow gates are deliberately untouched.
"""
from pathlib import Path
from contextlib import contextmanager
import hashlib,importlib.util,json,os,re,shutil,subprocess,sys,tempfile,time
import employee_net11_successor_v3 as v3
from verify_focused_native_review_plan import inspect as inspect_plan,PLAN_SHA256
HERE=Path(__file__).resolve().parent
PROJECTS={'Legacy.Maliev.EmployeeService.'+x for x in ('Api','Application','Data','Domain','Tests')}
PINS={'Legacy.Maliev.ServiceDefaults':'f938b4b6cb9976ea94fb190f753f77dc84948b56','Legacy.Maliev.CompatibilityContracts':'fe17b8cea8ace3eef5434f8b29c9038f5c975613'}
SDK='11.0.100'
REPOSITORY='MALIEV-Co-Ltd/Legacy.Maliev.EmployeeService'
def need(value,message):v3.require(value,message)
def git(root,*args):return subprocess.run(['git','-C',str(root),*args],capture_output=True,text=True,timeout=10,check=True).stdout.strip()
def source_rows():
    raw=v3.read(HERE,'metadata-v3.json')
    need(hashlib.sha256(raw).hexdigest()==v3.METADATA_SHA256,'unreviewed source manifest')
    return v3.parse(raw)
def plan():
    raw=v3.read(HERE,'focused-native-review-plan.json')
    need(hashlib.sha256(raw).hexdigest()==PLAN_SHA256,'unreviewed plan')
    value=v3.parse(raw);inspect_plan(value);return value
def generated_dir(relative):
    parts=relative.parts
    return len(parts)==2 and parts[0] in PROJECTS and parts[1] in {'bin','obj'}
def observed_set(root):
    paths=set()
    for parent,dirs,files in os.walk(root,followlinks=False):
        for d in list(dirs):
            p=Path(parent)/d;rel=p.relative_to(root)
            if rel.as_posix()=='.git' or generated_dir(rel):
                need(not p.is_symlink(),'generated directory symlink refused');dirs.remove(d);continue
            need(not p.is_symlink(),'source directory symlink refused')
        for f in files:
            p=Path(parent)/f;rel=p.relative_to(root).as_posix()
            if rel=='.git':continue
            paths.add(rel)
    return paths
@contextmanager
def projection(root,*,historical=False):
    root=Path(root).resolve();manifest=source_rows();rows={r['path']:r for r in manifest['candidateRows']}
    need(observed_set(root)==set(rows),'candidate source set changed or unknown generated path')
    delta={x['path']:x for x in manifest['exactTransforms']}
    with tempfile.TemporaryDirectory(prefix='employee-pagination-proof-source-') as temp:
        target=Path(temp)
        for name,row in rows.items():
            raw=v3.read(root,name);mode='100755' if (root/name).stat().st_mode & 0o100 else '100644'
            if historical and name in delta:
                transform=delta[name];need(transform['after']==row,'candidate transform changed')
                raw=v3.read(HERE,transform['archive']);row=transform['before'];mode=row['mode']
                need(v3.identity(name,raw,mode)==row,'frozen predecessor archive drift')
            dest=target/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(raw)
            dest.chmod(0o755 if mode=='100755' else 0o644)
        yield target
def check_source(root):
    with projection(root) as clean:
        return v3.validate(clean,HERE)
def import_original(root):
    if str(root/'scripts') not in sys.path:sys.path.insert(0,str(root/'scripts'))
    spec=importlib.util.spec_from_file_location('immutable_original_pagination',root/'scripts/verify_employee_pagination_focused.py')
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    return mod
def historical_controls(root):
    check_source(root)
    with projection(root,historical=True) as history:
        env=dict(os.environ);env.pop('PYTHONPATH',None);env['PYTHONDONTWRITEBYTECODE']='1'
        result=subprocess.run([sys.executable,'-B','scripts/test_employee_pagination_focused_validator.py'],cwd=history,env=env,capture_output=True,text=True,timeout=90,check=False)
        need(result.returncode==0 and 'Ran 52 tests' in result.stdout and result.stdout.rstrip().endswith('OK'),'historical49 parser/census controls refused: '+(result.stdout+result.stderr)[-2000:])
    return {'historicalSourceControls':52,'nativeExecuted':False}
def source_and_deps(root,deps):
    need(sys.platform=='linux' and os.environ.get('GITHUB_REPOSITORY')==REPOSITORY,'exact hosted Employee repository required')
    need(git(root,'rev-parse','HEAD')==v3.HEAD,'candidate commit drift')
    need(git(root,'status','--porcelain','--untracked-files=all')=='','candidate git tree drift')
    source=check_source(root)
    need(deps.resolve()==root.parent/'candidate-dependencies','separate current dependency root required')
    for name,head in PINS.items():
        d=deps/name
        need(git(d,'rev-parse','HEAD')==head,'exact current dependency commit required: '+name)
        need(git(d,'status','--porcelain','--untracked-files=all')=='','dependency source tree drift: '+name)
    return source
def memory_census(root):
    original=import_original(root)
    mem=dict(re.findall(r'^(\w+):\s+(\d+) kB$',Path('/proc/meminfo').read_text(),re.M))
    free=int(mem['MemFree']);need(free>=4194304,'Fresh physical MemFree4GiB required before native phase')
    census=[]
    for directory in Path('/proc').iterdir():
        if not directory.name.isdigit():continue
        identity=original.read_process_identity(directory)
        if identity is None:continue
        exe,source=identity
        row={'pid':int(directory.name),'identity':exe,'source':source}
        if exe is None:row.update(original.unknown_task_observation(directory))
        census.append(row)
    print(json.dumps({'mode':'process-census','physicalMemFreeKiB':free,'processes':census}),flush=True)
    native=original.require_authoritative_census(census)
    return {'physicalMemFreeKiB':free,'nativeProcesses':native,'unknownProcesses':[]}
def guard(root,deps,results,stage):
    source=source_and_deps(root,deps);inspect_plan(plan())
    cfg=json.loads((root.parent/'global.json').read_bytes())
    need(cfg=={'sdk':{'version':SDK,'rollForward':'disable','allowPrerelease':False}},'exact SDK policy required')
    if stage!='pre-sdk':
        need((results/'sdk-version.txt').read_text().strip()==SDK,'actual candidate SDK evidence required')
    census=memory_census(root)
    return {'mode':'supplemental-focused-guard','stage':stage,'candidate':v3.HEAD,'sourceRows':source['candidateRows'],'dependencyPins':PINS,'sdk':SDK,'census':census,'sealedGrants':v3.GRANTS}
def result(root,deps,results):
    source=source_and_deps(root,deps)
    need((results/'sdk-version.txt').read_text().strip()==SDK,'current native SDK missing')
    manifest=v3.parse(v3.read(root,'scripts/employee-pagination-focused-manifest.json'))
    original=import_original(root)
    files=list(results.rglob('*.trx'));need(len(files)==1,'One original focused TRX required')
    raw=files[0].read_bytes();structure=original.validate_trx(raw,manifest)
    build=(results/'build.log').read_text()
    need('Build succeeded.' in build and re.search(r'0 Warning\(s\)',build) and re.search(r'0 Error\(s\)',build) and not re.search(r'\b[1-9]\d* (?:Warning|Error)\(s\)',build),'Actual focused strict Release0WE required')
    # Distinguish historic .NET10 receipt from fresh current .NET11 proof.
    historic=plan()['lanes'][0]
    receipt={'result':'supplemental-current-pagination-proof-only','candidate':v3.HEAD,'candidateTFM':'net11.0','sdk':SDK,'runId':os.environ.get('GITHUB_RUN_ID'),'runAttempt':os.environ.get('GITHUB_RUN_ATTEMPT'),'currentTRXSha256':hashlib.sha256(raw).hexdigest(),'history':{'sdk':'10.0.403','run':historic['historicalRun'],'trx':historic['historicalPhases'][0]['trx'],'reusedAsCurrent':False},'currentPassed':49,'currentFailed':0,'currentSkipped':0,'strictTrxStructure':structure,'sourceRows':source['candidateRows'],'sealedGrants':v3.GRANTS,'originalFocusedGateSatisfied':False}
    need(receipt['currentTRXSha256']!=receipt['history']['trx'],'historical TRX reused')
    (results/'supplemental-pagination-proof.json').write_text(json.dumps(receipt,indent=2)+'\n')
    return receipt
if __name__=='__main__':
    mode=sys.argv[1];root=Path(sys.argv[2]).resolve()
    if mode=='controls':value=historical_controls(root)
    elif mode in ('guard','result'):
        deps=Path(sys.argv[3]).resolve();results=Path(sys.argv[4]).resolve()
        value=guard(root,deps,results,sys.argv[5]) if mode=='guard' else result(root,deps,results)
    else:raise ValueError('unknown mode')
    print(json.dumps(value,sort_keys=True))
