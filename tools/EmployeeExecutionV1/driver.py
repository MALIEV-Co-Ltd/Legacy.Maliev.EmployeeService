"""Non-enrolled Employee #98 process controller. No CLI, authority source, environment grants or runner fallback."""
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import re
from time import monotonic_ns, sleep

from tools.EmployeeProtectedJoinV3 import phase_receiver as receiver
from tools.EmployeeQualificationV1.request import exclusions

from .binding import Layout, bind, descriptor, one_trx
from .budget import Deadline, Held, SECOND, SETTLE, canonical, digest, profile, request, require, schedule
from .child import Process, _child
from .custody import Ledger, check_guard, reconcile, strict_json


@dataclass(frozen=True)
class Inputs:
    request: bytes
    hold: bytes
    retired: bytes
    later_exclusions: bytes
    packet: Path
    pristine: Path


@dataclass(frozen=True)
class PhaseOutput:
    identity: str
    template: str
    build: Process
    native: Process
    parser: Process
    trx_name: str
    trx: bytes
    receipt: bytes
    build_process_sha256: str
    native_process_sha256: str
    parser_process_sha256: str
    status: str = 'HOLD'


@dataclass(frozen=True)
class Proposal:
    request_sha256: str
    profile_sha256: str
    actions_sha256: str
    event: str
    branch: str
    job: str
    status: str = 'HOLD'


def proposal(raw, event, branch, job):
    r = request(raw, event, branch)
    s = r['selectedPlan']
    require(type(job) is str and job in s['jobs'], 'exact seven-job scope')
    actions = {}
    for name, block in s['jobs'].items():
        commands = {}
        for piece in schedule(s, name):
            if piece.kind in ('native', 'sdk', 'parser', 'control'):
                argv, source, _ = descriptor(block, s['reference'], piece)
                commands[piece.label] = dict(step=piece.step, argv=list(argv), source=source)
        actions[name] = commands
    return Proposal(digest(canonical(r)), digest(canonical(profile(s))), digest(canonical(actions)),
                    event, branch, job)


def _admit(proposed):
    """No authorized trust anchor, policy, issuer, manager or qualifying event is present here."""
    raise Held('independent route, manager, actual event and one-use admission absent')


def drive(inputs, event, branch, job):
    """Public entry. A request never supplies authority. There is no adapter selector."""
    proposed = proposal(inputs.request, event, branch, job)
    # A future, separately reviewed integration must authenticate all these fields, the driver, paths, binary
    # pins, exact approved schedule and execution context using an external verifier before returning a broker.
    with _admit(proposed) as manager:
        return _in_custody(proposed, inputs, manager)


def _event(job_event):
    require(type(job_event) is dict and set(job_event) ==
            {'run', 'attempt', 'job', 'event', 'head', 'githubSha', 'contextSha256'}, 'event shape')
    for field in ('run', 'attempt', 'job'):
        require(type(job_event[field]) is int and job_event[field] > 0, 'runtime identifier')
    for field in ('head', 'githubSha', 'contextSha256'):
        pattern = '[0-9a-f]{64}' if field == 'contextSha256' else '[0-9a-f]{40}'
        require(type(job_event[field]) is str and re.fullmatch(pattern, job_event[field]), 'context field')
    require(job_event['event'] in ('push', 'workflow_dispatch', 'pull_request')
            and (job_event['event'] == 'pull_request' or job_event['head'] == job_event['githubSha']),
            'actual event identity')
    return job_event.copy()


def _digest(value):
    require(type(value) is str and re.fullmatch('[a-f0-9]{64}', value), 'missing independent receipt')
    return value


def _handoff(inputs, event, state, layout):
    from .pagination import pagination_handoff
    return pagination_handoff(packet=inputs.packet, hold=inputs.hold, retired=inputs.retired,
                              later_exclusions=inputs.later_exclusions, pristine=inputs.pristine,
                              owner=layout.parser_owner, build_log=state.build.stdout,
                              trx_name=state.trx_name, trx=state.trx, event=event,
                              additional_exclusions=state.prior_exclusions)


class _Job:
    def __init__(self, proposed, inputs, custody, log):
        self.inputs = inputs
        self.key = proposed.job
        self.r = request(inputs.request, proposed.event, proposed.branch)
        self.plan = self.r['selectedPlan']
        self.job = self.plan['jobs'][self.key]
        self.phases = {p['identity']: p for p in self.job['phases']}
        role, self.lane = self.key.split('/')
        self.toolchain = self.r['dependencies']['profiles'][role]['toolchain']
        self.runtime = self.toolchain['runtime']
        self.specs, old_report = receiver.plan(inputs.hold)
        require(exclusions(inputs.retired, inputs.later_exclusions, sorted(old_report)) ==
                self.r['priorExclusions'], 'exclusion inputs')
        self.seen = set(inputs.retired.decode('ascii').splitlines()) | set(json.loads(inputs.later_exclusions))
        self.seen.update(old_report)
        self.lease = None
        self.log = log
        self.custody = custody
        self.event = _event(custody.event)
        self.build = self.native = None
        self.outputs = []
        self.guards = []
        self.process_ids = set()

    def guard(self, stage, window):
        require(stage == self.job['stages'][len(self.guards)], 'guard order')
        _digest(self.lease.material.verify_guard(stage, window))
        row = self.lease.guard(stage, window)
        sha = check_guard(row, stage, window.start, monotonic_ns(), self.lane, self.toolchain)
        self.log.note('guard', stage, streams=(row.raw_pair,), sha256=sha)
        self.guards.append(stage)

    def invoke(self, piece, window, *, view=None):
        layout = self.lease.layout
        cmd = bind(self.r, self.key, piece, layout, self.event, view=view,
                   actual_exit=self.native.actual_exit if self.native else None)
        # The manager must arm the independent watchdog, process-tree containment, persistent attribution and
        # deadline before Popen. The child has no access to controller, journal or manager privileges.
        with self.lease.supervise(cmd, window, piece=piece, view=view,
                                  actual_exit=self.native.actual_exit if self.native else None) as witness:
            self.log.note('armed', piece.label, argv=cmd.argv, program=str(cmd.program.path),
                          source=cmd.source, executableSha256=cmd.program.sha256, cwd=str(cmd.cwd))
            child = _child(cmd, window, self.log.failed)
            self.log.note('exited', piece.label, streams=(child.stdout, child.stderr), pid=child.pid,
                          birth=child.kernel_start_ticks, start=child.started_utc, end=child.finished_utc,
                          returncode=child.actual_exit)
            identity = _digest(witness.verify(child))
            require(identity not in self.process_ids, 'repeated process observation')
            self.process_ids.add(identity)
        require(cmd == bind(self.r, self.key, piece, layout, self.event, view=view,
                            actual_exit=self.native.actual_exit if self.native else None), 'source or argv drift')
        return child, identity

    def native_phase(self, piece, window):
        require(self.native is None and self.build is not None, 'native ordering')
        phase = self.phases[piece.label]
        requested = phase['requested']
        folder = self.lease.layout.evidence / requested['resultsDirectory']
        require(folder.is_absolute() and folder.resolve(strict=True) == folder and folder.is_dir()
                and not any(folder.iterdir()), 'native output root must be empty and separate')
        child, identity = self.invoke(piece, window)
        self.trx_name, self.trx = one_trx(folder, requested['filename'])
        self.log.note('report', piece.label, streams=(self.trx,), name=self.trx_name)
        require(child.actual_exit == phase['result']['exit'], 'unexpected native exit')
        prior = self.lease.additional_exclusions()
        require(type(prior) is frozenset and all(_digest(i) for i in prior), 'fresh exclusions')
        receipt, identities, start, finish = receiver.inspect(self.specs[piece.label], self.trx,
                                                              expected_runtime=self.runtime, excluded=prior | self.seen)
        require(receiver.SUBJECT_DATE <= datetime.fromisoformat(child.started_utc) <= start
                and finish <= datetime.fromisoformat(child.finished_utc), 'uncontained native interval')
        fresh = identities | {receipt['trxSha256']}
        _digest(self.lease.reserve_identities(piece.label, fresh, window))
        self.prior_exclusions = frozenset(prior | self.seen)
        self.seen.update(fresh)
        self.expected = receipt
        self.native = child
        self.native_identity = identity
        self.native_folder = folder
        self.native_key = piece.label

    def parse(self, piece, window):
        key = piece.label[len('parse/'):]
        require(self.native is not None and self.native_key == key and self.native.finished_ns <= window.start,
                'parser order')
        focused = key == receiver.PAGINATION
        handoff = (_handoff(self.inputs, self.event, self, self.lease.layout)
                   if focused else nullcontext())
        with handoff as view:
            parser, identity = self.invoke(piece, window, view=view)
            require(parser.actual_exit == 0 and not parser.stderr, 'parser exit or diagnostics')
            if focused:
                raw = view.receive(parser.stdout, parser.stderr)
            else:
                raw = parser.stdout
                require(canonical(strict_json(raw)) == canonical(self.expected), 'original parser receipt')
        require(one_trx(self.native_folder, self.trx_name) == (self.trx_name, self.trx), 'native drift')
        self.log.note('parsed', key, streams=(raw,), parser=identity)
        observed = PhaseOutput(key, self.job['build']['templateCommit'], self.build, self.native,
                               parser, self.trx_name, self.trx, raw, self.build_identity,
                               self.native_identity, identity)
        _digest(self.lease.verify_join(observed, window))
        self.outputs.append(observed)
        self.native = None

    def action(self, piece, window):
        label = piece.label
        if label == 'runner-setup':
            return _digest(self.custody.verify_setup(window))
        if label == 'acquire':
            self.lease = self.custody.acquire(window)
            require(type(self.lease.layout) is Layout, 'verified layout required')
            _digest(self.lease.verify_pristine(window))
            return _digest(self.lease.material.verify_pristine(window))
        lease = self.lease
        require(lease is not None, 'no owned allocation')
        if piece.kind == 'control':
            row, identity = self.invoke(piece, window)
            require(row.actual_exit == 0, 'control exit')
            return _digest(lease.verify_control(row, identity, window))
        if label == 'pre-sdk':
            _digest(lease.verify_controls_and_prepare_tools(window))
            self.guard('pre-sdk', window)
            return _digest(lease.verify_sdk_version(window))
        if label.startswith('guard/'):
            op = label[len('guard/'):]
            return self.guard('test-' + op.rsplit('/', 1)[1] if op in self.phases else op, window)
        if piece.kind == 'sdk':
            row, identity = self.invoke(piece, window)
            require(row.actual_exit == 0, 'SDK exit')
            if label == 'build':
                receiver.focused_build(row.stdout)
                self.build = row
                self.build_identity = identity
            return _digest(lease.verify_sdk(row, identity, window))
        if piece.kind == 'native':
            return self.native_phase(piece, window)
        if piece.kind == 'parser':
            return self.parse(piece, window)
        if piece.kind == 'settle':
            require(self.native is None and [o.identity for o in self.outputs] == list(self.phases),
                    'complete phase order required')
            remaining = window.start + SETTLE * SECOND - monotonic_ns()
            if remaining > 0:
                sleep(remaining / SECOND)
            return
        if label == 'final':
            return self.guard('final', window)
        if label == 'clean-and-invert':
            require(self.guards == self.job['stages'], 'all planned guards required')
            _digest(lease.seal_owned_inventory(window))
            _digest(lease.material.seal_invert_and_clean(window))
            return _digest(lease.clean_other_owned_outputs(window))
        if label == 'verify-release':
            _digest(lease.material.verify_release_and_source(window))
            self.released = _digest(lease.verify_release_and_source(window))
            row = lease.guard('post-cleanup', window)
            checked = check_guard(row, 'post-cleanup', window.start, monotonic_ns(), self.lane, self.toolchain)
            self.log.note('post-cleanup', self.key, streams=(row.raw_pair,), sha256=checked)
            return self.released
        if label == 'seal-and-upload':
            return _digest(self.custody.verify_unique_upload(tuple(self.outputs), self.released, window))
        if label == 'validate-audit':
            return _digest(lease.validate_audit(window))
        require(label in {'prepare-and-verify-three', 'apply-test-overlay', 'apply-dependency-overlay',
                          'recheck-predecessor-and-dependencies'}
                or label.startswith('inspect/'), 'unsupported action')
        return _digest(lease.material.verify_action(label, window))


def _in_custody(proposed, inputs, manager):
    """Called only by a separately enrolled verifier. Missing or late data end the attempt without a retry."""
    require(proposed == proposal(inputs.request, proposed.event, proposed.branch, proposed.job),
            'frozen proposal changed')
    r = request(inputs.request, proposed.event, proposed.branch)
    parts = schedule(r['selectedPlan'], proposed.job)
    timer = Deadline(parts, manager.job_start_ns, manager.expiry_ns)
    with Ledger(manager.ledger_root) as log, reconcile(log, manager, proposed.job, timer.end):
        _digest(manager.register_intent(proposed, log.last, timer.end))
        state = _Job(proposed, inputs, manager, log)
        for piece in parts:
            log.note('pending', piece.label, step=piece.step)
            step_start, step_end = manager.step_window(piece.step)
            window = timer.begin(monotonic_ns(), step_start, step_end)
            _digest(manager.check_current(proposed, piece, window))
            require(monotonic_ns() < window.term, 'expired admission')
            receipt = state.action(piece, window)
            log.note('complete', piece.label, receipt=receipt)
            timer.finish(monotonic_ns())
        return tuple(state.outputs)
