"""Describe the Employee #98 qualification request without launching or admitting work.

All command records are inert argument arrays. Named slots require later independent
binding to measured paths or exits. Never submit this document as an observation.
"""
from pathlib import PurePosixPath
import shlex

from tools.EmployeeProtectedReceiptV2.preflight import canonical, decode, require, same, sha
from tools.EmployeeProtectedJoinV3 import compare_v1 as join
from tools.EmployeeProtectedJoinV3 import phase_receiver as receiver
from tools.EmployeeProtectedJoinV3 import trigger_equivalence_v1 as trigger

SCHEMA = 'employee-qualification-runner-request-v1'
TARGETS = (('push', 'main'), ('pull_request', 'main'),
           ('pull_request', 'develop'), ('pull_request', 'staging'))
HISTORICAL = ('metadata', 'address', 'signature')
PROJECT = 'Legacy.Maliev.EmployeeService.Tests/Legacy.Maliev.EmployeeService.Tests.csproj'
PREFIX = ('timeout', '--signal=TERM', '--kill-after=15s')
GRACE = 15
SETTLEMENT = 5
MINUTES = 25
PROPOSED_CAP = 600
TIMED = (('restore', 180, 4), ('build', 300, 6), ('audit', 120, 3))
FOCUSED_FIELDS = (
    'actualFocusedPassed', 'failed', 'skipped', 'trxSha256', 'original49IdentitiesExact',
    'strictTrxStructure', 'behaviorHead', 'githubSha', 'runId', 'strictRelease0WE',
    'full437AcceptedByThisFocusedRun', 'consumerAccepted', 'mutantsExecuted',
)
# Canonical proposal binding for target selection. It supplies no external authority.
PLAN_DIGEST = '0c1a09afdb62672d72d94429c353b4040a4133a09ca97d2759f12f10214faeac'


def plan_sha256(plan):
    """Digest the compact, sorted ASCII JSON without adding a field to the input."""
    return sha(canonical(plan))


def _transcripts(call):
    """Keep count-only invocations independent of their later verbose companions."""
    if call.key == 'dependency':
        base = ['{observedAbsoluteSysExecutable}', '-B', '-m', 'unittest', 'discover',
                '-s', 'scripts', '-p', 'test_employee_dependency_profile.py']
    elif call.script is not None:
        base = ['python3', '-B', call.script]
    else:
        require(call.key.startswith('historical/') and len(call.modules) == 1, 'servicing module')
        base = ['python3', '-B', '-m', 'unittest', '-v', PurePosixPath(next(iter(call.modules))).name]
    if call.key.startswith('historical/') or call.key.endswith('/pagination'):
        return [dict(role='named-original', argv=base)]
    return [dict(role='count-only', argv=base), dict(role='verbose-companion', argv=base + ['-v'])]


def _reference(data, review, event, branch):
    original = trigger.reference_calls(data, review, event, branch)
    additional = trigger.additional_calls(data, review)
    require(original.keys().isdisjoint(additional), 'distinct control invocations')
    calls = original | additional
    placements = {}
    counts = {}
    for key, call in calls.items():
        historical = key.startswith('historical/')
        if historical:
            job, line = key.rsplit('/', 1)
            require(line in ('79', '90'), 'servicing position')
            step = 3 if line == '79' else 4
            source = review['identity']['112']['commit']
        elif key == 'dependency':
            job, step = 'current/pagination', 3
            source = data['subject']['parent']
        else:
            origin, _, suite = key.split('/')
            if event == 'push' and suite == 'pagination':
                origin = 'pagination'
            job, step = 'current/' + origin, 3
            source = data['subject']['parent']
        placements[key] = job
        counts[key] = dict(
            step=step, source=source, origin=call.origin, modules=call.modules,
            cwd='{historicalControlsDirectory}' if historical else '{disposablePredecessorRoot}',
            dependencyDiscoveryTimeoutSeconds=90 if key == 'dependency' else None,
            declarationCount=len(call.names), declarationsSha256=plan_sha256(sorted(call.names)),
            callSha256=call.fingerprint(), invocations=_transcripts(call),
            stream='stdout' if key.endswith('/pagination') else 'stderr',
            member='controls/' + key + '.json')
    join.check_placements(data, calls, placements)
    total = sum(len(v.names) for v in original.values())
    distinct = len({name for call in original.values() for name in call.names})
    extra = sum(len(v.names) for v in additional.values())
    require((total, distinct, extra) == (238 if event == 'push' else 290, 212, 44), 'control totals')
    require(sum(len(t['invocations']) == 2 for t in counts.values()) == 4, 'four count-only originals')
    # JSON object keys are unordered. This list alone denotes each job's chronology.
    order = {}
    for key in join.layout(data):
        slots = [k for k, job in placements.items() if job == key]
        order[key] = sorted(slots, key=lambda k: (counts[k]['step'], calls[k].origin.get('line', 0)))
    return dict(event=event, branch=branch, originalInvocations=total, originalDeclarationCount=distinct,
                additionalInvocations=extra, calls=counts, placements=placements, sequence=order)


def _positions(review, data, spec):
    """Extract original filter and verifier arguments from the exact reviewed map."""
    _, lane, phase = spec['identity'].split('/')
    source = review['workflows'][lane]
    original = source['filterLines'][str(spec['sourceLine'])]
    parser = source['originalSteps'][str(spec['parserLine'])]
    focus = spec['identity'] == receiver.PAGINATION
    native = shlex.split(original)
    verify = shlex.split(parser.removeprefix('run: '))
    expected = list(PREFIX) + [str(spec['nativeTimeoutSeconds']) + 's', 'dotnet', 'test']
    same(native[:6], expected, 'original timeout')
    require(native[6].endswith(PROJECT) and source['entry'] == spec['parser'], 'project and verifier')
    require(phase in ('baseline', 'characterizer', 'candidate', 'reader'), 'native phase name')
    switches = ['-c', 'Release', '--no-build', '--no-restore', '--filter', spec['filter'], '--logger',
                'trx' if focus else 'trx;LogFileName=' + phase + '.trx', '--results-directory']
    same(native[-10:-1], switches, 'native filter, logger and build mode')
    if not focus:
        same(native[7:-10], ['-p:UseLocalMalievDependencies=true', '-p:MalievWorkspaceRoot=$MalievWorkspaceRoot'],
             'original local dependency binding')
        require(verify[-3:-1] == ['|', 'tee'] and verify[-1].endswith('-receipt.json'), 'original receipt')
        directory = verify[5]
        require(native[-1].endswith('/' + directory), 'phase directory')
        same(verify[:-3], ['python3', '-B', spec['parser'], 'verify', phase, directory,
                           '$result' if phase == 'baseline' else '0'], 'parser invocation')
    else:
        require(native[7:-10] == [] and native[-1] == 'runner-focused', 'original pagination location')
        same(verify, ['python3', '-B', spec['parser'], 'verify'], 'original pagination verifier')
    return dict(workflow=source['path'], job=source['job'], workflowId=source['workflowId'],
                workflowSha256=data['contexts']['focused'][lane]['sha256'],
                sourceLine=spec['sourceLine'], native=original, argv=native, parserLine=spec['parserLine'],
                verification=parser, nativeTimeoutSeconds=spec['nativeTimeoutSeconds'])


def _phase(data, review, spec, position):
    track, lane, phase = spec['identity'].split('/')
    require(spec['measuredResult'] is None, 'unmeasured phase required')
    source = _positions(review, data, spec)
    seconds = min(spec['nativeTimeoutSeconds'], PROPOSED_CAP)
    prefix = list(PREFIX) + [str(seconds) + 's', 'dotnet', 'test']
    focus = spec['identity'] == receiver.PAGINATION
    directory = 'runner-focused/native' if focus else 'native/' + phase
    receipt = 'runner-focused/focused-proof.json' if focus else 'parsers/' + phase + '.json'
    # The selected project and output are on separate, independently bound roots.
    args = source['argv'][7:-1]
    args = [a.replace('$MalievWorkspaceRoot', '{dependencyRoot}') for a in args]
    argv = prefix + ['{buildRoot}/' + PROJECT] + args + ['{evidenceRoot}/' + directory]
    expected = {k: spec[k] for k in ('selected', 'passed', 'failed', 'exit', 'categories',
                'baselineFailureNoticesJoined', 'orderedNameOutcomeAndMethodOrPaginationIdSha256')}
    require(expected['selected'] == expected['passed'] + expected['failed']
            and expected['exit'] == int(phase == 'baseline')
            and sum(expected['categories'].values()) == expected['failed'], 'native classification')
    parser = dict(argv=['python3', '-B', spec['parser'], 'verify'], path=spec['parser'], cwd='{parserRoot}',
                  sha256=spec['parserSha256'], roster=spec['roster'], rosterSha256=spec['rosterSha256'],
                  receipt=receipt, separateCleanProcess=True, requiredExit=0,
                  sourceCommit=data['subject']['parent'] if track == 'historical' or focus else data['subject']['commit'])
    if focus:
        parser['focused'] = dict(
            predecessorRows=224, comparatorPaths=88, readOnlyOriginal=True, privateDisposableCopy=True,
            temporarySiblingInOwnedParent=True, verifyCleanBeforeAndAfter=True,
            parserViewInputs=['runner-focused/build.log', 'runner-focused/native'],
            rebindByExactRawCopy=True,
            candidateSource=data['subject']['commit'], nativeDirectory=directory, buildLog='runner-focused/build.log',
            preserveRawInputs=True, bindActualWorkflowRunAndEventSha=True, originalFields=list(FOCUSED_FIELDS),
            originFields=sorted(receiver.FOCUSED_ORIGIN))
    else:
        parser['argv'].extend([phase, '{evidenceRoot}/' + directory, '{actualNativeExit}'])
    return dict(identity=spec['identity'], step=position, parserStep=position + 1, original=source,
                custody=dict(directReportCount=1, parserAfterActualExit=True, bindNativeProcess=True,
                             parserIndependentOfAllOtherProcesses=True, separateRawDigests=True),
                timing=dict(seconds=seconds, graceSeconds=GRACE, stepMinutes=seconds // 60 + 1),
                requested=dict(argv=argv, cwd='{buildRoot}', timeoutPrefix=prefix, filter=spec['filter'], resultsDirectory=directory,
                               filename=None if focus else phase + '.trx', captureOriginalFilename=focus),
                parser=parser, result=expected)



def _build_actions(historical, focus):
    solution = 'Legacy.Maliev.EmployeeService.slnx'
    local = '-p:UseLocalMalievDependencies=true'
    commands = (
        ['restore', solution, local, '-nodeReuse:false'],
        ['build', solution, local, '-c', 'Release', '--no-restore', '--warnaserror',
         '-nodeReuse:false', '-p:UseSharedCompilation=false'],
        ['list', solution, 'package', '--vulnerable', '--include-transitive', '--no-restore'],
    )
    lines = (146, 153, 160) if historical else (131, 138, 145)
    actions = []
    for i, (operation, seconds, _) in enumerate(TIMED):
        log = ('runner-focused/' if focus and operation == 'build' else '') + operation + '.log'
        actions.append(dict(operation=operation, step=i+6, sourceLine=lines[i], cwd='{buildRoot}',
                            argv=[*PREFIX, str(seconds)+'s', 'dotnet', *commands[i]],
                            output=log, requiredExit=0))
    return actions


def deadline_margin(job, *, elapsed_seconds, completed, support_seconds, cleanup_seconds):
    """Static cost arithmetic for independently supplied integer budgets. Never grants work."""
    require(type(elapsed_seconds) is int and 0 <= elapsed_seconds < 60*MINUTES, 'elapsed seconds')
    require(type(completed) is tuple and all(type(x) is str for x in completed), 'completed prefix')
    require(all(type(n) is int and n > 0 for n in (support_seconds, cleanup_seconds)),
            'separate support and cleanup reserves required')
    commands = job['timedCommands']
    require(len(completed) <= len(commands)
            and tuple(v['operation'] for v in commands[:len(completed)]) == completed, 'sequential progress')
    pending = sum(v['seconds'] + GRACE for v in commands[len(completed):])
    remaining = MINUTES*60 - elapsed_seconds - pending - SETTLEMENT - support_seconds - cleanup_seconds
    require(remaining >= 0, 'insufficient job time including cleanup')
    return remaining


def _job(data, review, key):
    role, lane = key.split('/')
    track = data['tracks'][role]
    original = track['jobs'][lane]
    old = role == 'historical'
    phases = [_phase(data, review, spec, 9 + 2*i) for i, spec in enumerate(original['phases'])]
    guards = ['pre-sdk', 'restore', 'build', 'audit']
    steps = [
        'runner-setup', 'authenticate-allocation-and-pristine-sources',
        'prepare-three-baselines-and-overlay-controls' if old else 'reference-control-invocations',
        'service-tests-then-dependency-controls-then-service-dependency' if old else 'recheck-protected-source-and-dependencies',
        'pre-sdk-guard-and-toolchain-check', 'restore', 'build', 'audit',
    ]
    targets = []
    for phase in phases:
        leaf = phase['identity'].rsplit('/', 1)[1]
        guards.append('test-' + leaf)
        targets.append(dict(operation=phase['identity'], step=phase['step'], **phase['timing']))
        steps.extend(['test-' + leaf, 'parse-' + leaf])
    guards.append('final')
    same(guards, original['stages'], 'guard order')
    timed = [dict(operation=name, step=idx, seconds=seconds, stepMinutes=minutes, graceSeconds=GRACE)
             for idx, (name, seconds, minutes) in enumerate(TIMED, 6)] + targets
    for item in timed:
        item['marginAfterGrace'] = item['stepMinutes']*60 - item['seconds'] - item['graceSeconds']
        require(item['marginAfterGrace'] > 0, 'step ceiling')
    steps.extend(['settle-and-final-guard', 'restore-and-clean-owned-files', 'verify-release-and-source', 'evidence-upload'])
    members = {s: ('sdk' if old and s == 'pre-sdk' else s) + '-guard.jsonl' for s in guards}
    job = dict(stages=guards, steps=[dict(number=i, name=name) for i, name in enumerate(steps, 1)],
               phases=phases, uploadStep=len(steps), parserChain=original['parserChain'],
               toolchainSha256=plan_sha256(track['toolchain']), guardMembers=members, timedCommands=timed,
               custody=dict(pristineSubject=True, separateAllocation=True, privateBuildCopy=True,
                            oneUpload=True, verifyEachGuard=True, cleanupReceiptRequired=True))
    job['build'] = dict(templateCommit=review['identity']['112' if old else '118']['commit'],
                        sourceCommit=original['baseline']['gitCommit'] if old else data['subject']['commit'],
                        exactHistoricalServicing=old,
                        dependencyRoot=track['toolchain']['dependencyRoot'],
                        bindings={'MalievWorkspaceRoot': '{dependencyRoot}'},
                        actions=_build_actions(old, lane == 'pagination'),
                        distinctAuditedProjects=5, requireDirectAndTransitive=True, expectedWarnings=0, expectedErrors=0)
    if old:
        require(original['prepareAllThree'] and original['verifyServicedStateBeforeInverse']
                and original['originalFinalSourceAfterInverse'], 'historical lifecycle')
        job['historical'] = dict(
            prepareInOrder=[dict(lane=k, source=track['jobs'][k]['baseline']['gitCommit'],
                                 rows=track['jobs'][k]['baseline']['afterOverlay'],
                                 baselineSha256=plan_sha256(track['jobs'][k]['baseline']),
                                 receipt=k+'-original-preparation.json') for k in HISTORICAL],
            servicedLane=lane, controlCommit=review['identity']['112']['commit'],
            orderedActions=['prepare-metadata-address-signature', 'verify-original-receipts', 'four-test-overlay-controls',
                            'apply-approved-test-overlay', 'two-dependency-controls', 'apply-approved-dependency-overlay'],
            servicingSha256=plan_sha256(data['historicalServicing']))
    else:
        job['generatedRoots'] = original['onlyGeneratedRootsDuringBuild']
    return job


def _budgets(hold, jobs):
    commands = {v['identity']: v for job in jobs.values() for v in job['phases']}
    routes = dict.fromkeys(commands, PROPOSED_CAP)
    prefixes = {key: tuple(row['requested']['timeoutPrefix']) for key, row in commands.items()}
    placements = {key: (row['step'], row['timing']['stepMinutes']) for key, row in commands.items()}
    budget = receiver.timeout_budget(hold, routes, prefixes, dict.fromkeys(jobs, MINUTES), placements)
    require(budget['status'] == 'HOLD' and budget['executionGranted'] is False, 'deadline review only')
    for key, job in jobs.items():
        record = budget['jobs'][key]
        require(tuple(v['identity'] for v in job['phases']) == record['phases'], 'native order')
        for p in job['phases']:
            window = record['steps'][p['step']]
            require(window['phases'] == (p['identity'],) and window['afterGraceSeconds'] > 0, 'separate test step')
        native = record['nativeSeconds']
        total = sum(v['seconds'] for v in job['timedCommands'])
        grace = len(job['timedCommands'])*GRACE
        unallocated = MINUTES*60 - total - grace - SETTLEMENT
        require(unallocated > 0 and total == native + 600, 'insufficient job budget')
        job['timing'] = dict(jobMinutes=MINUTES, nativeSeconds=native, timedSeconds=total,
                             totalGraceSeconds=grace, settlementSeconds=SETTLEMENT,
                             remainingBeforeSupportAndCleanupSeconds=unallocated)


def _custody(data):
    return dict(
        guards=data['custody'], stageCounts={role: track['guardPairsBeforeCleanup']
                                           for role, track in data['tracks'].items()},
        actualGuardsAfterCleanupRequired=True, stagesRequireAuthoritativeKernelIdentity=True,
        controls=dict(countOnlyBeforeCompanion=True, exactModuleDigests=True, preserveDeclaringFile=True,
                      independentProcesses=True, preserveBothStreams=True, maxStreamBytes=1048576,
                      allBeforeFirstNative=True, missingOrSkippedAllowed=False),
        phases=dict(orderedWithinJob=True, parserAfterEachPhase=True, overlapAllowed=False,
                    exitsMeasuredSeparately=True, distinctProcessIdentitiesAcrossJobs=True,
                    nativeTimeResolutionNs=100, ambiguousWholeSecondStep='refuse',
                    parserEndByFirstUploadDigest=True, singleRegularNonlinkedTrxPerDirectory=True,
                    noReplacementOrRename=True),
        archive=dict(jobCount=7, uploadActionsPerJob=1, distinctArtifacts=7, freshReports=10,
                     maxZipBytesExclusive=4*1024**2, maxMemberBytes=4*1024**2,
                     maxTotalBytes=24*1024**2, maxMembers=256, completeMemberDigests=True,
                     reject=['empty', 'ambiguous-path', 'link', 'encrypted', 'duplicate', 'unlisted', 'mixed-attempt',
                             'missing', 'reused', 'retired', 'unattributed']),
        evidenceMap=dict(schema='employee-observation-map-v3', independentlyBoundAfterRun=True,
                         referenceTriggerSeparateFromTransport=True,
                         context=['subject', 'controller', 'policySha256', 'projectionSha256',
                                  'executionSha256', 'laterExclusionsSha256'],
                         job=['workflow', 'run', 'attempt', 'job', 'name', 'uploadStep', 'artifact',
                              'artifactName', 'archiveSha256', 'members', 'controls', 'phases'],
                         native=['step', 'trx', 'receipt', 'parserStep', 'parserProcessSha256'],
                         additionalPagination=['build', 'githubSha'],
                         control=['step', 'member', 'invocationSha256', 'observationSha256', 'original'],
                         jobAndArtifactMetadata=True, actualSourceBytesAndDefinition=True,
                         uploadObservationAndProcessIntervals=True, originalParserOutputs=True),
        previousRawDigests=sorted(data['retained']['excludedPriorTrxSha256']),
        extendAuthenticatedSessionAndExecutionExclusions=True)


def _recovery():
    return dict(
        on=['failure', 'timeout', 'cancellation', 'refusal', 'loss-of-custody', 'success'],
        noAutomaticRetry=True, noFurtherNativeWorkAfterRefusal=True, retainFailures=True,
        beforeAnyChange='Verify the authenticated owner and the exact recorded state of each disposable input.',
        historical=['Seal all serviced and production files before inverse.',
                    'Invert only verified servicing changes and compare every original input.',
                    'Require original final-source and cleanup checks on their own subjects.'],
        common=['Stop new work and preserve all completed records, exits and exclusions.',
                'Require termination and settlement evidence for owned processes, including cancellation.',
                'Capture the final census and guard. Preserve unreadable or unresolved ownership as a refusal.',
                'Verify exact inventories and clean only unchanged, owned disposable outputs.',
                'Recheck pristine and disposable sources, dependencies, parser projections, controller and evidence.',
                'Require independently observed post-cleanup release and an immutable attempt record.'],
        drift='Preserve drift and unresolved state. Do not overwrite or remove unverified material.',
        interrupted='An independent custodian must reconcile ownership and finish the release record. No inferred cleanup.',
        missingEvidence='HOLD')


def job_plan(hold: bytes, method: bytes) -> dict:
    """Return seven unexecuted obligations and four separately indexed reference shapes."""
    data, review, specs, excluded = trigger.projection(hold, method)
    require(len(specs) == 10 and len(excluded) == 30, 'original identities')
    jobs = {key: _job(data, review, key) for key in join.layout(data)}
    require(len(jobs) == 7, 'seven job groups')
    for group, expected in (('historical', (834, 194, 20)), ('current', (1705, 0, 25))):
        subset = [values for key, values in jobs.items() if key.startswith(group+'/')]
        rows = [v['result'] for job in subset for v in job['phases']]
        same([sum(v['passed'] for v in rows), sum(v['failed'] for v in rows),
              sum(len(job['stages']) for job in subset)], list(expected), 'track totals')
    _budgets(hold, jobs)
    controls = data['controls']
    obligations = dict(
        historicalPasses=834, historicalClassifiedFailures=194, currentPasses=1705,
        currentDistinctNames=data['currentDistinctNamedCases'], repeatedReaderCases=data['repeatedMetadataReaderCases'],
        separateIntegrationCasesPerDraftJob=controls['draftIntegrationCasesPerJob'],
        separateDraftPolicyCases=controls['draftPolicyCases'], separateSourceCases=controls['sourceComparisonCases'],
        earlierDependencyDiscoveries=49, freshEquivalentControlsRequired=True, preservePriorFailures=True,
        preserveEarlierSourceBindings=True, literalSuccessRequired='stop-at-this-subject',
        originalObligationsSha256=plan_sha256(data['requirements']))
    limits = dict(jobMinutes=MINUTES, terminationGraceSeconds=GRACE, settlementSeconds=SETTLEMENT,
                  proposedRouteCaps=dict.fromkeys(specs, PROPOSED_CAP), actualPolicyRequired=True,
                  enforceTighterApplicableLimit=True, cleanupReserveRequired=True,
                  admissionRule='Before acquisition and each action, require measured remaining time for all pending command ceilings, termination, settlement, support and independently bounded cleanup. Refuse any missing estimate or deficit.',
                  allowDeadlineExpansion=False, supportIncludes=['checkout', 'sdk', 'controls', 'guards', 'scans',
                                                              'parsers', 'evidence', 'upload', 'release'])
    return dict(schema=SCHEMA, status='HOLD', executionGranted=False, approvalAccepted=False,
                holdSha256=sha(hold), methodSha256=sha(method), projectionSha256=plan_sha256(data),
                subject=data['subject'], limits=limits, custody=_custody(data), recovery=_recovery(),
                originalObligations=obligations, jobs=jobs,
                references={event+'/'+branch: _reference(data, review, event, branch) for event, branch in TARGETS})


def select_plan(plan, event: str, branch: str) -> dict:
    """Return one reviewed target without mutating or accepting a supplied variant."""
    require(type(event) is str and type(branch) is str and (event, branch) in TARGETS, 'reference trigger')
    require(type(plan) is dict and plan_sha256(plan) == PLAN_DIGEST, 'altered proposal')
    selected = decode(canonical(plan))
    selected['reference'] = selected.pop('references')[event+'/'+branch]
    return selected
