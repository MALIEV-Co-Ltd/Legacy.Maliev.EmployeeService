"""Employee #98 control comparisons. No dispatch, authority, SDK, workflow or external adapter."""
from dataclasses import dataclass
from time import monotonic_ns

from tools.EmployeeProtectedReceiptV2 import preflight as reader
from tools.EmployeeProtectedJoinV3 import compare_v1 as batch
from tools.EmployeeProtectedJoinV3 import trigger_equivalence_v1 as trigger
from tools.EmployeeProtectedJoinV3 import unittest_output as output
from tools.EmployeeQualificationV1 import runner

from . import process_custody as kernel
from .binding import Layout, _configuration, _layout, bind
from .budget import Held, REQUESTS, SECOND, Window, canonical, digest, request as parse, require, schedule
from .child import Process, _inspect
from .control_inputs import Configuration, check_inputs
from .driver import _event


@dataclass(frozen=True)
class ControlCapture:
    """Measurements supplied through an independent manager, never derived from an expected proof."""
    expected: kernel.Expectation
    observation: kernel.Observation
    configuration: Configuration
    source_view: str
    context: bytes
    registered: batch.Process
    step: int
    role: str
    observation_sha256: str
    member: str | None
    proof: bytes | None


@dataclass(frozen=True)
class ToolReview:
    """Addresses of verified evidence, not approvals. The host must authenticate and retain every original."""
    inventory_sha256: str
    policy_sha256: str
    profile_sha256: str
    selector_sha256: str
    archive_sha256: str
    archive_sha512: str
    archive_bytes: int
    sdk: str
    runtime: str
    scanner_contract_sha256: str
    scanner_toolchain: str
    original_obligations_sha256: str
    equivalent_controls_review_sha256: str
    companion_review_sha256: str | None
    scan_review_sha256: str
    installation_sha256: str
    archive_trust_sha256: str
    configuration_sha256: str
    python_policy_sha256: str


def _reference(raw, hold, method):
    require(type(raw) is type(hold) is type(method) is bytes, 'request or retained originals')
    reference = next((k for k, v in REQUESTS.items() if v == digest(raw)), None)
    require(reference is not None, 'unrecognized request')
    request = parse(raw, *reference)
    plan = request['selectedPlan']
    require(digest(hold) == plan['holdSha256'] and digest(method) == plan['methodSha256'], 'original inputs')
    data, review, _, _ = trigger.projection(hold, method)
    reader.same(plan['reference'], runner._reference(data, review, *reference), 'original call map')
    calls = trigger.reference_calls(data, review, *reference) | trigger.additional_calls(data, review)
    return request, calls


def _context(raw, event, plan, key, profile):
    require(type(raw) is bytes and digest(raw) == event['contextSha256'], 'unbound execution context')
    context = reader.decode(raw)
    expected = {k: event[k] for k in ('run', 'attempt', 'job')}
    expected.update(lane=key, trigger={k: plan['reference'][k] for k in ('event', 'branch')},
                    projectionSha256=plan['projectionSha256'], subject=plan['subject'],
                    toolchain=profile['toolchain'])
    extra = {'policySha256', 'executionSha256', 'laterExclusionsSha256', 'controller',
             'workflowSha256', 'workflowProjectionSha256'}
    require(type(context) is dict and canonical(context) == raw and set(context) == expected.keys() | extra,
            'original context schema')
    reader.same({k: context[k] for k in expected}, expected, 'context lane, workflow or reference')
    batch.digest(context['controller'], 40)
    kernel._hash(*(context[k] for k in extra - {'controller'}))
    return context


def _tools(result, inventory, policy, request, profile, paired):
    require(type(result) is ToolReview and result.inventory_sha256 == digest(inventory)
            and result.policy_sha256 == policy and result.profile_sha256 == digest(canonical(profile))
            and result.selector_sha256 == profile['selectorSha256'], 'pre-SDK identity or policy')
    tools = profile['toolchain']
    require(result.archive_sha256 == tools['archiveSha256'] and result.archive_sha512 == tools['archiveSha512']
            and type(result.archive_bytes) is int and result.archive_bytes == tools['archiveBytes']
            and result.sdk == tools['sdk'] and result.runtime == tools['runtime']
            and result.scanner_contract_sha256 == request['dependencies']['scannerContractSha256']
            and result.scanner_toolchain == profile['scannerToolchain']
            and result.original_obligations_sha256 ==
            request['selectedPlan']['originalObligations']['originalObligationsSha256'],
            'pinned tool or original obligation mismatch')
    kernel._hash(result.equivalent_controls_review_sha256, result.scan_review_sha256,
                 result.installation_sha256, result.archive_trust_sha256, result.configuration_sha256,
                 result.python_policy_sha256)
    if paired:
        kernel._hash(result.companion_review_sha256)
    else:
        require(result.companion_review_sha256 is None, 'no verbose companion in this job')


class ControlCustody:
    """One manager-owned instance per job. Any interruption permanently holds this comparison."""
    def __init__(self, *, request: bytes, key: str, event: dict, layout: Layout, hold: bytes, method: bytes, host):
        self._request, self._calls = _reference(request, hold, method)
        self._plan = self._request['selectedPlan']
        self._reference = self._plan['reference']
        require(type(key) is str and key in self._plan['jobs'] and type(layout) is Layout, 'worker identity')
        self._event = _event(event)
        self._key = key
        self._layout = layout
        self._request_sha = digest(request)
        self._profile = self._request['dependencies']['profiles'][key.split('/')[0]]
        self._job = self._plan['jobs'][key]
        _layout(layout, key, self._event)
        self._roots = kernel._outer(layout)
        self._host = host
        pieces = schedule(self._plan, key)
        self._pieces = tuple(item for item in pieces if item.kind == 'control')
        self._prepare, = (item for item in pieces if item.label == 'pre-sdk')
        self._first_test = min(item.step for item in pieces if item.kind == 'native')
        self._receipts = []
        self._joined = {}
        self._pairs = []
        self._tasks, self._proofs, self._operations, self._views = set(), set(), set(), set()
        self._context = self._pending = self._last = self._previous = None
        self._held = self._active = self._finished = False
        self._closed_ns = 0

    @property
    def complete(self):
        return self._finished and not self._held and not self._active

    def _check(self, piece, window):
        require(not self._held and type(window) is Window and kernel._positive(window.start, window.term, window.stop)
                and self._closed_ns <= window.start <= monotonic_ns() < window.term
                and window.term - window.start == SECOND * piece.seconds
                and window.stop - window.term == SECOND * piece.grace and kernel._outer(self._layout) == self._roots,
                'interrupted, mismatched or expired control scope')

    def _operate(self, producer, *args):
        if self._active or self._held or self._finished:
            self._held = True
            raise Held('control comparison already used')
        self._active = True
        try:
            return producer(*args)
        except BaseException:
            self._held = True
            raise
        finally:
            self._active = False

    def _save(self, piece, window, **fields):
        raw = canonical(dict(kind='employee-control-comparison-v1', key=self._key, label=piece.label,
                             requestSha256=self._request_sha, contextSha256=self._event['contextSha256'],
                             previous=self._receipts[-1] if self._receipts else None, **fields))
        self._check(piece, window)
        receipt = self._host.retain_control(self._key, raw, window)
        require(type(receipt) is str and receipt == digest(raw), 'control retention')
        self._check(piece, window)
        self._closed_ns = monotonic_ns()
        self._receipts.append(receipt)
        return receipt

    def _expected(self, piece, window):
        layout = self._layout
        command = bind(self._request, self._key, piece, layout, self._event)
        image = _inspect(command)
        writes, git = kernel._paths(layout, self._key, self._job, piece, False)
        roots = self._roots + (kernel._root(layout.scratch), kernel._root(command.cwd))
        return kernel.Expectation(self._request_sha, self._key, tuple(sorted(self._event.items())), layout,
                                  piece, window, command, None, image, None, roots, writes, git, self._previous)

    def _observations(self, piece, process, identity, source_view, capture, window):
        expected = self._expected(piece, window)
        require(type(capture) is ControlCapture and type(capture.expected) is kernel.Expectation
                and capture.expected == expected and capture.expected.sha256 == expected.sha256
                and capture.source_view == source_view and source_view not in self._views,
                'wrong source view or control operation')
        report = capture.observation
        require(type(report) is kernel.Observation and type(report.arm) is kernel.Arm,
                'missing control operation')
        tasks, proofs = kernel.compare(expected, report.arm, process, report)
        require(digest(kernel.receipt_bytes(expected, process, report)) == identity
                and report.arm.operation_sha256 not in self._operations
                and not self._tasks.intersection(tasks) and not self._proofs.intersection(proofs),
                'unregistered process or reused control measurement')
        self._tasks.update(tasks)
        self._proofs.update(proofs)
        self._operations.add(report.arm.operation_sha256)
        self._views.add(source_view)
        context = _context(capture.context, self._event, self._plan, self._key, self._profile)
        require(self._context is None or self._context == context, 'changed job context')
        self._context = context
        observed = batch.Process(identity, kernel._clock(report.direct_start_utc), kernel._clock(report.direct_exit_utc))
        output.bind_activity(observed, capture.registered)
        require(self._last is None or self._last <= observed.start, 'overlapping UTC control intervals')
        self._last = observed.end
        return observed

    def _join(self, call, row, role, item, capture):
        key = call.key
        require(type(capture.step) is int and capture.step == row['step'] and capture.role == role
                and batch.invocation_digest(call, self._context, capture.step, role, item) ==
                capture.observation_sha256, 'step, role or independent invocation mapping')
        trace = dict(step=capture.step, invocationSha256=item.process.identity,
                     observationSha256=capture.observation_sha256)
        launcher = capture.configuration.wrapper_executable
        if role == 'count-only':
            require(self._pending is None and capture.proof is None and capture.member is None,
                    'a count has no named member')
            output._transcript(call, item, False, launcher or 'python3')
            self._pending = key, item, trace, capture.registered
            return trace
        require(type(capture.proof) is bytes and capture.member == row['member'] and key not in self._joined,
                'unbound or duplicate named member')
        registered = (capture.registered,)
        earlier = prior = None
        if role == 'verbose-companion':
            require(self._pending is not None and self._pending[0] == key, 'missing original count')
            _, earlier, prior, process = self._pending
            registered = (process, capture.registered)
            self._pairs.append(key)
        else:
            require(role == 'named-original' and self._pending is None, 'command role or pairing')
        trace.update(member=capture.member, original=prior)
        measured = batch.Control(item, earlier, launcher)

        def match(observed, identity, step, limit):
            require(observed.identity == identity and step == row['step'] < limit,
                    'unbound original process or placement')

        # Step success and independent job boundaries are still required at V3 batch comparison.
        self._joined[key] = batch.join_control(call, self._context, trace, reader.decode(capture.proof),
                                               measured, registered, match, self._first_test)
        self._pending = None
        return trace

    def verify_control(self, process, identity, window, *, source_view):
        return self._operate(self._control, process, identity, window, source_view)

    def _control(self, process, identity, window, source_view):
        kernel._hash(identity, source_view)
        require(len(self._receipts) < len(self._pieces) and type(process) is Process
                and type(process.actual_exit) is int and process.actual_exit == 0, 'control slot or exit')
        piece = self._pieces[len(self._receipts)]
        self._check(piece, window)
        capture = self._host.control_capture(identity, window)
        observed = self._observations(piece, process, identity, source_view, capture, window)
        key, index = piece.label.removeprefix('control/').rsplit('/', 1)
        row = self._reference['calls'][key]
        role = row['invocations'][int(index)]['role']
        call = self._calls[key]
        report = capture.observation
        modules = check_inputs(call, self._layout, self._profile['toolchain'], report, capture.configuration)
        item = output.Invocation(observed, report.command.argv, modules, process.stdout, process.stderr,
                                 digest(report.stdout), digest(report.stderr), process.actual_exit)
        trace = self._join(call, row, role, item, capture)
        require(self._expected(piece, window) == capture.expected, 'control source drift')
        self._previous = identity
        return self._save(piece, window, trace=trace, role=role, sourceView=source_view,
                          configurationSha256=report.configuration_sha256,
                          callSha256=call.fingerprint(), source=row['source'],
                          proofSha256=digest(capture.proof) if capture.proof is not None else None)

    def verify_controls_and_prepare_tools(self, window):
        return self._operate(self._tools, window)

    def _tools(self, window):
        self._check(self._prepare, window)
        require(len(self._receipts) == len(self._pieces) and self._pending is None
                and list(self._joined) == self._reference['sequence'][self._key], 'incomplete control inventory')
        batch.check_order(self._joined)
        inventory = canonical(dict(kind='employee-pre-sdk-control-inventory-v1', requestSha256=self._request_sha,
                                   contextSha256=self._event['contextSha256'], key=self._key,
                                   slots=list(self._joined), paired=self._pairs, commands=self._receipts,
                                   originalObligations=self._plan['originalObligations']))
        review = self._host.prepare_tools(self._key, inventory, window)
        _tools(review, inventory, self._context['policySha256'], self._request, self._profile, self._pairs)
        _configuration(self._layout, self._profile, self._key)
        require(not any(self._layout.packages.iterdir()), 'nonempty private restore location before SDK')
        value = self._save(self._prepare, window, tools=kernel._plain(review))
        self._finished = True
        return value
