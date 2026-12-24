"""Closed, deny-only v2 draft controller. No admission path exists."""
import hashlib,json,os,subprocess,sys
from pathlib import Path
P=Path(__file__).resolve().parent
BASE="58d817aa6c0ab56ca97e17f50c7246281fdb8f8b"
REPO="MALIEV-Co-Ltd/Legacy.Maliev.EmployeeService"
BASE_BRANCH="codex/employee-net11-adopted-policy-main-draft-20261223"
HEAD_BRANCH="review/employee-v2-deny-only-58d817a"
PREFIX="review/employee-admission-v2-deny-only/"
WORKFLOW=".github/workflows/employee-v2-deny-only-review.yml"
def require(v,m):
    if not v: raise ValueError(m)
def validate_event(e,head):
    pull=e["pull_request"]
    require(pull["base"]["sha"]==BASE and pull["base"]["ref"]==BASE_BRANCH and pull["base"]["repo"]["full_name"]==REPO,"wrong base")
    require(pull["head"]["sha"]==head and pull["head"]["ref"]==HEAD_BRANCH and pull["head"]["repo"]["full_name"]==REPO,"wrong head")
def verify_closed_additions(diff,files):
    observed={}
    for line in diff:
        status,path=line.split("\t",1)
        require(status=="A" and path not in observed,"only isolated new files permitted")
        observed[path]=status
    expected={WORKFLOW,PREFIX+"packet-manifest.json"}|{PREFIX+p for p in files}
    require(set(observed)==expected,"unexpected changed-file roster")
def verify_packet(root,manifest_sha):
    manifest_bytes=(P/"packet-manifest.json").read_bytes()
    require(hashlib.sha256(manifest_bytes).hexdigest()==manifest_sha,"packet manifest digest drift")
    d=json.loads(manifest_bytes); require(d["state"]=="private-deny-only-proposal" and d["base"]==BASE and d["authority"]==False,"packet authorization refused")
    files=d["files"]
    require(set(files)=={p.name for p in P.iterdir() if p.is_file() and p.name!="packet-manifest.json"},"additional packet file refused")
    for name,digest in files.items():
        f=P/name
        require(f.is_file() and not f.is_symlink() and hashlib.sha256(f.read_bytes()).hexdigest()==digest,"packet bytes changed")
    git=lambda *args:subprocess.check_output(["git","-C",str(root),*args],text=True).strip()
    head=git("rev-parse","HEAD")
    require(git("rev-list","--parents","-n","1","HEAD").split()==[head,BASE],"one isolated commit atop reviewed base required")
    require(not git("status","--porcelain","--untracked-files=all"),"dirty controller checkout")
    verify_closed_additions(git("diff","--no-renames","--name-status",BASE,head).splitlines(),files)
    validate_event(json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text()),head)
    return head
def run():
    require(sys.platform=="linux" and os.environ.get("GITHUB_REPOSITORY")==REPO and os.environ.get("GITHUB_EVENT_NAME")=="pull_request","isolated Linux PR required")
    root=P.parents[1]
    head=verify_packet(root,os.environ["DENY_ONLY_PACKET_SHA"])
    subprocess.run([sys.executable,"-B",str(P/"test_deny_only_controller.py")],check=True,cwd=P,timeout=30)
    subprocess.run([sys.executable,"-B",str(P/"test_employee_v2_private_proposal.py")],check=True,cwd=P,timeout=30)
    subprocess.run([sys.executable,"-B",str(P/"replay_original_raw_parsers_linux.py")],check=True,cwd=P,timeout=360)
    result=json.loads((Path(os.environ["EMPLOYEE_DENY_ONLY_RESULT_ROOT"])/"private-original-parser-replay.json").read_text())
    require(result["ownerApproval"] is None and all(v is False for v in result["grants"].values()) and len(result["phaseResults"])==10,"deny-only receipt refused")
    print(json.dumps({"head":head,"result":"deny-only-linux-original-parser-review","authority":result["grants"],"ownerApproval":None},sort_keys=True))
if __name__=="__main__":run()
