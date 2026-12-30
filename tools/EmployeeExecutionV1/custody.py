"""Controller-only intent and capture ledger. A manager must separately authenticate release and recovery."""
from contextlib import contextmanager
from dataclasses import dataclass
import json
import os
from pathlib import Path
import stat
from time import monotonic_ns

from .budget import RELEASE, SECOND, SETTLE, canonical, digest, require


@dataclass(frozen=True)
class Witness:
    stage: str
    observed_ns: int
    free_kib: int
    unknown: int
    native: int
    raw_pair: bytes
    verified_kernel_rows: int


def strict_json(raw):
    def unique(pairs):
        require(len(dict(pairs)) == len(pairs), 'duplicate output key')
        return dict(pairs)
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique,
                      parse_constant=lambda _: require(False, 'non-finite value'))


def inspect_pair(raw, stage, lane, toolchain):
    """Check the exact stored two-row bytes. Kernel provenance and process completeness need live supervision."""
    require(type(raw) is bytes and 0 < len(raw) <= 4194304 and len(raw.splitlines()) == 2, 'guard member')
    observed, receipt = map(strict_json, raw.splitlines())
    free = observed['physicalMemFreeKiB']
    processes = observed['processes']
    require(observed['mode'] == 'process-census' and type(free) is int and free >= 4194304
            and type(processes) is list and processes, 'physical census')
    pids = set()
    for process in processes:
        pid, name, origin = process['pid'], process['identity'], process['source']
        require(type(pid) is int and pid > 0 and pid not in pids and type(name) is str and name
                and name.lower() not in {'dotnet', 'msbuild', 'testhost', 'vbcscompiler'}
                and origin in {'exe', 'sudo-readlink-exe', 'kernel-status-Kthread=1'}
                and (name == '[kernel-thread]') == (origin == 'kernel-status-Kthread=1'), 'process identity')
        pids.add(pid)
    require(receipt['census'] == dict(physicalMemFreeKiB=free, nativeProcesses=[], unknownProcesses=[])
            and type(receipt['census']['physicalMemFreeKiB']) is int and receipt['lane'] == lane
            and receipt['stage'] == stage and receipt['sdk'] == toolchain['sdk'], 'matching census')
    require(receipt['dependencyPins'] == {'Legacy.Maliev.ServiceDefaults': toolchain['serviceDefaults'],
            'Legacy.Maliev.CompatibilityContracts': toolchain['compatibilityContracts']}, 'guard peer pins')
    return free, len(pids)


def check_guard(row, stage, since, now, lane, toolchain):
    require(type(row) is Witness and row.stage == stage and type(row.observed_ns) is int
            and since <= row.observed_ns <= now, 'guard scope and time')
    require(type(row.free_kib) is int and row.free_kib >= 4194304
            and type(row.verified_kernel_rows) is int and row.verified_kernel_rows > 0
            and type(row.native) is type(row.unknown) is int and row.native == row.unknown == 0,
            'physical memory or native, unknown or unresolved process')
    require(inspect_pair(row.raw_pair, stage, lane, toolchain) == (row.free_kib, row.verified_kernel_rows),
            'actual guard pair does not match live supervisor')
    return digest(row.raw_pair)


class Ledger:
    """Exclusive private journal, no retry or deletion. A partial event remains visible after interruption."""

    def __init__(self, root: Path):
        require(root.is_absolute() and root.resolve(strict=True) == root, 'ledger identity')
        self.root = root
        self.fd = os.open(root, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
        self.index = 0
        self.last = ''
        try:
            info = os.fstat(self.fd)
            require(os.path.samestat(info, root.lstat()) and info.st_uid == os.geteuid()
                    and stat.S_IMODE(info.st_mode) == 0o700 and not os.listdir(self.fd), 'fresh owner ledger')
        except BaseException:
            os.close(self.fd)
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        os.close(self.fd)

    def _store(self, name, value):
        info = os.fstat(self.fd)
        require(os.path.samestat(info, self.root.lstat()) and info.st_uid == os.geteuid()
                and stat.S_IMODE(info.st_mode) == 0o700, 'ledger replacement or exposure')
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=self.fd)
        with os.fdopen(fd, 'wb') as stream:
            require(stream.write(value) == len(value), 'incomplete capture')
            stream.flush()
            os.fsync(stream.fileno())
            observed = os.fstat(stream.fileno())
            require(os.path.samestat(observed, os.stat(name, dir_fd=self.fd, follow_symlinks=False))
                    and observed.st_nlink == 1 and stat.S_IMODE(observed.st_mode) == 0o600
                    and observed.st_size == len(value), 'ambiguous journal entry')
        os.fsync(self.fd)
        return digest(value)

    def note(self, state, label, *, streams=None, **details):
        counter = self.index
        self.index += 1
        if streams is not None:
            details['streams'] = [self._store(f'{counter:04d}-{position}.bin', raw)
                                  for position, raw in enumerate(streams)]
        raw = canonical(dict(sequence=counter, previous=self.last, mono=monotonic_ns(), status='HOLD',
                             state=state, action=label, details=details)) + b'\n'
        self.last = self._store(f'{counter:04d}.json', raw)
        return self.last

    def failed(self, label, begin, finish, pid, status, out, err):
        self.note('unsuccessful-child', label, streams=(out, err), start=begin, finish=finish,
                  pid=pid, returncode=status)


@dataclass(frozen=True)
class Recovery:
    stopped_ns: int
    settled_ns: int
    final_guard_ns: int
    cleanup_finished_ns: int
    post_cleanup_guard_ns: int
    independent_record: bytes


def check_recovery(row, start, expiry, now):
    """A manager must independently authenticate and retain the complete failed attempt."""
    require(type(row) is Recovery and type(row.independent_record) is bytes
            and 0 < len(row.independent_record) <= 4194304, 'unconfirmed independent release')
    times = (start, row.stopped_ns, row.settled_ns, row.final_guard_ns, row.cleanup_finished_ns,
             row.post_cleanup_guard_ns, now, expiry)
    require(all(type(x) is int for x in times) and list(times) == sorted(times)
            and row.settled_ns >= row.stopped_ns + SETTLE * SECOND
            and row.post_cleanup_guard_ns <= row.final_guard_ns + RELEASE * SECOND,
            'unconfirmed recovery chronology')


@contextmanager
def reconcile(log, manager, target, end_ns):
    """Register before acquisition. Reconciliation is required even if a response or its persistence is lost."""
    log.note('intent', target)
    try:
        yield
    except BaseException as error:
        try:
            log.note('refused', target, reason=type(error).__name__)
        finally:
            # No retries, borrowed cleanup rights or writes through unverified subject paths.
            # The independent manager owns interrupted release even if this controller cannot journal it.
            start = monotonic_ns()
            response = manager.recover(target, end_ns)
            if response is None:
                log.note('release-unconfirmed', target)
            else:
                check_recovery(response, start, end_ns, monotonic_ns())
                log.note('independent-recovery-reported', target, streams=(response.independent_record,))
        raise
