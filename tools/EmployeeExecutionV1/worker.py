"""Private Employee worker lease. The public execution route and all external custody remain held."""
from time import monotonic_ns

from tools.EmployeeProtectedReceiptV2 import preflight as p
from .binding import Layout, _layout, bind
from .budget import Held, REQUESTS, SECOND, Window, digest, request as parse_request, require, schedule
from .child import Command, Process
from .git_binding import GitBinding
from .material import ACTIONS, RECHECK, SourceMaterial, _within
from .material_files import root_id
from .worker_evidence import EvidenceReaders, audit, build, evidence
from .worker_restore import fresh_assets


def _bounded(piece, window):
    require(type(window) is Window and window.term - window.start == piece.seconds * SECOND
            and window.stop - window.term == piece.grace * SECOND, 'changed step allowance')
    _within(window)


def _subwindow(parent):
    _within(parent)
    return Window(monotonic_ns(), parent.term, parent.stop)


def _material_step(piece):
    name = piece.label
    if name in ('acquire', *ACTIONS, RECHECK, 'clean-and-invert', 'verify-release') or name.startswith('inspect/'):
        return name
    if name in ('pre-sdk', 'final'):
        return 'guard/' + name
    if name.startswith('guard/'):
        child = name.removeprefix('guard/')
        return 'guard/test-' + child.rsplit('/', 1)[1] if '/' in child else name
    return None


class _BoundMaterial:
    """Preserve the driver's original method signatures while sharing each operation's existing deadline."""

    def __init__(self, source, git, key, pieces):
        self._source, self._git = source, git
        self._pairs = [(s, step) for step in pieces if (s := _material_step(step))]
        require(tuple(s for s,_ in self._pairs) == source._order, 'material or schedule drift')
        self._timeline = tuple('probe/' + step.label if step.kind == 'control' else _material_step(step)
                               for step in pieces if step.kind == 'control' or _material_step(step))
        self._role = key.split('/')[0]
        self._all = ('predecessor', self._role + 'Defaults', self._role + 'Contracts')
        if self._role == 'current':
            self._all += ('current',)
        self._armed = None
        self._last = 0
        self._cursor = 0
        self._held = self._done = False
        self._notes = []

    @property
    def observations(self):
        return tuple(self._notes)

    @property
    def source_observations(self):
        return self._source.observations

    @property
    def git_observations(self):
        return self._git.observations

    def _arm(self, window, receipt, owned):
        require(not self._armed and not self._held and not self._cursor, 'duplicate lease priming')
        self._armed = window, receipt
        self._owned = owned

    def _roots(self):
        require(all(root_id(path, private=True) == identity for path,identity in self._owned),
                'worker output allocation changed')

    def _enter(self, window):
        require(self._armed and not self._held and not self._done, 'unverified, closed or held worker')
        self._held = True
        self._roots()
        _within(window)
        require(window.start >= self._last, 'overlapping worker operation')

    def _observe(self, labels, window):
        return {key:self._git.observe(key, _subwindow(window)) for key in labels}

    def _finish(self, window, operation, **fields):
        self._roots()
        raw = p.canonical(evidence('worker-source-only', operation=operation, acquisition=self._armed[1],
                        previousSha256=p.sha(self._notes[-1]) if self._notes else None,
                        originalGatesSatisfied=False, **fields))
        _within(window)
        self._last = monotonic_ns()
        self._notes.append(raw)
        self._held = False
        return p.sha(raw)

    def _advance(self, label, window, call, *args):
        self._enter(window)
        expected, step = self._pairs[self._cursor]
        require(label == expected == self._timeline[len(self._notes)] and
                (self._cursor or window is self._armed[0]), 'wrong source step, control sequence or window')
        _bounded(step, window)
        source = call(*args, window)
        git = self._git.checkpoint(window)
        probes = {}
        if label in ('acquire', RECHECK, ACTIONS[2]) or label.startswith('guard/'):
            probes = self._observe(self._all, window)
        elif label == ACTIONS[0]:
            probes = self._observe(('predecessor',), window)
        elif label == ACTIONS[1]:
            probes = self._observe(('historicalDefaults', 'historicalContracts'), window)
        self._cursor += 1
        self._done = self._cursor == len(self._pairs)
        return self._finish(window, label, step=step.step, source=source, git=git, probes=probes)

    def verify_pristine(self, window):
        return self._advance('acquire', window, self._source.verify_pristine)

    def prepare_originals(self, supervisor, window):
        return self._advance(ACTIONS[0], window, self._source.prepare_originals, supervisor)

    def verify_action(self, label, window):
        return self._advance(label, window, self._source.verify_action, label)

    def verify_guard(self, stage, window):
        return self._advance('guard/' + stage, window, self._source.verify_guard, stage)

    def seal_invert_and_clean(self, window):
        return self._advance('clean-and-invert', window, self._source.seal_invert_and_clean)

    def verify_release_and_source(self, window):
        return self._advance('verify-release', window, self._source.verify_release_and_source)

    def _control(self, piece, command, window):
        self._enter(window)
        _bounded(piece, window)
        require('probe/' + piece.label == self._timeline[len(self._notes)], 'out-of-order Git control')
        origin = self._pairs[self._cursor - 1][0] if self._cursor else None
        expected = ('acquire' if self._role == 'current' else
                    ACTIONS[1] if '/90/' in piece.label else ACTIONS[0])
        require(origin == expected, 'Git control view outside its original phase')
        observations = self._observe(self._all, window)
        return self._finish(window, 'probe/' + piece.label, probes=observations,
                            originalArgvSha256=p.sha(p.canonical(command.argv)), commandExecuted=False)

    def abort(self, window):
        """Only the externally fenced owner may request a source rollback. Never certify process recovery."""
        self._enter(window)
        require(self._cursor and self._pairs[self._cursor-1][0] != 'clean-and-invert', 'no active sources')
        source = self._source.abort(window)
        git = self._git.abort(window)
        self._done = True
        return self._finish(window, 'aborted', source=source, git=git, incomplete=True)


class WorkerLease:
    def __init__(self, *, key, request, event, layout, material_inputs, git_owner, git_vault, reader_inputs):
        require(type(request) is bytes and digest(request) in REQUESTS.values(), 'exact request bytes')
        context, = [k for k,v in REQUESTS.items() if digest(request) == v]
        r = parse_request(request, *context)
        plan = r['selectedPlan']
        require(type(layout) is Layout and key in plan['jobs'], 'one immutable job layout required')
        _layout(layout, key, event)
        self.key, self.layout, self._r, self._event = key, layout, r, event.copy()
        self._pieces = schedule(plan, key)
        self._actions = {piece.label:piece for piece in self._pieces}
        self._role = key.split('/')[0]
        self._started = False
        self._audit_input = None
        self._owner = git_owner
        self._profile = r['dependencies']['profiles'][self._role]
        self._request = digest(request)
        self._roots = (layout.home, layout.compiler, layout.packages, layout.parser_owner, layout.evidence)
        paths = (*self._roots, layout.predecessor.parent, layout.temp, git_owner, git_vault)
        require(len(set(root_id(n) for n in paths)) == len(paths) and
                all(not a.is_relative_to(b) for a in paths for b in paths if a != b), 'worker overlap')
        source = SourceMaterial(key=key, request=r, event=event, layout=layout, **material_inputs)
        git = GitBinding(material=source, layout=layout, event=event, owner=git_owner, vault=git_vault)
        self.material = _BoundMaterial(source, git, key, self._pieces)
        self.readers = EvidenceReaders(material_inputs['packet'], reader_inputs, r)

    def verify_pristine(self, window):
        require(not self._started, 'one worker acquisition')
        self._started = True
        _bounded(self._actions['acquire'], window)
        identities = []
        for path in (*self._roots, self._owner):
            identities.append(root_id(path, private=True))
            require(not any(path.iterdir()), 'worker allocation not empty')
        sdk = self.readers.sdk(self._role, window)
        require(self.layout.dotnet.sha256 == sdk['fingerprint']['dotnet'], 'selected SDK launcher digest')
        value = evidence('prior-source-prerequisites', requestSha256=self._request, key=self.key,
                         sdk=sdk, rootIdentities=identities, installedSdkVerified=False)
        self.pristine = p.canonical(value)
        _within(window)
        self.material._arm(window, p.sha(self.pristine), tuple(zip((*self._roots, self._owner), identities)))
        return p.sha(self.pristine)

    def control_view(self, command, window):
        """Check only the command's fixed Git namespace. Does not dispatch or certify the original control."""
        require(type(command) is Command and command.label in self._actions, 'unknown control')
        piece = self._actions[command.label]
        require(piece.kind == 'control' and command == bind(self._r, self.key, piece, self.layout, self._event),
                'command or control binding changed')
        return self.material._control(piece, command, window)

    def inspect_sdk_output(self, process, window):
        """Process data are untrusted here. Live command and loader authentication remain external."""
        require(type(process) is Process and type(process.command) is Command
                and process.command.label in self._actions, 'exact SDK process required')
        label = process.command.label
        piece = self._actions[label]
        _bounded(piece, window)
        require(piece.kind == 'sdk' and process.command == bind(self._r, self.key, piece, self.layout, self._event)
                and window.start <= process.started_ns < process.finished_ns <= monotonic_ns() < window.term
                and process.actual_exit == 0 and process.stderr == b'' and type(process.stdout) is bytes
                and 0 < len(process.stdout) <= process.command.max_stream, 'missing, failed or mismatched SDK call')
        require(self.material.observations and
                p.decode(self.material.observations[-1])['operation'] == 'guard/' + label,
                'output outside the matching source guard')
        if label == 'restore':
            details = fresh_assets(self.readers, self.key, self.layout, window)
        elif label == 'build':
            details = build(process.stdout, self._profile['toolchain']['tfm'], layout=self.layout)
        else:
            require(label == 'audit', 'unreviewed SDK output')
            require(self._audit_input is None, 'duplicated audit process')
            details = audit(process.stdout)
            self._audit_input = (process, p.sha(process.stdout))
        _within(window)
        return p.canonical(evidence('unattested-sdk-output', label=label, details=details,
                                   streamSha256=p.sha(process.stdout), processWitnessRequired=True))

    def verify_sdk(self, process, identity, window):
        self.inspect_sdk_output(process, window)
        raise Held('external SDK process, signed restore, compiler and loaded-file provenance required')

    def inspect_audit_output(self, window):
        _bounded(self._actions['validate-audit'], window)
        require(self._audit_input is not None and self.material.observations and
                p.decode(self.material.observations[-1])['operation'] == 'inspect/audit',
                'missing preceding audit observation')
        process, prior = self._audit_input
        require(process.finished_ns <= window.start and p.sha(process.stdout) == prior and
                process.command == bind(self._r, self.key, self._actions['audit'], self.layout, self._event),
                'audit evidence binding drift')
        details = audit(process.stdout)
        _within(window)
        return p.canonical(evidence('audit-reread', details=details, processWitnessRequired=True))

    def validate_audit(self, window):
        self.inspect_audit_output(window)
        raise Held('authenticated preceding direct and transitive audit process absent')

    def supervise(self, command, window):
        raise Held('independent command namespace, authorization and descendant supervision absent')

    def guard(self, stage, window):
        raise Held('independent kernel census and verified allocation absent')

    def verify_control(self, process, identity, window):
        raise Held('independent original control process and registered observation absent')

    def verify_controls_and_prepare_tools(self, window):
        raise Held('original control observations, review scans and installed toolchain provenance absent')

    def verify_join(self, phase_output, window):
        raise Held('independent native and parser identities absent')
