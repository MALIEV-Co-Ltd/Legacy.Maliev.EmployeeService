"""Reversible Employee source lifecycle for a separate, non-enrolled validation broker.

No subject module, job, process, scanner or Git command is launched here. Actual Git,
process and service custody remain external. Each result is a source observation only.
"""
from copy import deepcopy
from time import monotonic_ns

from tools.EmployeeProtectedReceiptV2 import preflight as p
from tools.EmployeeProtectedJoinV3.compare_v1 import digest as digest_field
from tools.EmployeeProtectedJoinV3.join_v1 import number
from .material_files import OwnedTree, digest, root_id
from .material_inputs import CONTRACTS, DEFAULTS, LANES, SERVICE_EDITS, history_digest, service, sources

PRIOR = 'employee-net10-predecessor'
CONTROLS = 'employee-net11-successor-v3-0934'
CURRENT = 'employee-net11-candidate-v4'
PARSER = 'parser-source'
METADATA = PRIOR + '/.metadata-baseline'
ACTIONS = ('prepare-and-verify-three', 'apply-test-overlay', 'apply-dependency-overlay')
RECHECK = 'recheck-predecessor-and-dependencies'


def _layout(layout, role, lane, event):
    p.require(type(event) is dict and set(event) ==
              {'run', 'attempt', 'job', 'event', 'githubSha', 'head', 'contextSha256'}, 'observation fields')
    run, attempt = number(event['run']), number(event['attempt'])
    number(event['job'])
    digest_field(event['contextSha256'])
    head, actual = digest_field(event['head'], 40), digest_field(event['githubSha'], 40)
    p.require(event['event'] == 'pull_request' or (event['event'] in ('push', 'workflow_dispatch') and
              head == actual), 'event source')
    review, temp = layout.predecessor.parent, layout.temp
    peer = 'historical-dependencies' if role == 'historical' else 'candidate-dependencies'
    p.require(review.name == 'review' and layout.predecessor == review / PRIOR
              and layout.controls == review / CONTROLS and layout.parser == review / PARSER
              and layout.dependency == review / peer and layout.scratch == temp / 'private-tmp',
              'source and peer layout')
    addr = f'employee-address-input-native-{run}-{attempt}'
    sig = f'employee-signature-input-native-{run}-{attempt}'
    p.require(layout.baseline_address == temp / addr and layout.baseline_signature == temp / sig,
              'historical external baselines')
    baselines = {'metadata':('review', METADATA), 'address':('temp', addr), 'signature':('temp', sig)}
    location, relative = baselines[lane] if role == 'historical' else ('review', CURRENT)
    selector = review if location == 'review' else temp
    p.require(layout.build == selector / relative and layout.selector == selector, 'build and SDK roots')
    return {'review':review, 'temp':temp}, baselines, peer, location, relative


def _within(window):
    begin, end, last = window.start, window.term, window.stop
    p.require(type(begin) is type(end) is type(last) is int and 0 < begin <= monotonic_ns() < end <= last,
              'source operation outside owned window')


class SourceMaterial:
    """Delegate only the source portions of a lease. Never treat these hashes as completed job checks."""

    def __init__(self, *, key, request, layout, event, packet, hold, public, peers, profile):
        self._inputs = dict(request=request, packet=packet, hold=hold, profile=profile, public=public, peers=peers)
        self._source = sources(**self._inputs)
        p.require(key in self._source.roster, 'one review job')
        self._key = key
        role, lane = key.split('/')
        self._role, self._lane = role, lane
        self._event = digest(event)
        roots, self._baselines, self._peer, self._location, self._build = _layout(layout, role, lane, event)
        paths = (packet, public, peers, roots['review'], roots['temp'])
        p.require(len(set(root_id(path) for path in paths)) == len(paths) and
                  all(not a.is_relative_to(b) for a in paths for b in paths if a != b), 'separate roots')
        self._trees = {k:OwnedTree(path, reserved='private-tmp' if k == 'temp' else None)
                       for k, path in roots.items()}
        self._selector = self._source.selectors[role]
        self._allowed = {'review':set(), 'temp':set()}
        self._allowed[self._location].update(self._build + '/' + name for name in p.GENERATED)
        for peer in (DEFAULTS, CONTRACTS):
            self._allowed['review'].update(f'{self._peer}/{peer}/src/{peer}/' + leaf for leaf in ('bin', 'obj'))
        job = self._source.roster[key]
        actions = ['acquire', *(ACTIONS if role == 'historical' else (RECHECK,)), 'guard/pre-sdk']
        stages = ['pre-sdk']
        for row in job['timedCommands']:
            name = row['operation']
            stage = 'test-' + name.split('/')[-1] if '/' in name else name
            actions.extend(('guard/' + stage, 'inspect/' + name))
            stages.append(stage)
        p.require(stages + ['final'] == job['stages'], 'guard chronology')
        self._order = tuple(actions + ['guard/final', 'clean-and-invert', 'verify-release'])
        self._history = []
        self._observations = []
        self._cursor = 0
        self._poisoned = False
        self._outputs = False
        self._last = 0
        self._sealed = None
        self._pending_preparation = None

    @property
    def observations(self):
        """Canonical local source records. Retain them separately from execution and original gate evidence."""
        return tuple(self._observations)

    def _check_preparation_layout(self):
        if self._pending_preparation is not None:
            for key, (added, before) in self._pending_preparation.items():
                p.require(self._trees[key].preparation_layout(added) == before,
                          'preparation replaced or changed an existing directory or entry')

    def _snapshot(self):
        self._check_preparation_layout()
        return {key:tree.check(self._allowed[key] if self._outputs else ()) for key, tree in self._trees.items()}

    def _record(self, label, outputs, details):
        tracked = {key:{path:p.sha(raw) for path, raw in tree.files.items()} for key, tree in self._trees.items()}
        value = dict(kind='employee-source-operation-v1', scope='disposable source only', status='HOLD',
                     executionGranted=False, gitCustodyVerified=False, originalGatesSatisfied=False,
                     job=self._key, eventSha256=self._event, operation=label, binding=self._source.input_digest,
                     previousSha256=p.sha(self._observations[-1]) if self._observations else None,
                     tracked={k:dict(files=len(v), visibleInventorySha256=digest(v)) for k, v in tracked.items()},
                     originalGitInventories=self._source.anchors, generated=outputs, details=details)
        raw = p.canonical(value)
        self._observations.append(raw)
        return p.sha(raw)

    def _transition(self, root, folder, old, new, name):
        self._trees[root].transition(folder, old, new)
        self._history.append((root, folder, old, new, name))

    def _start(self):
        src = self._source
        for root, tree in self._trees.items():
            p.require(not tree.files, 'fresh controlled source root')
            if root == 'temp':
                p.require(not any((tree.root / 'private-tmp').iterdir()), 'fresh SDK scratch')
        parser = src.predecessor if self._role == 'historical' or self._lane == 'pagination' else src.current
        for folder, values in ((PRIOR, src.predecessor), (PARSER, parser), (self._peer, src.peers[self._role])):
            self._transition('review', folder, {}, values, 'export-' + folder)
        if self._role == 'historical':
            self._transition('review', CONTROLS, {}, src.controls, 'original-historical-control-closure')
        else:
            self._transition('review', CURRENT, {}, src.predecessor, 'complete-predecessor')
            self._snapshot()
            self._transition('review', CURRENT, src.predecessor, src.current, 'protected-delta')
        return dict(parserRows=len(parser), peerRows=len(src.peers[self._role]),
                    protectedDeltaApplied=self._role == 'current', originalSourceRefusalsPreserved=True)

    def _prepare(self, supervisor, window):
        records, receipts = {}, set()
        inputs = self._source.historical, self._source.history
        historical, history = deepcopy(inputs) if supervisor is not None else inputs
        for lane in LANES:
            root, folder = self._baselines[lane]
            originals, prepared = historical[lane]
            contract = history[lane]
            self._transition(root, folder, {}, originals, lane + '-original')
            self._snapshot()
            if supervisor is None:
                # Source-only comparison and rollback. No original process or preparation receipt.
                self._transition(root, folder, originals, prepared, lane + '-tests')
            else:
                additions = tuple(folder + '/' + n for n in prepared.keys() - originals.keys())
                pending = {}
                for key, tree in self._trees.items():
                    added = additions if root == key else ()
                    pending[key] = added, tree.preparation_layout(added)
                self._pending_preparation = pending
                _within(window)
                receipt = supervisor.apply(self, lane, window)
                self._check_preparation_layout()
                p.require((self._source.historical, self._source.history) == (historical, history),
                          'historical source changed during preparation')
                self._trees[root].accept_test_overlay(folder, originals, prepared)
                self._pending_preparation = None
                self._history.append((root, folder, originals, prepared, lane + '-tests'))
            self._snapshot()
            records[lane] = dict(originalFiles=len(originals), preparedFiles=len(prepared),
                                 commit=contract['gitCommit'], tree=contract['tree'],
                                 originalInventorySha256=contract['gitInventorySHA256'],
                                 overlay=sorted(contract['overlay']),
                                 preparedInventorySha256=history_digest(prepared, contract))
            if supervisor is not None:
                _within(window)
                p.require(records[lane]['preparedInventorySha256'] == contract['preparedInventorySha256'],
                          'original prepared inventory changed')
                value = digest_field(receipt)
                p.require(value not in receipts, 'reused historical preparation process')
                receipts.add(value)
                records[lane]['originalProcessSha256'] = value
        return records

    def _select(self):
        self._transition(self._location, '', {}, {'global.json':self._selector}, 'external-selector')

    def _service(self, index):
        root, folder = (self._location, self._build) if index == 0 else ('review', self._peer)
        change = SERVICE_EDITS[index]
        path = change[0]
        before = self._trees[root].files[folder + '/' + path]
        after = service(before, change, self._source.service)
        self._transition(root, folder, {path:before}, {path:after}, change[3])
        return dict(path=path, beforeSha256=p.sha(before), afterSha256=p.sha(after))

    def _reverse(self, generated):
        for root, tree in self._trees.items():
            tree.clean(self._allowed[root], generated[root])
        self._outputs = False
        steps = []
        while self._history:
            root, folder, old, new, operation = self._history[-1]
            for edit in SERVICE_EDITS:
                if edit[3] == operation:
                    name = edit[0]
                    p.require(service(new[name], edit, self._source.service, inverse=True) == old[name],
                              'exact servicing inverse')
            self._trees[root].transition(folder, new, old)
            self._history.pop()
            self._snapshot()
            steps.append(dict(operation=operation, restoredRows=len(old),
                              restoredSha256=digest({name:p.sha(value) for name, value in old.items()})))
        p.require(all(not tree.files for tree in self._trees.values()), 'unreleased source files')
        return steps

    def _act(self, label, window, *, supervisor=None):
        p.require(not self._poisoned, 'prior materialization refusal')
        self._poisoned = True
        _within(window)
        p.require(self._cursor < len(self._order) and self._order[self._cursor] == label and
                  window.start >= self._last, 'source lifecycle order')
        initial = self._snapshot()
        details = {}
        if label == 'acquire':
            details = self._start()
        elif label == ACTIONS[0]:
            details = self._prepare(supervisor, window)
        elif label == ACTIONS[1]:
            self._select()
            details = self._service(0)
        elif label == ACTIONS[2]:
            details = self._service(1)
        elif label == RECHECK:
            self._select()
        elif label == 'guard/restore':
            self._outputs = True
        elif label == 'guard/final':
            self._sealed = initial
        elif label == 'clean-and-invert':
            p.require(initial == self._sealed, 'generated state changed after final guard')
            details = dict(sealedGeneratedSha256=digest(initial), inverse=self._reverse(initial))
        elif label == 'verify-release':
            p.require(not any((self._trees['temp'].root / 'private-tmp').iterdir()) and
                      not self._history and not any(t.files for t in self._trees.values()) and
                      self._source == sources(**self._inputs), 'retained inputs or released state changed')
            details = dict(sourceRootsEmpty=True, retainedInputsMatch=True, externalReleaseStillRequired=True)
        after = self._snapshot()
        value = self._record(label, after, details)
        _within(window)
        self._last = monotonic_ns()
        self._cursor += 1
        self._poisoned = False
        return value

    def verify_pristine(self, window):
        return self._act('acquire', window)

    def verify_guard(self, stage, window):
        if type(stage) is not str:
            self._poisoned = True
            raise p.Invalid('required source guard')
        return self._act('guard/' + stage, window)

    def prepare_originals(self, supervisor, window):
        p.require(supervisor is not None and self._role == 'historical', 'original command owner')
        return self._act(ACTIONS[0], window, supervisor=supervisor)

    def verify_action(self, label, window):
        if type(label) is not str or (label not in (*ACTIONS, RECHECK) and not label.startswith('inspect/')):
            self._poisoned = True
            raise p.Invalid('not a source operation')
        return self._act(label, window)

    def seal_invert_and_clean(self, window):
        return self._act('clean-and-invert', window)

    def verify_release_and_source(self, window):
        return self._act('verify-release', window)

    def abort(self, window):
        """Attempt verified source-only rollback. Foreign or changed objects require independent recovery."""
        self._poisoned = True
        _within(window)
        actual = self._snapshot()
        p.require(not self._history or self._sealed is None or actual == self._sealed,
                  'generated outputs changed after final guard')
        actions = self._reverse(actual)
        result = self._record('aborted', self._snapshot(), dict(inverse=actions, incomplete=True))
        _within(window)
        return result
