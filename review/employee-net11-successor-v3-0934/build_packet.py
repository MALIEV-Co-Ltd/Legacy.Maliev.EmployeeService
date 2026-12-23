"""Author the exact proposed v3 successor packet from two fixed Git commits."""
from pathlib import Path
import hashlib,json,subprocess
BASE='c0b3ae0a8eb91cdfa35173934cd26b18f6c22420'
HEAD='55e10faa2004d34baa12270eab44f61923fb68b7'
HERE=Path(__file__).resolve().parent
REPO=HERE.parent/'employee-net11-source-0922'
def git(*args): return subprocess.check_output(['git','-C',str(REPO),*args])
def entries(commit):
    result={}
    for raw in git('ls-tree','-rz',commit).split(b'\0'):
        if not raw: continue
        desc,p=raw.split(b'\t',1);mode,kind,oid=desc.decode().split()
        assert kind=='blob' and mode in ('100644','100755')
        name=p.decode();data=git('cat-file','blob',oid)
        result[name]={'path':name,'mode':mode,'blob':oid,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
    return result
def dump(path, data):
    raw=(json.dumps(data,indent=2,sort_keys=True)+'\n').encode()
    path.write_bytes(raw);return hashlib.sha256(raw).hexdigest()
before,after=entries(BASE),entries(HEAD)
assert set(before)==set(after) and len(before)==224
delta=[p for p in sorted(before) if before[p]!=after[p]]
assert len(delta)==14
archive=HERE/'predecessor';archive.mkdir(exist_ok=True)
for i,p in enumerate(delta):
    data=git('cat-file','blob',before[p]['blob']);(archive/f'{i:02}.bin').write_bytes(data)
meta='scripts/employee-metadata-source-successor.json'
page='scripts/employee-pagination-focused-manifest.json'
oldpage=json.loads(git('show',BASE+':'+page))
assert len(oldpage['codePins'])==88
base={'schemaVersion':3,'profile':'employee-net11-55e10fa','predecessorCommit':BASE,'candidateCommit':HEAD,'authority':'proposed-review-only', 'grants':{'sdkGranted':False,'executionGranted':False,'runtimeQualified':False}}
p={**base,'kind':'pagination successor','historicalManifest':before[page],'historicalScope':[row['path'] for row in oldpage['codePins']], 'candidateScope':[after[row['path']] for row in oldpage['codePins']]}
page_hash=dump(HERE/'pagination-v3.json',p)
m={**base,'kind':'metadata successor','historicalManifest':before[meta], 'paginationSha256':page_hash,'candidateRows':[after[p] for p in sorted(after)],'exactTransforms':[{'path':p,'before':before[p],'after':after[p],'archive':f'predecessor/{i:02}.bin'} for i,p in enumerate(delta)]}
meta_hash=dump(HERE/'metadata-v3.json',m)
(HERE/'reviewed_pins.py').write_text(f'# Candidate pins require independent review. No authority.\nMETADATA_SHA256 = "{meta_hash}"\nPAGINATION_SHA256 = "{page_hash}"\n')
print(meta_hash,page_hash,len(delta))
