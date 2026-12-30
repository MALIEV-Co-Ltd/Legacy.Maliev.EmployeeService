"""Read only the reviewed Employee request, public source archives and exact peer exports."""
from dataclasses import dataclass
import io
import os
from pathlib import Path, PurePosixPath
import stat
import zipfile

from tools.EmployeeProtectedReceiptV2 import preflight as p
from tools.EmployeeQualificationV1 import request as compiler
from .material_files import digest, inspect, relative

LANES = ('metadata', 'address', 'signature')
DEFAULTS = 'Legacy.Maliev.ServiceDefaults'
CONTRACTS = 'Legacy.Maliev.CompatibilityContracts'
PROJECT = p.SERVICE + 'Tests/' + p.SERVICE + 'Tests.csproj'
BCL = DEFAULTS + '/src/' + DEFAULTS + '/' + DEFAULTS + '.csproj'
DOC = b'    <GenerateDocumentationFile>true</GenerateDocumentationFile>\n'
YAML_OLD = b'<PackageReference Include="YamlDotNet" Version="16.3.0" />'
YAML_NEW = b'<PackageReference Include="YamlDotNet" Version="18.1.2" />'
JWT = b'    <PackageReference Include="System.IdentityModel.Tokens.Jwt" Version="8.23.0" />\n'
CRYPTO = b'    <PackageReference Include="Microsoft.Bcl.Cryptography" Version="10.0.16" />\n'
SERVICE_EDITS = ((PROJECT, YAML_OLD, YAML_NEW, 'testYamlDotNet'), (BCL, JWT, JWT + CRYPTO, 'bclCryptography'))


def identity(raw):
    return dict(bytes=len(raw), sha256=p.sha(raw), blob=p.git_id(b'blob', raw))


def canonical(raw, crlf):
    if not crlf:
        return raw
    lf = raw.replace(b'\r\n', b'\n')
    p.require(lf != raw and lf.replace(b'\n', b'\r\n') == raw, 'checkout representation')
    return lf


def history_digest(contents, contract):
    return digest({n:identity(canonical(raw, n in contract['checkoutExceptions'])) for n, raw in contents.items()})


def service(raw, edit, contract, *, inverse=False):
    _, old, new, key = edit
    before, after = (new, old) if inverse else (old, new)
    pre, post = ('postimage', 'preimage') if inverse else ('preimage', 'postimage')
    p.require(identity(raw) == contract[key][pre] and raw.count(before) == 1, 'reviewed servicing preimage')
    result = raw.replace(before, after, 1)
    p.require(identity(result) == contract[key][post], 'exact servicing postimage')
    return result


def _unpack(raw, contract):
    commit = contract['gitCommit']
    parent = 'Legacy.Maliev.EmployeeService-' + commit + '/'
    inventory = contract['inventory']
    p.require(p.sha(raw) == contract['archiveSHA256'] and digest(inventory) == contract['gitInventorySHA256']
              and p.tree_id(inventory) == contract['tree'], 'historical archive and tree')
    expected_dirs = {parent} | {parent + d.as_posix() + '/' for name in inventory
                               for d in PurePosixPath(name).parents if d.parts}
    expected = expected_dirs | {parent + n for n in inventory}
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        names = archive.namelist()
        p.require(archive.comment.decode('ascii') == commit and len(names) == len(expected) and
                  set(names) == expected, 'historical ZIP set')
        files = {}
        for row in archive.infolist():
            p.require(row.filename == row.orig_filename and not row.flag_bits & 1 and
                      not stat.S_ISLNK(row.external_attr >> 16), 'historical ZIP member')
            if row.is_dir():
                p.require(row.file_size == 0, 'directory payload')
                continue
            name = relative(row.filename.removeprefix(parent))
            p.require(0 < row.file_size <= p.MIB, 'historical source bound')
            content = archive.read(row)
            git_bytes = canonical(content, name in contract['checkoutExceptions'])
            p.same(dict(identity(git_bytes), mode='100644', checkoutSha256=p.sha(content)),
                   inventory[name], 'historical path binding')
            files[name] = content
    p.require(len(files) == contract['originalFiles'], 'historical original files')
    return files


def _historical(exports, original, history):
    contract = history['servicing']
    snapshots = {}
    for lane in LANES:
        details = history['source'][lane]
        files = _unpack(exports[lane + '.public-data.zip'], details)
        overlays = {}
        for key, expected in details['overlay'].items():
            p.require(key.startswith(p.SERVICE + 'Tests/'), 'test-only overlay')
            value = original[key]
            if key == PROJECT:
                p.require(lane == 'metadata' and value.count(DOC) == 1, 'metadata-only documentation exception')
                value = value.replace(DOC, b'', 1)
            p.same(identity(value), expected, 'overlay bytes')
            overlays[key] = value
        prepared = files | overlays
        p.require(len(prepared) == details['afterOverlay'] and
                  history_digest(prepared, details) == details['preparedInventorySha256'], 'all prepared paths')
        changed = service(prepared[PROJECT], SERVICE_EDITS[0], contract)
        p.require(history_digest(prepared | {PROJECT:changed}, details) == details['servicedInventorySha256'],
                  'test servicing inventory')
        snapshots[lane] = (files, prepared)
    return snapshots


def _peers(exports, profile, anchors):
    names = {'historicalDefaults':132, 'historicalContracts':19, 'currentDefaults':194, 'currentContracts':33}
    files = {key + '/' + n for key in names for n in profile['sources'][key]['files']}
    raw, _, _ = inspect(exports, files, immutable=True)
    packets = {'historical':{}, 'current':{}}
    for key, count in names.items():
        section = profile['sources'][key]
        anchor = anchors[key]
        p.require(section['commit'] == anchor['commit'] and len(section['files']) == anchor['files'] == count,
                  'peer source')
        role = 'historical' if key.startswith('historical') else 'current'
        repository = DEFAULTS if key.endswith('Defaults') else CONTRACTS
        rows = {}
        for name, (blob, form) in section['files'].items():
            source_key = key + '/' + name
            file = raw[source_key]
            p.require(form in ('raw', 'crlf') and p.sha(file) == profile['files']['src/' + source_key],
                      'peer checkout')
            data = canonical(file, form == 'crlf')
            p.require(p.git_id(b'blob', data) == blob, 'peer index identity')
            rows[name] = dict(mode='100644', size=len(data), blob=blob)
            packets[role][repository + '/' + name] = file
        p.require(p.tree_id(rows) == section['tree'] == anchor['tree']
                  and digest(rows) == anchor['ledger'], 'peer ledger')
    return packets


def _controls(packet, main):
    # These are the four #112 originals plus the entire imported module closure.
    old = p.decode(packet['tree-112.json'])['files']
    subset = {'qualify_historical_bcl_serviced_baseline.py':packet['112-parser.source.txt'],
              'qualify_historical_serviced_baseline.py':packet['112-common.source.txt']}
    for key in ('test_historical_bcl_servicing', 'test_historical_servicing_overlay'):
        subset[key + '.py'] = packet['112-' + key + '.source.txt']
    for key in ('qualify_pagination_candidate.py', 'employee_net11_successor_v3.py',
                'reviewed_pins.py', 'verify_focused_native_review_plan.py'):
        subset[key] = main[p.DRAFT + key]
    for name, data in subset.items():
        row = old[p.DRAFT + name]
        p.require(row['mode'] == '100644' and p.git_id(b'blob', data) == row['blob'] and
                  row['size'] == len(data), 'historical control import')
    return subset


@dataclass(frozen=True)
class MaterialInputs:
    predecessor: dict
    current: dict
    peers: dict
    historical: dict
    controls: dict
    history: dict
    service: dict
    anchors: dict
    selectors: dict
    roster: dict
    input_digest: str


def sources(*, request, packet, hold, profile, public, peers):
    """Authenticate every input before exposing any mutable source tree."""
    # Four private literal request bodies from the reviewed 294-file controller export.
    p.require(type(request) is dict and digest(request) in {
        '739b9152fdb7866111a768b10db75c978e2581c4420fc226399e4338a0269e28',
        '731fe787f9a4b7334ebb5b6a1e08b2b71d41b829502725c2dcf26d83d89e9f84',
        'ac452944f1b6455faeb63f59762aeb202b1dc8d1ce4469c1d902461b373bd286',
        '81ca1e1a7d91738d3776e07b7ae4d3bf72d46a2ba98338c183d46a5efd5cf034'},
        'reviewed request bytes')
    p.require(type(profile) is bytes and type(hold) is bytes and p.sha(hold) == compiler.HOLD,
              'original request evidence')
    p.check_receipt(p.preflight(packet), hold)
    config = p.read_file(Path(p.__file__).with_name('contract.json'), 32768)
    p.require(p.sha(config) == p.CONTRACT, 'retained packet contract')
    root = p.directory(packet)
    try:
        raw = p.read_packet(root, p.decode(config))
    finally:
        os.close(root)
    data = p.decode(hold)['executionProjection']
    review = p.decode(raw['method.json'])
    main = p.unpack(raw['source-main.zip'], source=True)
    original = p.unpack(raw['source-historical.zip'], source=True)
    source = compiler.source_contract(raw, data, review, main)
    build = compiler.build_contract(raw, data, main)
    p.same(request['source'], source, 'complete protected source and original contradictions')
    p.same(request['dependencies'], build, 'SDK and dependency selection')
    p.closed(request['authority'])
    p.require(request['status'] == 'HOLD' and request['validationAuthorization'] is None and
              request['executionEvent'] is None and request['originalGateSatisfied'] is False,
              'non-activating request only')
    ref = request['selectedPlan']['reference']
    plan = compiler.runner.select_plan(compiler.runner.job_plan(hold, raw['method.json']), ref['event'], ref['branch'])
    p.same(request['selectedPlan'], plan, 'original jobs')
    p.require(request['selectedPlanSha256'] == digest(plan), 'job plan identity')
    history = p.decode(raw['historical.json'])
    public_files, _, _ = inspect(public, {lane + '.public-data.zip' for lane in LANES}, immutable=True)
    snapshots = _historical(public_files, original, history)
    graph = p.decode(raw['source-graph.json'])
    p.require(p.sha(profile) == graph['profileSha256'], 'peer inventory profile')
    dependencies = _peers(peers, p.decode(profile), graph['sourceInputs'])
    edits = data['historicalServicing']
    service(dependencies['historical'][BCL], SERVICE_EDITS[1], edits)
    selectors = {role:item['selectorLine'].encode() for role, item in build['profiles'].items()}
    binding = digest(dict(contract=p.CONTRACT, hold=p.sha(hold), peerProfile=p.sha(profile),
                          source=digest(source), historic=p.sha(raw['historical.json']), plan=digest(plan)))
    return MaterialInputs(original, main, dependencies, snapshots, _controls(raw, main), history['source'],
                          edits, graph['sourceInputs'], selectors, plan['jobs'], binding)
