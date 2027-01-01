"""Private Employee direct-process comparison. No command launcher, admission or host adapter."""
from contextlib import contextmanager
from dataclasses import dataclass, fields, is_dataclass
from datetime import datetime, timedelta
import os
from pathlib import Path
import re
from time import monotonic_ns

from tools.EmployeeProtectedReceiptV2.preflight import GENERATED

from .binding import Layout, _layout, bind
from .budget import Held, Piece, REQUESTS, SECOND, Window, canonical, digest, request as parse, require, schedule
from .child import Command, ENV_KEYS, Executable, Process, _inspect, _resolve
from .driver import _event
from .material_inputs import CONTRACTS, DEFAULTS
from .pagination import PRIVATE, RESULT, ParserView


@dataclass(frozen=True)
class Expectation:
    """A comparison target. The host must independently authenticate the allocation and each field."""
    request_sha256: str
    key: str
    event: tuple[tuple[str, str | int], ...]
    layout: Layout
    piece: Piece
    window: Window
    command: Command
    actual_exit: int | None
    image: tuple[int, int]
    delegate_image: tuple[int, int] | None
    roots: tuple[tuple[Path, int, int], ...]
    write_scope: tuple[Path, ...]
    git_scope: tuple[Path, ...]
    previous: str | None

    @property
    def sha256(self):
        return digest(canonical(_plain(self)))


@dataclass(frozen=True)
class Arm:
    """Host pre-dispatch measurement. The guard may never come from the candidate or the command."""
    expected_sha256: str
    operation_sha256: str
    armed_ns: int
    owner: tuple[int, int]
    roots: tuple[tuple[Path, int, int], ...]
    writable: tuple[Path, ...]
    git: tuple[Path, ...]
    namespace_sha256: str
    watchdog_sha256: str


@dataclass(frozen=True)
class Task:
    """One complete task lifetime, tied to its observed original parent even after reparenting."""
    pid: int
    birth_ticks: int
    parent: tuple[int, int]
    group: int
    session: int
    born_ns: int
    observed_ns: int
    exited_ns: int
    executable: Executable
    image: tuple[int, int]
    status: int
    provenance_sha256: str


@dataclass(frozen=True)
class Observation:
    """The host retains full raw arm, birth, exec, exit, namespace and loaded-file evidence separately."""
    arm: Arm
    command: Command
    path: str
    tasks: tuple[Task, ...]
    direct_start_utc: str
    direct_exit_utc: str
    stdout: bytes
    stderr: bytes
    closed_ns: int
    configuration_sha256: str
    coverage_sha256: str


def _plain(value):
    if isinstance(value, Path):
        return str(value)
    if type(value) is bytes:
        return {'bytes':len(value), 'sha256':digest(value)}
    if type(value) is tuple:
        return [_plain(x) for x in value]
    if is_dataclass(value):
        return {f.name:_plain(getattr(value, f.name)) for f in fields(value)}
    require(value is None or type(value) in (int,str), 'unsupported custody value')
    return value


def task_digest(tasks):
    """Canonical task projection independently obtained from complete, separately retained host records."""
    return digest(canonical(_plain(tasks)))


def receipt_bytes(expected, process, observation):
    """Persist the exact descriptor and both stream hashes alongside the separately retained raw evidence."""
    return canonical(dict(kind='employee-process-comparison-v1', expected=_plain(expected),
                          process=_plain(process), observation=_plain(observation)))


def _hash(*values):
    require(all(type(v) is str and re.fullmatch('[0-9a-f]{64}',v) and int(v,16) for v in values),
            'missing independent observation')


def _positive(*values):
    return all(type(v) is int and v>0 for v in values)


def _pair(value):
    return type(value) is tuple and len(value)==2 and _positive(*value)


def _clock(value):
    require(type(value) is str, 'UTC process stamp')
    stamp = datetime.fromisoformat(value)
    require(stamp.utcoffset()==timedelta(0), 'non-UTC process stamp')
    return stamp


def _root(folder):
    require(isinstance(folder, Path) and folder.is_absolute() and folder.resolve(strict=True)==folder
            and folder.is_dir(), 'ambiguous worker directory')
    info = folder.stat(follow_symlinks=False)
    return (folder, info.st_dev, info.st_ino)


def _outer(layout):
    paths = (layout.predecessor.parent, layout.temp, layout.home, layout.packages, layout.evidence,
             layout.compiler, layout.parser_owner)
    roots = tuple(_root(folder) for folder in paths)
    require(len({pair[1:] for pair in roots})==len(paths)
            and all(a==b or not a.is_relative_to(b) for a in paths for b in paths),
            'overlapping worker roots')
    return roots


def _owner():
    # Only the calling process, never an allocation or whole-machine census.
    fields = Path('/proc/self/stat').read_bytes().rsplit(b') ',1)[1].split()
    return os.getpid(),int(fields[19])


def _window(piece, window):
    require(type(piece) is Piece and type(window) is Window
            and _positive(piece.step,piece.seconds,piece.grace,window.start,window.term,window.stop)
            and window.start <= monotonic_ns() < window.term < window.stop
            and window.stop-window.term==piece.grace*SECOND, 'invalid command window')
    elapsed=window.term-window.start
    if piece.kind=='version' or piece.label=='sdk-version':
        require(piece==Piece(5,'sdk-version',75,'version',15)
                and 0 < elapsed <= 75*SECOND,'version must share the pre-sdk window')
    else:
        require(elapsed==piece.seconds*SECOND,'changed command time')


def _paths(layout, key, job, piece, focused):
    # Logical upper bounds on writable targets, not instructions to create or expose a directory.
    writable = [layout.scratch,layout.home]
    git = []
    if piece.kind=='control':
        git.extend([layout.predecessor,layout.dependency/DEFAULTS,layout.dependency/CONTRACTS])
        if key.startswith('current/'):
            git.append(layout.build)
    elif piece.kind in ('native','sdk'):
        writable.append(layout.packages)
        writable.extend(layout.build/name for name in GENERATED)
        writable.extend(layout.dependency/repo/'src'/repo/out for repo in (DEFAULTS,CONTRACTS)
                        for out in ('bin','obj'))
        if piece.label=='build':
            writable.append(layout.compiler)
        if piece.kind=='native':
            phase, = [p for p in job['phases'] if p['identity']==piece.label]
            writable.append(layout.evidence/phase['requested']['resultsDirectory'])
    elif focused:
        # The handoff owns the disposable parser and a temporary sibling. All original inputs
        # under it must remain immutable except the sole original proof destination.
        writable.extend((layout.parser_owner,layout.parser_owner/PRIVATE/RESULT))
    return tuple(sorted(writable)),tuple(sorted(git))


def _pair_parser(piece, native, actual_exit, view, layout, command):
    parser = piece.kind=='parser'
    if parser:
        require(native==(piece.label.removeprefix('parse/'),actual_exit)
                and type(actual_exit) is int and actual_exit in (0,1), 'parser needs the observed native exit')
        if view is not None:
            require(type(view) is ParserView and view.cwd==layout.parser_owner/PRIVATE and view.argv==command.argv
                    and command.cwd==view.cwd, 'foreign parser handoff')
    else:
        require(native is None and actual_exit is None and view is None, 'unpaired native or parser')


def _command(cmd):
    require(type(cmd) is Command and type(cmd.env) is tuple and type(cmd.path) is tuple
            and type(cmd.argv) is tuple and cmd.argv and all(type(x) is str and x for x in cmd.argv)
            and all(type(kv) is tuple and len(kv)==2 and all(type(x) is str for x in kv) for kv in cmd.env)
            and len(dict(cmd.env))==len(cmd.env) and dict(cmd.env).keys() <= ENV_KEYS
            and type(cmd.max_stream) is int and cmd.max_stream==(1<<20 if cmd.delegate is None else 4<<20)
            and cmd.path and all(isinstance(x,Path) and x.is_absolute() for x in cmd.path),
            'command shape or ambient settings')
    for image in (cmd.program,) if cmd.delegate is None else (cmd.program,cmd.delegate):
        require(type(image) is Executable and isinstance(image.path,Path) and image.path.is_absolute(),
                'missing executable identity')
        _hash(image.sha256)


def _arm(expected, arm):
    require(type(arm) is Arm and arm.expected_sha256==expected.sha256
            and _positive(arm.armed_ns) and _pair(arm.owner) and arm.owner==_owner()
            and expected.window.start <= arm.armed_ns <= monotonic_ns() < expected.window.term,
            'unbound or late supervision')
    _hash(arm.operation_sha256,arm.namespace_sha256,arm.watchdog_sha256)
    require(arm.roots==expected.roots and type(arm.roots) is tuple
            and all(type(r) is tuple and len(r)==3 and _positive(*r[1:]) for r in arm.roots),
            'worker namespace roots')
    for observed,permitted in ((arm.writable,expected.write_scope),(arm.git,expected.git_scope)):
        require(type(observed) is tuple and len(observed)==len(set(observed)) and set(observed)<=set(permitted),
                'foreign write or Git target')
    layout,piece = expected.layout,expected.piece
    writes = set(arm.writable)
    if piece.kind=='control' and piece.label.endswith('/90/0'):
        require({layout.dependency/DEFAULTS,layout.dependency/CONTRACTS}<=set(arm.git),
                'missing historical BCL peer Git view')
    elif piece.kind=='parser' and expected.command.cwd==layout.parser_owner/PRIVATE:
        require({layout.parser_owner,expected.command.cwd/RESULT}<=writes,
                'missing focused parser sibling or proof location')
    elif piece.kind=='native':
        destinations = [p for p in expected.write_scope if p.is_relative_to(layout.evidence)]
        require(len(destinations)==1 and destinations[0] in writes, 'missing original native output')
    elif piece.kind=='sdk' and piece.label in ('restore','build'):
        require((layout.packages if piece.label=='restore' else layout.compiler) in writes,
                'missing restore or compiler destination')
    # The host independently checks the effective mode, original contents, exact mirror and
    # exclusion of controller custody. The parent directory right for the focused parser
    # allows a temporary sibling only, never writes through the immutable parser projection.


def compare(expected, arm, process, report):
    """Check a direct result and independently authenticated task projection. No permission is conferred."""
    _arm(expected,arm)
    command = expected.command
    _command(command)
    require(type(process) is Process and process.command==command and type(report) is Observation
            and report.arm==arm and report.command==command and report.path==os.pathsep.join(map(str,command.path)),
            'wrong operation or executable search path')
    _command(process.command)
    _command(report.command)
    _arm(expected,report.arm)
    _hash(report.configuration_sha256, report.coverage_sha256)
    require(_positive(process.pid,process.kernel_start_ticks,process.started_ns,process.finished_ns,report.closed_ns)
            and _pair(process.image) and type(process.actual_exit) is int
            and arm.armed_ns <= process.started_ns < process.finished_ns <= report.closed_ns
            <= monotonic_ns() < expected.window.term, 'uncontained process or observation')
    opened,closed = _clock(process.started_utc),_clock(process.finished_utc)
    require(opened<closed and opened<=_clock(report.direct_start_utc)<=_clock(report.direct_exit_utc)<=closed,
            'uncontained process UTC observation')
    for actual,observed in ((process.stdout,report.stdout),(process.stderr,report.stderr)):
        require(type(actual) is type(observed) is bytes and len(actual)<=command.max_stream and actual==observed,
                'separate stream custody or size')
    require(type(report.tasks) is tuple and report.tasks, 'missing kernel task projection')
    tasks = {}
    proofs = set()
    lifetimes = {}
    for task in report.tasks:
        require(type(task) is Task and _positive(task.pid,task.birth_ticks,task.group,task.session,
                                             task.born_ns,task.observed_ns,task.exited_ns)
                and _pair(task.image) and _pair(task.parent) and type(task.status) is int
                and type(task.executable) is Executable and isinstance(task.executable.path,Path)
                and task.executable.path.is_absolute() and '..' not in task.executable.path.parts
                and process.started_ns<=task.born_ns<=task.observed_ns<=task.exited_ns<=report.closed_ns,
                'invalid kernel task')
        _hash(task.executable.sha256,task.provenance_sha256)
        identity = task.pid,task.birth_ticks
        require(identity not in tasks and task.provenance_sha256 not in proofs and task.pid!=arm.owner[0],
                'duplicate task identity')
        if not tasks:
            require(identity==(process.pid,process.kernel_start_ticks) and task.parent==arm.owner
                    and task.group==task.session==task.pid and task.executable==command.program
                    and task.image==expected.image==process.image and task.status==process.actual_exit
                    and task.exited_ns<=process.finished_ns, 'direct child or executable mismatch')
        else:
            parent = tasks.get(task.parent)
            require(parent is not None and parent.born_ns<=task.born_ns<=parent.exited_ns,
                    'unattributed descendant')
        prior = lifetimes.setdefault(task.pid,[])
        require(all(stop < task.born_ns or task.exited_ns < start for start,stop in prior),
                'overlapping process identities')
        prior.append((task.born_ns,task.exited_ns))
        tasks[identity] = task
        proofs.add(task.provenance_sha256)
    require(report.coverage_sha256==task_digest(report.tasks), 'incomplete kernel projection')
    if command.delegate is not None:
        direct = [task for task in report.tasks[1:] if task.parent==(process.pid,process.kernel_start_ticks)]
        require(len(direct)==1 and direct[0].executable==command.delegate
                and direct[0].image==expected.delegate_image, 'expected one bound delegate under timeout')
        # Only 0 and 1 can qualify. GNU timeout waits for the command and propagates
        # its status in both cases. Other wrapper exits retain their own failure evidence.
        if process.actual_exit in (0,1):
            require(direct[0].status==process.actual_exit and direct[0].exited_ns<=report.tasks[0].exited_ns,
                    'timeout result disagrees with delegated command')
    return frozenset(tasks),frozenset(proofs)


class _Witness:
    def __init__(self, supervisor, armed, expected):
        self._supervisor = supervisor
        self._armed = armed
        self._expected = expected
        self._arm = armed.arm
        _arm(expected,self._arm)
        require(self._arm.operation_sha256 not in supervisor._operations, 'reused armed scope')
        self.closed = self.called = self.refused = self.duplicate = False
        self.result = None

    def verify(self, process):
        if self.called or self.closed:
            self.duplicate = self.refused = True
            raise Held('one verified child per armed operation')
        self.called = self.refused = True
        supervisor,expected = self._supervisor,self._expected
        report = self._armed.finish(process)
        identities,proofs = compare(expected,self._arm,process,report)
        require(not supervisor._identities.intersection(identities) and not supervisor._proofs.intersection(proofs)
                and report.coverage_sha256 not in supervisor._closures, 'replayed process evidence')
        identity = digest(receipt_bytes(expected,process,report))
        retained = supervisor.host.retain(expected,process,report,expected.window)
        require(type(retained) is str and retained==identity and self._armed.arm==self._arm,
                'independent raw retention missing or unbound')
        _window(expected.piece,expected.window)
        self.result = identity,identities,proofs,report,process.actual_exit
        self.refused = False
        return identity


class ProcessCustody:
    """One immutable selected command sequence. No host discovery, executable launch or admission."""
    def __init__(self, *, request:bytes, key:str, event:dict, layout:Layout, host):
        require(type(request) is bytes and type(key) is str and type(layout) is Layout, 'worker binding')
        reference, = [k for k,v in REQUESTS.items() if v==digest(request)]
        self._request = parse(request,*reference)
        self._request_sha = digest(request)
        self._event = _event(event)
        self._layout = layout
        self._key = key
        _layout(layout,key,self._event)
        self._roots = _outer(layout)
        self._pieces = tuple(p for p in schedule(self._request['selectedPlan'],key)
                             if p.kind in ('control','sdk','native','parser'))
        self.host = host
        self._operations,self._identities,self._proofs,self._closures = set(),set(),set(),set()
        self._previous = self._native = None
        self._active = self._held = False
        self._cursor = self._end = 0

    @property
    def complete(self):
        return (not self._held and not self._active and self._native is None
                and self._cursor==len(self._pieces))

    def _expect(self, command, window, piece, actual_exit, view):
        require(self._cursor < len(self._pieces) and piece==self._pieces[self._cursor],
                'unexpected original command')
        _window(piece,window)
        _command(command)
        require(window.start >= self._end and type(piece.step) is type(piece.seconds) is type(piece.grace) is int
                and _outer(self._layout)==self._roots, 'overlapping command or changed namespace owner')
        _pair_parser(piece,self._native,actual_exit,view,self._layout,command)
        bound = bind(self._request,self._key,piece,self._layout,self._event,
                     actual_exit=actual_exit,view=view)
        require(command==bound, 'changed original descriptor')
        image = _inspect(bound)
        delegate = _resolve('dotnet',bound.delegate,bound.path) if bound.delegate else None
        job = self._request['selectedPlan']['jobs'][self._key]
        if piece.kind=='parser':
            phase, = [row for row in job['phases'] if 'parse/'+row['identity']==piece.label]
            require(actual_exit==phase['result']['exit'], 'unexpected exit cannot admit parser')
        writers,git = _paths(self._layout,self._key,job,piece,view is not None)
        roots = self._roots + (_root(self._layout.scratch),_root(bound.cwd))
        return Expectation(self._request_sha,self._key,tuple(sorted(self._event.items())),self._layout,
                           piece,window,bound,actual_exit,image,delegate,roots,writers,git,self._previous)

    @contextmanager
    def supervise(self, command, window, *, piece, actual_exit=None, view=None):
        if self._held or self._active:
            self._held = True
            raise Held('refused or concurrent operation')
        self._active = True
        expected = witness = result = None
        try:
            expected = self._expect(command,window,piece,actual_exit,view)
            with self.host.observe(expected,window) as armed:
                witness = _Witness(self,armed,expected)
                # The host may wait for isolation. Recheck the live inputs and any intervening
                # refusal before handing the command to the caller, still inside this window.
                require(self._expect(command,window,piece,actual_exit,view)==expected and not self._held,
                        'operation changed while arming')
                _window(piece,window)
                try:
                    yield witness
                finally:
                    witness.closed = True
                require(not self._held and not witness.duplicate and not witness.refused and witness.result is not None,
                        'unverified or repeated process')
                result = witness.result
            require(result is not None and not self._held and not witness.duplicate and not witness.refused, 'interrupted observation')
            require(self._expect(command,window,piece,actual_exit,view)==expected, 'command or view drift')
            _window(piece,window)
            identity,identities,proofs,report,exit_code = result
            self._operations.add(report.arm.operation_sha256)
            self._closures.add(report.coverage_sha256)
            self._identities.update(identities)
            self._proofs.update(proofs)
            self._previous = identity
            self._native = (piece.label,exit_code) if piece.kind=='native' else None
            self._cursor += 1
            self._end = monotonic_ns()
        except BaseException:
            self._held = True
            self.host.refuse(expected,window)
            raise
        finally:
            self._active = False
