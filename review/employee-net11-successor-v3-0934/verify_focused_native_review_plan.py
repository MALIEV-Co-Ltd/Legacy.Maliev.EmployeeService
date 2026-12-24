"""Verify the proposed lane plan only. Does not execute .NET, checkout, or grant authority."""
from pathlib import Path
import hashlib,re,json,sys
from employee_net11_successor_v3 import validate,parse,read,require,HEAD,GRANTS
HERE=Path(__file__).resolve().parent
# Independent reviewer must verify the referenced native job receipts before
# accepting this proposed content pin. A changed manifest is never re-sealed.
PLAN_SHA256='c9c3768d5cbc16b754e2d979a76ab9873e6e0791e394fb43209a2ae51dfb10cb'
def inspect(plan):
    require(plan['schemaVersion']==1 and plan['authority']=='review-only-no-native' and all(plan['grants'][k] is False for k in GRANTS) and set(plan['grants'])==set(GRANTS), 'review-only authority required')
    require(plan['currentCandidate']==HEAD,'current candidate drift')
    tools=plan['toolchains']
    require(set(tools)=={'historical','candidate'},'exact separate toolchains required')
    old,new=tools['historical'],tools['candidate']
    require(old=={'sdk':'10.0.403','tfm':'net10.0','dependencyRoot':'historical-dependencies','serviceDefaults':'c40a7f82cea347b949444dcd7fb730f2b8dc3c0e','compatibilityContracts':'78e48ffc4ee000df0510cba5e7c7a3c4c4d539d7'},'historical toolchain drift')
    require(new=={'sdk':'11.0.100','tfm':'net11.0','dependencyRoot':'candidate-dependencies','serviceDefaults':'f938b4b6cb9976ea94fb190f753f77dc84948b56','compatibilityContracts':'fe17b8cea8ace3eef5434f8b29c9038f5c975613'},'current toolchain drift')
    require(old['dependencyRoot']!=new['dependencyRoot'],'mixed dependency roots')
    evidence=plan['ordinaryCurrentEvidence']
    require(evidence['passed']==2419 and evidence['failed']==evidence['skipped']==0 and evidence['focusedAccepted'] is False,'ordinary evidence cannot qualify focused lane')
    expected={
        'pagination':(None,[('candidate','candidate',49,0)]),
        'metadata':('972cc8f9a8e0cd8da69642f8423c14443f4236f7',[('baseline','historical',88,88),('reader','candidate',119,0),('candidate','candidate',442,0)]),
        'address':('b34700f3d65b5055bc9991a1fd6656b5e3259e87',[('characterizer','historical',347,0),('baseline','historical',65,53),('candidate','candidate',614,0)]),
        'signature':('a8728b1e7d020695680a23f93438f3cf6b9790e9',[('characterizer','historical',269,0),('baseline','historical',65,53),('candidate','candidate',481,0)]),
    }
    require([x['lane'] for x in plan['lanes']]==list(expected),'exact lane roster required')
    seen=set()
    for lane in plan['lanes']:
        baseline,phases=expected[lane['lane']]
        require(lane['baseline']==baseline,'historical baseline drift')
        actual=[(p['phase'],p['toolchain'],p['expectedPassed'],p['expectedClassifiedFailures']) for p in lane['proposedNativePhases']]
        require(actual==phases,'native phase or count drift')
        require(all(p['actualResult'] is None for p in lane['proposedNativePhases']),'historic receipts cannot become current result')
        history=lane['historicalPhases']
        require([(p['phase'],p['passed'],p['failed']) for p in history]==[(p[0],p[2],p[3]) for p in phases],'historical receipt counts drift')
        for p in history:
            require(re.fullmatch(r'[0-9a-f]{64}',p['trx']) and p['trx'] not in seen,'historical receipt identity required');seen.add(p['trx'])
    required=plan['mandatoryControls']
    require(required['physicalMemFreeKiBMinimum']==4194304 and all(v is True for k,v in required.items() if k!='physicalMemFreeKiBMinimum') and set(required)=={'exactSourceSuccessorReview','separateIsolatedSdkAndDependencyRoots','zeroWarningsOrErrors','vulnerabilityAudit','gitleaks','physicalMemFreeKiBMinimum','authoritativeNativeProcessCensusBeforeEveryPhase','unknownProcessRefusesAdmission','preserveExactTrxJoinsAndClassifiedRedBaseline','freshFinalSourceRecheckAndSettledProcessCensus','historicalReceiptsNeverCurrentEvidence','noOwnerOrRuntimeGrants'},'all inherited native controls required')
    return {'result':'review-plan-structure-only','historicalSdk':old['sdk'],'currentSdk':new['sdk'],'nativeLanes':4,'plannedPhases':10,'historicalReceipts':len(seen),'nativeGranted':False}
def verify(candidate,packet=HERE):
    raw=read(packet,'focused-native-review-plan.json')
    require(hashlib.sha256(raw).hexdigest()==PLAN_SHA256,'unreviewed focused plan')
    source=validate(candidate,packet)
    return {'source':source,'plan':inspect(parse(raw))}
if __name__=='__main__':
    print(json.dumps(verify(Path(sys.argv[1])),sort_keys=True))
