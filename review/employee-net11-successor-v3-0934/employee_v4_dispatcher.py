"""Proposed v4 evidence dispatcher. Evidence integrity only, never authority.

The old gate is not replaced. Current v3 native receipts and historical
dual-serviced SDK10 native receipts are never relabelled as v4 native proof.
"""
from pathlib import Path, PurePosixPath
import hashlib, io, json, os, re, stat, subprocess, sys, zipfile
import xml.etree.ElementTree as ET
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from employee_net11_successor_v4 import validate as verify_source
from employee_net11_successor_v3 import require, parse, GRANTS, HEAD
REPO='MALIEV-Co-Ltd/Legacy.Maliev.EmployeeService'
# role/lane -> exact hosted immutable artifact identity, separately qualified source.
ARTIFACTS={
 ('current','pagination'):(51233550690,158252513387,17622000121,'42618597c6d80de5667b'+'1aaea9567dc4fa3a06ac','04c124e190696d24cc84ce8fbc01895bb7369149720c9e9017db2cc3e350c3b2'),
 ('current','metadata'):(51235090041,158257594701,17622166158,'7563f5358fb64613ea3d'+'87f3bbd3eda296808a48','a8e0d96bd89f3496262ddae161ccbc1d4aab55655ad115dfd9a8ae1dc67ee290'),
 ('current','address'):(51235090041,158257595204,17622322531,'7563f5358fb64613ea3d'+'87f3bbd3eda296808a48','ae091380804c93082a86f9129e3a4a91273549d0d88f7b0a5a5bb16c3508d851'),
 ('current','signature'):(51235090041,158257595056,17622566628,'7563f5358fb64613ea3d'+'87f3bbd3eda296808a48','744b67915469238296d8b481122a728b1a2c5644a88fd6f35445e54884ab192d'),
 ('historical','metadata'):(51254499135,158321531501,17630410883,'ea6458fc377a09a09b2d'+'942586ec78f0e4cf551f','e669b0498b917175714657f761758e5146d9e4ce76a0eefc84e2729aab9e8eb8'),
 ('historical','address'):(51254499135,158321530993,17630305750,'ea6458fc377a09a09b2d'+'942586ec78f0e4cf551f','d4d7b219c10660ebd01b685496718adf81becc0ceb66e9e4080c195e246c32a5'),
 ('historical','signature'):(51254499135,158321531283,17630765313,'ea6458fc377a09a09b2d'+'942586ec78f0e4cf551f','4792f7a0e37b24f3ed51bb864936fdd57250047cc36f4b4bf59f620480406d3e'),
}
# Phase -> exact raw TRX, pass count, classified fail count and categories.
PHASES={
 ('current','pagination'):{'candidate':('aeb44060c5d3b035644724ff0a78e4b893b91441cbbd8ea13639ca16543732ee',49,0,{})},
 ('current','metadata'):{'reader':('21a3032a7cb173d7ed9adeea42382d296d8e578c30ef0f3f65ea8d441fb64eb1',119,0,{}),'candidate':('5ea176605504171727538a97dc2d61d5f67edfc93c6ac98ec30afe2ae8b12bd5',442,0,{})},
 ('current','address'):{'candidate':('e088ee3c5182a7ea8a7d248163a1fcf18ce06798e6e0f1889ad66fed049d2fff',614,0,{})},
 ('current','signature'):{'candidate':('e2e8cc11255010b9f4d97e1c2c8a06d63154ced68a2192c85a2d19c31e749805',481,0,{})},
 ('historical','metadata'):{'baseline':('e37bbc4b55267ca9f5878fef1b290c8b18eedb8642b2191f26f1eb191969b074',88,88,{'native-consumed-primitive-path':72,'ordered-null-overwrite':16})},
 ('historical','address'):{'baseline':('e9a11d6c98c0e0a010a73afbc69b2fd7dab27c0bfde6b152b1998bf4e581f42b',65,53,{'expected-address-input-rejection':53}),'characterizer':('eb379935c29b0305c32787afbf837eb8b2333526c7a9df7abcacef496e8580d9',347,0,{})},
 ('historical','signature'):{'baseline':('a0d2c4a06c842e61600f7891626c7638e2b2497d44f0df74190cf46fa3925f75',65,53,{'expected-signature-input-rejection':53}),'characterizer':('b8ea3b31f7e650a30aa5453a4b85d4125db2f3658a29c0c849fa3da77341d047',269,0,{})},
}
SDK={'current':'11.0.100','historical':'10.0.403'}
NS={'t':'http://microsoft.com/schemas/VisualStudio/TeamTest/2010'}
def sha(data):return hashlib.sha256(data).hexdigest()
def dispatch(role,lane):
    require((role,lane) in ARTIFACTS and (role,lane) in PHASES,'closed role/lane required')
    return ARTIFACTS[(role,lane)],PHASES[(role,lane)]
def validate_metadata(meta,job,identity):
    run,jid,aid,head,digest=identity
    require(meta['id']==aid and meta['expired'] is False and meta['digest']=='sha256:'+digest,'artifact identity mismatch')
    require(meta['workflow_run']['id']==run and meta['workflow_run']['head_sha']==head,'artifact run/head mismatch')
    require(job['id']==jid and job['run_id']==run and job['head_sha']==head and job['status']=='completed' and job['conclusion']=='success','exact successful job required')
def unpack(data,digest):
    require(0<len(data)<4*1024*1024 and sha(data)==digest,'exact archive digest required')
    entries={};total=0
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for item in z.infolist():
            p=PurePosixPath(item.filename)
            require(not p.is_absolute() and '\\' not in item.filename and all(seg not in ('','.','..') for seg in item.filename.rstrip('/').split('/')),'unsafe ZIP member')
            require(item.filename not in entries and not item.flag_bits&1,'duplicate or encrypted member')
            mode=item.external_attr>>16
            require(not stat.S_ISLNK(mode),'symlink member refused')
            if item.is_dir():continue
            require(item.file_size<=4*1024*1024,'member size refused')
            total+=item.file_size;require(total<=24*1024*1024 and len(entries)<256,'archive bound exceeded')
            entries[item.filename]=z.read(item)
    return entries
def counts(raw,passed,failed):
    require(b'<!DOCTYPE' not in raw.upper() and b'<!ENTITY' not in raw.upper(),'unsafe TRX XML')
    root=ET.fromstring(raw); found=root.findall('./t:ResultSummary/t:Counters',NS)
    require(len(found)==1,'exact TRX counters required')
    c=found[0].attrib
    require(int(c['total'])==int(c['executed'])==passed+failed and int(c['passed'])==passed and int(c['failed'])==failed,'TRX counter drift')
def check_phase(row,phase,expected,raw):
    digest,passed,failed,categories=expected
    require(sha(raw)==digest,'exact raw TRX prohibited substitution')
    counts(raw,passed,failed)
    require(row['phase']==phase and row['selected']==passed+failed and row['passed']==passed and row['failed']==failed and row['measured'] is True,'receipt roster drift')
    require(row['categories']==categories and row['baselineFailureNoticesJoined']==failed,'classified reject evidence drift')
    require(row['trxSha256']==digest and all(row[k] is False for k in GRANTS),'raw receipt or grant mismatch')
def verify_archive(data,role,lane):
    identity,phases=dispatch(role,lane); entries=unpack(data,identity[-1])
    trx={sha(raw):raw for name,raw in entries.items() if name.endswith('.trx')}
    require(len(trx)==sum(name.endswith('.trx') for name in entries) and set(trx)=={p[0] for p in phases.values()},'exact phase TRX roster required')
    matches=[]
    kind='supplemental-fresh-serviced-historical-proof-only' if role=='historical' else ('supplemental-current-pagination-proof-only' if lane=='pagination' else 'supplemental-current-focused-proof-only')
    for name,raw in entries.items():
        if name.endswith('.json'):
            try:r=parse(raw)
            except (ValueError,UnicodeError):continue
            if isinstance(r,dict) and r.get('result')==kind:matches.append(r)
    require(len(matches)==1,'exact proof receipt required')
    receipt=matches[0]
    require(receipt.get('sdk')==SDK[role],'SDK/evidence role mismatch')
    require(receipt.get('sealedGrants')==GRANTS and receipt.get('originalFocusedGateSatisfied') is False,'receipt cannot grant authority')
    require(str(receipt.get('runId'))==str(identity[0]) and str(receipt.get('runAttempt'))=='1','exact receipt run/attempt required')
    if role=='current':
        require(receipt.get('history',{}).get('reusedAsCurrent') is False,'historical evidence reused as current')
        require(receipt.get('candidate')==HEAD and receipt.get('candidateTFM')=='net11.0','current proof source mismatch')
        if lane=='pagination':
            digest,passed,failed,_=phases['candidate']
            require(receipt['currentTRXSha256']==digest and receipt['currentPassed']==passed and receipt['currentFailed']==failed and receipt['currentSkipped']==0,'pagination receipt mismatch')
            counts(trx[digest],passed,failed)
        else:
            rows=receipt['currentReceipts']
            require(set(rows)==set(phases),'current phase mismatch')
            for phase,expected in phases.items():check_phase(rows[phase],phase,expected,trx[expected[0]])
    else:
        expected_baseline={'metadata':'972cc8f9a8e0cd8da696'+'42f8423c14443f4236f7','address':'b34700f3d65b5055bc99'+'91a1fd6656b5e3259e87','signature':'a8728b1e7d020695680a'+'23f93438f3cf6b9790e9'}
        require(receipt['tfm']=='net10.0' and receipt['baseline']==expected_baseline[lane] and receipt['currentNet11Candidate']==HEAD and receipt['currentNet11EvidenceReused'] is False and receipt['priorHistoricalReused'] is False,'historical source/role drift')
        require(receipt['oldSource']=='c0b3ae0a8eb91cdfa351'+'73934cd26b18f6c22420','historical predecessor drift')
        require(receipt['dependencyPins']=={'Legacy.Maliev.CompatibilityContracts':'78e48ffc4ee000df0510'+'cba5e7c7a3c4c4d539d7','Legacy.Maliev.ServiceDefaults':'c40a7f82cea347b94944'+'4dcd7fb730f2b8dc3c0e'},'historical dependency pins drift')
        y=receipt['inventory']; b=receipt['dependencyServicing']
        require(y['productionSourcesUnchanged'] is True and y['state']=='serviced' and y['preimage']['sha256']=='86e20c56b715f3e20dc408e60d548d88a28d2c488fc430fcaf84fec60f14a22d' and y['postimage']['sha256']=='8327d41276e431c0f2bbaee1b63d89e6a8635810ed23036c0168f2f3c773bf34','historical exact test overlay drift')
        require(b['otherDependencySourcesUnchanged'] is True and b['state']=='serviced-dependency-copy-only' and b['preimage']['sha256']=='8938676ca6848677628fc11fccd78774c2732a991e7f8d166f8440e448093d4a' and b['postimage']['sha256']=='826e3dc12544eb724d20239b9d27777dd34d91ad22f3b8134963b813c31def07','historical exact dependency overlay drift')
        rows=receipt['historicalReceipts'];require(set(rows)==set(phases),'historical phase mismatch')
        for phase,expected in phases.items():check_phase(rows[phase],phase,expected,trx[expected[0]])
    return {'role':role,'lane':lane,'sdk':SDK[role],'run':identity[0],'job':identity[1],'artifact':identity[2],'phases':len(phases),'passed':sum(p[1] for p in phases.values()),'classifiedFailures':sum(p[2] for p in phases.values())}
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):return None
def bounded_get(opener, request):
    with opener.open(request,timeout=30) as response:
        raw=response.read(4*1024*1024+1)
        require(len(raw)<=4*1024*1024,'GitHub API response limit exceeded')
        return raw
def allowed_artifact_redirect(url):
    loc=urlsplit(url); host=loc.hostname or ''
    require(loc.scheme=='https' and not loc.username and not loc.password and loc.port in (None,443),'invalid artifact redirect')
    require(host.endswith(('.actions.githubusercontent.com','.blob.core.windows.net','.s3.amazonaws.com')),'unrecognized GitHub artifact storage origin')
def api(path):
    require(re.fullmatch(r'(?:artifacts|jobs)/[0-9]+(?:/zip)?',path),'closed GitHub artifact endpoint')
    token=os.environ.get('GH_TOKEN','')
    require(bool(token),'GitHub read-only action token missing')
    opener=build_opener(NoRedirect())
    request=Request(f'https://api.github.com/repos/{REPO}/actions/{path}',headers={'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28','User-Agent':'EmployeeEvidenceReview'})
    try:return bounded_get(opener,request)
    except HTTPError as error:
        if error.code not in (301,302,303,307,308) or not path.endswith('/zip'):
            raise ValueError('GitHub artifact API refused with HTTP '+str(error.code)) from None
        url=error.headers.get('Location','')
        allowed_artifact_redirect(url)
        # The signed storage URL is fetched with NO GitHub Authorization header.
        try:return bounded_get(opener,Request(url,headers={'User-Agent':'EmployeeEvidenceReview'}))
        except HTTPError as storage_error:raise ValueError('GitHub artifact storage refused with HTTP '+str(storage_error.code)) from None
        except (URLError,TimeoutError):raise ValueError('GitHub artifact storage connection failed') from None
    except (URLError,TimeoutError):raise ValueError('GitHub artifact API connection failed') from None
def review(candidate):
    require(os.environ.get('GITHUB_REPOSITORY')==REPO,'exact hosted repo required')
    source=verify_source(candidate)
    require(source['candidateRows']==225 and source['grants']==GRANTS,'source admission review refused')
    require(len({p[0] for phases in PHASES.values() for p in phases.values()})==10,'distinct historical/current TRX identity required')
    result=[]
    for role,lane in ARTIFACTS:
        identity,_=dispatch(role,lane);run,job,art,head,digest=identity
        validate_metadata(parse(api(f'artifacts/{art}')),parse(api(f'jobs/{job}')),identity)
        result.append(verify_archive(api(f'artifacts/{art}/zip'),role,lane))
    return {'result':'proposed-v4-evidence-dispatch-review-only','source':source,'lanes':result,'freshV4NativeProof':False,'originalFocusedGateSatisfied':False,'grants':GRANTS}
if __name__=='__main__':
    print(json.dumps(review(Path(sys.argv[1])),sort_keys=True))
