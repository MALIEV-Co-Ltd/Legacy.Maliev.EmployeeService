"""Compare individual Employee unittest observations. No execution, collection or approval."""
from __future__ import annotations

import ast
from dataclasses import dataclass
from datetime import datetime
from pathlib import PurePosixPath
import re
from typing import TYPE_CHECKING

from tools.EmployeeProtectedReceiptV2.preflight import Invalid, decode, require, same, sha
from . import trigger_equivalence_v1 as reference
from .join_v1 import utc_instant

if TYPE_CHECKING:
    from .compare_v1 import Process


@dataclass(frozen=True)
class Invocation:
    """Independently held command, source, process and binary stream observations."""
    process: Process
    command: tuple[str, ...]
    modules: dict[str, bytes]
    stdout: bytes
    stderr: bytes
    stdout_sha256: str
    stderr_sha256: str
    exit_code: int


@dataclass(frozen=True)
class Observation:
    """Separate local wrapper record used only for historical transcript comparisons."""
    process: Process
    record: bytes
    stdout: bytes
    stderr: bytes
    modules: dict[str, bytes]


@dataclass(frozen=True)
class Comparison:
    activities: tuple[Process, ...]
    named_role: str
    launcher: str
    named_count: int
    count_only: int
    local_only: bool


_ROW = re.compile(rb'(test_\w+) \(((\w+)\.\w+\.(test_\w+))\) \.\.\. ok')
_LOCAL_FIELDS = {'callSha256','command','completed','elapsedNs','exit','key','pid','recording',
                 'started','stderr','stdout'}


def _interval(process):
    from .compare_v1 import Process, digest
    require(type(process) is Process, 'control process type')
    digest(process.identity)
    start, end = utc_instant(process.start), utc_instant(process.end)
    require(start < end, 'control interval')
    return start, end


def bind_activity(observed, registered):
    """Compare instants in UTC, including repeated hours, against a separate job observation."""
    require(_interval(observed) == _interval(registered) and observed.identity == registered.identity,
            'control identity or interval')


def _command(call, named, launcher):
    if call.script is not None:
        base = [launcher, '-B', call.script]
    elif call.key == 'dependency':
        base = [launcher, '-B', '-m', 'unittest', 'discover', '-s', 'scripts',
                '-p', 'test_employee_dependency_profile.py']
    else:
        require(call.key.startswith('historical/') and named and len(call.modules)==1, 'control command')
        return [launcher, '-B', '-m', 'unittest', '-v', PurePosixPath(next(iter(call.modules))).name]
    return base + (['-v'] if named and not call.key.endswith('/pagination') else [])


def _origins(call, modules, entry):
    require(type(modules) is dict and modules.keys()==call.modules.keys()
            and all(type(v) is bytes for v in modules.values()), 'control module bytes')
    same({p:sha(v) for p,v in modules.items()}, call.modules, 'control module identity')
    origins, names = {}, []
    for path, data in modules.items():
        stem = PurePosixPath(path).stem
        label = '__main__' if path==entry else stem
        require(label not in origins, 'ambiguous declaring module')
        origins[label] = path
        for cls in ast.parse(data).body:
            if isinstance(cls, ast.ClassDef):
                names.extend(stem+'.'+cls.name+'.'+fn.name for fn in cls.body
                             if isinstance(fn, ast.FunctionDef) and fn.name.startswith('test_'))
    reference.compare_declarations(call, names)
    return origins


def _transcript(call, item, named, launcher):
    require(type(item) is Invocation, 'independent invocation required')
    _interval(item.process)
    require(type(item.command) is tuple and list(item.command)==_command(call,named,launcher),
            'observed control command')
    require(type(item.exit_code) is int and item.exit_code==0, 'control exit')
    require(type(item.stdout) is bytes and type(item.stderr) is bytes and
            sha(item.stdout)==item.stdout_sha256 and sha(item.stderr)==item.stderr_sha256, 'control stream identity')
    origins = _origins(call,item.modules,item.command[2] if call.script else None)
    raw, other = (item.stdout,item.stderr) if call.key.endswith('/pagination') else (item.stderr,item.stdout)
    require(not other and 0<len(raw)<=1024*1024, 'control output stream')
    lines = raw.split(b'\n')
    count = len(call.names)
    require(len(lines)>=6 and lines[-5]==b'-'*70 and lines[-3:]==[b'',b'OK',b'']
            and re.fullmatch(rb'Ran '+str(count).encode()+rb' tests in [0-9]+\.[0-9]+s',lines[-4]),
            'complete unittest footer and count')
    if not named:
        require(lines[:-5]==[b'.'*count], 'original count observation')
        return count
    require(len(lines)==count+6 and lines[-6]==b'', 'individual unittest results')
    cases = []
    for line in lines[:-6]:
        row = _ROW.fullmatch(line)
        require(row and row[1]==row[4], 'successful individual outcome')
        label = row[3].decode('ascii')
        require(label in origins, 'declaring module')
        cases.append(dict(id=row[2].decode('ascii'), source=origins[label], outcome='success'))
    reference.compare_case_rows(call,cases)
    return cases


def _compare(call, proof, named, original, executable, local):
    token = reference.compare_call(call,proof)
    companion = call.key=='dependency' or (call.script is not None and not call.key.endswith('/pagination'))
    require((original is not None)==companion, 'original and companion inventory')
    discovery = call.key=='dependency' and not local
    if discovery:
        require(type(executable) is str and PurePosixPath(executable).is_absolute()
                and PurePosixPath(executable).name and '\x00' not in executable, 'observed sys.executable')
    else:
        require(executable is None, 'unexpected interpreter override')
    launcher = executable if discovery else 'python3'
    cases = _transcript(call,named,True,launcher)
    require(named.process.identity==token, 'named control process')
    same(sorted(cases,key=lambda r:r['id']),sorted(proof['cases'],key=lambda r:r['id']), 'observed case rows')
    activities, count = (named.process,), 0
    if companion:
        count = _transcript(call,original,False,launcher)
        require(original.process.identity!=token and utc_instant(original.process.end)<=utc_instant(named.process.start),
                'distinct ordered original and verbose companion')
        activities = (original.process,named.process)
    label = 'sys.executable' if discovery else 'python3-reference' if call.key=='dependency' else 'python3'
    return Comparison(activities,'verbose-companion' if companion else 'named-original',label,len(cases),count,local)


def compare_invocations(call, proof, named, *, original=None, executable=None):
    """Only compare already observed data. The caller retains process and source authentication."""
    try:
        return _compare(call,proof,named,original,executable,False)
    except Invalid:
        raise
    except Exception:
        raise Invalid('invalid control observation') from None


def _local(call, observation, source):
    require(type(observation) is Observation and type(observation.record) is bytes, 'local wrapper input')
    start,end = _interval(observation.process)
    require(sha(observation.record)==observation.process.identity, 'local record identity')
    row = decode(observation.record)
    fields = _LOCAL_FIELDS
    if call.key.startswith('historical/'):
        require(source is None, 'unrecorded local view')
    else:
        fields = fields | {'view','commit'}
        require(type(source) is tuple and source==(row.get('view'),row.get('commit'))
                and source[0] in ('historical','main') and re.fullmatch('[0-9a-f]{40}',source[1]), 'local source')
    require(set(row)==fields and row['recording']=='local-bwrap-process' and row['key']==call.key
            and row['callSha256']==call.fingerprint() and type(row['command']) is list
            and all(type(row[k]) is int and row[k]>0 for k in ('elapsedNs','pid')), 'local invocation')
    require(row['started']==start.isoformat(timespec='microseconds')
            and row['completed']==end.isoformat(timespec='microseconds'), 'local process interval')
    return Invocation(observation.process,tuple(row['command']),observation.modules,observation.stdout,
                      observation.stderr,row['stdout'],row['stderr'],row['exit'])


def compare_control(call, proof, named, *, original=None, source=None):
    """Local wrapper comparison only. A discovery argument match cannot identify the child interpreter."""
    try:
        item = _local(call,named,source)
        count = _local(call,original,source) if original is not None else None
        return _compare(call,proof,item,count,None,True)
    except Invalid:
        raise
    except Exception:
        raise Invalid('invalid local control observation') from None


def projection_slots(plan):
    """Original #118 matrix only. Repeated source checks are not trigger calls."""
    slots = {}
    for lane, job in plan['tracks']['current']['jobs'].items():
        rows = [('controls/source',7), ('controls/application',7), ('controls/clean-source',7),
                ('controls/lane-source',7), ('integration-test/positive',8)]
        # The second validation in the negative test refuses its HEAD before projection.
        steps = {'pre-sdk':11,'restore':12,'build':13,'audit':14,'final':16}
        for stage in job['stages']:
            rows.append(('guard/'+stage,15 if stage.startswith('test-') else steps[stage]))
        rows.append(('verify/source',17))
        slots.update((lane+'/'+key,step) for key,step in rows)
    return slots


def compare_projection_discoveries(hold, method, observations, *, collection_sha256,
                                   expected_sha256, executables, reserved):
    """Check separately observed count streams. Never supply a named case or a workflow result."""
    from .compare_v1 import digest, invocation_digest
    from tools.EmployeeProtectedReceiptV2.preflight import canonical
    try:
        data,review,_,_ = reference.projection(hold,method)
        call = reference.additional_calls(data,review)['dependency']
        slots = projection_slots(data)
        require(type(observations) is dict and observations.keys()==slots.keys(), 'discovery inventory')
        require(type(executables) is dict and executables.keys()==data['tracks']['current']['jobs'].keys(),
                'discovery launchers')
        require(type(reserved) is frozenset, 'reserved process identities')
        seen = {digest(identity) for identity in reserved}
        last, bindings = {}, {}
        count = 0
        for key,step in slots.items():
            lane = key.split('/',1)[0]
            exe = executables[lane]
            require(type(exe) is str and PurePosixPath(exe).is_absolute() and PurePosixPath(exe).name
                    and '\x00' not in exe, 'observed sys.executable')
            item = observations[key]
            count += _transcript(call,item,False,exe)
            proc = item.process
            require(proc.identity not in seen, 'reused discovery')
            seen.add(proc.identity)
            require(lane not in last or last[lane]<=utc_instant(proc.start), 'discovery order')
            last[lane] = utc_instant(proc.end)
            context = dict(collectionSha256=digest(collection_sha256),draft=data['originalDraft'],slot=key)
            bindings[key] = invocation_digest(call,context,step,'count-only',item)
        require(sha(canonical(bindings))==digest(expected_sha256), 'discovery observation digest')
    except Invalid:
        raise
    except Exception:
        raise Invalid('invalid discovery observation') from None
    return dict(status='HOLD',countOnly=count,named=0,observations=len(bindings),
                executionGranted=False,qualification=None)
