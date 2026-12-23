"""Proposed v2 review-only source qualifier; never authorizes native execution."""
from pathlib import Path, PurePosixPath
import hashlib,json,os,stat,subprocess,sys,tempfile
from reviewed_pins import METADATA_SHA256,PAGINATION_SHA256
BASE='c0b3ae0a8eb91cdfa35173934cd26b18f6c22420'
HEAD='66354361a85cfb14f617925d7d7cf4d02067fb9a'
GRANTS={'executionGranted':False,'runtimeQualified':False,'sdkGranted':False}
META='scripts/employee-metadata-source-successor.json'
PAGE='scripts/employee-pagination-focused-manifest.json'
MAX=1024*1024
def require(ok,message):
    if not ok: raise ValueError(message)
def parse(raw):
    def unique(pairs):
        result={}
        for k,v in pairs:
            require(k not in result,'duplicate JSON key');result[k]=v
        return result
    return json.loads(raw,object_pairs_hook=unique)
def read(root,name):
    rel=PurePosixPath(name)
    require(not rel.is_absolute() and rel.parts and all(p not in ('.','..') for p in name.split('/')),'unsafe path')
    require('\\' not in name,'unsafe path')
    root=Path(root).resolve();path=root
    for part in rel.parts:
        path=path/part
        s=path.lstat()
        require(not stat.S_ISLNK(s.st_mode),'symlink refused')
    require(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and s.st_size<=MAX,'invalid bounded file')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as file:
        a=os.fstat(file.fileno());data=file.read(MAX+1);b=os.fstat(file.fileno())
    c=path.lstat()
    require((s.st_ino,s.st_dev,s.st_size,s.st_mtime_ns,s.st_ctime_ns)==(a.st_ino,a.st_dev,a.st_size,a.st_mtime_ns,a.st_ctime_ns)==(b.st_ino,b.st_dev,b.st_size,b.st_mtime_ns,b.st_ctime_ns)==(c.st_ino,c.st_dev,c.st_size,c.st_mtime_ns,c.st_ctime_ns) and len(data)==s.st_size,'file changed during read')
    return data
def identity(path,data,mode):
    return dict(path=path,mode=mode,bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),blob=hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest())
def source_set(root):
    paths=set()
    for parent,dirs,files in os.walk(root,followlinks=False):
        for d in list(dirs):
            p=Path(parent)/d
            if p==root/'.git':dirs.remove(d);continue
            require(not p.is_symlink(),'symlink directory refused')
        for f in files:
            p=Path(parent)/f
            if p==root/'.git':continue
            paths.add(p.relative_to(root).as_posix())
    return paths
def validate(candidate,packet):
    candidate=Path(candidate).resolve();packet=Path(packet).resolve()
    m_raw=read(packet,'metadata-v2.json');p_raw=read(packet,'pagination-v2.json')
    require(hashlib.sha256(m_raw).hexdigest()==METADATA_SHA256,'unreviewed metadata manifest')
    require(hashlib.sha256(p_raw).hexdigest()==PAGINATION_SHA256,'unreviewed pagination manifest')
    meta,page=parse(m_raw),parse(p_raw)
    for item in (meta,page):
        require(item['schemaVersion']==2 and item['profile']=='employee-net11-6635436' and item['authority']=='proposed-review-only' and item['predecessorCommit']==BASE and item['candidateCommit']==HEAD and type(item['grants']) is dict and set(item['grants'])==set(GRANTS) and all(item['grants'][k] is False for k in GRANTS),'profile or authority drift')
    require(meta['paginationSha256']==PAGINATION_SHA256,'mixed dual manifest')
    rows={row['path']:row for row in meta['candidateRows']}
    require(len(rows)==len(meta['candidateRows'])==224 and source_set(candidate)==set(rows),'complete candidate inventory required')
    require(len(page['historicalScope'])==88 and len(set(page['historicalScope']))==88 and [rows[x] for x in page['historicalScope']]==page['candidateScope'],'pagination scope mismatch')
    require(rows[META]==meta['historicalManifest'] and rows[PAGE]==page['historicalManifest'],'historical manifest modified')
    deltas={x['path']:x for x in meta['exactTransforms']}
    require(len(deltas)==len(meta['exactTransforms'])==12,'exact transform roster required')
    historical_metadata=read(candidate,META)
    require(identity(META,historical_metadata,rows[META]['mode'])==rows[META],'historical metadata bytes changed')
    checkout={r['path']:r for r in parse(historical_metadata)['checkoutRepresentations']}
    require(set(checkout)=={'Legacy.Maliev.EmployeeService.Data/ScaffoldContext.ps1','tooling/Test-EmployeeScaffoldContract.ps1'},'unknown checkout representation')
    for name,row in rows.items():
        mode='100755' if (candidate/name).stat().st_mode & stat.S_IXUSR else '100644'
        raw=read(candidate,name)
        if name in checkout:
            c=checkout[name]
            require(c['gitBlob']==row['blob'] and c['gitBytes']==row['bytes'],'checkout binding drift')
            raw_id=identity(name,raw,mode)
            if raw_id['blob']==c['checkoutBlob'] and raw_id['bytes']==c['checkoutBytes']:
                raw=raw.replace(b'\r\n',b'\n')
        require(identity(name,raw,mode)==row,'candidate input drift: '+name)
    # A new, owned predecessor projection is authenticated by the original
    # exact EF13 verifier and its 26 original adversarial controls. No current
    # bytes are substituted for the archived changed source preimages.
    with tempfile.TemporaryDirectory(prefix='employee-net11-v2-history-') as td:
        history=Path(td)
        for name,row in rows.items():
            raw=read(candidate,name);dest=history/name
            if name in deltas:
                delta=deltas[name]
                require(delta['after']==row,'transform candidate mismatch')
                raw=read(packet,delta['archive']);row=delta['before']
                require(identity(name,raw,row['mode'])==row,'unaltered predecessor archive required: '+name)
            dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(raw)
            dest.chmod(0o755 if row['mode']=='100755' else 0o644)
        env=dict(os.environ);env.pop('PYTHONPATH',None);env['PYTHONDONTWRITEBYTECODE']='1'
        p=subprocess.run([sys.executable,'-B','-m','unittest','discover','-s','scripts','-p','test_employee_dependency_profile.py'],cwd=history,env=env,capture_output=True,text=True,timeout=90,check=False)
        require(p.returncode==0 and 'Ran 26 tests' in p.stderr and p.stderr.rstrip().endswith('OK'),'historical verifier refused reconstructed source: '+p.stderr[-2000:])
    return {'result':'proposed-source-match-only','candidateRows':len(rows),'transforms':len(deltas),'historicalControls':26,'paginationRows':len(page['candidateScope']),'grants':GRANTS}
if __name__=='__main__':
    print(json.dumps(validate(Path(sys.argv[1]),Path(sys.argv[2])),sort_keys=True))
