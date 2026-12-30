"""Cross-bind each host-side SDK observation to the original independent process receipt."""
from dataclasses import dataclass, fields, is_dataclass
from pathlib import Path
import os
import re

from tools.EmployeeExecutionV1.budget import canonical, digest, require
from tools.EmployeeProtectedReceiptV2 import preflight as p
from .catalog import essentials, member
from .configuration import config_paths
from .signing import SignatureRecord
from tools.EmployeeExecutionV1.worker_evidence import PROJECTS


@dataclass(frozen=True)
class SourcePolicy:
    prior_assets: Path
    policy_sha256: str
    sdk_custody_sha256: str
    source_policy_sha256: str
    signing_policy_sha256: str


@dataclass(frozen=True)
class LoadedFile:
    """One externally observed image in the selected SDK root, including managed assembly loads."""
    pid: int
    birth_ticks: int
    path: Path
    image: tuple[int, int]
    sha256: str


@dataclass(frozen=True)
class SdkObservation:
    process_receipt: bytes
    files: tuple[LoadedFile, ...]
    configurations: tuple[tuple[Path, str], ...]
    signing: tuple[SignatureRecord, ...]
    machine_sha256: str
    imports_sha256: str
    source_policy_sha256: str
    sdk_custody_sha256: str


def _sha(*items):
    require(all(type(v) is str and re.fullmatch('[0-9a-f]{64}',v) and int(v,16) for v in items),
            'independent provenance reference required')


def _plain(value):
    if isinstance(value, Path):
        return str(value)
    if type(value) is bytes:
        return dict(bytes=len(value),sha256=digest(value))
    if type(value) is tuple:
        return [_plain(v) for v in value]
    if is_dataclass(value):
        return {field.name:_plain(getattr(value,field.name)) for field in fields(value)}
    require(value is None or type(value) in (int,str), 'unexpected evidence field')
    return value


def sdk_configuration_digest(observation):
    """Compute for Observation.configuration_sha256 prior to durable retention. No receipt self-reference."""
    require(type(observation) is SdkObservation and type(observation.process_receipt) is bytes,
            'complete SDK observation')
    value = {f.name:_plain(getattr(observation,f.name)) for f in fields(observation) if f.name!='process_receipt'}
    return digest(canonical(value))


def process_join(observation, identity, process, window, request_sha, key, event, layout):
    _sha(identity,request_sha)
    require(type(observation) is SdkObservation and type(observation.process_receipt) is bytes
            and 0 < len(observation.process_receipt) <= 16*p.MIB
            and digest(observation.process_receipt) == identity, 'SDK process receipt')
    row = p.decode(observation.process_receipt)
    require(canonical(row) == observation.process_receipt and row['kind'] == 'employee-process-comparison-v1'
            and set(row)=={'kind','expected','process','observation'}, 'process receipt format')
    expected, observed = row['expected'], row['observation']
    require(canonical(row['process']) == canonical(_plain(process)) and expected['request_sha256']==request_sha
            and expected['key']==key and canonical(expected['event']) == canonical(sorted(event.items()))
            and expected['layout'] == _plain(layout) and expected['window']==_plain(window)
            and expected['command']==observed['command']==_plain(process.command)
            and observed['path']==os.pathsep.join(map(str,process.command.path))
            and expected['image']==list(process.image) and expected['actual_exit'] is None,
            'different job, layout, command, image or evidence lifetime')
    label = process.command.label
    piece = expected['piece']
    require(piece['label']==label and piece['step']=={'sdk-version':5,'restore':6,'build':7,'audit':8}[label]
            and piece['grace']==15, 'SDK command or step')
    arm, tasks = observed['arm'], observed['tasks']
    _sha(arm['operation_sha256'],arm['namespace_sha256'],arm['watchdog_sha256'])
    require(arm['expected_sha256']==digest(canonical(expected)) and observed['stdout']==_plain(process.stdout)
            and observed['stderr']==_plain(process.stderr) and observed['configuration_sha256']==
            sdk_configuration_digest(observation) and type(tasks) is list and tasks
            and digest(canonical(tasks))==observed['coverage_sha256'], 'process and configuration coverage')
    root = tasks[0]
    require(root['pid']==process.pid and root['birth_ticks']==process.kernel_start_ticks
            and root['image']==expected['image'] and root['executable']==expected['command']['program']
            and root['status']==process.actual_exit, 'SDK root task identity')
    if process.command.delegate:
        require(any(t['parent']==[process.pid,process.kernel_start_ticks] and
                    t['executable']==_plain(process.command.delegate) and t['image']==expected['delegate_image']
                    for t in tasks[1:]), 'missing original delegate')
    else:
        require(label=='sdk-version' and expected['delegate_image'] is None, 'version must use original direct CLI')
    for task in tasks:
        _sha(task['provenance_sha256'])
        require(type(task['status']) is int and task['status']==0, 'failed SDK helper')
    return tasks,arm['operation_sha256']


def check_configurations(observation, policy, label, key, layout, allowed):
    _sha(observation.machine_sha256,observation.imports_sha256,policy.policy_sha256,
         policy.sdk_custody_sha256,policy.source_policy_sha256,policy.signing_policy_sha256)
    require(observation.source_policy_sha256==policy.source_policy_sha256
            and observation.sdk_custody_sha256==policy.sdk_custody_sha256
            and type(observation.configurations) is tuple, 'unbound SDK policy')
    rows = {}
    selector = str(layout.selector/'global.json')
    for pair in observation.configurations:
        require(type(pair) is tuple and len(pair)==2 and isinstance(pair[0],Path), 'configuration observation')
        path,sha = pair
        require(str(path) not in rows and str(path) in allowed and allowed[str(path)]==sha,
                'foreign or changed configuration')
        require(path.name != 'global.json' or str(path) == selector, 'inactive peer selector loaded')
        rows[str(path)] = sha
    require(selector in rows, 'actual SDK selector absent')
    if label=='restore':
        required = {path for name in PROJECTS for path in config_paths(key,layout,name)}
        require(required<=rows.keys(), 'incomplete actual NuGet source observation')
    if label!='restore':
        require(observation.signing==(), 'misplaced signature observation')


def check_signatures(signatures, policy, facts):
    require(type(signatures) is tuple and len(signatures)==len(facts), 'incomplete package proofs')
    records, receipts = {}, set()
    for row in signatures:
        require(type(row) is SignatureRecord and row.policy_sha256 == policy.signing_policy_sha256
                and row.fact == facts.get(row.fact.package) and row.fact.package not in records,
                'unbound package or policy')
        _sha(row.signature_proof_sha256,row.source_proof_sha256)
        require(row.signature_proof_sha256 not in receipts,'repeated signature witness')
        receipts.add(row.signature_proof_sha256)
        records[row.fact.package] = _plain(row)
    require(records.keys()==facts.keys(), 'missing package witness')
    return digest(canonical(records))


def check_loads(files, tasks, layout, label, ledger, meta):
    """The external custodian attests completeness, intermediate images and all non-SDK imports."""
    root = layout.dotnet.path.parent
    sdk, runtime = meta['sdk'],meta['runtime']
    compiler = 'sdk/'+sdk+'/Roslyn/bincore/csc'
    require(type(files) is tuple and files and len(files)<=65536, 'loaded SDK files')
    expected = {}
    for row in (tasks if label=='sdk-version' else tasks[1:]):
        key = row['pid'],row['birth_ticks']
        binary = Path(row['executable']['path'])
        require(key not in expected and binary in (root/'dotnet', root/compiler), 'unreviewed SDK helper')
        name,sha = member(ledger,str(binary.relative_to(root)))
        st = binary.lstat()
        require(row['executable']['sha256']==sha and row['image']==[st.st_dev,st.st_ino], 'loaded SDK executable')
        expected[key] = (name,set())
    for file in files:
        require(type(file) is LoadedFile and type(file.pid) is type(file.birth_ticks) is int
                and isinstance(file.path,Path) and file.path.is_relative_to(root), 'unbound loaded file')
        key = file.pid,file.birth_ticks
        require(key in expected, 'foreign process loaded SDK')
        seen = expected[key][1]
        name,sha = member(ledger,str(file.path.relative_to(root)))
        st = (root/name).lstat()
        require(file.sha256==sha and type(file.image) is tuple and all(type(x) is int for x in file.image)
                and file.image==(st.st_dev,st.st_ino) and name not in seen,
                'SDK file process, digest or image conflict')
        seen.add(name)
    cli, csc = 0,0
    for binary,seen in expected.values():
        role = 'cli' if binary=='dotnet' else 'compiler'
        must = {member(ledger,n)[0] for n in essentials(sdk,runtime,role)}
        if role == 'cli':
            if label in ('restore','build'):
                must.add('sdk/'+sdk+'/MSBuild.dll')
            cli += 1
        else:
            csc += 1
        require(must<=seen, 'incomplete host or compiler observations')
    require(cli and ((label=='build' and csc) or (label!='build' and not csc)),
            'unexpected or missing compilation')
    return dict(cli=cli,compiler=csc,loaded=len(files),sha256=digest(canonical(_plain(files))))
