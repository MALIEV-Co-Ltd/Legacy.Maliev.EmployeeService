"""Compile one Employee #98 review request offline. No runtime, grant or event transport."""
import ast
import base64
import json
import os
from pathlib import Path
import re
import stat
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.EmployeeProtectedReceiptV2 import preflight as p
from tools.EmployeeProtectedJoinV3.phase_receiver import HOLD
from tools.EmployeeProtectedJoinV3.trigger_equivalence_v1 import projection
from tools.EmployeeQualificationV1 import runner

BASE = 'f548c5b1d2d3f2d954b5b4babbb576fbd39a86af'
BASE_TREE = 'e017e01953397be28d5850cccf54cb894c90d43a'
METHOD = '5b0273119c48ccab6fd1d2373d9446df287b85c1340984160ba3e720090ec8e1'
RETIRED = '89d5025d2ff7da8e5e9898a20e71727b33a43c44e7f76e194b8e4e71f827c92c'
LATER = '21e2e24ddc5741274efd0206cd6960e5d11394b61079d701fe82e382784b009a'
FILES = {'tools/EmployeeQualificationV1/' + name for name in
         ('README.md', 'request.py', 'runner.py', 'test_request.py', 'test_runner.py')}
TARGETS = {('push', 'main'), ('pull_request', 'main'), ('pull_request', 'develop'), ('pull_request', 'staging')}
OPTIONS = {'--packet', '--hold', '--retired', '--later-exclusions', '--controller-tree', '--event', '--branch'}
COMMIT_OPTIONS = {'--controller-commit', '--controller-object'}


def digest(value):
    return p.sha(p.canonical(value))


def arguments(args):
    p.require(len(args) in (2 * len(OPTIONS), 2 * len(OPTIONS | COMMIT_OPTIONS)), 'argument count')
    options = p.unique(list(zip(args[::2], args[1::2], strict=True)))
    p.require(set(options) in (OPTIONS, OPTIONS | COMMIT_OPTIONS) and
              (options['--event'], options['--branch']) in TARGETS, 'one reference')
    for key, value in options.items():
        if key in ('--controller-tree', '--controller-commit'):
            p.require(re.fullmatch('[0-9a-f]{40}', value) and value != '0' * 40, 'controller identity')
        elif key not in ('--event', '--branch'):
            path = Path(value)
            p.require(path.is_absolute() and value == str(path) and '..' not in path.parts
                      and path.anchor == '/' and not path.is_relative_to(ROOT), 'external input')
            options[key] = path
    return options


def controller_files(fd, result, prefix=''):
    """Read the independent export including dotfiles. No Git metadata or generated files."""
    names = os.listdir(fd)
    p.require(names and len(names) <= 294 and prefix.count('/') < 32, 'controller directory')
    for name in sorted(names):
        path = prefix + name
        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        if stat.S_ISDIR(info.st_mode):
            child = os.open(name, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd)
            try:
                p.require(os.path.samestat(info, os.fstat(child)), 'controller directory drift')
                controller_files(child, result, path + '/')
            finally:
                os.close(child)
        else:
            p.require(stat.S_ISREG(info.st_mode) and not info.st_mode & 0o111 and info.st_nlink == 1
                      and 0 < info.st_size <= p.MIB and len(result) < 294, 'controller file')
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            with os.fdopen(os.open(name, flags, dir_fd=fd), 'rb') as stream:
                p.require(os.path.samestat(info, os.fstat(stream.fileno())), 'controller file replaced')
                raw = stream.read(p.MIB + 1)
                p.require(len(raw) == info.st_size and os.path.samestat(info, os.fstat(stream.fileno())),
                          'controller drift')
            result[path] = raw
        after = os.stat(name, dir_fd=fd, follow_symlinks=False)
        p.require(os.path.samestat(info, after) and info.st_ctime_ns == after.st_ctime_ns
                  and info.st_mtime_ns == after.st_mtime_ns, 'controller changed')
    p.require(sorted(names) == sorted(os.listdir(fd)), 'controller directory changed')


def literal_commit(tree, oid, raw):
    """Only an external, independently recorded object can bind the proposed tool tree."""
    head, separator, message = raw.partition(b'\n\n')
    headers = head.split(b'\n')
    p.require(separator and message and b'\x00' not in raw and b'\r' not in head and
              headers[:2] == [b'tree ' + tree.encode(), b'parent ' + BASE.encode()] and
              len(headers) >= 4 and headers[2].startswith(b'author ') and headers[3].startswith(b'committer ')
              and not any(h.startswith((b'tree ', b'parent ')) for h in headers[2:])
              and p.git_id(b'commit', raw) == oid, 'controller literal commit')
    return p.sha(raw)


def controller(options, main, protected):
    files = {}
    fd = p.directory(ROOT)
    try:
        controller_files(fd, files)
    finally:
        os.close(fd)
    p.require(len(files) == 294 and FILES.issubset(files) and protected.keys() == main.keys() and
              all(files[n] == raw for n, raw in main.items()), 'controller export')
    additions = {name: {'blob': p.git_id(b'blob', data), 'mode': '100644'} for name, data in files.items()
                 if name not in main}
    parent = {n: row for n, row in additions.items() if n not in FILES}
    tree = options['--controller-tree']
    p.require(len(parent) == 21 and p.tree_id(protected | parent) == BASE_TREE
              and p.tree_id(protected | additions) == tree, 'controller ancestry')
    oid = options.get('--controller-commit')
    raw_digest = None
    if oid:
        raw_digest = literal_commit(tree, oid, p.read_file(options['--controller-object'], 128 * 1024))
    return dict(tree=tree, commit=oid, rawCommitSha256=raw_digest, parent=BASE, parentTree=BASE_TREE,
                binding='literal-object' if oid else 'tree-only', independentVerificationRequired=True,
                files=294, toolSha256={name:p.sha(files[name]) for name in additions})


def identity(path, raw):
    return dict(path=path, mode='100644', bytes=len(raw), sha256=p.sha(raw), blob=p.git_id(b'blob', raw))


def original_transforms(main, previous, changes):
    # Only literal assignments in the authenticated module are data. Never import a subject program.
    path = 'scripts/employee_dependency_profile.py'
    assignments = [(node.targets[0].id, ast.literal_eval(node.value)) for node in ast.parse(main[path]).body
                   if isinstance(node, ast.Assign) and len(node.targets) == 1 and
                   getattr(node.targets[0], 'id', None) in ('ARCHIVES', 'TRANSFORMS')]
    literals = p.unique(assignments)
    archives, transforms = literals['ARCHIVES'], literals['TRANSFORMS']
    p.require((len(archives), len(transforms)) == (13, 10), 'original dependency scope')
    for name, row in archives.items():
        original = identity(name, main[row['archive']])
        p.require(all(original[k] == row[k] for k in ('bytes', 'blob', 'sha256')), 'original archive')
    results = {}
    for name, edits in transforms.items():
        archive = archives[name]['archive']
        lines = main[archive].splitlines(keepends=True)
        for edit in reversed(edits):
            start = edit['startLine'] - 1
            stop = start + edit['oldLineCount']
            p.require(b''.join(lines[start:stop]) == edit['before'].encode(), 'archived preimage')
            lines[start:stop] = [edit['after'].encode()]
        expected = b''.join(lines)
        p.require(expected == previous[name], 'original postimage')
        different = expected != main[name]
        p.require(different == (name in changes), 'dependency transformation')
        results[name] = dict(archive=archive, archiveSha256=p.sha(main[archive]), editsSha256=digest(edits),
                             expectedSha256=p.sha(expected), protectedSha256=p.sha(main[name]),
                             refusesProtected=different)
    conflicts = [n for n, item in results.items() if item['refusesProtected']]
    props = 'Directory.Build.props'
    p.require(len(conflicts) == 5 and conflicts[0] == props and previous[props].count(b'10.0.13') == 3
              and previous[props].replace(b'10.0.13', b'10.0.16') == main[props], 'original refusal')
    return dict(module=path, sourceSha256=p.sha(main[path]), archivesSha256=digest(archives),
                rows=results, firstRefusal=props, conflicts=conflicts, originalGuardsUnchanged=True)


def source_contract(packet, data, review, main):
    previous = p.unpack(packet['source-historical.zip'], source=True)
    source = review['source']
    identities = review['identity']
    metadata = p.decode(main[p.DRAFT + 'metadata-v3.json'])
    page = p.decode(main[p.DRAFT + 'pagination-v3.json'])
    policy = p.decode(main[p.DRAFT + 'employee-admission-policy-v1-draft.json'])
    frozen = p.unique([(row['path'], row) for row in policy['frozenOriginalGateRows']])
    p.require(len(frozen) == data['sourceFrozenRows'] == 58 and
              all(previous[n] == main[n] and identity(n, main[n]) == row for n, row in frozen.items()),
              'frozen original controls')
    candidate = p.unique([(row['path'], row) for row in metadata['candidateRows']])
    p.require(len(previous) == 224 and previous.keys() == candidate.keys()
              and previous.keys() < main.keys() and len(main) == 268, 'source scope')
    for name, row in candidate.items():
        raw = main[name].replace(b'\r\n', b'\n') if name.endswith('.ps1') else main[name]
        p.require(identity(name, raw) == row, 'protected Git bytes')
    changes = p.unique([(row['path'], row) for row in metadata['exactTransforms']])
    added = sorted(main.keys() - previous.keys())
    p.require(set(changes) == {name for name in previous if previous[name] != main[name]} == set(source['edited'])
              and len(changes) == 14 and len(added) == 44 and set(added) == set(source['added'])
              and not changes.keys() & frozen.keys(), 'complete changes')
    for name, row in changes.items():
        p.require(main[p.DRAFT + row['archive']] == previous[name]
                  and row['before'] == identity(name, previous[name]) and row['after'] == candidate[name],
                  'reviewed transformation')
    application = p.decode(packet['tree-113.json'])['files']
    p.require(set(application) == previous.keys() | {'.gitleaksignore'} and
              len(application) == source['retainedApplication'] == 225 and
              len(source['retainedPacket']) == 37 and len(source['integration']) == 6 and
              set(main) == set(application) | set(source['retainedPacket']) | set(source['integration']),
              'application and review layers')
    p.require(identities['main']['tree'] == identities['118']['tree'] and
              identities['main']['commit'] != identities['118']['commit'] and
              identities['main']['parents'] != identities['118']['parents'], 'separate original integration')
    scope = page['historicalScope']
    p.require(len(scope) == len(set(scope)) == 88 and
              [candidate[name] for name in scope] == page['candidateScope'], 'pagination identity')
    parser = dict(subject=identities['historical'], parentFiles=len(previous),
                  parentMaterializedInventorySha256=data['predecessorInventorySha256'],
                  parentSourceZipSha256=p.sha(packet['source-historical.zip']),
                  inputs={name:p.sha(previous[name]) for name in scope}, inputsSha256=digest(scope),
                  independentOwnedRoot=True, verifyEntireParentBeforeAndAfter=True, neverBuildParserView=True,
                  requireProtectedResultAndBuildLog=True, requireOriginalThirteenFields=True,
                  splitViewEquivalenceApproved=False)
    return dict(subject=data['subject'], originalIntegration=identities['118'], application=identities['113'],
                earlierManifestSubject=metadata['candidateCommit'], sourceZipSha256=p.sha(packet['source-main.zip']),
                originalControlsSha256=digest(frozen), frozenControls=len(frozen),
                retainedPolicyPaths=sorted(source['retainedPacket']), integrationPaths=sorted(source['integration']),
                edited=changes, added={n:identity(n, main[n]) for n in added},
                dependency=original_transforms(main, previous, changes), paginationParser=parser,
                verifyLiteralIndexAndWorktreeAtEveryGuard=True, isolatedDisposableBuildCopy=True,
                generatedRoots=p.GENERATED, removeOnlyOwnedOutputs=True)


def exclusions(retired, later, prior):
    p.require(p.sha(retired) == RETIRED and p.sha(later) == LATER, 'exclusion files')
    old = retired.decode('ascii').splitlines()
    extra = p.decode(later)
    p.require(old == sorted(set(old)) and extra == sorted(set(extra)) and prior == sorted(set(prior))
              and (len(old), len(extra), len(prior)) == (6163, 29918, 30), 'exclusion identities')
    combined = sorted(set(old + extra + prior))
    p.require(len(combined) == 36111 and all(re.fullmatch('[0-9a-f]{64}', v) for v in combined),
              'exclusion overlap')
    return dict(retiredSha256=RETIRED, retiredCount=len(old), laterSha256=LATER, laterCount=len(extra),
                priorTrxSha256=prior, combinedCount=len(combined), combinedCanonicalSha256=digest(combined),
                extendAndAuthenticateBeforeExecution=True, rejectEveryPriorIdentity=True)


def refused_jobs(packet, review, data):
    replay = p.decode(packet['replay.json'])
    jobs = {item['id']:item['name'] for item in review['sightings']['checks'] if item['conclusion'] == 'failure'}
    names = {spec['name']:lane for lane, spec in data['contexts']['focused'].items()}
    original = {}
    for failure in replay['mainOriginalFailures']:
        lane = names[jobs[failure['job']]]
        p.require(lane not in original and failure['nativeStarted'] is False and failure['trxCount'] == 0
                  and len(failure['failedSteps']) == 3 and
                  failure['observedReason'].endswith('unreviewed source transform: Directory.Build.props'),
                  'retained original failure')
        original[lane] = dict(run=failure['run'], job=failure['job'], artifact=failure['artifact'],
                              failedSteps=failure['failedSteps'], nativeStarted=False, trxCount=0,
                              failedStepNumbers=[6, 15, 16] if lane == 'metadata' else [5, 13, 14],
                              reason=failure['observedReason'])
    p.require(set(original) == {'address', 'metadata', 'signature'}
              and sorted(jobs) == data['retained']['originalFailureJobs'], 'original job set')
    return original


def build_contract(packet, data, main):
    graph = p.decode(packet['source-graph.json'])
    sources = graph['sourceInputs']
    history = p.decode(packet['historical.json'])['packageReconstruction']
    historical = {key:dict(bytes=row['bytes'], sha256=row['archiveSha256'], sha512=row['archiveSha512'])
                  for key, row in history['packages'].items()}
    current = {key:dict(bytes=row['size'], sha256=row['sha256'],
                        sha512=base64.b64decode(row['zipSha512'], validate=True).hex())
               for key, row in graph['packageEvidence']['entries'].items() if row['role'] == 'resolved'}
    common = historical.keys() & current.keys()
    prior = data['priorGraphs']
    p.require((len(historical), len(current), len(common)) == (140, 155, 72) and
              all(current[key] == historical[key] for key in common) and
              len(prior['current']['projects']) == 7 and prior['current']['hostedGraphKnown'] is False
              and prior['historical']['restored'] is False, 'archive comparisons')
    p.require(len(sources) == 6 and sources['current']['commit'] == data['subject']['commit']
              and sources['predecessor']['commit'] == data['subject']['parent'], 'source anchors')
    tools = {}
    for role, track in data['tracks'].items():
        pins = track['toolchain']
        p.require(pins['serviceDefaults'] == sources[role + 'Defaults']['commit']
                  and pins['compatibilityContracts'] == sources[role + 'Contracts']['commit']
                  and pins['rollForward'] == 'disable' and pins['allowPrerelease'] is False, 'SDK selection')
        selector = dict(sdk=dict(version=pins['sdk'], rollForward='disable', allowPrerelease=False))
        # Preserve the original printf payload byte-for-byte, including key order and final LF.
        raw = json.dumps(selector, separators=(',', ':')).encode() + b'\n'
        template = (packet['112-workflow.source.txt'] if role == 'historical' else
                    main['.github/workflows/employee-adopted-policy-v1-draft-integration.yml'])
        env = dict(MSBUILDDISABLENODEREUSE='1', DOTNET_CLI_DO_NOT_USE_MSBUILD_SERVER='1',
                   PYTHONDONTWRITEBYTECODE='1')
        p.require(template.count(raw[:-1]) == 1 and b'export GITHUB_ACTIONS=false' in template and
                  all((key + ": '" + value + "'").encode() in template for key, value in env.items()),
                  'original native configuration')
        p.require(b'GOTOOLCHAIN: go1.26.8' in template, 'reviewed scanner toolchain')
        tools[role] = dict(toolchain=pins, globalJson=selector, externalToSubject=True,
                           selectorLine=raw.decode(), selectorSha256=p.sha(raw), templateSha256=p.sha(template),
                           requireExclusiveBuildAncestor=True, requireNoInterveningSelector=True,
                           nativeEnvironment=dict(env, MalievWorkspaceRoot='{dependencyRoot}', GITHUB_ACTIONS='false'),
                           dependencyBinding={'MalievWorkspaceRoot':pins['dependencyRoot']},
                           scannerToolchain='go1.26.8', nativeScope=['restore', 'build', 'audit', 'test'],
                           actualRunnerBindings=['GITHUB_REPOSITORY', 'GITHUB_RUN_ID', 'GITHUB_RUN_ATTEMPT',
                                                 'GITHUB_SHA', 'RUNNER_TEMP'],
                           separateSdkRootAndProfile=True, requireActualProcessAndLoadedFiles=True,
                           exactHostCompilerRuntimeAndAdapterEvidence=True)
    baselines = {name:job['baseline'] for name, job in data['tracks']['historical']['jobs'].items()}
    p.require({name:(row['afterOverlay'], len(row['overlay'])) for name, row in baselines.items()} ==
              {'address':(177, 4), 'metadata':(166, 6), 'signature':(187, 4)}, 'original composition')
    compiler = p.SERVICE + 'Api/' + p.SERVICE + 'Api.csproj'
    condition = ("'$(GITHUB_RUN_ID)' != '' And '$(Configuration)' == 'Release' "
                 "And '$(VSTestResultsDirectory)' != ''")
    p.require(condition.encode() in main[compiler] and
              b'Name="PreserveHostedCompilerEvidence" AfterTargets="Build"' in main[compiler],
              'compiler evidence configuration')
    return dict(sourceInputs=sources, profiles=tools, priorGraphs=prior,
                packageReferences=dict(historicalReconstruction=historical, currentLocalObservation=current,
                                       commonIdenticalArchives=len(common), freshRestoreObserved=False,
                                       historicalSourceSha256=p.sha(packet['historical.json']),
                                       currentSourceSha256=p.sha(packet['source-graph.json'])),
                historicalPreparation=dict(prepareAllInEachJob=baselines, servicing=data['historicalServicing'],
                    originalServiceBindings={'EMPLOYEE_HISTORICAL_TEST_SOURCE':'{disposablePredecessorRoot}',
                        'EMPLOYEE_HISTORICAL_TEST_METADATA':'{disposablePredecessorRoot}/.metadata-baseline',
                        'EMPLOYEE_HISTORICAL_TEST_ADDRESS':'{ownedAddressBaseline}',
                        'EMPLOYEE_HISTORICAL_TEST_SIGNATURE':'{ownedSignatureBaseline}',
                        'EMPLOYEE_HISTORICAL_TEST_DEPS':'{historicalDependencyRoot}'},
                    serviceBindingSourceLines=[74, 75, 76, 77, 90],
                    retainMetadataDocumentationExceptionOnly=True, authenticateBeforeAndAfterServicing=True,
                    verifyPostimageBeforeExactInverse=True, runOriginalFinalChecksAfterInverse=True),
                protectedCompilerTarget=dict(project=compiler, projectSha256=p.sha(main[compiler]),
                    condition=condition, target='PreserveHostedCompilerEvidence', after='Build',
                    requireIndependentLoadedFileEvidenceEvenIfTargetSkipped=True,
                    requireAuthenticRunAndEventIdentity=True, isolateResultRoot=True,
                    releaseBuildBindings={'VSTestResultsDirectory':'{ownedCompilerOutputRoot}'},
                    requireSeparationFromNativeAndParserRoots=True),
                requireFreshRestore=True, requireCompleteSevenProjectGraph=True, requireLocalPeerProjects=True,
                requireSignedPackageMaterial=True, privateRestoreRootPerJob=True, refuseUnreviewedDrift=True,
                releaseWarningsAndErrors=0, directAndTransitiveAuditProjects=5,
                retainFormatScaffoldCoverageAndOriginalScans=True, scannerContractSha256=digest(data['scanner']))


def read_inputs(options):
    hold = p.read_file(options['--hold'], 128 * 1024)
    p.check_receipt(p.preflight(options['--packet']), hold)
    contract = p.decode(p.read_file(Path(p.__file__).with_name('contract.json'), 32768))
    fd = p.directory(options['--packet'])
    try:
        packet = p.read_packet(fd, contract)
    finally:
        os.close(fd)
    main = p.unpack(packet['source-main.zip'], source=True)
    rows = p.decode(packet['tree-main.json'])['files']
    return (hold, packet, main, controller(options, main, rows), p.read_file(options['--retired'], p.MIB),
            p.read_file(options['--later-exclusions'], 2 * p.MIB))


def compile_request(options, inputs):
    hold, packet, main, binding, retired, later = inputs
    method = packet['method.json']
    p.require(type(hold) is bytes and p.sha(hold) == HOLD, 'exact prior HOLD required')
    data, review, phases, _ = projection(hold, method)
    restrictions = exclusions(retired, later, data['retained']['excludedPriorTrxSha256'])
    plan = runner.job_plan(hold, method)
    p.require(set(plan['references']) == {'/'.join(pair) for pair in TARGETS}, 'reference inventory')
    selected = runner.select_plan(plan, options['--event'], options['--branch'])
    selected_digest = runner.plan_sha256(selected)
    p.require(selected['executionGranted'] is False and selected['approvalAccepted'] is False
              and selected['status'] == 'HOLD' and len(selected['jobs']) == 7 and len(phases) == 10
              and selected['holdSha256'] == p.sha(hold) and selected['methodSha256'] == p.sha(method)
              and selected['projectionSha256'] == p.PROJECTION and selected_digest == digest(selected)
              and selected['subject'] == data['subject'] and selected['limits']['jobMinutes'] == 25
              and (selected['reference']['event'], selected['reference']['branch']) ==
              (options['--event'], options['--branch']), 'job plan')
    request = dict(
        schema='employee-qualification-request-v1', status='HOLD', repository=data['repository'],
        repositoryId=data['repositoryId'], scope='proposal for independent synthetic validation review only',
        controller=binding, authority=data['authority'], validationAuthorization=None, executionEvent=None,
        runtimeEvidence=None, liveRulesChecked=False, acceptedPolicyDigest=None, approvedRunner=None,
        workflowIdentity=None, independentAcceptance=None, finalOwnerApproval=None,
        preservedFailures=refused_jobs(packet, review, data), originalGateSatisfied=False,
        literalSuccessRequired='stop-with-original-refusal', reviewMethodSha256=METHOD,
        priorContractSha256=p.CONTRACT, packetIndexSha256=data['packetIndexSha256'],
        retainedPolicySha256=data['retainedDraftPolicySha256'], retainedManifestSha256=data['retainedDraftManifestSha256'],
        source=source_contract(packet, data, review, main), dependencies=build_contract(packet, data, main),
        priorExclusions=restrictions, requirements=data['requirements'], custodyRequirements=data['custody'],
        referenceContexts=data['contexts'], selectedPlan=selected, selectedPlanSha256=selected_digest,
        decisionOrder=['resolve-original-refusal-and-split-parser-equivalence',
                       'review-real-controller-workflow-policy-source-controls-timing-and-inputs',
                       'obtain-current-rule-check-and-security-readback',
                       'require-separate-attributable-validation-only-authorization',
                       'authenticate-actual-allocation-before-acquisition',
                       'require-independent-fresh-evidence-and-protected-check-acceptance',
                       'require-separate-final-owner-policy-and-integration-approval'])
    p.closed(request['authority'])
    return dict(request=request, requestSha256=digest(request))


def generate(args):
    options = arguments(args)
    inputs = read_inputs(options)
    result = compile_request(options, inputs)
    p.require(inputs == read_inputs(options), 'input drift')
    return p.canonical(result) + b'\n'


def main():
    try:
        p.require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site and
                  sys.version_info[:2] in ((3, 12), (3, 13)), 'isolated Python')
        output = generate(sys.argv[1:])
    except Exception:
        print('Employee qualification request refused.', file=sys.stderr)
        return 1
    sys.stdout.buffer.write(output)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
