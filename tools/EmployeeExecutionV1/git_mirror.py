"""Shallow, detached, process-local Git mirrors of nine authenticated, already retained heads."""
from contextlib import contextmanager
import hashlib
import os
import select
from pathlib import Path
import stat
import subprocess
from time import monotonic_ns

from tools.EmployeeProtectedReceiptV2 import preflight as p
from .material import _within
from .material_files import DIRECTORY, inspect, read_regular, relative, root_id, stable
from .material_inputs import BCL, SERVICE_EDITS, service

INDEX = 'e01b117ee7411f778a8d1836f00e9bf98592c2739cab8dd657464e6dc4540913'
PARENTS = {'current':'predecessor', 'PR118':'PR113'}
PATH = BCL.partition('/')[2]
GIT = '/usr/bin/git'
BOX = '/usr/bin/bwrap'
ENV = dict(PATH='/usr/bin:/bin', LANG='C.UTF-8', LC_ALL='C.UTF-8', GIT_ALLOW_PROTOCOL='',
           GIT_NO_LAZY_FETCH='1', GIT_NO_REPLACE_OBJECTS='1', GIT_CONFIG_NOSYSTEM='1',
           GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_COUNT='0', GIT_OPTIONAL_LOCKS='0',
           GIT_TERMINAL_PROMPT='0')


def packets(directory):
    """The retained data authority is the fixed pack set, never local repository configuration."""
    raw = p.read_file(directory / 'index.json', 8192)
    p.require(p.sha(raw) == INDEX, 'unrecognized Git inventory')
    rows = p.decode(raw)
    names = {key + '.pack' for key in rows}
    data, _, _ = inspect(directory, names | {'index.json'}, immutable=True)
    p.require(data.pop('index.json') == raw, 'Git inventory changed')
    for key, row in rows.items():
        pack = data[key + '.pack']
        p.require(len(pack) == row['packBytes'] and p.sha(pack) == row['packSha256'], 'unreviewed pack')
    return rows, data


def _query(window, cwd, *args, data=b'', namespace=()):
    _within(window)
    limit = (window.term - monotonic_ns()) / 1_000_000_000
    p.require(limit > 0, 'Git deadline exhausted')
    command = [*namespace, GIT, '-C', str(cwd), *args]
    try:
        result = subprocess.run(command, input=data, capture_output=True, env=ENV, timeout=min(8, limit),
                                close_fds=True)
    except (OSError, subprocess.SubprocessError):
        raise p.Invalid('Git observation unavailable') from None
    _within(window)
    p.require(result.returncode == 0 and not result.stderr and len(result.stdout) <= 2*p.MIB,
              'Git observation refused')
    return result.stdout


HELPER = 'b88c713253d0c5a9a4ba9f47c39ca3f29977250cf8958a14a707e8f03765a299'


def _remaining(end):
    left = (end - monotonic_ns()) / 1_000_000_000
    p.require(left > 0, 'Git deadline exhausted')
    return min(8, left)


def _mounted(namespace):
    # A bind can mask replacement of the original name. Check every projected source and
    # parent at every boundary in addition to the ordinary full source and mirror reads.
    paths = set()
    for i, value in enumerate(namespace):
        if value == '--ro-bind' and namespace[i+1] != '/usr':
            entry = Path(namespace[i+1])
            paths.update((entry, entry.parent))
    paths.add(Path(namespace[namespace.index('--tmpfs') + 1]))
    return tuple(sorted(paths))


def _exchange(probe, window, paths, before, *args):
    _within(window)
    p.require(_pins(paths) == before, 'projected Git input changed')
    end = min(window.term, monotonic_ns() + 8_000_000_000)
    token = hashlib.sha256(b'\0'.join(arg.encode() for arg in args)).digest()
    p.require(os.write(probe.stdin.fileno(), token) == len(token), 'Git query not acknowledged')
    read = probe.stdout.fileno()
    error = probe.stderr.fileno()
    monitor = select.poll()
    monitor.register(read, select.POLLIN)
    monitor.register(error, select.POLLIN)

    def receive(size):
        data = bytearray()
        while len(data) < size:
            ready = monitor.poll(int(_remaining(end) * 1000))
            p.require(ready == [(read, select.POLLIN)], 'Git query unavailable')
            part = os.read(read, min(65536, size - len(data)))
            p.require(part, 'short Git reply')
            data.extend(part)
        return bytes(data)

    size = int.from_bytes(receive(4), 'big')
    p.require(size <= 2 * p.MIB, 'long Git reply')
    reply = receive(size)
    p.require(_pins(paths) == before, 'projected Git input changed')
    _remaining(end)
    return reply


def _pins(paths):
    return tuple(stable(os.stat(path, follow_symlinks=False)) for path in paths)


@contextmanager
def _queries(window, target, namespace, key, applied):
    if not namespace:
        yield lambda *args: _query(window, target, *args)
        return
    _within(window)
    p.require(namespace[0] == BOX and namespace[-1] == '--', 'isolated Git observer required')
    mode = ('serviced' if applied else 'original') if key == 'historicalDefaults' else 'plain'
    helper = Path(__file__).with_name('git_queries.py')
    try:
        p.require(os.statvfs(helper).f_flag & os.ST_RDONLY and
                  p.sha(p.read_file(helper, 8192)) == HELPER, 'immutable Git observer required')
        paths = _mounted(namespace) + (helper,)
        before = _pins(paths)
        command = [*namespace[:-1], '--ro-bind', str(helper), '/git-queries.py', '--',
                   '/usr/bin/python3', '-IBS', '-Werror', '/git-queries.py', str(target), mode, str(window.term)]
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env=ENV, close_fds=True, bufsize=0) as probe:
            try:
                yield lambda *args: _exchange(probe, window, paths, before, *args)
                probe.stdin.close()
                p.require(probe.wait(timeout=_remaining(window.term)) == 0 and not probe.stdout.read(1)
                          and not probe.stderr.read(1) and _pins(paths) == before, 'Git query settlement')
                _within(window)
            finally:
                if probe.poll() is None:
                    probe.kill()
                    probe.wait()
    except (OSError, subprocess.SubprocessError):
        raise p.Invalid('Git observation unavailable') from None


def _record(root):
    """Physical identity and contents of all mirror paths, including only its own real administration."""
    seen = {}

    def walk(fd, prefix=''):
        first = stable(os.fstat(fd))
        for name in sorted(os.listdir(fd)):
            entry = prefix + name
            p.require(name.isprintable() and name not in ('.', '..') and
                      (name != '.git' or entry == '.git'), 'nested Git root')
            st = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if stat.S_ISDIR(st.st_mode):
                seen[entry] = ('directory', stable(st))
                child = os.open(name, DIRECTORY, dir_fd=fd)
                try:
                    p.require(stable(os.fstat(child)) == stable(st), 'Git directory replacement')
                    walk(child, entry + '/')
                finally:
                    os.close(child)
            else:
                value, checked = read_regular(fd, name, source=False)
                p.require(stable(checked) == stable(st), 'Git file replacement')
                seen[entry] = ('file', stable(st), value)
            p.require(stable(os.stat(name, dir_fd=fd, follow_symlinks=False)) == stable(st), 'Git drift')
        p.require(stable(os.fstat(fd)) == first, 'Git directory drift')

    fd = p.directory(root)
    try:
        walk(fd)
    finally:
        os.close(fd)
    return seen


def _tree(raw):
    rows = {}
    p.require(raw.endswith(b'\0'), 'Git inventory delimiter')
    for line in raw[:-1].split(b'\0'):
        left, name = line.decode().split('\t')
        mode, kind, blob = left.split()
        p.require(mode == '100644' and kind == 'blob' and name not in rows, 'Git entry mode or duplicate')
        rows[relative(name)] = blob
    return rows


def _bytes(fields):
    return b''.join(x.encode() + b'\0' for x in fields)


class Mirror:
    def __init__(self, root, key, index, packs, expected, window):
        root.mkdir(mode=0o700)
        self.root = root
        self.identity = root_id(root, private=True)
        self.key = key
        self.row = row = index[key]
        self.applied = False
        parent = PARENTS.get(key)
        group = (key, parent) if parent else (key,)
        q = lambda *args, **kw: _query(window, root, *args, **kw)
        q('init', '--quiet', '--template=', '--object-format=sha1')
        for entry in group:
            content = packs[entry + '.pack']
            report = q('index-pack', '--stdin', '--no-rev-index', data=content)
            p.require(report == b'pack\t' + content[-20:].hex().encode() + b'\n', 'Git pack identity')
        # These are the literal depth-one retained boundaries. Preserve the real parent for both joins.
        with (root / '.git/shallow').open('xb') as f:
            f.write((index[group[-1]]['commit'] + '\n').encode())
        q('checkout', '--detach', '--quiet', row['commit'])
        p.require(q('fsck', '--strict', '--no-dangling', '--no-progress') == b'', 'disconnected object check')
        p.require(not q('remote') and not q('for-each-ref'), 'detached local mirror required')
        for entry in group:
            bound = index[entry]
            raw = q('cat-file', 'commit', bound['commit'])
            head = ('tree ' + bound['tree'] + '\nparent ' + bound['parent'] + '\n').encode()
            p.require(p.git_id(b'commit', raw) == bound['commit'] and p.sha(raw) == bound['commitSha256']
                      and raw.startswith(head), 'raw commit ancestry')
        if parent:
            p.require(row['parent'] == index[parent]['commit'], 'wrong parent role')
        self.revisions = [row['commit']] + ([row['parent']] if parent else [])
        self.files = files = _tree(q('ls-tree', '-r', '-z', 'HEAD'))
        self.index = _bytes(f'100644 {files[n]} 0\t{n}' for n in sorted(files))
        self.flags = _bytes('H ' + n for n in sorted(files))
        p.require(len(files) == row['count'], 'checkout size')
        self.seal = _record(root)
        visible = {n:v[2] for n,v in self.seal.items() if v[0] == 'file' and not n.startswith('.git/')}
        p.require(set(visible) == set(files), 'checkout inventory')
        if expected is not None:
            p.same(visible, {n:p.sha(v) for n,v in expected.items()}, 'checkout and export divergence')
        self.verify(window)

    def intact(self):
        p.require(root_id(self.root, private=True) == self.identity and _record(self.root) == self.seal,
                  'detached Git state changed')

    def verify(self, window, *, view=None, namespace=(), extra=(), generated=()):
        self.intact()
        target = view or self.root
        with _queries(window, target, namespace, self.key, self.applied) as q:
            status, ignored = self._facts(q, target, extra, generated)
        self.intact()
        return dict(commit=self.row['commit'], tree=self.row['tree'], revisions=self.revisions,
                    indexed=len(self.files), indexSha256=p.sha(self.index), rawIndexSha256=self.seal['.git/index'][2],
                    unstaged=[PATH] if self.applied else [], statusSha256=p.sha(status), ignoredSha256=p.sha(ignored),
                    declaredExtras=len(extra), generated=len(generated))

    def _facts(self, q, target, extra, generated):
        p.require(q('rev-parse', '--show-toplevel') == os.fsencode(target) + b'\n' and
                  q('rev-parse', 'HEAD') == (self.row['commit'] + '\n').encode() and
                  q('rev-list', '--parents', '-n', '1', 'HEAD').decode().split() == self.revisions,
                  'worktree and parent identity')
        p.require(q('ls-files', '--stage', '-z') == self.index and q('ls-files', '-v', '-z') == self.flags
                  and not q('diff', '--cached', '--name-only', 'HEAD'), 'Git index drift')
        touched = (PATH + '\n').encode() if self.applied else b''
        # #112 asks Git for a worktree diff only on the serviced branch. A clean comparison
        # after restoring a prior mtime can refresh index stat entries even with optional locks off.
        if touched:
            p.require(q('diff', '--name-only', 'HEAD') == touched, 'unexpected unstaged change')
        status = q('status', '--porcelain', '--untracked-files=all')
        approved = (b' M ' + touched if touched else b'') + b''.join(
            ('?? ' + n + '\n').encode() for n in sorted(extra))
        p.require(status == approved, 'Git status or ignored drift')
        ignored = q('ls-files', '--others', '--ignored', '--exclude-standard', '-z')
        p.require(ignored == _bytes(sorted(generated)), 'Git status or ignored drift')
        if self.key == 'historicalDefaults':
            p.require(p.sha(q('show', 'HEAD:' + PATH)) ==
                      '8938676ca6848677628fc11fccd78774c2732a991e7f8d166f8440e448093d4a', 'BCL Git preimage')
        return status, ignored

    def service(self, window, contract, inverse=False):
        p.require(self.key == 'historicalDefaults' and self.applied is inverse, 'servicing order')
        self.verify(window)
        path = self.root / PATH
        old = path.read_bytes()
        new = service(old, SERVICE_EDITS[1], contract, inverse=inverse)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_NOFOLLOW), 'wb') as f:
            p.require(stable(os.fstat(f.fileno())) == self.seal[PATH][1], 'BCL physical preimage')
            p.require(f.write(new) == len(new), 'incomplete BCL servicing')
            f.truncate()
        changed = _record(self.root)
        p.require(changed[PATH][1][:4] == self.seal[PATH][1][:4] and changed[PATH][2] == p.sha(new)
                  and changed == self.seal | {PATH:changed[PATH]}, 'BCL-only Git worktree change')
        self.seal = changed
        self.applied = not inverse
        return self.verify(window)

    def release(self, window):
        p.require(not self.applied, 'unrestored dependency')
        self.verify(window)
        for path, row in sorted(self.seal.items(), key=lambda item:-item[0].count('/')):
            target = self.root / path
            _within(window)
            current = stable(target.stat(follow_symlinks=False))
            if row[0] == 'directory':
                p.require(current[:3] == row[1][:3], 'directory changed during release')
                target.rmdir()
            else:
                p.require(current == row[1], 'file changed during release')
                target.unlink()
        p.require(root_id(self.root, private=True) == self.identity, 'Git root replacement')
        self.root.rmdir()


def integration(mirrors, window):
    """The protected and integrated heads have equal trees and different parents and policy obligations."""
    main, pr, policy = (mirrors[k] for k in ('current', 'PR118', 'PR117'))
    p.require(main.files == pr.files and main.revisions[1] != pr.revisions[1]
              and main.revisions[0] != pr.revisions[0], 'distinct protected and PR ancestry')
    previous = _tree(_query(window, pr.root, 'ls-tree', '-r', '-z', 'HEAD^'))
    reviewed = {n:b for n,b in policy.files.items() if n.startswith(p.DRAFT)}
    names = {p.INTEGRATION + name for name in (
        'integration-manifest-v1.json', 'owner-adoption-v1.json', 'verify_integrated_source_v1.py',
        'qualify_integrated_native_v1.py', 'test_integrated_policy_v1.py')}
    names.add('.github/workflows/employee-adopted-policy-v1-draft-integration.yml')
    changed = _query(window, pr.root, 'diff', '--name-only', '-z', 'HEAD^', 'HEAD')
    p.require(len(previous) == 225 and previous.items() <= pr.files.items()
              and reviewed.items() <= pr.files.items() and reviewed and set(previous).isdisjoint(reviewed)
              and changed == _bytes(sorted(set(reviewed) | names)), 'reviewed PR input changes')
    return dict(protectedRevisions=main.revisions, integrationRevisions=pr.revisions,
                reviewedPolicy=policy.revisions[0], originalHeadAdmitted=False, policyFiles=len(reviewed),
                applicationFiles=len(previous), changeSha256=p.sha(changed))
