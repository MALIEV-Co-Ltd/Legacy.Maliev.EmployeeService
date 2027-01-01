"""Employee #98 private driver profile. A schedule or request never grants authority."""
from dataclasses import dataclass
import hashlib
import json
from types import MappingProxyType

SECOND = 1_000_000_000
JOB_SECONDS = 1500
GRACE = 15
NATIVE_SECONDS = 120
SETTLE = 5
RELEASE = 120
CONTROLLER = 'b85164709945083ac80b30789ea69eee1c0bb6ad'
REQUESTS = MappingProxyType({
    ('push', 'main'): 'c9c3b7bb01557af3888eb9e2d6e0637d9c76e13748814e03ac012468d1dbc583',
    ('pull_request', 'main'): '9c77a37868149b57c45ea0f74b24936275875fc68ef875bbc7d0afdc73a5dbc7',
    ('pull_request', 'develop'): 'a9a2193daed81cbd9f0fda7def4fdc417c4d5241d59326966bdef88d3c91f43e',
    ('pull_request', 'staging'): '80ece5d6672d78f5c6d117b6f10fb963f47ddef469af17b0a83c5a7f4edb749a',
})


class Held(Exception):
    """Stop admissions. Reconcile every outstanding intent, including uncertain start."""


def require(condition, reason):
    if not condition:
        raise Held(reason)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, allow_nan=False, separators=(',', ':')).encode()


def request(raw: bytes, event: str, branch: str) -> dict:
    """Only the four already frozen exact literal requests. No tree-only or recomputed substitutes."""
    require(type(raw) is bytes and type(event) is type(branch) is str
            and digest(raw) == REQUESTS.get((event, branch)), 'literal request identity')
    envelope = json.loads(raw)
    r = envelope['request']
    s = r['selectedPlan']
    ref = s['reference']
    require(digest(canonical(r)) == envelope['requestSha256']
            and digest(canonical(s)) == r['selectedPlanSha256']
            and r['controller']['commit'] == CONTROLLER and r['controller']['binding'] == 'literal-object'
            and (ref['event'], ref['branch']) == (event, branch)
            and r['status'] == 'HOLD' and not any(r['authority'].values()), 'request contract')
    return r


@dataclass(frozen=True)
class Piece:
    step: int
    label: str
    seconds: int
    kind: str = 'support'
    grace: int = 0

    @property
    def total(self):
        return self.seconds + self.grace


def native_cap(label):
    return 60 if label == 'current/metadata/reader' else NATIVE_SECONDS


def schedule(plan, key):
    """Proposed child ceilings. No increase to any outer limit or non-test command."""
    require(key in plan['jobs'], 'unknown job')
    job = plan['jobs'][key]
    ref = plan['reference']
    items = [Piece(1, 'runner-setup', 30), Piece(2, 'acquire', 25)]
    old = key.startswith('historical/')
    if old:
        items.append(Piece(3, 'prepare-and-verify-three', 8))
    for call in ref['sequence'][key]:
        step = 3
        if old and call.endswith('/90'):
            items.append(Piece(4, 'apply-test-overlay', 6))
            step = 4
        record = ref['calls'][call]
        require(ref['placements'][call] == key and 20 <= (record['dependencyDiscoveryTimeoutSeconds'] or 20),
                'control scope')
        for i, invocation in enumerate(record['invocations']):
            items.append(Piece(step, f'control/{call}/{i}', 20, 'control', GRACE))
    if old:
        items.append(Piece(4, 'apply-dependency-overlay', 6))
    else:
        items.append(Piece(4, 'recheck-predecessor-and-dependencies', 20))
    items.append(Piece(5, 'pre-sdk', 90))
    phases = {p['identity']: p for p in job['phases']}
    for row in job['timedCommands']:
        op, step, seconds = row['operation'], row['step'], row['seconds']
        phase = phases.get(op)
        if phase:
            require(native_cap(op) <= min(seconds, phase['original']['nativeTimeoutSeconds'],
                                          plan['limits']['proposedRouteCaps'][op]), 'native ceiling')
            seconds = native_cap(op)
        require(row['graceSeconds'] == GRACE, 'termination grace')
        items.append(Piece(step, 'guard/' + op, 4))
        items.append(Piece(step, op, seconds, 'native' if phase else 'sdk', GRACE))
        items.append(Piece(step, 'inspect/' + op, 4))
        if op == 'audit':
            items.append(Piece(step, 'validate-audit', 10))
        if phase:
            items.append(Piece(phase['parserStep'], 'parse/' + op, 25, 'parser', GRACE))
        require(sum(x.total for x in items if x.step == step) <= 60 * row['stepMinutes'],
                'command step would exceed original window')
    upload = job['uploadStep']
    items.extend((Piece(upload - 3, 'settle', SETTLE + 1, 'settle'),
                  Piece(upload - 3, 'final', 9),
                  Piece(upload - 2, 'clean-and-invert', 75, 'release'),
                  Piece(upload - 1, 'verify-release', 45, 'release'),
                  Piece(upload, 'seal-and-upload', 35)))
    require([i.step for i in items] == sorted(i.step for i in items)
            and sorted({i.step for i in items}) == [s['number'] for s in job['steps']]
            and len({i.label for i in items}) == len(items)
            and sum(i.total for i in items if i.kind == 'release') == RELEASE
            and sum(i.total for i in items) <= JOB_SECONDS == 60 * job['timing']['jobMinutes'],
            'job order, release or outer capacity')
    return tuple(items)


def profile(plan):
    return {job: [vars(x) for x in schedule(plan, job)] for job in plan['jobs']}


@dataclass(frozen=True)
class Window:
    start: int
    term: int
    stop: int


class Deadline:
    """Absolute monotonic ns. Account independently for elapsed setup, allocation and measured step starts."""

    def __init__(self, pieces, job_start, allocation_end):
        require(type(job_start) is type(allocation_end) is int and 0 < job_start < allocation_end,
                'job start and allocation expiry required')
        self.pieces = pieces
        self.end = min(job_start + JOB_SECONDS * SECOND, allocation_end)
        self.last = job_start
        self.index = 0
        self.current = None
        self.step = 0
        self.opened = 0
        self.step_end = 0

    def begin(self, now, step_start, step_end):
        require(self.current is None and self.index < len(self.pieces), 'out-of-order admission')
        pending = self.pieces[self.index:]
        piece = pending[0]
        require(type(now) is type(step_start) is type(step_end) is int
                and self.last <= now and 0 < step_start <= now < step_end
                and ((step_start, step_end) == (self.opened, self.step_end) if piece.step == self.step else step_start >= self.last),
                'invalid monotonic chronology or observed step window')
        require(now + sum(x.total for x in pending) * SECOND <= self.end,
                'job remainder including support and release')
        require(now + sum(x.total for x in pending if x.step == piece.step) * SECOND <= step_end,
                'step remainder including support and grace')
        self.step, self.opened, self.step_end = piece.step, step_start, step_end
        self.current = Window(now, now + piece.seconds * SECOND, now + piece.total * SECOND)
        return self.current

    def finish(self, now):
        require(self.current is not None and type(now) is int
                and self.current.start <= now <= self.current.term, 'late or missing completion')
        if self.pieces[self.index].kind == 'settle':
            require(now >= self.current.start + SETTLE * SECOND, 'insufficient settlement')
        self.last = now
        self.index += 1
        self.current = None
