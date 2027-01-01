"""Exact post-guard SDK version comparison. This module never starts a process."""
from datetime import datetime, timedelta
from time import monotonic_ns
import re

from tools.EmployeeExecutionV1.binding import bind
from tools.EmployeeExecutionV1.budget import GRACE, SECOND, Window, canonical, digest, require, schedule
from tools.EmployeeExecutionV1.child import Command, Process
from tools.EmployeeExecutionV1.material import _within
from tools.EmployeeExecutionV1.worker import WorkerLease
from tools.EmployeeExecutionV1.worker_evidence import evidence
from tools.EmployeeProtectedReceiptV2 import preflight as p

SDK = {'historical': '10.0.403', 'current': '11.0.100'}
# #112 lines 138-139 and #118 lines 123-124. The tee path is an evidence destination, never a shell token.
ORIGINAL = {'historical': ('$HISTORICAL_RESULTS/sdk-version.txt', 138),
            'current': ('../runner-fresh-v4/sdk-version.txt', 123)}


def _outer(window):
    require(type(window) is Window, 'version requires the original pre-sdk step')
    _within(window)
    require(window.stop == window.term == window.start + 90 * SECOND, 'changed pre-sdk budget')


def version_window(window, *, guard_ns):
    """Share the original absolute cutoff. Never add time to an already running pre-sdk step."""
    _outer(window)
    now = monotonic_ns()
    term = window.term - GRACE * SECOND
    require(type(guard_ns) is int and window.start <= guard_ns <= now < term, 'guard or version budget')
    return Window(now, term, window.term)


def _bound(r, key, layout, event):
    role = key.split('/')[0]
    profile = r['dependencies']['profiles'][role]
    require(profile['toolchain']['sdk'] == SDK[role]
            and profile['nativeScope'] == ['restore', 'build', 'audit', 'test'], 'version scope')
    pieces = schedule(r['selectedPlan'], key)
    guard, = [x for x in pieces if x.label == 'pre-sdk']
    restore, = [x for x in pieces if x.label == 'restore']
    require(guard.seconds == 90 and not guard.grace and guard.step == 5, 'pre-sdk position')
    # Bind the same job, source, layout, SDK selector and exact isolated roots. Native-only overrides do
    # not apply to this earlier command, which must use the original dotnet executable directly.
    original = bind(r, key, restore, layout, event)
    env = dict(original.env)
    require(env.pop('GITHUB_ACTIONS') == 'false' and env.pop('UseLocalMalievDependencies') == 'true'
            and 'VSTestResultsDirectory' not in env, 'version environment')
    return Command('sdk-version', ('dotnet', '--version'), layout.build, layout.dotnet,
                   layout.search, tuple(sorted(env.items())), original.source, None, 1048576)


def version_command(lease, window):
    _outer(window)
    require(type(lease) is WorkerLease and lease.material.observations
            and p.decode(lease.material.observations[-1])['operation'] == 'guard/pre-sdk',
            'missing matching source guard')
    command = _bound(lease._r, lease.key, lease.layout, lease._event)
    _outer(window)
    return command


def _process(process, expected, identity, window):
    require(type(process) is Process and type(process.command) is Command
            and process.command == expected and type(identity) is str
            and re.fullmatch('[0-9a-f]{64}', identity) and int(identity, 16), 'unbound SDK result')
    require(type(process.image) is tuple and len(process.image) == 2 and
            all(type(n) is int and n > 0 for n in
                (process.pid, process.kernel_start_ticks, *process.image, process.started_ns, process.finished_ns)),
            'process identity')
    require(window.start <= process.started_ns < process.finished_ns <= window.term
            and process.finished_ns <= monotonic_ns(), 'SDK process deadline')
    times = tuple(datetime.fromisoformat(t) for t in (process.started_utc, process.finished_utc))
    require(times[0] < times[1] and all(t.utcoffset() == timedelta(0) for t in times), 'UTC process time')
    require(type(process.stdout) is bytes and 0 < len(process.stdout) <= expected.max_stream and
            type(process.stderr) is bytes and not process.stderr and
            type(process.actual_exit) is int and process.actual_exit == 0, 'failed SDK process or diagnostics')


def _result(process, identity, command, window, child_window, guard_ns, role, evidence_root):
    _outer(window)
    require(type(child_window) is Window and type(guard_ns) is int
            and all(type(n) is int for n in (child_window.start, child_window.term, child_window.stop))
            and window.start <= guard_ns <= child_window.start < child_window.term
            and child_window.term + GRACE * SECOND == child_window.stop == window.term,
            'version subwindow or original grace')
    _process(process, command, identity, child_window)
    raw = p.read_file(evidence_root / 'sdk-version.txt', 128)
    require(process.stdout == raw == (SDK[role] + '\n').encode('ascii'), 'wrong SDK version, output or evidence')
    path, line = ORIGINAL[role]
    result = canonical(evidence('post-guard-version-comparison', role=role, version=SDK[role],
                    processReceipt=identity, originalDestination=path, originalLine=line,
                    retained=str(evidence_root / 'sdk-version.txt'), guardNs=guard_ns,
                    parent=vars(window), child=vars(child_window), exit=process.actual_exit,
                    stdoutSha256=digest(raw), stderrSha256=digest(process.stderr),
                    subject=command.source, command=list(command.argv), cwd=str(command.cwd)))
    _outer(window)
    return result


def version_result(lease, process, identity, window, child_window, *, guard_ns):
    """The independent process witness retains even failed exits and both original byte streams."""
    return _result(process, identity, version_command(lease, window), window, child_window,
                   guard_ns, lease.key.split('/')[0], lease.layout.evidence)
