"""Private v2 acceptance proposal. Evidence only; cannot grant authority or replace any gate."""
import json,hashlib
from pathlib import Path
REPO="MALIEV-Co-Ltd/Legacy.Maliev.EmployeeService"
BASE="c0b3ae0a8eb91cdfa35173934cd26b18f6c22420"
CANDIDATE="a3e1f2f25e04a642784bc8d914aea3cd680fbfda"
INTEGRATED="58d817aa6c0ab56ca97e17f50c7246281fdb8f8b"
POLICY="3b95367e168c681d8aa1f5a9a42ce0df057c96d963cbdcd67eff448154f3a3e2"
MANIFEST="f6fe8e1b6e54baa256a75212ce8510e1e17850daf658417a35911c8ea9fbc0aa"
GRANTS=dict.fromkeys(("admissionGranted","deploymentGranted","executionGranted","mergeGranted","originalFocusedGateSatisfied","runtimeQualified","sdkGranted"),False)
CURRENT={"pagination":(49,17635794494,158372998540),"metadata":(561,17636003893,158372998768),"address":(614,17635882818,158372998767),"signature":(481,17635234124,158372998698)}
def demand(condition,reason):
    if not condition: raise ValueError(reason)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def verify(policy, original, history, integrated, adoption):
    demand(policy["scope"]["candidate"]==CANDIDATE and policy["scope"]["predecessor"]==BASE and policy["scope"]["repository"]==REPO,"scope")
    demand(policy["authority"]==GRANTS,"prior authority")
    demand(adoption["finalOwnerApproval"] is None and adoption["finalIndependentTechnicalAttestation"] is None and not adoption["mergeAuthorized"] and not adoption["deploymentAuthorized"] and not adoption["branchRuleChangeAuthorized"],"no genuine final approval recorded")
    demand(set(original["commits"])=={BASE,CANDIDATE,INTEGRATED},"source identities")
    roster={r["path"]:(r["blob"],r["mode"],r["bytes"]) for r in policy["frozenOriginalGateRows"]}
    demand(len(roster)==58,"frozen roster length")
    for head,count in [(BASE,224),(CANDIDATE,225),(INTEGRATED,268)]:
        c=original["commits"][head]
        demand(c["rowCount"]==count and c["verifiedFrozenGateCount"]==58 and {r["path"]:(r["sha"],r["mode"],r["size"]) for r in c["rows"]}==roster,"frozen source drift")
    expected={r["id"]:r for r in policy["runs"]}
    demand(len(original["runs"])==len(expected)==5,"historical run roster")
    for a in original["runs"]:
        r=expected.pop(a["id"])
        demand(all(a[k]==r[l] for k,l in [("head_sha","head"),("workflow_id","workflowId"),("run_attempt","attempt"),("name","name"),("path","path")]) and a["status"]=="completed" and a["conclusion"]=="success" and a["event"]=="pull_request","historical run identity")
    demand(history["policySha256"]==POLICY and history["authority"]==GRANTS and history["ownerApproval"] is None and history["independentReviewOfThisExactPolicy"] is None and history["verifiedRuns"]==5 and history["verifiedArtifacts"]==7 and history["verifiedPhases"]==10 and history["sourceRows"]==225 and history["frozenOriginalGateRows"]==58,"historical replay identity")
    seen={(r["role"],r["lane"]):r for r in history["rawOriginalReplay"]}
    demand(len(seen)==7,"historical replay roster")
    prior_hashes=set()
    for role,key in [("current","freshCurrentArtifacts"),("historical","historicalArtifacts")]:
        for lane,a in policy[key].items():
            r=seen[role,lane];phase=list(a["phases"].values())
            demand(r["artifact"]==a["artifact"] and r["originalRawReplay"] is True and r["phases"]==len(phase) and r["passed"]==sum(x[1] for x in phase) and r["classifiedFailures"]==sum(x[2] for x in phase),"historical parser proof")
            prior_hashes|={x[0] for x in phase}
    run=integrated["run"]
    demand(run=={"id":51270230442,"workflow_id":465037752,"head_sha":INTEGRATED,"run_attempt":1,"event":"pull_request","status":"completed","conclusion":"success","path":".github/workflows/employee-adopted-policy-v1-draft-integration.yml"},"integrated run")
    jobs={j["id"]:j for j in integrated["jobs"]}
    demand(set(jobs)=={158372998204}|{v[2] for v in CURRENT.values()} and all(j["status"]=="completed" and j["conclusion"]=="success" for j in jobs.values()),"integrated jobs")
    lanes=set()
    for a in integrated["artifacts"]:
        p=a["receipt"];lane=p["lane"]
        demand(lane in CURRENT and lane not in lanes,"duplicate or unknown lane")
        lanes.add(lane);count,artifact,job=CURRENT[lane]
        demand(a["id"]==artifact and a["name"]==f"employee-adopted-v1-integrated-{lane}-51270230442-1" and p["integratedHead"]==INTEGRATED and p["applicationSource"]==CANDIDATE and p["sourceRows"]==268 and p["applicationRows"]==225 and p["sdk"]=="11.0.100" and p["tfm"]=="net11.0" and p["integrationManifestSha256"]==MANIFEST and p["policySha256"]==POLICY and p["finalOwnerApproval"] is None and p["sealedGrants"]==GRANTS and p["originalFocusedGateSatisfied"] is False and p["freshIntegratedNativeProof"] is True and p["runId"]=="51270230442" and p["runAttempt"]=="1","integrated evidence identity")
        rows=p["currentReceipts"]
        expected_phases={"pagination":{"candidate":49},"metadata":{"candidate":442,"reader":119},"address":{"candidate":614},"signature":{"candidate":481}}
        demand({k:r["selected"] for k,r in rows.items()}==expected_phases[lane],"exact phase selection")
        hashes={r["trxSha256"] for r in rows.values()}
        demand(hashes==set(a["rawTrx"]) and len(hashes)==len(rows) and not hashes&prior_hashes and all(0<n<=4*1024*1024 for n in a["rawTrx"].values()),"raw TRX replay or inventory")
        prior_hashes|=hashes
        demand(sum(r["passed"] for r in rows.values())==count and all(r["passed"]==r["selected"] and r["failed"]==0 and r["measured"] is True for r in rows.values()),"exact native roster")
    demand(lanes==set(CURRENT),"missing current lane")
    return {"result":"evidence-bound-proposal-only","originalGatesFrozen":58,"historicArtifactPhases":10,"currentIntegratedTests":1705,"authority":GRANTS,"finalPolicyDigest":None,"finalOwnerApproval":None,"independentReview":None}
def load(root):
    # Files are immutable local readbacks. No supplied fixture or JSON can authorize admission.
    names=["employee-admission-policy-v1-draft.json","original-gates-observed.json","historical-original-replay-observed.json","fresh-integrated-observed.json","owner-adoption-v1.json"]
    manifest_raw=(root/"observation-lock.json").read_bytes()
    demand(sha(manifest_raw)=="37db5807c7b5bffb3b5c560f8907723fdf4ae7894e45c906ae4be4ad0a3adef5","sealed observation manifest changed")
    manifest=json.loads(manifest_raw)
    demand(set(manifest)==set(names),"closed observation inventory")
    raw=[(root/name).read_bytes() for name in names]
    demand(all(sha(b)==manifest[name] for name,b in zip(names,raw)),"observation bytes changed")
    demand(sha(raw[0])==POLICY,"v1 bytes changed")
    return [json.loads(b) for b in raw]
if __name__=="__main__":
    print(json.dumps(verify(*load(Path(__file__).resolve().parent)),sort_keys=True))
