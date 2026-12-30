"""Bounded source exports and two disposable source roots. Never follows file or directory links."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path, PurePosixPath
import stat

from tools.EmployeeProtectedReceiptV2 import preflight as p

DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
READER = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
WRITER = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW


def digest(value):
    return p.sha(p.canonical(value))


def relative(name):
    p.require(type(name) is str and name.isprintable() and '\\' not in name and ':' not in name
              and all(item not in ('', '.', '..', '.git') for item in name.split('/')), 'source path')
    return name


def stable(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def root_id(path, *, private=False):
    p.require(isinstance(path, Path) and path.anchor == '/' and '..' not in path.parts, 'absolute root')
    fd = p.directory(path)
    try:
        info = os.fstat(fd)
        if private:
            p.require(info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o700,
                      'exclusive temporary allocation')
        return info.st_dev, info.st_ino
    finally:
        os.close(fd)


def read_regular(fd, name, *, source=True):
    info = os.stat(name, dir_fd=fd, follow_symlinks=False)
    p.require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, 'one regular unlinked file required')
    if source:
        p.require(not info.st_mode & 0o111 and 0 < info.st_size <= 4*p.MIB, 'bounded source')
    sha = hashlib.sha256()
    with os.fdopen(os.open(name, READER, dir_fd=fd), 'rb') as stream:
        p.require(stable(os.fstat(stream.fileno())) == stable(info), 'source replacement')
        if source:
            result = stream.read(info.st_size + 1)
            p.require(len(result) == info.st_size, 'source size')
        else:
            # Generated outputs include large binaries and empty sentinels. Stream without a second copy.
            left = info.st_size
            while left:
                block = stream.read(min(p.MIB, left))
                p.require(block, 'short output')
                sha.update(block)
                left -= len(block)
            p.require(not stream.read(1), 'long output')
            result = sha.hexdigest()
        p.require(stable(os.fstat(stream.fileno())) == stable(info), 'source changed during read')
    p.require(stable(os.stat(name, dir_fd=fd, follow_symlinks=False)) == stable(info), 'source path drift')
    return result, info


def _dirs(paths):
    return {d.as_posix() for path in paths for d in PurePosixPath(relative(path)).parents if d.parts}


def inspect(root, files, generated=(), reserved=None, *, immutable=False):
    """Return source bytes, filesystem identities and a distinct complete generated inventory."""
    inputs, identities, outputs = {}, {}, {}
    folders = _dirs(files)
    pinned = root_id(root)

    def walk(fd, prefix='', output=False):
        before = stable(os.fstat(fd))
        ro = bool(os.statvfs(fd).f_flag & os.ST_RDONLY)
        p.require(not immutable or ro or not os.fstat(fd).st_mode & 0o222, 'writable input directory')
        for name in sorted(os.listdir(fd)):
            path = relative(prefix + name)
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            is_dir = stat.S_ISDIR(info.st_mode)
            if path == reserved:
                p.require(is_dir, 'reserved directory')
                continue
            transient = output or path in generated
            p.require(transient or path in (folders if is_dir else files), 'undeclared source path')
            if is_dir:
                if transient:
                    outputs[path] = ('directory', stat.S_IMODE(info.st_mode), stable(info))
                child = os.open(name, DIRECTORY, dir_fd=fd)
                try:
                    p.require(stable(info) == stable(os.fstat(child)), 'directory replacement')
                    walk(child, path + '/', transient)
                finally:
                    os.close(child)
                p.require(stable(info) == stable(os.stat(name, dir_fd=fd, follow_symlinks=False)),
                          'directory changed')
            else:
                p.require(path not in generated, 'generated root must be a directory')
                raw, found = read_regular(fd, name, source=not transient)
                p.require(stable(info) == stable(found), 'file identity changed')
                if transient:
                    outputs[path] = ('file', stat.S_IMODE(info.st_mode), info.st_size, raw, stable(info))
                else:
                    p.require(not immutable or ro or not info.st_mode & 0o222, 'writable input')
                    inputs[path] = raw
                    identities[path] = stable(info)
        p.require(stable(os.fstat(fd)) == before, 'directory inventory changed')

    fd = p.directory(root)
    try:
        walk(fd)
    finally:
        os.close(fd)
    p.require(root_id(root) == pinned and inputs.keys() == set(files), 'incomplete inventory')
    return inputs, identities, outputs


class OwnedTree:
    """Only files written under this initially empty private root can become a source preimage."""

    def __init__(self, root, *, reserved=None):
        self.root = root
        self.identity = root_id(root, private=True)
        self.reserved = reserved
        self.scratch = root_id(root / reserved, private=True) if reserved else None
        self.files = {}
        self.expected = {}
        self.check()

    def _root(self):
        p.require(root_id(self.root, private=True) == self.identity and
                  (not self.reserved or root_id(self.root / self.reserved, private=True) == self.scratch),
                  'allocation changed')

    @contextmanager
    def _parent(self, path, make=False):
        self._root()
        fields = relative(path).split('/')
        fd = p.directory(self.root)
        try:
            for field in fields[:-1]:
                if make:
                    try:
                        os.mkdir(field, 0o700, dir_fd=fd)
                    except FileExistsError:
                        pass
                child = os.open(field, DIRECTORY, dir_fd=fd)
                os.close(fd)
                fd = child
            yield fd, fields[-1]
        finally:
            os.close(fd)

    def check(self, generated=()):
        self._root()
        actual, locked, outputs = inspect(self.root, self.files, generated, self.reserved)
        p.require(locked == self.expected and actual == self.files, 'changed tracked inputs')
        self._root()
        return outputs

    def _change(self, key, before, after):
        p.require(self.files.get(key) == before and before != after, 'source transition')
        with self._parent(key, make=before is None) as (fd, name):
            if before is not None:
                raw, info = read_regular(fd, name)
                p.require(raw == before and stable(info) == self.expected[key], 'exact preimage')
                os.unlink(name, dir_fd=fd)
                del self.expected[key], self.files[key]
            if after is not None:
                with os.fdopen(os.open(name, WRITER, mode=0o600, dir_fd=fd), 'wb') as stream:
                    p.require(stream.write(after) == len(after), 'write incomplete')
                result, info = read_regular(fd, name)
                p.require(result == after, 'postimage mismatch')
                self.expected[key], self.files[key] = stable(info), after

    def transition(self, prefix, prior, following):
        """Verify a complete mapped transition and prune only its empty, previously tracked directories."""
        base = relative(prefix) + '/' if prefix else ''
        p.require(all(self.files.get(base + name) == content for name, content in prior.items()),
                  'mapped preimages')
        removed = set()
        for path in sorted(prior.keys() | following.keys()):
            if prior.get(path) == following.get(path):
                continue
            name = base + relative(path)
            self._change(name, prior.get(path), following.get(path))
            if path not in following:
                removed.add(name)
        if removed:
            for path in sorted(_dirs(removed) - _dirs(self.files), key=lambda s:-s.count('/')):
                with self._parent(path) as (fd, name):
                    os.rmdir(name, dir_fd=fd)

    def preparation_layout(self, additions=()):
        """Existing source directories must survive. Only parents of new test paths gain entries."""
        self._root()
        if self.reserved:
            fd = p.directory(self.root / self.reserved)
            try:
                p.require(not os.listdir(fd), 'preparation wrote to reserved scratch')
            finally:
                os.close(fd)
        folders = _dirs(self.files)
        expanded = {next(str(d) for d in PurePosixPath(relative(name)).parents if str(d) in folders)
                    for name in additions}
        identities = {}
        for name in folders:
            fd = p.directory(self.root / name)
            try:
                stamp = stable(os.fstat(fd))
                identities[name] = stamp[:3] if name in expanded else stamp
            finally:
                os.close(fd)
        return identities

    def accept_test_overlay(self, prefix, prior, following):
        """Adopt only the original verified writes made by the supervised preparation command."""
        self._root()
        base = relative(prefix) + '/'
        p.require(prior.keys() <= following.keys() and
                  {n[len(base):]:v for n,v in self.files.items() if n.startswith(base)} == prior,
                  'baseline file set or preimage')
        changed = {base + relative(n):result for n,result in following.items() if prior.get(n) != result}
        p.require(changed and all(n.startswith(base + p.SERVICE + 'Tests/') for n in changed),
                  'non-test preparation write')
        intended = self.files | changed
        contents, locked, output = inspect(self.root, intended, reserved=self.reserved)
        p.require(not output and contents == intended, 'unexpected preparation result')
        for n,identity in self.expected.items():
            # Only the metadata project is overwritten in place. A replacement is never necessary.
            p.require(locked[n][:4] == identity[:4] if n in changed else locked[n] == identity,
                      'unchanged input or original project replaced')
        p.require(all(stat.S_IMODE(locked[n][2]) == 0o600 for n in changed),
                  'non-private preparation output')
        self._root()
        self.files, self.expected = intended, locked

    def clean(self, allowed, recorded):
        p.require(self.check(allowed) == recorded, 'generated inventory drift')
        for path, row in sorted(recorded.items(), key=lambda item:-item[0].count('/')):
            p.require(any(path == name or path.startswith(name + '/') for name in allowed), 'cleanup scope')
            with self._parent(path) as (fd, name):
                if row[0] == 'directory':
                    # Removing inventoried children changes directory timestamps and link count.
                    # Preserve the captured directory's device, inode and mode throughout cleanup.
                    info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                    p.require(stable(info)[:3] == row[2][:3], 'generated directory replaced')
                    os.rmdir(name, dir_fd=fd)
                else:
                    raw, info = read_regular(fd, name, source=False)
                    p.require((stat.S_IMODE(info.st_mode), info.st_size, raw, stable(info)) == row[1:], 'cleanup identity')
                    os.unlink(name, dir_fd=fd)
        self.check()
