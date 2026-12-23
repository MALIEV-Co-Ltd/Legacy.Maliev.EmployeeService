"""Supplemental current-only proof; historical SDK10 receipts remain distinct."""
from pathlib import Path
import hashlib,json,os,re,subprocess,sys
import qualify_pagination_candidate as common
import employee_net11_successor_v3 as v3
SPECS={
 'metadata':{'script':'metadata','controls':120,'phases':{
   'reader':(119,'FullyQualifiedName~EmployeeMetadataPublicReaderTests'),
   'candidate':(442,'FullyQualifiedName~Legacy.Maliev.EmployeeService.Tests.Metadata')}},
 'address':{'script':'address_input','controls':33,'phases':{
   'candidate':(614,'FullyQualifiedName~Legacy.Maliev.EmployeeService.Tests.AddressInput')}},
 'signature':{'script':'signature_input','controls':33,'phases':{
   'candidate':(481,'FullyQualifiedName~Legacy.Maliev.EmployeeService.Tests.SignatureInput')}}
}
def need(value,message):common.need(value,message)
def spec(lane):need(lane in SPECS,'closed supplemental lane');return SPECS[lane]
def historical_controls(root,lane):
    s=spec(lane);common.check_source(root)
    with common.projection(root,historical=True) as history:
        env=dict(os.environ);env.pop('PYTHONPATH',None);env['PYTHONDONTWRITEBYTECODE']='1'
        execution=subprocess.run([sys.executable,'-B',f"scripts/test_employee_{s['script']}_proof.py"],cwd=history,env=env,capture_output=True,text=True,timeout=90,check=False)
        output=execution.stdout+execution.stderr
        need(execution.returncode==0 and f"Ran {s['controls']} tests" in output and output.rstrip().endswith('OK'),'historical parser/refusal controls refused: '+output[-2000:])
    return {'lane':lane,'historicalParserControls':s['controls'],'nativeExecuted':False}
def historical_lane(lane):
    return next(x for x in common.plan()['lanes'] if x['lane']==lane)
def validate_receipt(lane,phase,receipt,raw_trx_sha):
    s=spec(lane);need(phase in s['phases'],'closed current phase')
    expected=s['phases'][phase][0]
    need(receipt['phase']==phase and receipt['selected']==receipt['passed']==expected and receipt['failed']==0 and receipt['measured'] is True,'exact fresh all-pass roster required')
    need(receipt['categories']=={} and receipt['baselineFailureNoticesJoined']==0,'no baseline classified failures in current evidence')
    need(all(receipt[k] is False for k in v3.GRANTS),'sealed grants stay false')
    need(re.fullmatch(r'[0-9a-f]{64}',raw_trx_sha) and receipt['trxSha256']==raw_trx_sha,'raw current TRX digest drift')
    historical=historical_lane(lane)
    need(raw_trx_sha not in {p['trx'] for p in historical['historicalPhases']},'historical receipt reused as current')
    return receipt
def verify(root,deps,results,lane):
    s=spec(lane);source=common.source_and_deps(root,deps)
    need((results/'sdk-version.txt').read_text().strip()==common.SDK,'actual candidate SDK evidence required')
    build=(results/'build.log').read_text()
    need('Build succeeded.' in build and re.search(r'0 Warning\(s\)',build) and re.search(r'0 Error\(s\)',build) and not re.search(r'\b[1-9]\d* (?:Warning|Error)\(s\)',build),'strict current Release build required')
    need((results/'audit.log').read_text().count('has no vulnerable packages given the current sources')==5,'all five current packages must audit clean')
    receipts={}
    for phase in s['phases']:
        directory=results/phase;need(directory.is_dir() and not directory.is_symlink(),'bounded native phase directory required')
        files=list(directory.iterdir());need(len(files)==1 and files[0].suffix=='.trx' and not files[0].is_symlink(),'exact one fresh phase TRX required')
        st=files[0].lstat();need(0<st.st_size<=4*1024*1024 and st.st_nlink==1,'TRX byte bound')
        digest=hashlib.sha256(files[0].read_bytes()).hexdigest()
        env=dict(os.environ);env.pop('PYTHONPATH',None);env['PYTHONDONTWRITEBYTECODE']='1'
        execution=subprocess.run([sys.executable,'-B',f"scripts/verify_employee_{s['script']}_proof.py",'verify',phase,str(directory),'0'],cwd=root,env=env,capture_output=True,text=True,timeout=30,check=False)
        need(execution.returncode==0,'immutable original TRX parser refused '+lane+'/'+phase+': '+execution.stderr[-2000:])
        receipt=validate_receipt(lane,phase,v3.parse(execution.stdout),digest)
        (results/f'{phase}-supplemental-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n');receipts[phase]=receipt
    history=historical_lane(lane)
    result={'result':'supplemental-current-focused-proof-only','lane':lane,'candidate':v3.HEAD,'candidateTFM':'net11.0','sdk':common.SDK,'currentReceipts':receipts,'history':{'sdk':'10.0.403','run':history['historicalRun'],'job':history['historicalJob'],'phases':history['historicalPhases'],'reusedAsCurrent':False,'freshBaselineRerun':False},'sourceRows':source['candidateRows'],'sealedGrants':v3.GRANTS,'originalFocusedGateSatisfied':False,'runId':os.environ.get('GITHUB_RUN_ID'),'runAttempt':os.environ.get('GITHUB_RUN_ATTEMPT')}
    (results/'supplemental-focused-proof.json').write_text(json.dumps(result,indent=2)+'\n');return result
if __name__=='__main__':
    mode=sys.argv[1];lane=sys.argv[2];s=spec(lane)
    if mode=='filter':print(s['phases'][sys.argv[3]][1]);sys.exit(0)
    if mode=='phases':print(' '.join(s['phases']));sys.exit(0)
    root=Path(sys.argv[3]).resolve()
    if mode=='controls':result=historical_controls(root,lane)
    elif mode=='verify':result=verify(root,Path(sys.argv[4]).resolve(),Path(sys.argv[5]).resolve(),lane)
    else:raise ValueError('closed supplemental mode')
    print(json.dumps(result,sort_keys=True))
