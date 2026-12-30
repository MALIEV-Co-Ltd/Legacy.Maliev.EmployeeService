"""Prepare one isolated Employee pagination parser view. No process or admission API."""
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import stat

from tools.EmployeeProtectedJoinV3 import phase_receiver as phase
from tools.EmployeeProtectedJoinV3.compare_v1 import digest
from tools.EmployeeProtectedJoinV3.join_v1 import number
from tools.EmployeeProtectedReceiptV2 import preflight as p
from tools.EmployeeQualificationV1.request import exclusions

PARSER = 'scripts/verify_employee_pagination_focused.py'
ROSTER = 'scripts/employee-pagination-focused-manifest.json'
RESULT = 'runner-focused/focused-proof.json'
BUILD = 'runner-focused/build.log'
SOURCE = 'c0b3ae0a8eb91cdfa35173934cd26b18f6c22420'
SUBJECT = 'e37f7fae012edb0e6c9fce8cfc0da945c44746a9'
ORIGIN = {'run', 'attempt', 'job', 'event', 'githubSha', 'head', 'contextSha256'}
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
READ_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
PRIVATE = 'parser'
MAX_REPORT = 4 * p.MIB
MAX_RECEIPT = 64 * 1024


def _event(raw):
    p.require(type(raw) is dict and set(raw) == ORIGIN, 'one original event')
    for key in ('run', 'attempt', 'job'):
        number(raw[key])
    digest(raw['contextSha256'])
    head = digest(raw['head'], 40)
    event_sha = digest(raw['githubSha'], 40)
    p.require(type(raw['event']) is str and (raw['event'] == 'pull_request' or
              (raw['event'] in ('push', 'workflow_dispatch') and event_sha == head)), 'event identity')
    return raw.copy()


def _inputs(packet, hold):
    spec = phase.plan(hold)[0][phase.PAGINATION]
    p.check_receipt(p.preflight(packet), hold)
    config = p.read_file(Path(p.__file__).with_name('contract.json'), 32768)
    p.require(p.sha(config) == p.CONTRACT, 'review reader')
    fd = p.directory(packet)
    try:
        files = p.read_packet(fd, p.decode(config))
    finally:
        os.close(fd)
    original = p.unpack(files['source-historical.zip'], source=True)
    current = p.unpack(files['source-main.zip'], source=True)
    prior = p.decode(files['tree-historical.json'])
    metadata = p.decode(current[p.DRAFT + 'pagination-v3.json'])
    data = p.decode(hold)['executionProjection']
    p.require(prior['commit'] == metadata['predecessorCommit'] == data['subject']['parent'] == SOURCE and
              data['subject']['commit'] == SUBJECT and len(original) == len(prior['files']) == 224 and
              p.tree_id(prior['files']) == prior['tree'] and
              p.source_inventory(original, prior['files']) == data['predecessorInventorySha256'],
              'complete predecessor')
    for name, key in ((PARSER, 'parser'), (ROSTER, 'roster')):
        p.require(name == spec[key] and original[name] == current[name] and
                  p.sha(original[name]) == spec[key + 'Sha256'], 'parser identity')
    manifest = p.decode(original[ROSTER])
    pins = manifest['codePins']
    scope = [row['path'] for row in pins]
    p.require(scope == metadata['historicalScope'] and len(scope) == len(set(scope)) == 88 and
              all(row['bytes'] == len(original[row['path']]) and
                  row['sha256'] == p.sha(original[row['path']]) for row in pins), 'pagination inputs')
    props = 'Directory.Build.props'
    p.require(original[props].count(b'10.0.13') == 3 and
              original[props].replace(b'10.0.13', b'10.0.16') == current[props], 'original guard refusal')
    return original, spec, manifest['behaviorHead'], data['retained']['excludedPriorTrxSha256']


def _entry(path):
    p.require(isinstance(path, Path) and path.anchor == '/' and '..' not in path.parts, 'absolute root')
    fd = p.directory(path)
    try:
        info = os.fstat(fd)
        return info.st_dev, info.st_ino
    finally:
        os.close(fd)


def _identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mode, info.st_nlink,
            info.st_mtime_ns, info.st_ctime_ns)


def _read(fd, name, limit):
    info = os.stat(name, dir_fd=fd, follow_symlinks=False)
    p.require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and not info.st_mode & 0o111
              and 0 < info.st_size <= limit, 'bounded regular file')
    with os.fdopen(os.open(name, READ_FLAGS, dir_fd=fd), 'rb') as stream:
        p.require(_identity(info) == _identity(os.fstat(stream.fileno())), 'file replaced')
        raw = stream.read(limit + 1)
        p.require(len(raw) == info.st_size and _identity(info) == _identity(os.fstat(stream.fileno())),
                  'file changed')
    p.require(_identity(info) == _identity(os.stat(name, dir_fd=fd, follow_symlinks=False)),
              'path changed')
    return raw, _identity(info)


def _layout(rows):
    tree = {}
    for path, raw in rows.items():
        parts = path.split('/')
        node = tree
        for name in parts[:-1]:
            node = node.setdefault(name, {})
        node[parts[-1]] = raw
    return tree


def _verify(fd, tree, seen, *, prefix='', read_only=False):
    p.require(set(os.listdir(fd)) == set(tree), 'exact directory contents')
    if read_only:
        p.require(os.statvfs(fd).f_flag & os.ST_RDONLY or not os.fstat(fd).st_mode & 0o222,
                  'writable pristine directory')
    for name, expected in tree.items():
        key = prefix + name
        if type(expected) is dict:
            child = os.open(name, DIR_FLAGS, dir_fd=fd)
            try:
                identity = os.fstat(child)
                _verify(child, expected, seen, prefix=key + '/', read_only=read_only)
                p.require(os.path.samestat(identity, os.stat(name, dir_fd=fd, follow_symlinks=False)),
                          'directory replaced')
            finally:
                os.close(child)
        else:
            raw, identity = _read(fd, name, MAX_REPORT if key.startswith('runner-focused/') else p.MIB)
            p.require(raw == expected, 'unexpected parser material')
            if read_only:
                p.require(os.statvfs(fd).f_flag & os.ST_RDONLY or not identity[3] & 0o222,
                          'writable pristine file')
            seen[key] = identity
    p.require(set(os.listdir(fd)) == set(tree), 'directory changed')


def _snapshot(path, files, *, read_only=False):
    seen = {}
    fd = p.directory(path)
    try:
        root = os.fstat(fd)
        _verify(fd, _layout(files), seen, read_only=read_only)
        p.require(_entry(path) == (root.st_dev, root.st_ino), 'root replaced')
    finally:
        os.close(fd)
    return seen


def _write(fd, tree, owned, prefix=''):
    for name, item in tree.items():
        path = prefix + name
        if type(item) is dict:
            os.mkdir(name, 0o700, dir_fd=fd)
            child = os.open(name, DIR_FLAGS, dir_fd=fd)
            try:
                owned[path] = os.fstat(child)
                _write(child, item, owned, path + '/')
                os.fchmod(child, 0o700 if path == 'runner-focused' else 0o500)
            finally:
                os.close(child)
        else:
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
            with os.fdopen(os.open(name, flags, 0o400, dir_fd=fd), 'wb') as stream:
                p.require(stream.write(item) == len(item), 'incomplete copy')


def _remove(fd, owned, prefix=''):
    """Only remove contents of the captured view. Never traverse a replacement directory."""
    os.fchmod(fd, 0o700)
    unknown = []
    for name in os.listdir(fd):
        path = prefix + name
        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        if stat.S_ISDIR(info.st_mode):
            if path not in owned or not os.path.samestat(info, owned[path]):
                unknown.append(path)
                continue
            child = os.open(name, DIR_FLAGS, dir_fd=fd)
            try:
                p.require(os.path.samestat(info, os.fstat(child)), 'cleanup identity')
                _remove(child, owned, path + '/')
            finally:
                os.close(child)
            os.rmdir(name, dir_fd=fd)
        else:
            os.unlink(name, dir_fd=fd)
    p.require(not unknown, 'unowned directory requires separate recovery')


@dataclass(frozen=True)
class ParserView:
    """The outer controller must independently observe the command, exit, times and custody."""
    cwd: Path
    argv: tuple[str, ...]
    _compare: Callable[[bytes, bytes], bytes]

    def receive(self, stdout: bytes, stderr: bytes) -> bytes:
        return self._compare(stdout, stderr)


def _read_receipt(root, stdout, stderr, observation, behavior, trx_sha, structure):
    p.require(type(stdout) is bytes and 0 < len(stdout) <= MAX_RECEIPT and
              type(stderr) is bytes and not stderr, 'single parser response')
    with_output = root / RESULT
    raw = p.read_file(with_output, MAX_RECEIPT)
    output = p.decode(raw)
    phase.focused_result(output, run=observation['run'], github_sha=observation['githubSha'],
                         behavior=behavior, trx_sha256=trx_sha, structure=structure)
    # The exact original writer uses indent=2 on disk and one compact line on standard output.
    p.require(raw == json.dumps(output, indent=2).encode() and
              stdout == json.dumps(output).encode() + b'\n', 'parser file and stream')
    return raw


@contextmanager
def pagination_handoff(*, packet: Path, hold: bytes, retired: bytes, later_exclusions: bytes,
                       pristine: Path, owner: Path, build_log: bytes, trx_name: str, trx: bytes, event: dict,
                       additional_exclusions: frozenset[str] = frozenset()):
    """One comparison on a private empty 0700 root. No grant, activation or native evidence producer."""
    roots = (packet, pristine, owner)
    root_ids = tuple(_entry(path) for path in roots)
    p.require(len(set(root_ids)) == 3 and not any(a.is_relative_to(b) for a in roots for b in roots if a != b),
              'separate owned roots')
    observation = _event(event)
    p.require(type(trx_name) is str and trx_name.endswith('.trx') and 4 < len(trx_name.encode()) <= 255
              and not any(c in trx_name for c in ('/', '\\', ':')) and trx_name.isprintable(), 'raw TRX name')
    phase.focused_build(build_log)
    original, spec, behavior, previous = _inputs(packet, hold)
    exclusions(retired, later_exclusions, previous)
    p.require(type(additional_exclusions) is frozenset and all(digest(s) for s in additional_exclusions),
              'additional exclusions')
    excluded = frozenset(retired.decode('ascii').splitlines() + p.decode(later_exclusions) + previous)
    checked, _, start, _ = phase.inspect(spec, trx, expected_runtime='11.0.0',
                                         excluded=excluded | additional_exclusions)
    p.require(start >= phase.SUBJECT_DATE, 'pre-subject native time')
    pristine_before = _snapshot(pristine, original, read_only=True)
    projection = original | {BUILD:build_log, 'runner-focused/native/' + trx_name:trx}
    cwd = owner / PRIVATE
    base = p.directory(owner)
    owned = {}
    active = False
    consumed = False
    accepted = None
    view = None
    try:
        parent = os.fstat(base)
        p.require((parent.st_dev, parent.st_ino) == root_ids[2] and parent.st_uid == os.geteuid()
                  and stat.S_IMODE(parent.st_mode) == 0o700 and not os.listdir(base), 'exclusive owner')
        os.mkdir(PRIVATE, 0o700, dir_fd=base)
        view = os.open(PRIVATE, DIR_FLAGS, dir_fd=base)
        child = os.fstat(view)
        _write(view, _layout(projection), owned)
        os.fchmod(view, 0o500)
        before = _snapshot(cwd, projection)

        def verify(receipt):
            p.require(tuple(_entry(path) for path in roots) == root_ids and os.listdir(base) == [PRIVATE] and
                      os.path.samestat(child, os.stat(PRIVATE, dir_fd=base, follow_symlinks=False)),
                      'projection owner changed')
            p.require(_snapshot(pristine, original, read_only=True) == pristine_before, 'pristine source changed')
            files = projection if receipt is None else projection | {RESULT:receipt}
            observed = _snapshot(cwd, files)
            p.require(all(observed[k] == v for k, v in before.items()), 'projection changed')
            return observed.get(RESULT)

        def receive(stdout, stderr):
            nonlocal accepted, consumed
            # A second response invalidates the whole exchange, even if its exception is caught.
            if consumed:
                accepted = None
            p.require(active and not consumed, 'parser response out of order')
            consumed = True
            raw = _read_receipt(cwd, stdout, stderr, observation, behavior, checked['trxSha256'],
                                checked['strictTrxStructure'])
            accepted = (raw, verify(raw))
            return raw

        verify(None)
        active = True
        yield ParserView(cwd, ('python3', '-B', PARSER, 'verify'), receive)
        p.require(accepted is not None and verify(accepted[0]) == accepted[1], 'incomplete original receipt')
    finally:
        active = False
        try:
            if view is not None:
                try:
                    _remove(view, owned)
                    p.require(os.path.samestat(os.fstat(view), os.stat(PRIVATE, dir_fd=base, follow_symlinks=False)),
                              'cleanup target changed')
                    os.rmdir(PRIVATE, dir_fd=base)
                    p.require(not os.listdir(base) and _entry(owner) == root_ids[2], 'unsettled parser owner')
                finally:
                    os.close(view)
        finally:
            os.close(base)
            p.require(tuple(_entry(path) for path in roots) == root_ids and
                      _snapshot(pristine, original, read_only=True) == pristine_before,
                      'pristine source changed during cleanup')
            p.check_receipt(p.preflight(packet), hold)
