"""Historical supplemental native rerun with exact test-only YAML and dependency-copy BCL servicing.

The original preparation and TRX parsers are immutable. The original source
inventory is verified before servicing; only the identified Tests.csproj
preimage may change. This is a separately documented overlay, never original
source admission, a new owner/SDK grant, or production qualification.
"""
from pathlib import Path
import hashlib,importlib,json,os,re,subprocess,sys
import qualify_pagination_candidate as common
import employee_net11_successor_v3 as v3
SDK='10.0.403'
OLD_SOURCE='c0b3ae0a8eb91cdfa35173934cd26b18f6c22420'
PINS={'Legacy.Maliev.ServiceDefaults':'c40a7f82cea347b949444dcd7fb730f2b8dc3c0e','Legacy.Maliev.CompatibilityContracts':'78e48ffc4ee000df0510cba5e7c7a3c4c4d539d7'}
PATH='Legacy.Maliev.EmployeeService.Tests/Legacy.Maliev.EmployeeService.Tests.csproj'
PRE={'bytes':1701,'blob':'b39f14f5c601928a5b93ee68a5b432968697b7c1','sha256':'86e20c56b715f3e20dc408e60d548d88a28d2c488fc430fcaf84fec60f14a22d'}
POST={'bytes':1701,'blob':'826f1b619d31bd3b8292699f220cf1c65322b96f','sha256':'8327d41276e431c0f2bbaee1b63d89e6a8635810ed23036c0168f2f3c773bf34'}
OLD=b'<PackageReference Include="YamlDotNet" Version="16.3.0" />'
NEW=b'<PackageReference Include="YamlDotNet" Version="18.1.2" />'
SPECS={
 'metadata':{'script':'metadata','baseline':'972cc8f9a8e0cd8da69642f8423c14443f4236f7','paths':166,'phases':{
   'baseline':(88,88,'FullyQualifiedName~EmployeeMetadataRequestBindingTests.ConsumedField_MatchesPublicTypedReader|FullyQualifiedName~EmployeeMetadataRequestBindingTests.OccurrenceOrder_MatchesNullIgnoringProjection')}},
 'address':{'script':'address_input','baseline':'b34700f3d65b5055bc9991a1fd6656b5e3259e87','paths':177,'phases':{
   'characterizer':(347,0,'FullyQualifiedName~EmployeeAddressInputOracleTests|FullyQualifiedName~EmployeeAddressInputBindingTests.CurrentNativeBaseline_IgnoresIgnoredMetadata'),
   'baseline':(65,53,'FullyQualifiedName~EmployeeAddressInputBindingTests.CandidateMatchesSource')}},
 'signature':{'script':'signature_input','baseline':'a8728b1e7d020695680a23f93438f3cf6b9790e9','paths':187,'phases':{
   'characterizer':(269,0,'FullyQualifiedName~EmployeeSignatureInputOracleTests|FullyQualifiedName~EmployeeSignatureInputBindingTests.CurrentNativeBaseline_IgnoresIgnoredMetadata'),
   'baseline':(65,53,'FullyQualifiedName~EmployeeSignatureInputBindingTests.CandidateMatchesSource')}}
}
def need(value,reason):common.need(value,reason)
def spec(lane):need(lane in SPECS,'closed historical lane');return SPECS[lane]
def identity(raw):return {'bytes':len(raw),'blob':hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest(),'sha256':hashlib.sha256(raw).hexdigest()}
BCL_PATH='src/Legacy.Maliev.ServiceDefaults/Legacy.Maliev.ServiceDefaults.csproj'
BCL_PRE={'bytes':3216,'blob':'577bafa41deeee806be2cd3216baf559f75d3bdd','sha256':'8938676ca6848677628fc11fccd78774c2732a991e7f8d166f8440e448093d4a'}
BCL_POST={'bytes':3296,'blob':'1b41a615b66eadcba240a6f35e7fc6563ef216b0','sha256':'826e3dc12544eb724d20239b9d27777dd34d91ad22f3b8134963b813c31def07'}
BCL_ANCHOR=b'    <PackageReference Include="System.IdentityModel.Tokens.Jwt" Version="8.23.0" />\n'
BCL_LINE=b'    <PackageReference Include="Microsoft.Bcl.Cryptography" Version="10.0.16" />\n'
def serviced_bcl(raw):
    need(identity(raw)==BCL_PRE and raw.count(BCL_ANCHOR)==1 and BCL_LINE not in raw,'exact frozen dependency project preimage required')
    result=raw.replace(BCL_ANCHOR,BCL_ANCHOR+BCL_LINE,1)
    need(identity(result)==BCL_POST,'exact dependency servicing postimage required')
    return result
def dependency_inventory(deps,applied):
    for name,head in PINS.items():
        d=deps/name;need(common.git(d,'rev-parse','HEAD')==head,'historical dependency drift')
        status=common.git(d,'status','--porcelain','--untracked-files=all')
        if name!='Legacy.Maliev.ServiceDefaults':
            need(status=='','historical Contracts source drift');continue
        original=subprocess.run(['git','-C',str(d),'show','HEAD:'+BCL_PATH],capture_output=True,timeout=10,check=True).stdout
        need(identity(original)==BCL_PRE,'frozen Defaults Git preimage changed')
        raw=v3.read(d,BCL_PATH)
        if applied:
            need(status=='M '+BCL_PATH and common.git(d,'diff','--name-only','HEAD')==BCL_PATH,'only one unstaged Defaults project transform permitted')
            need(raw==serviced_bcl(original) and identity(raw)==BCL_POST,'exact BCL security overlay drift')
        else:
            need(status=='' and raw==original,'unserviced Defaults copy must be exact and clean')
    return {'state':'serviced-dependency-copy-only' if applied else 'original','dependencyCommit':PINS['Legacy.Maliev.ServiceDefaults'],'path':BCL_PATH,'preimage':BCL_PRE,'postimage':BCL_POST,'otherDependencySourcesUnchanged':True}
def apply_bcl(deps):
    dependency_inventory(deps,False)
    target=deps/'Legacy.Maliev.ServiceDefaults'/BCL_PATH
    target.write_bytes(serviced_bcl(v3.read(deps/'Legacy.Maliev.ServiceDefaults',BCL_PATH)))
    return dependency_inventory(deps,True)
def serviced(raw):
    need(identity(raw)==PRE and raw.count(OLD)==1 and NEW not in raw,'exact frozen test-package preimage required')
    result=raw.replace(OLD,NEW,1)
    need(identity(result)==POST,'exact approved-for-review test-package postimage required')
    return result
def modules(source,lane):
    if str(source/'scripts') not in sys.path:sys.path.insert(0,str(source/'scripts'))
    shared=importlib.import_module('verify_employee_metadata_proof')
    native=importlib.import_module(f"verify_employee_{spec(lane)['script']}_proof")
    return shared,native
def expected(source,lane):
    shared,native=modules(source,lane)
    shared.verify_source()
    manifest=shared.object_json(shared.bounded_read(shared.CUSTODY))
    candidate={row['path']:row for row in manifest['candidate']}
    if lane=='metadata':
        rows={row['path']:row for row in manifest['baseline']}
        for name in manifest['baselineTestOverlay']:rows[name]=shared.baseline_overlay_binding(manifest,name)
        helper=manifest['productionHelper']
    else:
        definition=native.manifest()
        rows={row['path']:row for row in definition['baseline']}
        for name in definition['baselineOverlay']:rows[name]=candidate[name]
        helper='Legacy.Maliev.EmployeeService.Api/Serialization/Employee'+lane.capitalize()+'InputJsonOptions.cs'
    need(len(rows)==spec(lane)['paths'] and rows[PATH]['blob']==PRE['blob'] and rows[PATH]['bytes']==PRE['bytes'],'exact original composed inventory required')
    return shared,manifest,rows,helper
def inventory(source,baseline,lane,after,generated=False):
    shared,manifest,rows,helper=expected(source,lane)
    if after:rows[PATH]={'path':PATH,'bytes':POST['bytes'],'blob':POST['blob']}
    excludes=shared.generated_outputs(manifest) if generated else ()
    shared.source_inventory(baseline,list(rows.values()),excludes,shared.checkout_contracts(manifest))
    need(not (baseline/helper).exists(),'new production helper forbidden in historical baseline')
    raw=v3.read(baseline,PATH);need(identity(raw)==(POST if after else PRE),'test-only servicing source mismatch')
    return {'sourcePaths':len(rows),'productionSourcesUnchanged':True,'servicingPath':PATH,'preimage':PRE,'postimage':POST,'state':'serviced' if after else 'original'}
def apply(source,baseline,lane):
    inventory(source,baseline,lane,False)
    file=baseline/PATH;raw=v3.read(baseline,PATH);file.write_bytes(serviced(raw))
    return inventory(source,baseline,lane,True)
def required_baseline(source,lane):
    if lane=='metadata':return source/'.metadata-baseline'
    run,attempt=os.environ.get('GITHUB_RUN_ID',''),os.environ.get('GITHUB_RUN_ATTEMPT','')
    need(re.fullmatch(r'[0-9]+',run) and re.fullmatch(r'[0-9]+',attempt),'finite hosted owner identity required')
    return Path(os.environ['RUNNER_TEMP']).resolve()/f'employee-{lane}-input-native-{run}-{attempt}'
def hosted_source(source,baseline,deps,lane,serviced_deps=True):
    need(sys.platform=='linux' and os.environ.get('GITHUB_REPOSITORY')==common.REPOSITORY,'exact hosted Employee repository required')
    need(common.git(source,'rev-parse','HEAD')==OLD_SOURCE,'historical source commit drift')
    need(baseline==required_baseline(source,lane),'exact task owned baseline path required')
    need(deps==source.parent/'historical-dependencies','distinct historic dependency root required')
    return dependency_inventory(deps,serviced_deps)
def guard(source,baseline,deps,results,lane,stage):
    hosted_source(source,baseline,deps,lane)
    exact=inventory(source,baseline,lane,True,generated=True)
    policy=source.parent/'global.json' if lane=='metadata' else baseline.parent/'global.json'
    need(json.loads(policy.read_bytes())=={'sdk':{'version':SDK,'rollForward':'disable','allowPrerelease':False}},'historical SDK pinned policy required')
    if stage!='pre-sdk':need((results/'sdk-version.txt').read_text().strip()==SDK,'historical SDK evidence required')
    census=common.memory_census(source)
    return {'mode':'supplemental-serviced-historical-guard','lane':lane,'stage':stage,'sdk':SDK,'baseline':spec(lane)['baseline'],'dependencyPins':PINS,'dependencyServicing':dependency_inventory(deps,True),'inventory':exact,'census':census,'sealedGrants':v3.GRANTS}
def result(source,baseline,deps,results,lane):
    hosted_source(source,baseline,deps,lane)
    exact=inventory(source,baseline,lane,True,generated=True)
    need((results/'sdk-version.txt').read_text().strip()==SDK,'historical SDK evidence required')
    build=(results/'build.log').read_text()
    need('Build succeeded.' in build and re.search(r'0 Warning\(s\)',build) and re.search(r'0 Error\(s\)',build) and not re.search(r'\b[1-9]\d* (?:Warning|Error)\(s\)',build),'strict historical Release build required')
    need((results/'audit.log').read_text().count('has no vulnerable packages given the current sources')==5,'all five historical packaged projects must audit clean')
    history=next(x for x in common.plan()['lanes'] if x['lane']==lane);receipts={}
    for phase,(passed,failed,_) in spec(lane)['phases'].items():
        directory=results/phase;files=list(directory.iterdir())
        need(len(files)==1 and files[0].suffix=='.trx' and not files[0].is_symlink(),'exact one historical phase TRX required')
        size=files[0].lstat();need(size.st_nlink==1 and 0<size.st_size<=4*1024*1024,'bounded historical phase evidence')
        digest=hashlib.sha256(files[0].read_bytes()).hexdigest()
        code=(results/f'{phase}-exit-code.txt').read_text().strip()
        need(code==('1' if failed else '0'),'classified RED native exit required')
        env=dict(os.environ);env.pop('PYTHONPATH',None);env['PYTHONDONTWRITEBYTECODE']='1'
        execution=subprocess.run([sys.executable,'-B',f"scripts/verify_employee_{spec(lane)['script']}_proof.py",'verify',phase,str(directory),code],cwd=source,env=env,capture_output=True,text=True,timeout=30,check=False)
        need(execution.returncode==0,'original historical parser refused '+lane+'/'+phase+': '+execution.stderr[-2000:])
        receipt=v3.parse(execution.stdout)
        need(receipt['phase']==phase and receipt['passed']==passed and receipt['failed']==failed and receipt['selected']==passed+failed and receipt['measured'] is True and receipt['trxSha256']==digest,'exact fresh historical roster required')
        need(all(receipt[k] is False for k in v3.GRANTS),'sealed grants stay false')
        need(digest not in {p['trx'] for p in history['historicalPhases']},'prior historical receipt reused')
        receipts[phase]=receipt
    value={'result':'supplemental-fresh-serviced-historical-proof-only','lane':lane,'oldSource':OLD_SOURCE,'baseline':spec(lane)['baseline'],'tfm':'net10.0','sdk':SDK,'dependencyPins':PINS,'dependencyServicing':dependency_inventory(deps,True),'inventory':exact,'currentNet11Candidate':v3.HEAD,'currentNet11EvidenceReused':False,'historicalReceipts':receipts,'priorHistoricalRun':history['historicalRun'],'priorHistoricalReused':False,'sealedGrants':v3.GRANTS,'originalFocusedGateSatisfied':False,'runId':os.environ.get('GITHUB_RUN_ID'),'runAttempt':os.environ.get('GITHUB_RUN_ATTEMPT')}
    (results/'supplemental-historical-proof.json').write_text(json.dumps(value,indent=2)+'\n');return value
if __name__=='__main__':
    mode=sys.argv[1];lane=sys.argv[2];s=spec(lane)
    if mode=='baseline':print(s['baseline']);sys.exit(0)
    if mode=='phases':print(' '.join(s['phases']));sys.exit(0)
    if mode=='filter':print(s['phases'][sys.argv[3]][2]);sys.exit(0)
    if mode=='exit-code':print(1 if s['phases'][sys.argv[3]][1] else 0);sys.exit(0)
    source=Path(sys.argv[3]).resolve();baseline=Path(sys.argv[4]).resolve()
    if mode=='apply':
        deps=Path(sys.argv[5]).resolve();hosted_source(source,baseline,deps,lane,False)
        value=apply(source,baseline,lane)
    elif mode=='apply-bcl':
        deps=Path(sys.argv[5]).resolve();hosted_source(source,baseline,deps,lane,False)
        inventory(source,baseline,lane,True)
        value=apply_bcl(deps)
    elif mode in ('guard','result'):
        deps=Path(sys.argv[5]).resolve();results=Path(sys.argv[6]).resolve()
        value=guard(source,baseline,deps,results,lane,sys.argv[7]) if mode=='guard' else result(source,baseline,deps,results,lane)
    else:raise ValueError('closed historical mode')
    print(json.dumps(value,sort_keys=True))
