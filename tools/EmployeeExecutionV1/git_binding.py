"""Bind the frozen source lifecycle to detached Git data. Exposes observations only, never execution."""
from pathlib import Path
from time import monotonic_ns

from tools.EmployeeProtectedReceiptV2 import preflight as p
from .git_mirror import BOX, INDEX, Mirror, integration, packets
from .material import ACTIONS, CURRENT, PRIOR, SourceMaterial, _layout, _within
from .material_files import digest, root_id
from .material_inputs import CONTRACTS, DEFAULTS


def _view(review, mounts, cwd):
    """Only the command namespace gets genuine administration. Never write .git into an export."""
    p.require(not any(review.is_relative_to(Path(n)) for n in ('/usr', '/dev', '/proc', '/home/worker'))
              and len(review.parts) >= 3 and review.name == 'review', 'private projection path')
    args = [BOX, '--die-with-parent', '--new-session', '--unshare-all', '--unshare-user', '--disable-userns',
            '--cap-drop', 'ALL', '--clearenv', '--setenv', 'HOME', '/home/worker', '--dir', '/home/worker',
            '--setenv', 'PATH', '/usr/bin:/bin', '--setenv', 'LANG', 'C.UTF-8', '--setenv', 'LC_ALL', 'C.UTF-8',
            '--ro-bind', '/usr', '/usr', '--symlink', 'usr/bin', '/bin', '--symlink', 'usr/lib', '/lib',
            '--symlink', 'usr/lib64', '/lib64', '--dev', '/dev', '--proc', '/proc', '--tmpfs', str(review)]
    for target, mirror in mounts.items():
        p.require(target.is_relative_to(review) and target != review, 'Git view path')
        for entry in sorted(target.iterdir()):
            p.require(entry.name != '.git', 'source administration refused')
            args.extend(('--ro-bind', str(entry), str(entry)))
        args.extend(('--ro-bind', str(mirror.root / '.git'), str(target / '.git')))
    # Other reviewed export entries, notably the original historical controls, remain read-only.
    for entry in sorted(review.iterdir()):
        if not any(target.is_relative_to(entry) for target in mounts):
            args.extend(('--ro-bind', str(entry), str(entry)))
    args.extend(('--remount-ro', str(review), '--chdir', str(cwd), '--'))
    return tuple(args)


class GitBinding:
    """One broker-owned mirror root and one immutable pack vault for a single SourceMaterial lease."""

    def __init__(self, *, material, layout, event, owner, vault):
        p.require(type(material) is SourceMaterial and not material.observations and not material._poisoned,
                  'fresh material required')
        role, lane = material._key.split('/')
        roots, _, peer, _, _ = _layout(layout, role, lane, event)
        p.require(digest(event) == material._event and
                  roots == {k:t.root for k,t in material._trees.items()}, 'different source lease')
        protected = list(roots.values()) + [material._inputs[k] for k in ('packet', 'public', 'peers')]
        paths = [owner, vault] + protected
        p.require(len(set(root_id(n) for n in paths)) == len(paths) and
                  all(not a.is_relative_to(b) for a in paths for b in paths if a != b),
                  'Git owner, vault or export overlap')
        self._owner = owner
        self._identity = root_id(owner, private=True)
        p.require(not any(owner.iterdir()), 'exclusive empty Git owner')
        self._vault = vault
        self._vault_id = root_id(vault)
        self._index, self._packs = packets(vault)
        self._material = material
        self._review = roots['review']
        self._role = role
        self._cwd = layout.controls if role == 'historical' else layout.predecessor
        self._targets = {'predecessor':self._review / PRIOR, role + 'Defaults':self._review / peer / DEFAULTS,
                         role + 'Contracts':self._review / peer / CONTRACTS}
        if role == 'current':
            self._targets['current'] = self._review / CURRENT
        self._mirrors = {}
        self._notes = []
        self._count = 0
        self._last = 0
        self._claim = None
        self._poisoned = self._done = False

    @property
    def observations(self):
        return tuple(self._notes)

    def _check(self):
        p.require(root_id(self._owner, private=True) == self._identity and
                  set(self._owner.iterdir()) == {m.root for m in self._mirrors.values()}, 'Git owner drift')
        p.require(root_id(self._vault) == self._vault_id and
                  packets(self._vault) == (self._index, self._packs), 'Git pack drift')
        for mirror in self._mirrors.values():
            mirror.intact()

    def _source(self, claim):
        m = self._material
        aborted = claim['operation'] == 'aborted'
        p.require(m._poisoned is aborted and m._cursor + int(aborted) == self._count
                  and len(m.observations) == self._count and p.sha(m.observations[-1]) == self._claim,
                  'source changed, refused or skipped')
        if aborted:
            p.require(not m._history and not any(t.files for t in m._trees.values()) and
                      claim['details']['incomplete'] is True, 'unconfirmed abort')
        p.same(m._snapshot(), claim['generated'], 'generated inventory drift')
        for key, tree in m._trees.items():
            seen = {name:p.sha(b) for name,b in tree.files.items()}
            p.same(claim['tracked'][key], dict(files=len(seen), visibleInventorySha256=digest(seen)),
                   'unbound visible inventory')

    def _start(self, window):
        src = self._material._source
        expected = {'predecessor':src.predecessor, 'current':src.current, 'PR118':src.current, 'PR117':None}
        for name, suffix in ((DEFAULTS, 'Defaults'), (CONTRACTS, 'Contracts')):
            expected[self._role + suffix] = {path.removeprefix(name + '/'):raw
                for path,raw in src.peers[self._role].items() if path.startswith(name + '/')}
        for key, files in expected.items():
            row = self._index[key]
            if key in src.anchors:
                required = src.anchors[key]
                p.require(row['commit'] == required['commit'] and row['tree'] == required['tree']
                          and row['count'] == required['files'], 'source anchor drift')
            self._mirrors[key] = Mirror(self._owner / key, key, self._index, self._packs, files, window)
        return integration(self._mirrors, window)

    def _join(self, key, claim):
        root = self._targets[key]
        prefix = root.relative_to(self._review).as_posix() + '/'
        mirror = self._mirrors[key]
        visible = {name.removeprefix(prefix):p.sha(raw)
                   for name,raw in self._material._trees['review'].files.items() if name.startswith(prefix)}
        extra = set(visible) - set(mirror.files)
        p.require(not extra or (key == 'predecessor' and self._role == 'historical'
                  and all(n.startswith('.metadata-baseline/') for n in extra)), 'unexpected Git worktree additions')
        p.require(all(visible.get(name) == mirror.seal[name][2] for name in mirror.files),
                  'mirror and projected source divergence')
        generated = {n.removeprefix(prefix) for n,v in claim['generated']['review'].items()
                     if v[0] == 'file' and n.startswith(prefix)}
        return extra, generated

    def _enter(self, window, next_claim, *, aborted=False):
        p.require(not self._done and not self._poisoned, 'Git lease already held or closed')
        self._poisoned = True
        _within(window)
        p.require(window.start >= self._last, 'overlapping Git operation')
        self._check()
        m = self._material
        if next_claim:
            self._count += 1
        p.require(len(m.observations) == self._count > 0, 'source action missing, skipped or repeated')
        raw = m.observations[-1]
        claim = p.decode(raw)
        if next_claim:
            expected = 'aborted' if aborted else m._order[self._count-1]
            p.require(claim['previousSha256'] == self._claim and claim['binding'] == m._source.input_digest
                      and claim['job'] == m._key and claim['eventSha256'] == m._event
                      and claim['operation'] == expected and claim['status'] == 'HOLD'
                      and all(claim[k] is False for k in
                              ('gitCustodyVerified', 'executionGranted', 'originalGatesSatisfied')),
                      'different source operation or authority')
            self._claim = p.sha(raw)
        self._source(claim)
        return claim

    def _finish(self, window, claim, kind, details):
        self._source(claim)
        self._check()
        note = dict(kind='employee-disposable-git-observation-v1', scope=kind, operation=claim['operation'],
                    sourceSha256=self._claim, packIndexSha256=INDEX, job=claim['job'], details=details,
                    previousSha256=p.sha(self._notes[-1]) if self._notes else None, status='HOLD',
                    originalGatesSatisfied=False, runtimeQualified=False, executionGranted=False)
        raw = p.canonical(note)
        _within(window)
        self._last = monotonic_ns()
        self._notes.append(raw)
        self._poisoned = False
        return p.sha(raw)

    def _release(self, claim, window):
        details = {}
        peer = self._mirrors.get('historicalDefaults')
        inverted = [r for r in claim['details']['inverse'] if r['operation'] == 'bclCryptography']
        p.require(len(inverted) == int(bool(peer and peer.applied)), 'source and Git inverse disagree')
        if inverted:
            details['inverse'] = peer.service(window, self._material._source.service, inverse=True)
        for key in tuple(self._mirrors):
            self._mirrors[key].release(window)
            del self._mirrors[key]
        details['ownedMirrorsRemoved'] = True
        return details

    def abort(self, window):
        """After a source-only cancellation, release verified mirrors without accepting the job."""
        claim = self._enter(window, True, aborted=True)
        details = self._release(claim, window)
        details['incomplete'] = True
        self._done = True
        return self._finish(window, claim, 'aborted detached mirrors', details)

    def checkpoint(self, window):
        """Call once immediately following each successful material operation in the same deadline."""
        claim = self._enter(window, True)
        operation = claim['operation']
        details = {}
        if operation == 'acquire':
            details['ancestry'] = self._start(window)
        if operation == ACTIONS[2]:
            details['overlay'] = self._mirrors['historicalDefaults'].service(window, self._material._source.service)
        if operation == 'clean-and-invert':
            details = self._release(claim, window)
        elif operation == 'verify-release':
            p.require(not self._mirrors and not any(self._owner.iterdir()), 'Git lease still populated')
            self._done = True
            details['retainedPacksUnchanged'] = True
        else:
            for key in self._targets:
                self._join(key, claim)
            details['worktrees'] = {key:dict(commit=m.row['commit'], tree=m.row['tree'], indexed=len(m.files),
                                         rawIndexSha256=m.seal['.git/index'][2], serviced=m.applied)
                                    for key,m in self._mirrors.items()}
        return self._finish(window, claim, 'detached mirrors', details)

    def observe(self, key, window):
        """Only fixed Git probes are possible. No caller-provided command, override or executable."""
        claim = self._enter(window, False)
        p.require(key in self._targets and self._mirrors, 'inactive or unreviewed Git projection')
        mounts = {root:self._mirrors[name] for name,root in self._targets.items()}
        view = _view(self._review, mounts, self._cwd)
        extra, generated = self._join(key, claim)
        proof = self._mirrors[key].verify(window, view=self._targets[key], namespace=view,
                                          extra=extra, generated=generated)
        proof.update(role=key, exactWorktree=True, commandPrivateNamespace=True, sourceUnchanged=True)
        return self._finish(window, claim, 'read-only Git probes', proof)
