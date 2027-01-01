"""Owned direct child primitives. Real jobs additionally require an independent manager for the entire allocation."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
from selectors import DefaultSelector, EVENT_READ
import signal
import stat
import subprocess
from time import monotonic_ns

from .budget import SECOND, Window, require

ENV_KEYS = frozenset("""
    HOME TMPDIR RUNNER_TEMP LANG LC_ALL TZ PYTHONDONTWRITEBYTECODE PYTHONNOUSERSITE
    GITHUB_REPOSITORY GITHUB_RUN_ID GITHUB_RUN_ATTEMPT GITHUB_SHA GITHUB_ACTIONS
    EMPLOYEE_HISTORICAL_TEST_SOURCE EMPLOYEE_HISTORICAL_TEST_ADDRESS EMPLOYEE_HISTORICAL_TEST_METADATA
    EMPLOYEE_HISTORICAL_TEST_SIGNATURE EMPLOYEE_HISTORICAL_TEST_DEPS
    DOTNET_CLI_DO_NOT_USE_MSBUILD_SERVER MSBUILDDISABLENODEREUSE MalievWorkspaceRoot DOTNET_ROOT
    DOTNET_CLI_HOME NUGET_PACKAGES UseLocalMalievDependencies VSTestResultsDirectory
""".split())


@dataclass(frozen=True)
class Executable:
    path: Path
    sha256: str


@dataclass(frozen=True)
class Command:
    label: str
    argv: tuple[str, ...]
    cwd: Path
    program: Executable
    path: tuple[Path, ...]
    env: tuple[tuple[str, str], ...]
    source: str
    delegate: Executable | None = None
    max_stream: int = 1 << 20


@dataclass(frozen=True)
class Process:
    command: Command
    pid: int
    kernel_start_ticks: int
    image: tuple[int, int]
    started_ns: int
    finished_ns: int
    started_utc: str
    finished_utc: str
    actual_exit: int
    stdout: bytes = field(repr=False)
    stderr: bytes = field(repr=False)


def stable(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_uid, info.st_gid, info.st_mode,
            info.st_nlink, info.st_mtime_ns, info.st_ctime_ns)


def _immutable(path):
    for entry in (path, *path.parents):
        require(not os.access(entry, os.W_OK, effective_ids=True)
                and (entry.stat().st_uid != os.geteuid() or os.statvfs(entry).f_flag & os.ST_RDONLY),
                'writable tool or search ancestry')


def _identity(path, pin):
    require(path.is_absolute() and path == path.resolve(strict=True), 'unresolved executable')
    _immutable(path)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as handle:
        before = os.fstat(handle.fileno())
        require(stat.S_ISREG(before.st_mode) and before.st_mode & 0o111
                and not before.st_mode & 0o6022 and os.access(path, os.X_OK), 'executable mode')
        require(hashlib.file_digest(handle, 'sha256').hexdigest() == pin, 'executable digest')
        require(stable(os.fstat(handle.fileno())) == stable(before) == stable(path.lstat()), 'executable drift')
    return before.st_dev, before.st_ino


def _resolve(token, binary, path):
    require(path and len(set(path)) == len(path), 'empty or repeated executable search path')
    for item in path:
        require(item.is_absolute() and item.resolve(strict=True) == item and item.is_dir()
                and ':' not in str(item) and not item.stat().st_mode & 0o022, 'executable search root')
        _immutable(item)
    absolute = Path(token).is_absolute()
    require(absolute or ('/' not in token and token not in ('', '.', '..')), 'executable token')
    found = [d / Path(token).name for d in path if os.path.lexists(d / Path(token).name)]
    require(len(found) == 1 and found[0].resolve(strict=True) == binary.path
            and (not absolute or token == str(binary.path)), 'executable search binding')
    return _identity(binary.path, binary.sha256)


def _inspect(command):
    image = _resolve(command.argv[0], command.program, command.path)
    if command.delegate is not None:
        require(command.argv[:3] == ('timeout', '--signal=TERM', '--kill-after=15s')
                and command.argv[4] == 'dotnet', 'delegate prefix')
        _resolve('dotnet', command.delegate, command.path)
    require(command.cwd.is_absolute() and command.cwd.resolve(strict=True) == command.cwd
            and command.cwd.is_dir(), 'command working directory')
    return image


def _observe(pid, image):
    """Called while our direct child is still unreaped. Short or ambiguous observations fail closed."""
    root = Path('/proc') / str(pid)
    fields = (root / 'stat').read_bytes().rsplit(b') ', 1)[1].split()
    require((int(fields[1]), int(fields[2]), int(fields[3])) == (os.getpid(), pid, pid), 'child session')
    running = (root / 'exe').stat()
    require((running.st_dev, running.st_ino) == image, 'actual executable binding')
    return int(fields[19])


def _wait_seconds(deadline):
    return max(0, deadline - monotonic_ns()) / SECOND


def _read(process, handle, window, limit, buffers):
    with DefaultSelector() as poll:
        poll.register(handle, EVENT_READ)
        poll.register(process.stdout, EVENT_READ, 0)
        poll.register(process.stderr, EVENT_READ, 1)
        while poll.get_map():
            remaining = _wait_seconds(window.term)
            require(remaining > 0, 'direct child deadline')
            for key, _ in poll.select(remaining):
                if key.fd == handle:
                    poll.unregister(handle)
                    continue
                buf = buffers[key.data]
                chunk = os.read(key.fd, min(65536, limit - len(buf) + 1))
                if not chunk:
                    poll.unregister(key.fd)
                else:
                    require(len(chunk) <= limit - len(buf), 'raw stream bound')
                    buf.extend(chunk)
        return process.wait(timeout=_wait_seconds(window.term))


def _stop_owned(process, handle, window):
    """Signal only the still-owned direct child. External custody must reconcile descendants separately."""
    if process.returncode is not None:
        return
    if handle is None:
        # Failed to obtain pidfd. This is our own unreaped child; admission has already failed.
        process.kill()
    else:
        try:
            signal.pidfd_send_signal(handle, signal.SIGTERM)
            remaining = min(window.stop - window.term, max(0, window.stop - monotonic_ns()))
            process.wait(timeout=remaining / SECOND)
            return
        except ProcessLookupError:
            pass
        except subprocess.TimeoutExpired:
            try:
                signal.pidfd_send_signal(handle, signal.SIGKILL)
            except ProcessLookupError:
                pass
    process.wait(timeout=_wait_seconds(window.stop + SECOND))


def _child(command: Command, window: Window, on_failure):
    """Internal only. Never a generic command endpoint. No shell, inherited flags, stdin or open descriptors."""
    image = _inspect(command)
    environment = dict(command.env)
    require(len(environment) == len(command.env) and environment.keys() <= ENV_KEYS, 'duplicate or ambient configuration')
    environment['PATH'] = os.pathsep.join(map(str, command.path))
    started = monotonic_ns()
    utc = datetime.now(timezone.utc).isoformat()
    require(window.start <= started < window.term < window.stop, 'command lifetime')
    buffers = bytearray(), bytearray()
    handle = process = None
    try:
        process = subprocess.Popen(command.argv, executable=str(command.program.path), cwd=command.cwd,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   env=environment, close_fds=True, start_new_session=True, shell=False,
                                   bufsize=0, umask=0o077)
        handle = os.pidfd_open(process.pid)
        birth = _observe(process.pid, image)
        status = _read(process, handle, window, command.max_stream, buffers)
        end_utc = datetime.now(timezone.utc).isoformat()
        end = monotonic_ns()
        require(started < end <= window.term and utc < end_utc and _inspect(command) == image,
                'late or unattributed process result')
        return Process(command, process.pid, birth, image, started, end, utc, end_utc, status,
                       bytes(buffers[0]), bytes(buffers[1]))
    except BaseException:
        try:
            if process is not None:
                _stop_owned(process, handle, window)
        finally:
            on_failure(command.label, started, monotonic_ns(), process.pid if process else None,
                       process.returncode if process else None, bytes(buffers[0]), bytes(buffers[1]))
        raise
    finally:
        if handle is not None:
            os.close(handle)
        if process is not None:
            process.stdout.close()
            process.stderr.close()
