"""Native and parser comparisons over original retained manager observations. No execution."""
from dataclasses import dataclass, fields, is_dataclass, replace
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import re
from xml.etree import ElementTree as ET

from tools.EmployeeProtectedJoinV3 import phase_receiver as receiver
from tools.EmployeeProtectedReceiptV2 import preflight as p
from .binding import bind, read_exact
from .budget import SECOND, canonical, digest, require
from .child import Process
from .material_files import stable
from .pagination import PRIVATE, RESULT

# Both measured archive inventories agree on the .NET Core VSTest members.
ADAPTER = 'xunit.runner.visualstudio.testadapter.dll'
TESTHOST = 'testhost.dll'
ADAPTER_SHA = '98a7395cd6abd03d0ac8eeb82d720c24db00602f047ca49bd6e88e77fc6d1153'
TESTHOST_SHA = '92cbdf52db5249112f9f53f1fcdaf9f9aa3fce467141c688a31a7fe095e4d304'
SDK_STEPS = ('prepare', 'sdk-version', 'before/restore', 'restore', 'before/build',
             'build', 'before/audit', 'audit', 'validate-audit')


@dataclass(frozen=True)
class Load:
    """One actual loaded identity in the host's independently verified mandatory subset."""
    task: str
    path: Path
    sha256: str
    image: tuple[int, int]


@dataclass(frozen=True)
class NativeInputs:
    operation: str
    source: str
    report: Path
    report_sha256: str
    report_stat: tuple[int, ...]
    loads: tuple[Load, ...]
    complete_loads_sha256: str
    environment_sha256: str
    diagnostics_sha256: str
    unexpected: tuple[str, ...]


@dataclass(frozen=True)
class ParserInputs:
    operation: str
    source: str
    module: bytes
    roster: bytes
    trx: bytes
    filename: str
    original_exit: int
    receipt: bytes
    receipt_file: Path | None
    imports_sha256: str
    configuration_sha256: str
    diagnostics_sha256: str
    unexpected: tuple[str, ...]


@dataclass(frozen=True)
class NativeCapture:
    build_receipt: bytes
    native_receipt: bytes
    parser_receipt: bytes
    native: NativeInputs
    parser: ParserInputs
    focused: receiver.FocusedInputs | None


def sha(*values):
    require(all(type(v) is str and re.fullmatch('[a-f0-9]{64}', v) and int(v,16) for v in values),
            'missing retained observation')


def plain(value):
    if isinstance(value, Path):
        return str(value)
    if type(value) is bytes:
        return dict(bytes=len(value), sha256=digest(value))
    if type(value) is tuple:
        return [plain(t) for t in value]
    if is_dataclass(value):
        return {f.name:plain(getattr(value, f.name)) for f in fields(value)}
    require(value is None or type(value) in (int, str), 'invalid observation type')
    return value


def measurement_digest(value):
    require(type(value) in (NativeInputs, ParserInputs), 'typed native observation')
    return digest(canonical(plain(value)))


def decode(raw):
    require(type(raw) is bytes, 'original record bytes')
    obj = p.decode(raw)
    require(type(obj) is dict and raw == canonical(obj), 'noncanonical observation')
    return obj


def sdk_records(records, worker):
    require(type(records) is tuple and len(records) == len(SDK_STEPS), 'complete SDK comparison chain')
    previous = policy = None
    data = {}
    for label, raw in zip(SDK_STEPS, records, strict=True):
        item = decode(raw)
        sha(item['policy'])
        require(item['kind'] == 'sdk-preflight-comparison' and item['operation'] == label
                and item['status'] == 'HOLD' and item['executionGranted'] is False
                and item['key'] == worker.key and item['request_sha256'] == worker._request
                and item['event'] == digest(canonical(worker._event)) and item['previous'] == previous
                and (policy is None or policy == item['policy']), 'SDK inputs, job, policy or chronology')
        previous, policy = digest(raw), item['policy']
        data[label] = item['details']
    tools = worker._profile['toolchain']
    archive = data['prepare']['archive']
    require(archive['sha256'] == tools['archiveSha256'] and archive['sha512'] == tools['archiveSha512']
            and archive['sdk'] == tools['sdk'] and archive['runtime'] == tools['runtime']
            and archive['fingerprint']['dotnet'] == worker.layout.dotnet.sha256,
            'wrong measured SDK archive')
    for label in ('sdk-version', 'restore', 'build', 'audit'):
        sha(data[label]['observation']['receipt'])
    require(data['validate-audit']['process'] == data['audit']['observation']['receipt'], 'SDK audit chain')
    return dict(sha256=previous, policy=policy, sdk=archive['fingerprint'],
                restore=data['restore']['comparison'], build=data['build']['comparison'],
                process=data['build']['observation']['receipt'], last=data['audit']['observation']['receipt'])


def _utc(text):
    value = datetime.fromisoformat(text)
    require(value.utcoffset() == timedelta(0), 'expected original UTC observations')
    return value


def _process(worker, process, raw, identity, step, measured, *, actual=None, previous=None, window=None):
    """Read the actual prior manager comparison. Do not obtain a new observation after the deadline."""
    sha(identity)
    require(type(process) is Process and type(process.actual_exit) is int and type(raw) is bytes
            and digest(raw) == identity, 'different process receipt')
    record = decode(raw)
    e, o = record['expected'], record['observation']
    require(set(record) == {'kind','expected','process','observation'}
            and record['kind'] == 'employee-process-comparison-v1'
            and canonical(record['process']) == canonical(plain(process))
            and e['request_sha256'] == worker._request and e['key'] == worker.key
            and canonical(e['event']) == canonical(sorted(worker._event.items()))
            and canonical(e['layout']) == canonical(plain(worker.layout))
            and e['piece'] == plain(step) and e['image'] == list(process.image)
            and canonical(e['actual_exit']) == canonical(actual)
            and e['command'] == o['command'] == plain(process.command)
            and o['path'] == os.pathsep.join(map(str, process.command.path))
            and o['stdout'] == plain(process.stdout) and o['stderr'] == plain(process.stderr)
            and (previous is None or previous == e['previous']), 'process, layout, step or raw stream mismatch')
    start, term, stop = (e['window'][k] for k in ('start','term','stop'))
    if window is not None:
        require(e['window'] == plain(window), 'wrong parser window')
    arm, tasks = o['arm'], o['tasks']
    sha(arm['operation_sha256'], arm['namespace_sha256'], arm['watchdog_sha256'], o['configuration_sha256'])
    require(term - start == step.seconds * SECOND and stop - term == step.grace * SECOND
            and start <= arm['armed_ns'] <= process.started_ns < process.finished_ns <= o['closed_ns'] < term
            and arm['expected_sha256'] == digest(canonical(e)) and digest(canonical(tasks)) == o['coverage_sha256']
            and tasks and type(tasks[0]['status']) is int and tasks[0]['status'] == process.actual_exit
            and (tasks[0]['pid'],tasks[0]['birth_ticks']) == (process.pid,process.kernel_start_ticks),
            'unbound clock, kernel identity or actual exit')
    begin, end = _utc(o['direct_start_utc']), _utc(o['direct_exit_utc'])
    require(_utc(process.started_utc) <= begin < end <= _utc(process.finished_utc), 'unbound process interval')
    if measured is not None:
        require(measured.operation == arm['operation_sha256'] and measured.source == process.command.source
                and o['configuration_sha256'] == measurement_digest(measured) and measured.unexpected == (),
                'unbound loaded inputs, diagnosis or source')
    return e, o, begin, end


def _images(worker, measured, expected, observed, sdk, exit_code):
    """Join original SDK, VSTest, testhost, adapter and the actual assembly to their observed tasks."""
    sha(measured.environment_sha256, measured.complete_loads_sha256, measured.diagnostics_sha256)
    layout, tools = worker.layout, worker._profile['toolchain']
    root = layout.dotnet.path.parent
    output = layout.build / receiver.ASSEMBLY.removesuffix('.dll') / 'bin/Release' / tools['tfm']
    assembly = output / receiver.ASSEMBLY
    binary = sdk['build']['pairs'][str(assembly)]
    required = {output / TESTHOST: TESTHOST_SHA, output / ADAPTER: ADAPTER_SHA, assembly: binary}
    for path, pin in required.items():
        require(digest(read_exact(path,64 * p.MIB)) == pin, 'selected test assemblies changed')
    host = {root / n: v for n,v in sdk['sdk'].items() if Path(n).name in
            ('libhostfxr.so','libhostpolicy.so','libcoreclr.so')}
    cli = root / 'sdk' / tools['sdk'] / 'dotnet.dll'
    vstest = cli.parent / 'vstest.console.dll'
    require(len(host) == 3 and all(str(p.relative_to(root)).split('/')[-2] == tools['runtime'] for p in host),
            'wrong runtime load projection')
    required.update(host)
    for path in (cli, vstest):
        required[path] = sdk['sdk'][str(path.relative_to(root))]
    # The sealed fingerprints select five regular members in both archives. SDK inventory
    # separately verifies the archive's links. Recheck each selected object once per phase.
    sdk_images = {}
    for path in (*host, cli, vstest):
        before = stable(path.lstat())
        require(os.statvfs(path).f_flag & os.ST_RDONLY
                and digest(read_exact(path,64 * p.MIB)) == required[path]
                and stable(path.lstat()) == before, 'selected SDK member changed or writable')
        sdk_images[path] = before[:2]
    tasks = observed['tasks']
    direct = [tasks[0]['pid'], tasks[0]['birth_ticks']]
    by_proof = {entry['provenance_sha256']:entry for entry in tasks[1:]}
    delegates = [item for item in tasks[1:] if item['parent'] == direct]
    require(len(delegates) == 1 and delegates[0]['executable'] == plain(layout.dotnet)
            and delegates[0]['image'] == expected['delegate_image']
            and type(delegates[0]['status']) is int and delegates[0]['status'] == exit_code,
            'CLI delegate, identity or actual native exit')
    loaded, images = {}, {}
    require(type(measured.loads) is tuple, 'native image observations')
    for load in measured.loads:
        require(type(load) is Load and load.task in by_proof and load.path in required
                and load.sha256 == required[load.path] and type(load.image) is tuple and len(load.image) == 2
                and all(type(v) is int and v > 0 for v in load.image)
                and by_proof[load.task]['executable'] == plain(layout.dotnet)
                and by_proof[load.task]['image'] == expected['delegate_image'], 'foreign task or native file')
        if load.path.is_relative_to(output):
            require(load.image == stable(load.path.stat(follow_symlinks=False))[:2], 'test assembly image drift')
        else:
            require(load.image == sdk_images[load.path], 'SDK member image drift')
        paths = loaded.setdefault(load.task, set())
        require(load.path not in paths and images.setdefault(load.path, load.image) == load.image,
                'duplicate or conflicting loaded image')
        paths.add(load.path)
    runner = delegates[0]['provenance_sha256']
    runtime = set(host)
    require({cli} | runtime <= loaded.get(runner,set()), 'original CLI or runtime missing')
    owners = [task for task, names in loaded.items() if vstest in names and runtime <= names]
    tests = [task for task, names in loaded.items() if {assembly,output / TESTHOST,output / ADAPTER} | runtime <= names]
    require(len(owners) == len(tests) == 1 and owners[0] != tests[0] and runner != tests[0],
            'missing distinct observed testhost or adapter')
    # ProcessCustody has already established a topologically ordered, complete task tree.
    # A second dotnet sibling cannot be credited for the actual VSTest run.
    lineage = {tuple(direct):False}
    for task in tasks[1:]:
        parent = tuple(task['parent'])
        key = task['pid'],task['birth_ticks']
        require(parent in lineage and key not in lineage, 'missing testhost lineage')
        lineage[key] = lineage[parent] or task['provenance_sha256'] == owners[0]
        if task['provenance_sha256'] == tests[0]:
            require(lineage[parent], 'unexpected testhost lineage')
    for proof, task in by_proof.items():
        sha(proof)
        # A historical failure must come from VSTest, not just the surrounding CLI.
        expected_status = exit_code if proof in (runner, owners[0]) else 0
        require(type(task['status']) is int and task['status'] == expected_status,
                'unexpected native helper exit')
    return assembly


def comparison(worker, phase, spec, output, capture, sdk, prior, window, previous):
    """Join the existing strict receiver and separate protected parser to the original registered command."""
    require(type(capture) is NativeCapture and type(capture.native) is NativeInputs
            and type(capture.parser) is ParserInputs, 'native and parser measurements')
    key = phase['identity']
    parser, requested = phase['parser'], phase['requested']
    layout, event, steps = worker.layout, worker._event, worker._actions
    focused = key == receiver.PAGINATION
    require(output.identity == key == spec['identity'] and output.status == 'HOLD'
            and output.template == worker._r['selectedPlan']['jobs'][worker.key]['build']['templateCommit']
            and output.build_process_sha256 == sdk['process'] and output.build.actual_exit == 0
            and output.native.actual_exit == spec['exit'] == phase['result']['exit']
            and output.parser.actual_exit == parser['requiredExit'] == 0 and not output.parser.stderr
            and requested['filter'] == spec['filter'], 'phase identity, native or parser exit')
    labels = ('build', key, 'parse/' + key)
    build, native, parsed = output.build, output.native, output.parser
    for label, process in zip(labels[:2], (build,native), strict=True):
        require(process.command == bind(worker._r,worker.key,steps[label],layout,event), 'original test or build')
    if focused:
        # The handoff has already removed its temporary copy. Reconstruct the immutable descriptor from
        # the retained predecessor parser, without recreating the transient workspace or invoking it.
        require(not any(layout.parser_owner.iterdir()) and parser['argv'] ==
                ['python3','-B',parser['path'],'verify'], 'unreleased focused view or parser arguments')
        expected_parser = replace(native.command, label=labels[2], argv=tuple(parser['argv']),
                                  cwd=layout.parser_owner / PRIVATE, program=layout.python,
                                  env=tuple((k,v) for k,v in native.command.env if k in (
                                      'HOME','TMPDIR','RUNNER_TEMP','PYTHONDONTWRITEBYTECODE','PYTHONNOUSERSITE',
                                      'LANG','LC_ALL','TZ','GITHUB_REPOSITORY','GITHUB_RUN_ID',
                                      'GITHUB_RUN_ATTEMPT','GITHUB_SHA')), source=parser['sourceCommit'],
                                  delegate=None, max_stream=p.MIB)
    else:
        expected_parser = bind(worker._r,worker.key,steps[labels[2]],layout,event,actual_exit=native.actual_exit)
    require(parsed.command == expected_parser, 'different parser, argv or actual exit propagation')
    _, built, _, build_end = _process(worker, build, capture.build_receipt, output.build_process_sha256,
                                      steps['build'], None)
    e, tested, start, end = _process(worker, native, capture.native_receipt, output.native_process_sha256,
                                    steps[key],capture.native, previous=previous or sdk['last'])
    _, read, parser_start, finish = _process(worker, parsed, capture.parser_receipt, output.parser_process_sha256,
                                            steps[labels[2]], capture.parser, actual=native.actual_exit,
                                            previous=output.native_process_sha256,window=window)
    require(built['closed_ns'] <= e['window']['start'] and tested['closed_ns'] <= window.start
            and receiver.SUBJECT_DATE <= build_end <= start < end <= parser_start < finish
            and len(read['tasks']) == 1, 'uncontained, overlapping or extra parser activity')
    native_inputs, parser_inputs = capture.native, capture.parser
    sha(parser_inputs.imports_sha256,parser_inputs.configuration_sha256,parser_inputs.diagnostics_sha256)
    require(native_inputs.report == layout.evidence / requested['resultsDirectory'] / output.trx_name
            and (requested['filename'] is None or requested['filename'] == output.trx_name)
            and native_inputs.report_sha256 == digest(output.trx)
            and type(parser_inputs.original_exit) is int and parser_inputs.original_exit == native.actual_exit
            and parser_inputs.filename == output.trx_name and parser_inputs.trx == output.trx
            and parser_inputs.receipt == output.receipt
            and parser_inputs.module == read_exact(layout.parser / parser['path'])
            and parser_inputs.roster == read_exact(layout.parser / parser['roster'])
            and digest(parser_inputs.module) == spec['parserSha256'] == parser['sha256']
            and digest(parser_inputs.roster) == spec['rosterSha256'] == parser['rosterSha256'],
            'report, parser, roster, original exit or captured output')
    receipt, ids, lower, upper = receiver.inspect(spec,output.trx,
        expected_runtime=worker._profile['toolchain']['runtime'], excluded=prior)
    assembly = _images(worker, native_inputs, e, tested, sdk, native.actual_exit)
    root = ET.fromstring(output.trx.decode('utf-8-sig'))
    require(all(method.get('codeBase') == str(assembly) for method in root.iter(receiver.NS+'TestMethod')),
            'TRX references a different output root')
    body = p.decode(output.receipt)
    if focused:
        extra = capture.focused
        require(type(extra) is receiver.FocusedInputs and extra.manifest == parser_inputs.roster
                and extra.build_log == build.stdout and parser_inputs.receipt_file == parsed.command.cwd / RESULT
                and json.dumps(body,indent=2).encode() == output.receipt
                and json.dumps(body).encode() + b'\n' == parsed.stdout, 'original focused streams and files')
        expected = dict(event, buildSource=native.command.source, controlSource=parsed.command.source,
                        parserProcessSha256=output.parser_process_sha256,parserSha256=spec['parserSha256'],
                        manifestSha256=spec['rosterSha256'],buildSha256=digest(build.stdout),
                        trxSha256=digest(output.trx),receiptSha256=digest(output.receipt))
        p.same(extra.origin, expected, 'thirteen-field focused proof provenance')
    else:
        require(capture.focused is None and parser_inputs.receipt_file is None and output.receipt == parsed.stdout,
                'phase must use the literal original parser stream')
    item = receiver.Observation(output.trx,body,native.actual_exit,parser['sha256'],parser['rosterSha256'],
                                requested['filter'],start,end,capture.focused,native.command.argv[:6])
    receiver.match_observation(item,receipt,lower,upper)
    result = dict(phase=key, selected=receipt['selected'], failed=receipt['failed'],
                  template=output.template, start=start.isoformat(), end=end.isoformat(),
                  parserStart=parser_start.isoformat(), parserEnd=finish.isoformat(),
                  buildProcess=output.build_process_sha256, nativeProcess=output.native_process_sha256,
                  parserProcess=output.parser_process_sha256, originalExit=native.actual_exit,
                  report=str(native_inputs.report), trxSha256=digest(output.trx),
                  receiptSha256=digest(output.receipt), member=parser['receipt'], timeout=native.command.argv[:6],
                  nativeInputs=measurement_digest(native_inputs), parserInputs=measurement_digest(parser_inputs),
                  focusedOrigin=capture.focused.origin if focused else None)
    return item, ids | {receipt['trxSha256']}, result, tested['closed_ns'], e['window']['term']
