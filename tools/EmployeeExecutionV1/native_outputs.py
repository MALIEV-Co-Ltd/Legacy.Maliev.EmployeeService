"""Owned output identities for one already isolated Employee worker. No external path inventory."""
from dataclasses import dataclass
from pathlib import Path
import os
import stat
from time import monotonic_ns

from tools.EmployeeProtectedReceiptV2 import preflight as p
from .budget import canonical, digest, require
from .material_files import DIRECTORY, read_regular, relative, root_id, stable

ROOTS = ('home', 'compiler', 'packages', 'parser_owner', 'evidence', 'scratch')


@dataclass(frozen=True)
class OwnedCapture:
    """Independent host inventory and custody evidence from the externally fenced owner."""
    inventory: bytes
    operation: str
    owner_sha256: str
    writes_sha256: str
    settlement_sha256: str
    unresolved: tuple[str, ...]


def _clock(window):
    require(window.start <= monotonic_ns() < window.term, 'expired output custody')


def _empty(path):
    fd = p.directory(path)
    try:
        return not os.listdir(fd)
    finally:
        os.close(fd)


def _all(path, identity, window):
    """Use the same streaming file identities as the earlier generated-package inventory."""
    _clock(window)
    require(root_id(path, private=True) == identity, 'allocation root changed')
    rows = {}
    directories = set()

    def visit(fd, prefix):
        _clock(window)
        initial = stable(os.fstat(fd))
        require(initial[:2] not in directories, 'directory alias')
        directories.add(initial[:2])
        for name in sorted(os.listdir(fd)):
            _clock(window)
            key = relative(prefix + name)
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            require(info.st_dev == identity[0] and info.st_uid == os.geteuid(), 'unowned worker output')
            before = stable(info)
            if stat.S_ISDIR(info.st_mode):
                rows[key] = ('directory', stat.S_IMODE(info.st_mode), before)
                child = os.open(name, DIRECTORY, dir_fd=fd)
                try:
                    require(stable(os.fstat(child)) == before, 'directory changed')
                    visit(child, key + '/')
                finally:
                    os.close(child)
            else:
                value, seen = read_regular(fd, name, source=False)
                require(stable(seen) == before, 'output drift')
                rows[key] = ('file', stat.S_IMODE(info.st_mode), info.st_size, value, before)
            require(stable(os.stat(name, dir_fd=fd, follow_symlinks=False)) == before,
                    'changed output entry')
        require(stable(os.fstat(fd)) == initial, 'changed output directory')

    fd = p.directory(path)
    try:
        require(stable(os.fstat(fd))[:2] == identity, 'directory replacement')
        visit(fd, '')
    finally:
        os.close(fd)
    require(root_id(path, private=True) == identity, 'worker root replacement')
    _clock(window)
    return rows


def _remove(root, identity, rows, window):
    """Remove only previously sealed files. Every ancestor remains bound to its held descriptor."""
    _clock(window)
    require(root_id(root, private=True) == identity, 'unowned output root')
    used = set()

    def release(fd, prefix):
        selected = sorted(os.listdir(fd))
        for name in selected:
            _clock(window)
            key = relative(prefix + name)
            require(key in rows and key not in used, 'unregistered cleanup entry')
            record = rows[key]
            used.add(key)
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            require(stable(info) == record[-1], 'cleanup entry identity')
            if record[0] == 'directory':
                child = os.open(name, DIRECTORY, dir_fd=fd)
                try:
                    require(stable(os.fstat(child)) == record[-1], 'changed cleanup folder')
                    release(child, key + '/')
                    require(not os.listdir(child), 'new output during cleanup')
                    require(stable(os.stat(name, dir_fd=fd, follow_symlinks=False))[:3] == record[-1][:3]
                            == stable(os.fstat(child))[:3], 'directory exchanged')
                    _clock(window)
                    os.rmdir(name, dir_fd=fd)
                finally:
                    os.close(child)
            else:
                value, captured = read_regular(fd, name, source=False)
                require(record[0] == 'file' and value == record[3] and stable(captured) == record[-1],
                        'output bytes changed before cleanup')
                _clock(window)
                os.unlink(name, dir_fd=fd)

    fd = p.directory(root)
    try:
        require(stable(os.fstat(fd))[:2] == identity, 'wrong directory at cleanup')
        release(fd, '')
        require(used == set(rows) and not os.listdir(fd), 'partial cleanup or new output')
    finally:
        os.close(fd)
    _clock(window)
    require(root_id(root, private=True) == identity, 'allocation replacement')


def _parents(paths):
    return {str(part) for path in paths for part in Path(path).parents if part.parts}


def _contents(rows, files, folders):
    require(set(rows) == set(files) | set(folders), 'additional or missing output paths')
    for name, row in rows.items():
        if name in files:
            require(row[0] == 'file' and row[3] == files[name], 'unexpected output bytes')
        else:
            require(row[0] == 'directory', 'expected owned directory')


class Outputs:
    """No caller-selected deletion targets. Sources and Git roots are released separately by the worker."""
    def __init__(self, worker, phases, tools):
        self.paths = {name: getattr(worker.layout, name) for name in ROOTS}
        self.paths.update(review=worker.layout.predecessor.parent, temp=worker.layout.temp, git=worker._owner)
        self.identities = {k: root_id(v, private=True) for k, v in self.paths.items()}
        require(len(set(self.identities.values())) == len(self.identities) and
                all(not a.is_relative_to(b) for i, a in self.paths.items() for j, b in self.paths.items()
                    if i != j and (i, j) != ('scratch', 'temp')) and
                self.paths['scratch'] == self.paths['temp'] / 'private-tmp', 'overlapping private roots')
        self._sdk = tools['sdk']
        locations = [relative(step['requested']['resultsDirectory']) for step in phases]
        require(len(set(locations)) == len(locations) and set(locations) <=
                {'native/reader', 'native/candidate', 'native/baseline', 'native/characterizer',
                 'runner-focused/native'}, 'original native locations')
        self._directories = set(locations) | _parents(locations)
        self._prepared = self._sealed = None
        self._reports = {}

    def verify(self, worker):
        require(all(getattr(worker.layout, name) == self.paths[name] for name in ROOTS)
                and worker._owner == self.paths['git'] and worker.layout.temp == self.paths['temp']
                and worker.layout.predecessor.parent == self.paths['review']
                and self.identities == {k: root_id(v, private=True) for k,v in self.paths.items()},
                'worker output ownership drift')

    def _rows(self, key, window):
        return _all(self.paths[key], self.identities[key], window)

    def prepare(self, window):
        require(self._prepared is None and all(_empty(self.paths[k]) for k in ROOTS),
                'original output or private roots not empty')
        root = self.paths['evidence']
        fd = p.directory(root)
        try:
            require(stable(os.fstat(fd))[:2] == self.identities['evidence'], 'evidence allocation')
            for folder in sorted(self._directories):
                _clock(window)
                parts = relative(folder).split('/')
                parent = os.open(parts[0], DIRECTORY, dir_fd=fd) if len(parts) == 2 else os.dup(fd)
                try:
                    if len(parts) == 2:
                        require(stable(os.fstat(parent))[:2] == self._created_root, 'output parent replaced')
                    os.mkdir(parts[-1], mode=0o700, dir_fd=parent)
                    if len(parts) == 1:
                        self._created_root = stable(os.stat(parts[0], dir_fd=parent, follow_symlinks=False))[:2]
                finally:
                    os.close(parent)
        finally:
            os.close(fd)
        directory_rows = self._rows('evidence', window)
        _contents(directory_rows, {}, self._directories)
        require(all(row[1] == 0o700 for row in directory_rows.values()), 'non-private evidence subtree')
        self._prepared = {name: row[-1][:3] for name, row in directory_rows.items()}
        return self._prepared

    def report(self, phase, name, raw, measured, window):
        key = phase['requested']['resultsDirectory'] + '/' + relative(name)
        require(Path(name).name == name and key not in self._reports and type(measured) is tuple,
                'original report path')
        self._reports[key] = (digest(raw), measured)
        self._evidence(self._rows('evidence', window))
        return key

    def _evidence(self, rows):
        expected = {key: value[0] for key,value in self._reports.items()}
        expected['sdk-version.txt'] = digest((self._sdk + '\n').encode())
        _contents(rows, expected, self._directories)
        require(all(rows[k][-1][:3] == v for k,v in self._prepared.items()) and
                all(canonical(rows[k][-1]) == canonical(v[1]) for k,v in self._reports.items()),
                'native directory replacement or report identity')

    def _snapshot(self, window):
        return {key: self._rows(key, window) for key in ROOTS}

    def seal(self, sdk, window):
        require(self._prepared and not self._sealed, 'unprepared or duplicate seal')
        rows = self._snapshot(window)
        self._evidence(rows['evidence'])
        require(not rows['parser_owner'] and digest(canonical(rows['packages'])) == sdk['restore']['fullInventory'],
                'parser residue or changed package inventory')
        compiler = sdk['build']['compilerCopies']
        _contents(rows['compiler'], compiler, _parents(compiler))
        self._sealed = rows
        return rows

    def clean(self, window):
        require(self._sealed and self._snapshot(window) == self._sealed, 'outputs changed after seal')
        # The host must have exclusively fenced every writer and preserved originals before entry.
        for key in ('scratch', 'home', 'packages', 'compiler', 'parser_owner', 'evidence'):
            _remove(self.paths[key], self.identities[key], self._sealed[key], window)
        return self.released(window)

    def source_empty(self):
        temp = p.directory(self.paths['temp'])
        try:
            require(os.listdir(temp) == ['private-tmp'] and _empty(self.paths['git'])
                    and _empty(self.paths['review']), 'source, mirror or selector residue')
        finally:
            os.close(temp)

    def released(self, window):
        self.source_empty()
        rows = self._snapshot(window)
        require(not any(rows.values()), 'unreleased worker outputs')
        return rows
