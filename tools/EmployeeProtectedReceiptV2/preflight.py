"""Employee #98 offline evidence preflight. Reads data only. Never authorizes execution."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
import zipfile

CONTRACT = 'aca4274ba42e2e1e0ee88e01e9ca8b2b45d4ec3d07b21aafc7ca6ade1b0a2ac5'
DRAFT = 'review/employee-net11-successor-v3-0934/'
INTEGRATION = 'review/employee-adopted-policy-v1/'
PROJECTS = ('Api', 'Application', 'Data', 'Domain', 'Tests')
SERVICE = 'Legacy.Maliev.EmployeeService.'
GENERATED = [SERVICE + p + '/' + d for p in PROJECTS for d in ('bin', 'obj')]
OLD_FLAGS = ('executionGranted', 'runtimeQualified', 'sdkGranted')
FLAGS = OLD_FLAGS + ('admissionGranted', 'deploymentGranted', 'mergeGranted', 'originalFocusedGateSatisfied')
MIB = 1024 * 1024


class Invalid(ValueError):
    """A fixed diagnostic never contains file contents, input paths or user data."""


def require(condition, reason):
    if not condition:
        raise Invalid(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git_id(kind, data):
    return hashlib.sha1(kind + b' ' + str(len(data)).encode() + b'\0' + data).hexdigest()


def unique(items):
    result = dict(items)
    require(len(result) == len(items), 'duplicate key')
    return result


def reject_number(_):
    raise Invalid('non-integral number')


def decode(raw):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique, parse_float=reject_number,
                      parse_constant=reject_number)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()


def same(a, b, reason):
    require(canonical(a) == canonical(b), reason)


def closed(row, keys=FLAGS):
    require(set(row) == set(keys) and all(row[k] is False for k in keys), 'unexpected authority')


def directory(path):
    """Keep directory traversal under descriptors. Never follow a supplied link."""
    path = Path(os.path.abspath(path))
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    fd = os.open('/', flags)
    try:
        for name in path.parts[1:]:
            child = os.open(name, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def read_member(fd, name, limit):
    require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', name), 'invalid file name')
    before = os.stat(name, dir_fd=fd, follow_symlinks=False)
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and
            0 < before.st_size <= limit, 'invalid evidence file')
    with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd), 'rb') as f:
        require(os.path.samestat(before, os.fstat(f.fileno())), 'input replaced')
        raw = f.read(limit + 1)
        after = os.fstat(f.fileno())
    require(len(raw) == before.st_size == after.st_size and
            (before.st_ctime_ns, before.st_mtime_ns) == (after.st_ctime_ns, after.st_mtime_ns)
            and os.path.samestat(after, os.stat(name, dir_fd=fd, follow_symlinks=False)), 'input changed')
    return raw


def read_packet(fd, contract):
    index = read_member(fd, 'index.json', 16384)
    require(sha(index) == contract['packetIndexSha256'], 'unrecognized packet')
    rows = decode(index)
    require(len(rows) == 50 and set(os.listdir(fd)) == set(rows) | {'index.json'}, 'packet inventory')
    packet = {}
    for name, (size, digest) in rows.items():
        raw = read_member(fd, name, min(size, 4 * MIB))
        require(len(raw) == size and sha(raw) == digest, 'packet member drift')
        packet[name] = raw
    return packet


def unpack(raw, *, source=False):
    require(0 < len(raw) < 4 * MIB, 'archive size')
    total = 0
    entries = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        require(0 < len(z.infolist()) <= (268 if source else 256), 'archive count')
        for row in z.infolist():
            name = row.filename
            require(name == row.orig_filename and '\\' not in name and ':' not in name and
                    all(p not in ('', '.', '..') for p in name.split('/')), 'archive path')
            mode = row.external_attr >> 16
            require(not row.is_dir() and name not in entries and not row.flag_bits & 1
                    and (not stat.S_IFMT(mode) or stat.S_ISREG(mode)), 'archive entry')
            if source:
                require(mode == 0o100644 and row.file_size <= MIB, 'source representation')
            total += row.file_size
            require(row.file_size <= 4 * MIB and total <= 24 * MIB, 'archive bound')
            entries[name] = z.read(row)
            require(len(entries[name]) == row.file_size, 'truncated member')
    return entries


def tree_id(rows):
    tree = {}
    for path, row in rows.items():
        parts = path.split('/')
        node = tree
        for name in parts[:-1]:
            node = node.setdefault(name, {})
        require(row['mode'] == '100644' and parts[-1] not in node, 'unexpected Git entry')
        node[parts[-1]] = bytes.fromhex(row['blob'])

    def visit(node):
        pieces = {}
        for name, item in node.items():
            leaf = name.encode()
            if isinstance(item, dict):
                pieces[leaf + b'/'] = b'40000 ' + leaf + b'\0' + visit(item)
            else:
                pieces[leaf] = b'100644 ' + leaf + b'\0' + item
        return bytes.fromhex(git_id(b'tree', b''.join(pieces[k] for k in sorted(pieces))))

    return visit(tree).hex()


def source_inventory(raw, rows, generated=False):
    """Check immutable tracked inputs even when the disposable build declares generated outputs."""
    extra = set(raw) - set(rows)
    require(not (set(rows) - set(raw)), 'source omission')
    for path in extra:
        require(generated and all(p not in ('', '.', '..') for p in path.split('/'))
                and '\\' not in path and any(path.startswith(g + '/') for g in GENERATED), 'unexpected output')
    materialized = []
    for name, row in sorted(rows.items()):
        data = raw[name]
        materialized.append((name, row['mode'], row['blob'], row['size'], sha(data)))
        if name in ('Legacy.Maliev.EmployeeService.Data/ScaffoldContext.ps1',
                    'tooling/Test-EmployeeScaffoldContract.ps1'):
            lf = data.replace(b'\r\n', b'\n')
            require(lf.replace(b'\n', b'\r\n') == data, 'checkout representation')
            data = lf
        require(len(data) == row['size'] and git_id(b'blob', data) == row['blob'], 'source bytes')
    return sha(canonical(materialized))


def comparison(packet, contract, review):
    pr = decode(packet['pr124.json'])
    same(pr['commit'], contract['sourceComparison'], 'source draft head')
    same(review['pr124']['commit'], pr['commit'], 'draft comparison')
    subject = contract['subject']
    require(pr['pr']['draft'] is True and pr['pr']['head'] == pr['commit']['sha']
            and pr['commit']['parents'] == [subject['commit']] and pr['pr']['base'] == subject['commit']
            and pr['pr']['baseRef'] != 'main' and pr['actions']['total_count'] == 0, 'inactive draft')
    paths = review['pr124']['files']
    require(len(paths) == len(pr['files']) == 7 and {p['filename'] for p in pr['files']} == paths.keys(),
            'draft paths')
    for f in pr['files']:
        path = f['filename']
        content = packet['pr124-' + Path(path).name + '.data']
        require(path.startswith('tools/EmployeeProtectedSourceV1/') and f['status'] == 'added'
                and f['sha'] == git_id(b'blob', content) == paths[path]['blob']
                and sha(content) == paths[path]['sha256'], 'draft content')
    profile = decode(packet['pr124-profile.json.data'])
    literal = decode(packet['literal.json'])
    for row in (profile, literal):
        closed(row['authority'])
        require(row['ownerApproval'] is None, 'approval claimed')
    report = literal['sourceComparison']
    require(literal['status'] == 'HOLD' and literal['actualRulesChecked'] is False
            and literal['nativeExecution'] is False and report['initialAndFinalInventoryMatch'] is True
            and report['initialAndFinalGitIndexAndWorktreeClean'] is True, 'comparison scope')
    require(literal['profileSha256'] == sha(packet['pr124-profile.json.data'])
            and profile['methodSha256'] == sha(packet['pr124-METHOD.md.data'])
            and profile['portableReaderSha256'] == sha(packet['pr124-verify_employee_snapshot.py.data']),
            'original comparison pins')
    for row in (profile, report):
        same(row['subject'], subject, 'wrong subject')
        require(row['repository'] == contract['repository'] and row['repositoryId'] == contract['repositoryId']
                and row['manifestSha256'] == contract['sourceDraftManifestSha256']
                and row['policySha256'] == contract['sourceDraftPolicySha256'], 'comparison binding')
    raw = packet['protected.commit']
    header = raw.partition(b'\n\n')[0].splitlines()
    require(sha(raw) == subject['rawCommitSha256'] and git_id(b'commit', raw) == subject['commit']
            and [v.decode() for v in header if v.startswith((b'tree ', b'parent '))] ==
            ['tree ' + subject['tree'], 'parent ' + subject['parent']], 'literal commit')
    trees = {}
    for key, pin in profile['treeRecords'].items():
        source = packet['tree-' + key + '.json']
        require(sha(source) == pin, 'tree record')
        t = decode(source)
        rows = t.pop('files')
        same(dict(t, rows=len(rows)), review['identity'][key], 'reviewed tree')
        require(tree_id(rows) == t['tree'], 'Git tree drift')
        trees[key] = rows
    ids = review['identity']
    require(ids['main']['parents'] == [ids['historical']['commit']] == [subject['parent']]
            and ids['main']['commit'] == subject['commit'] and ids['main']['tree'] == subject['tree']
            and ids['118']['commit'] == report['sameTreeDifferentHead'] == contract['originalDraft']
            and ids['118']['parents'] == [ids['113']['commit']] == [contract['application']]
            and trees['main'] == trees['118'] and len(trees['main']) == 268, 'parent distinction')
    draft = {n: {'mode':'100644', 'blob':r['blob']} for n, r in paths.items()}
    require(tree_id(trees['main'] | draft) == pr['commit']['tree'], 'unexpected draft tree')
    main = unpack(packet['source-main.zip'], source=True)
    prior = unpack(packet['source-historical.zip'], source=True)
    require(source_inventory(main, trees['main']) == subject['materializedInventorySha256'], 'checkout digest')
    prior_digest = source_inventory(prior, trees['historical'])
    require(len(prior) == 224 and prior.keys() < main.keys() and len(main.keys() - prior.keys()) == 44
            and sorted(n for n in prior if main[n] != prior[n]) == review['source']['edited']
            and len(review['source']['edited']) == 14, 'predecessor delta')
    app = trees['113']
    packet_paths = {n for n in trees['117'] if n.startswith(DRAFT)}
    integration = set(review['source']['integration'])
    require((len(app),len(packet_paths),len(integration)) == (225,37,6)
            and set(app) | packet_paths | integration == main.keys()
            and all(trees['main'][n] == app[n] for n in app)
            and all(trees['main'][n] == trees['117'][n] for n in packet_paths), 'application projection')
    return main, prior, prior_digest


def draft_policy(main, prior, contract, review):
    raw = main[DRAFT + 'employee-admission-policy-v1-draft.json']
    manifest_raw = main[INTEGRATION + 'integration-manifest-v1.json']
    require(sha(raw) == contract['sourceDraftPolicySha256']
            and sha(manifest_raw) == contract['sourceDraftManifestSha256'], 'old policy digest')
    p, m = decode(raw), decode(manifest_raw)
    a = decode(main[INTEGRATION + 'owner-adoption-v1.json'])
    closed(p['authority'])
    closed(m['grants'])
    same({k:p[k] for k in review['policy']}, review['policy'], 'policy fields')
    require(p['state'] == 'draft-review-only' and p['approval']['draftPreparationOnly'] is True
            and p['scope']['candidate'] == m['applicationSource'] == contract['application']
            and a['adoptedPolicyDraftSha256'] == m['reviewedPolicySha256'] == sha(raw)
            and a['reviewedPolicyHead'] == m['reviewedHead'] == review['identity']['117']['commit']
            and a['finalOwnerApproval'] is None and a['finalIndependentTechnicalAttestation'] is None
            and a['mergeAuthorized'] is False and a['genuineHumanGitHubApproval'] is False, 'draft authority')
    frozen = p['frozenOriginalGateRows']
    require(len({r['path'] for r in frozen}) == len(frozen) == 58 and len(m['additions']) == 5, 'frozen roster')
    for r in frozen + m['additions']:
        data = main[r['path']]
        require((sha(data), git_id(b'blob', data), len(data)) == (r['sha256'],r['blob'],r['bytes']),
                'immutable implementation')
    require(all(main[r['path']] == prior[r['path']] for r in frozen), 'original gate drift')
    require(len(p['reviewedProofImplementation']) == 10 and all(
        sha(main[DRAFT + n]) == h for n,h in p['reviewedProofImplementation'].items()), 'reviewed proof')
    return p


def historical_sources(history, prior, bindings, policy):
    evidence = history['source']
    require(set(evidence) == {'metadata','address','signature'}, 'baseline set')
    prepared = {}
    for lane, details in evidence.items():
        recorded = bindings['threeOriginalPreparationsPerHistoricalJob'][lane]
        original, overlay = details['inventory'], details['overlay']
        expected = {'metadata':(161,6,166), 'address':(173,4,177), 'signature':(183,4,187)}[lane]
        require((len(original), len(overlay), len(original | overlay)) == expected
                and tree_id(original) == details['tree'] and details['productionBytesUnchanged'] is True
                and recorded.get('baseCommit', recorded.get('baselineHead')) == details['gitCommit']
                and details['afterOverlay'] == recorded['sourcePaths'] == expected[2]
                and len(recorded['overlayPaths']) == len(overlay)
                and set(recorded['overlayPaths']) == set(overlay), 'historical preparation')
        for path, identity in overlay.items():
            require(path.startswith(SERVICE + 'Tests/'), 'non-test overlay')
            content = prior[path]
            if path.endswith('.csproj'):
                doc = b'    <GenerateDocumentationFile>true</GenerateDocumentationFile>\n'
                require(lane == 'metadata' and content.count(doc) == 1, 'historical test project')
                content = content.replace(doc, b'', 1)
            same(identity, {'bytes':len(content),'blob':git_id(b'blob',content),'sha256':sha(content)},
                 'predecessor overlay')
        project = SERVICE + 'Tests/' + SERVICE + 'Tests.csproj'
        source = (original | overlay)[project]
        require(source['blob'] == 'b39f14f5c601928a5b93ee68a5b432968697b7c1'
                and source['sha256'] == policy['historicalSecurityServicing']['testYamlDotNet']['preimageSha256']
                and details['servicedProject'] == history['servicing']['testYamlDotNet']['postimage'],
                'historical preimage')
        prepared[lane] = {k:details[k] for k in (
            'gitCommit','tree','gitInventorySHA256','originalFiles','overlay','afterOverlay',
            'preparedInventorySha256','servicedInventorySha256','productionBytesUnchanged')}
    same(history['servicing'], bindings['securityOverlays'], 'servicing evidence')
    for name, steps in history['servicing'].items():
        for state in ('preimage','postimage'):
            require(steps[state]['sha256'] == policy['historicalSecurityServicing'][name][state+'Sha256'],
                    'servicing drift')
    return prepared


def retained_graphs(packet, prior, bindings, policy, contract):
    graph = decode(packet['source-graph.json'])
    history = decode(packet['historical.json'])
    tools = decode(packet['toolchains.json'])
    for evidence in (graph, history, tools):
        closed(evidence['authority'])
        require(evidence['status'] == 'HOLD' and evidence['ownerApproval'] is None, 'graph authority')
    require(sha(packet['literal.json']) == graph['sourceReceiptSha256']
            and graph['methodSha256'] == sha(packet['pr124-METHOD.md.data'])
            and graph['policySha256'] == history['policySha256'] == contract['sourceDraftPolicySha256']
            and graph['nativeExecution'] is False and graph['actualRulesChecked'] is False
            and history['earlierGraphSha256'] == tools['priorGraphSHA256'] == sha(packet['source-graph.json']),
            'prior receipt linkage')
    roles = policy['toolchains']
    same(graph['requiredToolchains'], roles, 'toolchain pairing')
    same(history['toolchain'], roles['historical'], 'historical toolchain')
    require(tools['installed'] is False and tools['extracted'] is False and tools['SDKCommands'] == 0,
            'archive comparison is data only')
    sdks = {}
    for role, fields in roles.items():
        sdk = fields['sdk']
        entry = tools['artifacts'][sdk]
        release = entry['release']
        require(release['version'] == sdk and release['rid'] == 'linux-x64'
                and entry['sha512'] == release['sha512'] == graph['sdkInventory'][sdk]['catalogArchiveSha512']
                and entry['bytes'] == entry['counts']['archiveBytes']
                and release['runtime'] == graph['sdkInventory'][sdk]['runtime'], 'SDK provenance')
        sdks[role] = dict(fields, archiveSha256=entry['sha256'], archiveSha512=entry['sha512'],
                          archiveBytes=entry['bytes'], runtime=release['runtime'], rid=release['rid'],
                          rollForward='disable', allowPrerelease=False)
    require(sdks['historical']['sdk'] == '10.0.403' and sdks['current']['sdk'] == '11.0.100'
            and all(sdks['historical'][k] != sdks['current'][k] for k in (
                'dependencyRoot','serviceDefaults','compatibilityContracts','tfm')), 'toolchain isolation')
    prepared = historical_sources(history, prior, bindings, policy)
    reconstruction = history['packageReconstruction']
    require(history['nativeExecution'] is history['actualHistoricalRestore'] is history['nativeBaselineMaterialized'] is False
            and reconstruction['officialResolvedGraph'] is reconstruction['evidenceOfHistoricalPackageInstallation'] is False,
            'historical reconstruction cannot prove restore')
    earlier = reconstruction['packages']
    require(len(earlier) == reconstruction['packageCount'] == 140 and
            sum(p['memberCount'] for p in earlier.values()) == reconstruction['verifiedPackageMembers'] == 3733,
            'reconstructed package inventory')
    require(reconstruction['lanes'].keys() == prepared.keys(), 'reconstructed lanes')
    for lane, values in reconstruction['lanes'].items():
        projects = values['projected']
        require(set(projects) == set(values['inputs']) == set(PROJECTS) | {'Defaults','Contracts'}
                and {p for v in projects.values() for p in v['packageIds']} == earlier.keys(), 'historic project sets')
        prepared[lane]['projectGraphsSha256'] = sha(canonical(values))
    current = graph['protectedLocalGraph']
    packages = graph['packageEvidence']
    selected = {k:v for k,v in packages['entries'].items() if v['role'] == 'resolved'}
    require(packages['retainedPhysicalMemberCheck'] is packages['selectedPathsPresent'] is True
            and packages['graphTransferOrExecutionGranted'] is False and len(selected) == 155
            and set(current) == {SERVICE+p for p in PROJECTS} |
                {'Legacy.Maliev.ServiceDefaults', 'Legacy.Maliev.CompatibilityContracts'}, 'current package inventory')
    project_refs = {n+'/1.0.0' for n in current if n != SERVICE+'Tests'}
    identities = {i for v in current.values() for t in v['targets'].values() for i in t['identities']}
    require(identities == selected.keys() | project_refs and all(v['sdk'] == '11.0.100'
            and v['matchedPdbCount'] == 7 for v in graph['localBuilds'].values()), 'local build graph')
    shared = earlier.keys() & selected.keys()
    require(len(shared) == 72 and all(earlier[k]['archiveSha256'] == selected[k]['sha256']
            and earlier[k]['archiveSha512'] == base64.b64decode(selected[k]['zipSha512'],validate=True).hex()
            for k in shared), 'cross-graph archive identity')
    ordinary = graph['protectedOrdinary']
    require(ordinary['passed'] == 2419 and ordinary['requestedInstaller'] == '11.0.100'
            and ordinary['compilerMatches'] == '11.0.101' and ordinary['exactFocusedSdkDemonstrated'] is False
            and ordinary['hostedResolvedPackagesVerified'] is False, 'ordinary run scope')
    return {
        'toolchains':sdks, 'historicalCopies':prepared, 'servicing':history['servicing'],
        'priorGraphs':{
            'historical':{'kind':'reconstruction', 'restored':False,'packageCount':len(earlier),
                          'inventorySha256':sha(canonical(earlier))},
            'current':{'kind':'local-builds', 'hostedGraphKnown':False, 'packageCount':len(selected),
                       'inventorySha256':sha(canonical(selected)),
                       'projects':{p:v['normalized'] for p,v in current.items()}},
            'commonArchiveCount':len(shared), 'ordinary':ordinary}}


def scan_contract(packet, main, policy, review):
    scanner = review['scanner']
    raw = main['.gitleaksignore']
    fingerprints = raw.splitlines()
    same({k:scanner[k] for k in policy['scanner']}, policy['scanner'], 'scanner policy')
    require(scanner['fileBlob'] == git_id(b'blob', raw) and scanner['fileSha256'] == sha(raw)
            and len(fingerprints) == len(set(fingerprints)) == scanner['approvedCount'] == 13
            and scanner['newExceptionsAllowed'] is False, 'approved fingerprints')
    lines = [{'line':i,'sha256':sha(row)} for i,row in enumerate(fingerprints,1)]
    same(lines, scanner['fingerprintSha256ExcludingLf'], 'fingerprint identity')
    w = main['.github/workflows/employee-adopted-policy-v1-draft-integration.yml']
    for version, source in [('112',packet['112-workflow.source.txt']),('118',w)]:
        previous = scanner['historicalImplementations'][version]
        require(sha(source) == previous['workflowSha256'] and scanner['tool'].encode() in source
                and scanner['go'].encode() in source and all(source.decode().splitlines()[int(n)-1].strip() == cmd
                    for n,cmd in previous['commands'].items()), 'scanner implementation')
    return {'fingerprintFileSha256':sha(raw), 'orderedFingerprints':lines,
            'tool':scanner['tool'], 'go':scanner['go'], 'redactionPercent':100,
            'requireAuthorizedRefInventory':True, 'requireScannerBinaryDigest':True,
            'before':{'mode':'full-all-ref','exactApprovedSet':True,'exit':1,'count':13},
            'after':{'mode':'full-all-ref','exit':0,'count':0},
            'materialized':{'exceptions':0,'count':0,'exit':0,
                            'targets':['predecessor','each-serviced-baseline','current']}}


def check_census(raw, lane, stage, toolchain, expected, contract, version):
    # The raw process table and its admission summary must be paired, in order.
    rows = raw.splitlines()
    require(len(rows) == 2, 'guard cardinality')
    observed, receipt = map(decode, rows)
    processes = observed['processes']
    free = observed['physicalMemFreeKiB']
    require(observed['mode'] == 'process-census' and len(processes) == expected['processRows'] > 0
            and len({p['pid'] for p in processes}) == len(processes)
            and type(free) is int and free == expected['physicalMemFreeKiB'] >= contract['physicalMemFreeKiBMinimum'],
            'physical memory or process census')
    for process in processes:
        name = process['identity']
        require(type(process['pid']) is int and process['pid'] > 0 and isinstance(name, str) and name
                and name.lower() not in {'dotnet','msbuild','testhost','vbcscompiler'}
                and process['source'] in {'exe','kernel-status-Kthread=1','sudo-readlink-exe'}
                and (name == '[kernel-thread]') == (process['source'] == 'kernel-status-Kthread=1'), 'process identity')
    same(receipt['census'], {'physicalMemFreeKiB':free,'nativeProcesses':[],'unknownProcesses':[]},
         'census result mismatch')
    require(receipt['lane'] == lane and receipt['stage'] == stage == expected['stage']
            and receipt['sdk'] == toolchain['sdk'], 'guard phase')
    same(receipt['dependencyPins'], {'Legacy.Maliev.ServiceDefaults':toolchain['serviceDefaults'],
         'Legacy.Maliev.CompatibilityContracts':toolchain['compatibilityContracts']}, 'guard dependencies')
    closed(receipt['sealedGrants' if version == '112' else 'grants'], FLAGS if version == '118' else OLD_FLAGS)
    require(sha(raw) == expected['sha256'], 'guard digest')


def audited_projects(raw):
    names = re.findall(r'The given project `([^`]+)` has no vulnerable packages given the current sources\.',
                       raw.decode())
    require(sorted(names) == [SERVICE + p for p in PROJECTS], 'audit project coverage')
    return names


def check_old_job(members, record, review, policy, contract, bindings):
    version = record['pr']
    role = 'historical' if version == '112' else 'current'
    scope = '112' if version == '112' else '118'
    proof = decode(members['supplemental-historical-proof.json' if role == 'historical' else 'fresh-v4-current-proof.json'])
    lane = proof['lane']
    old = policy['toolchains'][role]
    closed(proof['sealedGrants'], FLAGS if version == '118' else OLD_FLAGS)
    require(proof['originalFocusedGateSatisfied'] is False and proof['runId'] == str(record['run'])
            and proof['runAttempt'] == str(record['attempt']) and proof['tfm'] == old['tfm']
            and members['sdk-version.txt'].decode().strip() == proof['sdk'] == old['sdk'], 'archived proof role')
    if version == '112':
        require(proof['oldSource'] == contract['subject']['parent'] and proof['priorHistoricalReused'] is False
                and proof['currentNet11EvidenceReused'] is False, 'historical reuse')
        for name, original in bindings['threeOriginalPreparationsPerHistoricalJob'].items():
            same(decode(members[name+'-original-preparation.json']), original, 'historical preparation receipt')
        for name, key in [('test','testYamlDotNet'),('dependency','bclCryptography')]:
            row = decode(members[name+'-security-overlay.json'])
            same({k:row[k] for k in ('preimage','postimage')}, bindings['securityOverlays'][key], 'overlay receipt')
    else:
        controls = decode(members['historical-controls.json'])
        if version == '118':
            require(proof['integratedHead'] == contract['originalDraft'] and proof['sourceRows'] == 268
                    and proof['applicationSource'] == contract['application'] and proof['finalOwnerApproval'] is None
                    and proof['integrationManifestSha256'] == contract['sourceDraftManifestSha256']
                    and proof['policySha256'] == contract['sourceDraftPolicySha256'], 'integrated role')
            controls = controls['historicalControls']
        else:
            require(version == '116' and proof['candidate'] == contract['application']
                    and proof['sourceRows'] == 225, 'application role')
        summary = controls['phaseControls']
        key = 'historicalSourceControls' if lane == 'pagination' else 'historicalParserControls'
        require(controls['lane'] == lane and summary['nativeExecuted'] is False
                and summary[key] == contract['controls'][lane], 'archived control summary')
    same(decode(members['secret-scan-scope.json']),
         review['scanner']['historicalImplementations'][scope]['oldReceipt'], 'scanner scope receipt')
    require(audited_projects(members['audit.log']) == record['projectsAudited'], 'archived project order')
    build = members['build.log']
    require(b'Build succeeded.' in build and b'0 Warning(s)' in build and b'0 Error(s)' in build
            and not re.search(rb'\b[1-9]\d* (?:Warning|Error)\(s\)', build), 'archived Release build')
    expected = contract['phases'][role][lane]
    receipts = proof[role+'Receipts']
    require(set(receipts) == set(expected) and {n for n in members if n.endswith('.trx')} ==
            {p+'/'+p+'.trx' for p in expected}, 'old phase roster')
    guards = {g['stage']:g for g in record['guards']}
    require(len(guards) == len(record['guards']) == len(expected)+5 and set(guards) ==
            {'pre-sdk','restore','build','audit','final'} | {'test-'+p for p in expected}, 'guard matrix')
    for stage, guard in guards.items():
        prefix = 'sdk' if stage == 'pre-sdk' and version == '112' else stage
        check_census(members[prefix+'-guard.jsonl'], lane, stage, old, guard, contract, version)
    for phase, row in receipts.items():
        identity = '/'.join((role,lane,phase))
        facts = record['phases'][identity]
        specification = review['phases'][identity]
        raw = members[phase+'/'+phase+'.trx']
        require(0 < len(raw) <= 4 * MIB and sha(raw) == facts['trxSha256'] and facts['measured'] is True,
                'prior phase digest')
        same({k:row[k] for k in facts}, facts, 'archived parser comparison')
        closed({k:row[k] for k in OLD_FLAGS}, OLD_FLAGS)
        for key in ('passed','failed','selected','categories','baselineFailureNoticesJoined'):
            same(row[key], specification[key], 'old outcome classification')
        if role == 'historical':
            require(members[phase+'-exit-code.txt'].decode().strip() == str(specification['exit']),
                    'baseline native exit')


def recorded_actions(packet, policy, contract, review, bindings):
    replay = decode(packet['replay.json'])
    closed(replay['authority'])
    require(replay['ownerApproval'] is None and replay['acceptance'] == 'HOLD' and replay['treeMatches'] is True
            and replay['commitMatches'] is False and replay['main'] == contract['subject']['commit']
            and replay['integratedPrHead'] == contract['originalDraft'], 'prior disposition')
    raw = unpack(packet['actions.zip'])
    same({'archive/'+name:sha(v) for name,v in raw.items()},
         {n:d for n,d in replay['readbackSHA256'].items() if n.startswith('archive/')}, 'Actions metadata')
    actions = {n:decode(data) for n,data in raw.items()}
    for identity in policy['runs']:
        entry = actions['runs-'+str(identity['id'])+'.json']
        same(entry, bindings['oldPolicyRuns'][identity['role']], 'workflow provenance')
        require(entry['status'] == 'completed' and entry['conclusion'] == 'success'
                and entry['head_sha'] == identity['head'] and entry['workflow_id'] == identity['workflowId']
                and entry['path'] == identity['path'] and entry['run_attempt'] == identity['attempt']
                and entry['event'] == 'pull_request', 'old run identity')
    for run, row in bindings['laterObservations'].items():
        same(actions['runs-'+run+'.json'], row, 'later observation')
    records = review['priorArtifacts']
    require(len(records) == len(bindings['archivedEnvelopes']) == 11
            and len(replay['verifiedZipFiles']) == 15, 'archive roster')
    blocked = {str(r['artifact']):r for r in replay['mainOriginalFailures']}
    require(len(blocked) == len(replay['mainOriginalFailures']) == 3, 'original failures')
    archived = []
    parser_replay = None
    for number, evidence in replay['verifiedZipFiles'].items():
        meta = actions['artifacts-'+number+'.json']
        run = actions['runs-'+str(evidence['run'])+'.json']
        job = actions['jobs-'+str(evidence['job'])+'.json']
        blob = packet['artifact-'+number+'.zip']
        require(meta['id'] == int(number) and meta['expired'] is False
                and meta['digest'] == 'sha256:'+sha(blob) == 'sha256:'+evidence['sha256']
                and len(blob) == meta['size_in_bytes'] == evidence['size'], 'archived bytes')
        require(job['id'] == evidence['job'] and job['run_id'] == run['id'] == meta['workflow_run']['id']
                and job['head_sha'] == run['head_sha'] == meta['workflow_run']['head_sha'] == evidence['head']
                and job['conclusion'] == run['conclusion'] == evidence['conclusion']
                and job['run_attempt'] == run['run_attempt'] == 1 and job['status'] == run['status'] == 'completed'
                and run['repository']['id'] == meta['workflow_run']['repository_id'] == contract['repositoryId'],
                'job provenance')
        contents = unpack(blob)
        same({n:sha(v) for n,v in contents.items()}, evidence['memberSHA256'], 'archive members')
        if number in blocked:
            failure = blocked[number]
            require(run['conclusion'] == 'failure' and run['head_sha'] == replay['main']
                    and failure['job'] == job['id'] and failure['nativeStarted'] is False
                    and failure['trxCount'] == 0 and not any(n.endswith('.trx') for n in contents),
                    'original failed attempt')
        elif number in records:
            r = records[number]
            require(r['job'] == job['id'] and r['run'] == run['id'] and r['attempt'] == run['run_attempt']
                    and r['path'] == run['path'] and r['workflow'] == run['workflow_id']
                    and r['name'] == job['name'] and r['digest'] == sha(blob)
                    and run['head_sha'] == r['head'] == review['identity'][r['pr']]['commit']
                    and run['conclusion'] == 'success', 'reviewed archive')
            check_old_job(contents, r, review, policy, contract, bindings)
            for key, facts in r['phases'].items():
                role, lane, phase = key.split('/')
                archived.append({'role':'fresh-integrated' if r['pr']=='118' else role,
                                 'phase':phase,'lane':lane,'rawSha256':facts['trxSha256'],
                                 'passed':facts['passed'],'classifiedFailures':facts['failed'],
                                 'categories':facts['categories'],'originalNamedParserReplayed':True})
        else:
            require(number == '17721446349' and parser_replay is None, 'unrecognized archive')
            [only] = contents.values()
            parser_replay = decode(only)
            closed(parser_replay['grants'])
            require(parser_replay['ownerApproval'] is None and parser_replay['allOriginalGateRows'] == 58
                    and parser_replay['sourceCheckouts'] == [contract['subject']['parent'], contract['originalDraft']],
                    'replay scope')
    same(sorted(archived,key=canonical), sorted(replay['archivedPhaseDetails'],key=canonical), 'phase binding')
    require(len(archived) == len({r['rawSha256'] for r in archived}) == 15 and parser_replay is not None,
            'prior result identities')
    subset = [{k:v for k,v in row.items() if k != 'categories'} for row in archived if row['role'] != 'current']
    same(sorted(subset,key=canonical), sorted(parser_replay['phaseResults'],key=canonical), 'prior parser replay')
    denied = {p[k] for p in review['phases'].values() for k in ('oldPlanTrxSha256','v4TrxSha256')}
    denied.update(r['rawSha256'] for r in archived)
    require(len(denied) == 30 and denied == review['rejectFreshTrxSha256'].keys(), 'replay exclusions')
    return {'excludedPriorTrxSha256':sorted(denied), 'originalFailureJobs':sorted(r['job'] for r in blocked.values()),
            'archivedDigestByArtifact':{k:v['sha256'] for k,v in replay['verifiedZipFiles'].items()},
            'evidenceRole':'historical-only', 'newPhaseResults':[]}


def review_controls(packet, main, review, bindings, contract):
    controls = review['controls']
    same(controls['invocations'], contract['controls'], 'suite counts')
    suites = controls['suites']
    cases = controls['declaredCases']
    hashes = {}
    for name, suite in suites.items():
        source = main[suite['file']]
        require(sha(source) == suite['sha256'], 'suite digest')
        lines = source.splitlines(keepends=True)
        direct = suite['direct']
        require(len(direct) == len(set(direct)) and set(direct) ==
                {n for n, row in cases.items() if row['path'] == suite['file']}, 'suite identity')
        for identifier in direct:
            row = cases[identifier]
            body = b''.join(lines[row['start']-1:row['end']])
            require(sha(body) == row['sha256'] and ('def '+identifier.split('.')[-1]+'(').encode() in body,
                    'control declaration drift')
        imports = suite['imports']
        require(len(imports) == int(name in ('metadata','pagination')), 'imported controls')
        for item in imports:
            require(item['fromSuite'] == 'dependency' and item['import'] == 'DependencyProfileControls'
                    and lines[item['line']-1].strip() == b'from test_employee_dependency_profile import DependencyProfileControls',
                    'control import')
        required = direct + (suites['dependency']['direct'] if imports else [])
        require(len(required) == suite['invocations'] == contract['controls'].get(name,suite['invocations']),
                'suite invocations')
        hashes[name] = {'invocations':len(required),'declarationsSha256':sha(canonical(sorted(required))),
                        'file':suite['file'],'sha256':suite['sha256']}
    require(sum(len(suites[k]['direct']) for k in contract['controls']) == 212
            and sum(r['invocations'] for n,r in hashes.items() if n in contract['controls']) == 264
            and hashes['test_integrated_policy_v1']['invocations'] == 4
            and hashes['test_employee_admission_policy_v1_draft']['invocations'] == 10, 'control coverage')
    old_files = decode(packet['tree-112.json'])
    require(old_files['commit'] == review['identity']['112']['commit'], 'historical controller head')
    extras = bindings['historicalServicingControls']
    for path, row in extras.items():
        source = packet['112-'+Path(path).stem+'.source.txt']
        require(sha(source) == row['sha256'] and git_id(b'blob',source) == old_files['files'][path]['blob']
                and Path(path).name in packet['112-workflow.source.txt'].decode().splitlines()[row['workflowLine']-1],
                'servicing controls')
    for path, row in review['historicalAdapters'].items():
        data = packet[row['file']]
        require(sha(data) == row['sha256'] and git_id(b'blob',data) == old_files['files'][path]['blob'],
                'historical adapter')
    require(sorted(len(v['tests']) for v in extras.values()) == [2,4], 'historical negative controls')
    return {'suites':hashes, 'declarationsSha256':sha(canonical(cases)), 'distinctOriginalCases':212,
            'servicingPerHistoricalJob':extras, 'phaseInvocations':238, 'standaloneDependencyInvocations':26,
            'draftPolicyCases':10,'draftIntegrationCasesPerJob':4,'sourceComparisonCases':12,
            'runStatus':'unmeasured'}


def original_contexts(packet, main, review, contract, earlier):
    state = decode(packet['observed.json'])
    workflows = decode(packet['workflows.json'])['workflows']
    branch = state['main']['observation']
    shas = contract['subject']
    require(branch['protected'] is True and branch['head'] == shas['commit'] and branch['tree'] == shas['tree']
            and branch['parents'] == [shas['parent']], 'recorded main')
    gate = branch['summary']['required_status_checks']
    same(gate['checks'], [contract['originalRequiredContext']], 'required app or context')
    require(gate['enforcement_level'] == 'everyone' and state['classic']['status'] == 403
            and state['effective']['observation'] == state['rulesets']['observation'] == [], 'rule readback')
    checks = state['main-checks']['observation']['rows']
    same(review['sightings']['checks'], checks, 'check readback')
    require(all(r['head_sha'] == shas['commit'] for r in checks)
            and sorted(r['id'] for r in checks if r['conclusion']=='failure') == earlier['originalFailureJobs']
            and any(r['id'] == 159074749647 and r['app'] == 15368 and r['name'] == 'validate / validate'
                    and r['conclusion'] == 'success' for r in checks), 'original checks')
    prior = state['124-checks']['observation']['rows']
    require(len(prior) == 1 and prior[0]['app'] == 46505 and prior[0]['conclusion'] == 'success'
            and prior[0]['head_sha'] == contract['sourceComparison']['sha'], 'source-only provider check')
    contexts = {}
    for lane, item in review['workflows'].items():
        flow = workflows[Path(item['path']).name]
        raw = main[item['path']]
        lines = raw.decode().splitlines()
        require(item['workflowId'] == contract['originalWorkflows'][lane] == flow['id']
                and flow['state']=='active' and flow['path']==item['path']
                and lines[item['jobStart']-1].strip() == item['job']+':'
                and lines[item['jobStart']].strip() == 'name: '+item['name']
                and item['pullRequest'] == ['main','develop','staging']
                and item['push'] == ([] if lane=='pagination' else ['main']), 'workflow identity')
        for row in item['originalSuites']:
            suite = row['suite']
            require(row['invocations'] == contract['controls'][suite]
                    and review['controls']['suites'][suite]['file'] in lines[row['line']-1], 'job control')
        contexts[lane] = {k:item[k] for k in ('workflowId','path','name','job','pullRequest','push','originalSuites')}
        contexts[lane]['sha256'] = sha(raw)
    totals = {event:sum(r['invocations'] for v in contexts.values() if v[event] for r in v['originalSuites'])
              for event in ('push','pullRequest')}
    require(totals == {'push':238,'pullRequest':290}, 'trigger coverage')
    return {'focused':contexts, 'referenceInvocations':totals, 'original':contract['originalWorkflows'],
            'observedUTC':state['main']['observed'], 'recordedRequiredContext':gate['checks'][0],
            'classicReadback':'unavailable', 'liveReadbackRequired':True, 'equivalenceApproved':False,
            'originalFailuresPreserved':True}


def tracks(main, review, contract, policy, graphs):
    result = {}
    for role, lanes in contract['phases'].items():
        jobs = {}
        historical = role == 'historical'
        for lane, names in lanes.items():
            spec = review['workflows'][lane]
            flow = main[spec['path']].decode().splitlines()
            stages = ['pre-sdk','restore','build','audit', *['test-'+p for p in names], 'final']
            job = {'entry':spec['entry'], 'parserChain':spec['parserChain'], 'separateParserProcesses':True,
                   'stages':stages, 'cleanupReceiptRequired':True, 'phases':[]}
            if historical:
                base = graphs['historicalCopies'][lane]
                require(base['gitCommit'] == spec['historical']['baseline']
                        and base['afterOverlay'] == spec['historical']['paths'], 'old baseline identity')
                job.update(prepareAllThree=True, baseline=base, controlsBeforeOverlay=4,
                           dependencyControlsBeforeServicing=2, verifyServicedStateBeforeInverse=True,
                           originalFinalSourceAfterInverse=True)
            else:
                job.update(subject=contract['subject'], laneControls=contract['controls'][lane],
                           separateReadOnlySource=True, onlyGeneratedRootsDuringBuild=GENERATED)
            for phase in names:
                key = '/'.join((role,lane,phase))
                entry = review['phases'][key]
                required = policy['historicalArtifacts' if historical else 'freshCurrentArtifacts'][lane]
                digest, passed, failed, categories = required['phases'][phase]
                require(entry['oldPolicyTrxSha256'] == digest and entry['oldPolicyArtifact'] == required['artifact']
                        and entry['selected'] == passed+failed and entry['passed'] == passed
                        and entry['failed'] == failed == sum(categories.values()) == entry['baselineFailureNoticesJoined']
                        and entry['categories'] == categories and entry['exit'] == int(failed>0)
                        and (failed == 0 or historical and phase == 'baseline'), 'phase outcomes')
                command = flow[entry['sourceLine']-1]
                verify = flow[entry['parserLine']-1]
                parser = entry['parser']
                require(re.findall(r'--filter "([^"]+)"',command) == [entry['filter']]
                        and ' -c Release --no-build --no-restore ' in command
                        and ' '+str(entry['nativeTimeoutSeconds'])+'s dotnet test ' in command
                        and parser == spec['entry'] and parser+' verify' in verify
                        and (lane == 'pagination' or 'verify '+phase+' ' in verify)
                        and sha(main[parser]) == review['parserSource'][parser]['sha256']
                        and entry['roster'] == spec['roster']['path']
                        and sha(main[entry['roster']]) == spec['roster']['sha256'], 'filter or parser changed')
                item = {k:v for k,v in entry.items() if not k.startswith(('old','v4'))}
                item.update(identity=key, parserSha256=sha(main[parser]), rosterSha256=spec['roster']['sha256'],
                            measuredResult=None)
                job['phases'].append(item)
            jobs[lane] = job
        all_phases = [row for job in jobs.values() for row in job['phases']]
        counts = (len(all_phases),sum(r['passed'] for r in all_phases),sum(r['failed'] for r in all_phases))
        require(counts == ((5,834,194) if historical else (5,1705,0)), 'track totals')
        result[role] = {'jobs':jobs,'requiredPasses':counts[1],'requiredClassifiedFailures':counts[2],
                        'guardPairsBeforeCleanup':sum(len(j['stages']) for j in jobs.values()),
                        'toolchain':graphs['toolchains'][role], 'freshExecutionRecorded':False}
    require(len(review['phases']) == 10 and set(result) == {'historical','current'}, 'two contracts')
    return result


def project(packet, contract):
    closed(contract['authority'])
    review = decode(packet['method.json'])
    bindings = decode(packet['bindings.json'])
    require(bindings['methodMapSha256'] == sha(packet['method.json']), 'review map')
    main, prior, earlier_digest = comparison(packet, contract, review)
    policy = draft_policy(main, prior, contract, review)
    graphs = retained_graphs(packet, prior, bindings, policy, contract)
    scanner = scan_contract(packet, main, policy, review)
    earlier = recorded_actions(packet, policy, contract, review, bindings)
    return {
        'schema':'employee-focus-projection-v2', 'repository':contract['repository'],
        'repositoryId':contract['repositoryId'], 'subject':contract['subject'],
        'sourceComparison':contract['sourceComparison'], 'predecessorInventorySha256':earlier_digest,
        'application':contract['application'], 'originalDraft':contract['originalDraft'],
        'retainedDraftPolicySha256':contract['sourceDraftPolicySha256'],
        'retainedDraftManifestSha256':contract['sourceDraftManifestSha256'],
        'packetIndexSha256':contract['packetIndexSha256'], 'comparisonReceiptSha256':sha(packet['literal.json']),
        'reviewMapSha256':sha(packet['method.json']), 'reviewedBindingsSha256':sha(packet['bindings.json']),
        'methodAddendumSha256':sha(packet['join.txt']), 'findingsSha256':sha(packet['findings.txt']),
        'originalToolSources':{n:r['sha256'] for n,r in review['parserSource'].items()},
        'historicalToolSources':{n:r['sha256'] for n,r in review['historicalAdapters'].items()},
        'historicalWorkflowSha256':sha(packet['112-workflow.source.txt']),
        'sourceFrozenRows':58, 'priorGraphs':graphs['priorGraphs'], 'historicalServicing':graphs['servicing'],
        'tracks':tracks(main,review,contract,policy,graphs), 'retained':earlier, 'scanner':scanner,
        'controls':review_controls(packet, main, review, bindings, contract),
        'contexts':original_contexts(packet, main, review, contract, earlier),
        'custody':{'physicalMemFreeKiBMinimum':contract['physicalMemFreeKiBMinimum'],
                   'nativeProcesses':0,'unknownProcesses':0,'rowsPerStage':['process-census','matching-guard'],
                   'finalAfterCleanupRequired':True, 'approvedRunner':None},
        'requirements':contract['execution'], 'authority':contract['authority'],
        'currentDistinctNamedCases':1586, 'repeatedMetadataReaderCases':119,
        'originalGateSatisfied':False, 'newPolicyDigest':None, 'validationAuthorization':None,
        'independentAcceptance':None, 'finalOwnerApproval':None}


# A changed projection requires a separate review. Neither this pin nor a matching receipt grants permission.
PROJECTION = '75def5cc32952686156eeda623d871b00a4985a314bdf13c0b6045f5ac6958c3'


def read_file(path, cap):
    fd = directory(path.parent)
    try:
        return read_member(fd, path.name, cap)
    finally:
        os.close(fd)


def preflight(root):
    own = Path(__file__)
    config = own.with_name('contract.json')
    raw = read_file(config, 32768)
    require(sha(raw) == CONTRACT, 'contract changed')
    contract = decode(raw)
    fd = directory(root)
    try:
        packet = read_packet(fd, contract)
        plan = project(packet, contract)
        require(sha(canonical(plan)) == PROJECTION, 'execution projection changed')
        end = directory(root)
        try:
            require(os.path.samestat(os.fstat(fd), os.fstat(end))
                    and read_packet(end, contract) == packet, 'inputs changed')
        finally:
            os.close(end)
        require(read_file(config, 32768) == raw, 'contract replaced')
    finally:
        os.close(fd)
    return {'schema':'employee-evidence-review-v2', 'status':'HOLD',
            'scope':'retained evidence only', 'contractSha256':CONTRACT,
            'readerSha256':sha(read_file(own, 128 * 1024)), 'executionProjectionSha256':PROJECTION,
            'executionProjection':plan, 'liveRulesChecked':False,'nativeExecution':False,
            'ownerApproval':None, 'authority':contract['authority']}


def check_receipt(expected, raw):
    supplied = decode(raw)
    closed(supplied['authority'])
    closed(supplied['executionProjection']['authority'])
    require(raw == canonical(supplied)+b'\n' and supplied['status'] == 'HOLD'
            and sha(canonical(supplied['executionProjection'])) == PROJECTION, 'receipt changed')
    same(supplied,expected,'evidence changed')


def run(args):
    try:
        require(len(args) in (1,2), 'expected an evidence directory and optional receipt')
        receipt = preflight(args[0])
        if len(args) == 2:
            check_receipt(receipt, read_file(Path(args[1]), 128 * 1024))
        return 2, receipt
    except Exception as error:
        reason = str(error) if isinstance(error, Invalid) else 'invalid or inaccessible evidence'
        return 1, {'schema':'employee-evidence-review-v2','status':'INVALID','reason':reason,
                   'ownerApproval':None, 'authority':dict.fromkeys(FLAGS,False)}


if __name__ == '__main__':
    status, result = run(sys.argv[1:])
    sys.stdout.buffer.write(canonical(result)+b'\n')
    sys.exit(status)
