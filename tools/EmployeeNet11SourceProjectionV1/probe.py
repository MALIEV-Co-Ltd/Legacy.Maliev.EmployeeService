"""Source-only checkout reconciliation; no authorization, SDK, application or data execution."""
import hashlib,json,os,pathlib,re,stat,subprocess,sys
REPO='MALIEV-Co-Ltd/Legacy.Maliev.EmployeeService'
HEAD='e37f7fae012edb0e6c9fce8cfc0da945c44746a9'
TREE='045c6e9cfd3ebb23a98368bccc9bd93402623c9d'
OLD='scripts/employee-metadata-source-successor.json'
OLD_BLOB='65e1eabee3eeb86b13745bbafcea510f1ab69c35'
PROFILE='scripts/employee_dependency_profile.py'
PROFILE_BLOB='509e90f6fd2cf3578c59217baf69ed08de2dc1e8'
INTEGRATED='review/employee-adopted-policy-v1/integration-manifest-v1.json'
INTEGRATED_BLOB='2529c4b17b15133bf576ef62af70dd634ff0db3b'
WF='.github/workflows/employee-net11-source-projection-v1.yml'
SCRIPT='tools/EmployeeNet11SourceProjectionV1/probe.py'
BASE_REF='codex/employee-net11-source-projection-base-v1'
HEAD_REF='codex/employee-net11-source-projection-head-v1'
PS1={'Legacy.Maliev.EmployeeService.Data/ScaffoldContext.ps1':'2b4d2b41b10776fa5ce4450a7a2c9c0a007cfd31','tooling/Test-EmployeeScaffoldContract.ps1':'4084d5406237df28bb094ccf6bba129fbdad7b2e'}
GRANTS={'admissionGranted':False,'deploymentGranted':False,'executionGranted':False,'mergeGranted':False,'originalFocusedGateSatisfied':False,'runtimeQualified':False,'sdkGranted':False}
def need(x):
    if not x:raise ValueError('SOURCE_ONLY_DENIED')
def strict(raw):
    def pairs(rows):
        d={}
        for k,v in rows:
            need(k not in d);d[k]=v
        return d
    return json.loads(raw,object_pairs_hook=pairs)
def sha(raw):
    return hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
def safe_path(name):
    return isinstance(name,str) and not name.startswith('/') and all(x and x not in ('.','..') for x in name.split('/')) and '\0' not in name
def canonical(name,raw,blob,object_raw,attrs):
    need(safe_path(name) and sha(object_raw)==blob)
    if raw==object_raw:return raw
    need(name in PS1 and PS1[name]==blob and attrs==(True,'crlf'))
    need(b'\r' not in object_raw and raw==object_raw.replace(b'\n',b'\r\n'))
    return object_raw
def source_projection(old_raw,integrated_raw,rows):
    need(sha(old_raw)==OLD_BLOB)
    need(sha(integrated_raw)==INTEGRATED_BLOB)
    integrated=strict(integrated_raw)
    need(integrated['state']=='draft-integration-only' and integrated['grants']==GRANTS)
    old=strict(old_raw)
    need(old['grants']=={'executionGranted':False,'sdkGranted':False,'runtimeQualified':False})
    p=old['dependencySourceSuccessor'];need(p['profile']=='employee-ef13-main5f')
    before=old['candidate']+p['additionalInputs'];prior={r['path']:(r['blob'],r['bytes']) for r in before}
    need(len(prior)==len(before)==223)
    after={n:(b,s) for n,m,b,s in rows}
    need(len(after)==len(rows)==268 and set(prior)<=set(after))
    need(after[OLD]==(OLD_BLOB,len(old_raw)) and after[PROFILE][0]==PROFILE_BLOB and after[INTEGRATED]==(INTEGRATED_BLOB,len(integrated_raw)))
    need(sum(prior[k]!=after[k] for k in prior)==14)
    need(len(set(after)-set(prior)-{OLD})==44)
    return {'oldBindings':223,'changedBindings':14,'additionalPaths':44,'currentBlobs':268,**GRANTS}
def git(root,*args):
    return subprocess.check_output(['git','-C',str(root),*args],stderr=subprocess.DEVNULL,timeout=20)
def clean(root):
    need(git(root,'status','--porcelain','--untracked-files=all','--ignored')==b'')
def source_gate(event,env):
    pr=event['pull_request'];n=event['number'];repo=event['repository']
    need(type(n) is int and n>0 and pr['number']==n and event['action']=='opened' and pr['draft'] is True)
    need(repo['full_name']==REPO and all(pr[x]['repo']['id']==repo['id'] and pr[x]['repo']['full_name']==REPO for x in ('head','base')))
    need(pr['head']['ref']==HEAD_REF and pr['base']['ref']==BASE_REF and pr['base']['sha']==HEAD)
    need(event['sender']['type']=='User' and str(event['sender']['id'])==env['GITHUB_ACTOR_ID'])
    need(env['GITHUB_EVENT_NAME']=='pull_request' and env['GITHUB_REPOSITORY']==REPO and env['GITHUB_REPOSITORY_ID']==str(repo['id']) and env['GITHUB_RUN_ATTEMPT']=='1')
    need(env['LEGACY_DEPLOY_ENABLED']=='false' and env['GITHUB_WORKFLOW_REF']==REPO+'/'+WF+'@refs/pull/'+str(n)+'/merge')
    need(re.fullmatch('[0-9a-f]{40}',pr['head']['sha']) is not None)
    return pr['head']['sha']
def main():
    env=os.environ;workspace=pathlib.Path(env['GITHUB_WORKSPACE']).resolve()
    control=workspace/'probe';candidate=workspace/'candidate'
    receipt=pathlib.Path(env['RUNNER_TEMP'])/'employee-source-projection-receipt.json'
    record={'status':'SOURCE_ONLY_DENIED',**GRANTS}
    def write():receipt.write_text(json.dumps(record,sort_keys=True,indent=2)+'\n')
    write()
    try:
        event=strict(pathlib.Path(env['GITHUB_EVENT_PATH']).read_bytes()); head=source_gate(event,env)
        need(git(control,'rev-parse','HEAD').decode().strip()==head)
        need(git(control,'show','-s','--format=%P','HEAD').decode().strip()==HEAD)
        delta=git(control,'diff','--name-status','--no-renames',HEAD,'HEAD').decode().splitlines()
        need(len(delta)==2 and set(delta)=={'A\t'+WF,'A\t'+SCRIPT})
        clean(control);clean(candidate)
        need(git(candidate,'rev-parse','HEAD').decode().strip()==HEAD and git(candidate,'rev-parse','HEAD^{tree}').decode().strip()==TREE)
        rows=[];conversions=0
        for entry in git(candidate,'ls-tree','-r','-z','HEAD').split(b'\0'):
            if not entry:continue
            meta,name_bytes=entry.split(b'\t',1);mode,kind,blob=meta.decode().split(' ');name=name_bytes.decode('utf-8')
            need(kind=='blob' and mode in ('100644','100755') and safe_path(name))
            path=candidate/name;need(path.resolve().is_relative_to(candidate) and not path.is_symlink() and stat.S_ISREG(path.lstat().st_mode))
            need(path.stat().st_size<=4*1024*1024 and int(git(candidate,'cat-file','-s',blob))<=4*1024*1024)
            data=path.read_bytes();obj=git(candidate,'cat-file','blob',blob)
            need(len(data)<=4*1024*1024 and len(obj)<=4*1024*1024)
            attrs=(False,'')
            if data!=obj and name in PS1:
                attr=git(candidate,'check-attr','-z','text','eol','--',name).split(b'\0')
                attrs=(attr==[name_bytes,b'text',b'set',name_bytes,b'eol',b'crlf',b''], 'crlf')
            canonical(name,data,blob,obj,attrs)
            conversions+=int(data!=obj);rows.append((name,mode,blob,len(obj)))
        need(conversions in (0,1,2))
        old_raw=git(candidate,'show','HEAD:'+OLD)
        record.update(source_projection(old_raw,git(candidate,'show','HEAD:'+INTEGRATED),rows))
        record.update({'status':'SOURCE_PROJECTION_VALID_NO_AUTHORITY','candidate':HEAD,'tree':TREE,'controlHead':head,'checkoutCrLfConversions':conversions})
        clean(candidate);clean(control);write();print(record['status']);return 0
    except Exception:
        record={'status':'SOURCE_ONLY_DENIED',**GRANTS};write();print('SOURCE_ONLY_DENIED');return 1
if __name__=='__main__':raise SystemExit(main())
