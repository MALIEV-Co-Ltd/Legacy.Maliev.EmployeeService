"""Exact main-target integration draft source boundary; no authority."""
from pathlib import Path
from contextlib import contextmanager
import hashlib,os,re,sys,tempfile
HERE=Path(__file__).resolve().parent
PACKET='review/employee-net11-successor-v3-0934'
INTEGRATION='review/employee-adopted-policy-v1'
sys.path.insert(0,str(HERE.parent/'employee-net11-successor-v3-0934'))
import employee_net11_successor_v3 as v3
import employee_net11_successor_v4 as v4
import qualify_pagination_candidate as old
import verify_employee_admission_policy_v1_draft as policy
REVIEWED='fbf4f6872c7a80159b3c8'+'ab075eba1d2a3e7506e'
MANIFEST=INTEGRATION+'/integration-manifest-v1.json'
ADOPTION=INTEGRATION+'/owner-adoption-v1.json'
BRANCH='codex/employee-net11-adopted-policy-main-draft-20261223'
ADDED={ADOPTION,INTEGRATION+'/verify_integrated_source_v1.py',INTEGRATION+'/qualify_integrated_native_v1.py',INTEGRATION+'/test_integrated_policy_v1.py','.github/workflows/employee-adopted-policy-v1-draft-integration.yml'}
GRANTS=policy.GRANTS
def need(v,m):v3.require(v,m)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def row(root,name):
    raw=v3.read(root,name);mode='100755' if (root/name).stat().st_mode&0o100 else '100644'
    return v3.identity(name,raw,mode)
def check_adoption(data):
    need(data=={'schemaVersion':1,'status':'authenticated-owner-adoption-for-draft-integration-only','decision':'Adopt both for draft integration','decisionSource':'Authenticated owner selection communicated in the private assistant conversation','repository':old.REPOSITORY,'adoptedPolicyDraftSha256':policy.POLICY_SHA,'reviewedPolicyHead':REVIEWED,'finalOwnerApproval':None,'finalIndependentTechnicalAttestation':None,'genuineHumanGitHubApproval':False,'mergeAuthorized':False,'deploymentAuthorized':False,'branchRuleChangeAuthorized':False},'draft adoption cannot grant further authority')
def read_manifest(root):
    raw=v3.read(root,MANIFEST);d=v3.parse(raw)
    need(d['schemaVersion']==1 and d['state']=='draft-integration-only' and d['reviewedPolicySha256']==policy.POLICY_SHA and d['reviewedHead']==REVIEWED and d['applicationSource']==v4.CANDIDATE and d['grants']==GRANTS,'unapproved integration manifest')
    rows={r['path']:r for r in d['additions']}
    need(len(rows)==len(d['additions'])==len(ADDED) and set(rows)==ADDED,'closed additions inventory required')
    for name,r in rows.items():need(row(root,name)==r,'integration addition drift: '+name)
    return d,sha(raw)
@contextmanager
def projected_application(root):
    original={r['path'] for r in old.source_rows()['candidateRows']}|{v4.EXCEPTION['path']}
    need(len(original)==225,'exact original application roster required')
    with tempfile.TemporaryDirectory(prefix='employee-adopted-v1-app-') as td:
        target=Path(td)
        for name in sorted(original):
            data=v3.read(root,name);dest=target/name
            dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
            dest.chmod(0o755 if (root/name).stat().st_mode&0o100 else 0o644)
        src=v4.validate(target);need(src['candidateRows']==225 and src['grants']==v3.GRANTS,'immutable v4 comparator refused')
        yield target,original,src
        need(all(row(root,p)==row(target,p) for p in original),'application source changed during projection')
def validate(root,reviewed,head):
    root=Path(root).resolve();reviewed=Path(reviewed).resolve()
    need(re.fullmatch(r'[0-9a-f]{40}',head) and old.git(root,'rev-parse','HEAD')==head,'exact integrated PR head required')
    need(old.git(root,'rev-list','--parents','-n','1','HEAD').split()==[head,v4.CANDIDATE],'one exact integration commit atop unchanged #113 source required')
    need(old.git(root,'status','--porcelain','--untracked-files=all')=='','integrated tracked source drift')
    need(old.git(reviewed,'rev-parse','HEAD')==REVIEWED and old.git(reviewed,'status','--porcelain','--untracked-files=all')=='','exact clean reviewed policy checkout required')
    source_files={PACKET+'/'+p.relative_to(reviewed/PACKET).as_posix() for p in (reviewed/PACKET).rglob('*') if p.is_file()}
    need(bool(source_files),'empty reviewed policy packet refused')
    manifest,digest=read_manifest(root)
    check_adoption(v3.parse(v3.read(root,ADOPTION)))
    policy.load_policy()
    with projected_application(root) as (_,original,src):
        expected=original|source_files|ADDED|{MANIFEST}
        observed=old.observed_set(root);need(observed==expected,'complete integrated source inventory required')
        need(not (source_files&original or source_files&ADDED or original&ADDED),'overlapping source roster')
        for name in source_files:need(row(root,name)==row(reviewed,name),'reviewed policy packet drift: '+name)
        actual_changes=set(old.git(root,'diff','--name-only',v4.CANDIDATE,'HEAD').splitlines())
        need(actual_changes==source_files|ADDED|{MANIFEST},'unexpected integrated commit changes')
        need(old.observed_set(root)==expected,'integrated source inventory changed')
        return {'integrationHead':head,'applicationSource':v4.CANDIDATE,'applicationRows':225,'integratedRows':len(expected),'reviewedPacketRows':len(source_files),'integrationManifestSha256':digest,'policySha256':policy.POLICY_SHA,'draftAdoptionRecorded':True,'finalApproval':None,'grants':GRANTS}
if __name__=='__main__':
    print(__import__('json').dumps(validate(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3]),sort_keys=True))
