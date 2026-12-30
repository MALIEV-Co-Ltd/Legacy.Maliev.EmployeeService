"""Private Employee manager comparison for planned test results and owned-output release only."""
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from time import monotonic_ns

from tools.EmployeeProtectedJoinV3 import phase_receiver as receiver
from tools.EmployeeProtectedReceiptV2 import preflight as p
from tools.EmployeeQualificationV1.request import exclusions
from .binding import Layout, one_trx
from .budget import Held, REQUESTS, Window, canonical, digest, request as parse, require, schedule
from .driver import PhaseOutput, _event
from .material import ACTIONS, RECHECK
from .native_outputs import OwnedCapture, Outputs
from .native_receipts import comparison, decode, sdk_records, sha
from .worker import WorkerLease, _bounded


def _position(worker, label, expected=None):
    """Consume the actual acquisition and command-path observations without repeating source or Git actions."""
    bound = worker.material
    observed, source, git = bound.observations, bound.source_observations, bound.git_observations
    require(observed and source and git and (expected is None or digest(observed[-1]) == expected),
            'missing worker observation')
    role = worker.key.split('/')[0]
    names = ()
    if label in (RECHECK, ACTIONS[-1]) or label.startswith('guard/'):
        names = ('predecessor', role+'Defaults', role+'Contracts') + (('current',) if role=='current' else ())
    require(len(git) > len(names), 'missing Git checkpoint or role probes')
    checkpoints = git[:len(git)-len(names)]
    combined, local, index = (decode(data[-1]) for data in (observed, source, checkpoints))
    require(all(row['operation'] == label and row['status'] == 'HOLD' and row['executionGranted'] is False
                and row['originalGatesSatisfied'] is False and row['previousSha256'] ==
                (digest(notes[-2]) if len(notes)>1 else None)
                for row,notes in ((combined,observed),(local,source),(index,checkpoints))),
            'worker ordering or predecessor receipt mismatch')
    require(combined['kind'] == 'worker-source-only' and combined['acquisition'] == digest(worker.pristine)
            and combined['source'] == digest(source[-1]) == index['sourceSha256']
            and combined['git'] == digest(checkpoints[-1]) and index['scope'] == 'detached mirrors'
            and type(combined['probes']) is dict and set(combined['probes']) == set(names)
            and local['kind'] == 'employee-source-operation-v1'
            and index['kind'] == 'employee-disposable-git-observation-v1'
            and local['job'] == index['job'] == worker.key
            and local['eventSha256'] == digest(canonical(worker._event)), 'worker, material or Git join')
    for i, name in enumerate(names, len(checkpoints)):
        row = decode(git[i])
        facts = row['details']
        require(combined['probes'][name] == digest(git[i]) and row['job'] == worker.key
                and row['scope'] == 'read-only Git probes' and row['kind'] == index['kind']
                and row['previousSha256'] == digest(git[i-1]) and row['operation'] == label
                and row['sourceSha256'] == combined['source'] and row['status'] == 'HOLD'
                and row['executionGranted'] is False and row['originalGatesSatisfied'] is False
                and facts['role'] == name and facts['sourceUnchanged'] is True
                and facts['commandPrivateNamespace'] is True and facts['exactWorktree'] is True,
                'Git probe source, role or order changed')
    return digest(observed[-1]), local, index


def _reservation(raw, identity, batch, token, key, fresh, earliest, cutoff):
    claim = decode(raw)
    sha(identity, claim['previous'])
    require(digest(raw) == identity and set(claim) == {'batch','key','action','record','previous','observed'}
            and claim['batch'] == batch and claim['key'] == token and claim['action'] == 'reserved'
            and type(claim['observed']) is int and earliest <= claim['observed'] < cutoff,
            'wrong, late or incomplete reservation')
    p.same(claim['record'], dict(phase=key, identities=digest(canonical(sorted(fresh))), observed=len(fresh)),
           'reserved phase contents')


class NativeJoin:
    """One independent manager-owned attempt. This is not an authority source or an execution API."""
    def __init__(self, *, worker, request: bytes, hold: bytes, retired: bytes, later_exclusions: bytes,
                 event: dict, host, batch_sha256: str, token: str):
        require(type(worker) is WorkerLease and type(worker.layout) is Layout
                and type(request) is type(hold) is type(retired) is type(later_exclusions) is bytes,
                'exact worker and immutable inputs')
        reference = next((v for v, pin in REQUESTS.items() if pin == digest(request)), None)
        require(reference is not None, 'unknown worker request')
        self._request = parse(request, *reference)
        self._sha = digest(request)
        self._event = _event(event)
        self._worker, self._layout, self._key = worker, worker.layout, worker.key
        self._host, self._batch, self._token = host, batch_sha256, token
        sha(self._batch, self._token, self._event['contextSha256'])
        plan = self._request['selectedPlan']
        self._job = plan['jobs'][self._key]
        self._phases = self._job['phases']
        self._steps = {p.label:p for p in schedule(plan, self._key)}
        self._specs, old = receiver.plan(hold)
        require(exclusions(retired, later_exclusions, sorted(old)) == self._request['priorExclusions'],
                'prior exclusion identities')
        self._excluded = frozenset(retired.decode('ascii').splitlines()) | frozenset(p.decode(later_exclusions)) | old
        self._tools = self._request['dependencies']['profiles'][self._key.split('/')[0]]['toolchain']
        self._owned = Outputs(worker, self._phases, self._tools)
        self._sdk = self._previous = self._last_source = None
        self._outputs, self._observations, self._records = [], {}, []
        self._sealed = self._cleaned = self._generated = self._clean_window = None
        self._used, self._task_ids = set(), set()
        self._state, self._last = 'prepare', 0
        self._active = self._held = False

    @property
    def complete(self):
        return self._state == 'released' and not self._held and not self._active

    @property
    def observations(self):
        """For independent batch verification only. A per-job comparison cannot confer qualification."""
        require(self.complete, 'release required')
        return deepcopy(self._observations)

    def _check(self, worker, step, window):
        require(not self._held and worker is self._worker and worker.layout == self._layout
                and worker._started and worker.key == self._key and worker._r == self._request
                and worker._request == self._sha and worker._profile['toolchain'] == self._tools
                and canonical(worker._event) == canonical(self._event)
                and worker._actions == self._steps and type(window) is Window
                and all(type(n) is int and n > 0 for n in (window.start, window.term, window.stop)),
                'mismatched operation, worker or job')
        _bounded(self._steps[step], window)
        self._owned.verify(worker)

    def _enter(self, worker, stage, step, window, run, *args):
        if self._active or self._held or self._state != stage:
            self._held = True
            raise Held('held or out-of-order native comparison')
        self._active = True
        try:
            self._check(worker, step, window)
            require((window == self._clean_window if stage == 'clean' else window.start >= self._last),
                    'overlapping steps or changed cleanup budget')
            next_state, detail = run(*args, window)
            self._check(worker, step, window)
            record = canonical(dict(kind='employee-native-comparison-v1', key=self._key, requestSha256=self._sha,
                                   eventSha256=digest(canonical(self._event)), batch=self._batch, token=self._token,
                                   action=stage, step=step, status='HOLD', executionGranted=False,
                                   previous=digest(self._records[-1]) if self._records else None, details=detail))
            receipt = self._host.retain_native(self._key, stage, record, window)
            require(type(receipt) is str and receipt == digest(record), 'durable native receipt')
            self._records.append(record)
            self._readback(window)
            self._check(worker, step, window)
            if stage in ('clean', 'release'):
                self._owned.released(window)
            self._state, self._last = next_state, monotonic_ns()
            require(self._last < window.term, 'late worker comparison')
            return receipt
        except BaseException:
            self._held = True
            raise
        finally:
            self._active = False

    def _readback(self, window):
        for data in self._records:
            retained = self._host.read_native(self._key, digest(data), window)
            require(type(retained) is bytes and retained == data, 'retained comparison changed')

    def prepare_native_outputs(self, worker, window):
        return self._enter(worker, 'prepare', 'pre-sdk', window, self._prepare)

    def _prepare(self, window):
        action = ACTIONS[-1] if self._key.startswith('historical/') else RECHECK
        source, _, _ = _position(self._worker, action)
        roots = self._owned.prepare(window)
        return 'join', dict(source=source, directories=roots, evidence=self._owned.identities['evidence'])

    def _sdk_data(self, window):
        facts = sdk_records(self._host.sdk_observations(self._key, window), self._worker)
        require(self._sdk is None or self._sdk == facts, 'SDK comparison history changed')
        self._sdk = facts
        return facts

    def verify_join(self, worker, output, reservation, prior, window):
        if self._state != 'join' or len(self._outputs) >= len(self._phases):
            self._held = True
            raise Held('no pending native result')
        phase = self._phases[len(self._outputs)]
        return self._enter(worker, 'join', 'parse/' + phase['identity'], window, self._join,
                           phase, output, reservation, prior)

    def _join(self, phase, output, reservation, prior, window):
        key = phase['identity']
        require(type(output) is PhaseOutput and output.identity == key and type(prior) is frozenset
                and self._excluded <= prior, 'missing prior observations, wrong phase or order')
        sha(reservation, *prior)
        source, _, _ = _position(self._worker, 'inspect/' + key)
        folder = self._layout.evidence / phase['requested']['resultsDirectory']
        require(one_trx(folder, phase['requested']['filename']) == (output.trx_name, output.trx),
                'direct report changed')
        capture = self._host.native_capture(self._key,key,window)
        sdk = self._sdk_data(window)
        item, fresh, detail, closed, cutoff = comparison(
            self._worker, phase, self._specs[key], output, capture, sdk, prior, window, self._previous)
        require(len(fresh) == phase['result']['selected'] + 2 and prior.isdisjoint(fresh),
                'retired or overlapping report identities')
        raw = self._host.reservation(self._token,key,reservation,window)
        _reservation(raw,reservation,self._batch,self._token,key,fresh,closed,min(cutoff,window.start))
        process_ids = {output.native_process_sha256, output.parser_process_sha256}
        tasks = {(p.pid,p.kernel_start_ticks) for p in (output.native,output.parser)}
        require(len(process_ids) == len(tasks) == 2 and not self._used.intersection(process_ids)
                and not self._task_ids.intersection(tasks) and output.build_process_sha256 not in process_ids,
                'reused native or parser identity')
        if self._outputs:
            previous = self._outputs[-1]
            require(previous.build == output.build and previous.parser.finished_ns <= output.native.started_ns and
                    datetime.fromisoformat(previous.parser.finished_utc) <= item.start, 'native chronology')
        self._owned.report(phase,output.trx_name,output.trx,capture.native.report_stat,window)
        self._used.update(process_ids)
        self._task_ids.update(tasks)
        self._excluded = prior | fresh
        self._outputs.append(output)
        self._observations[key] = deepcopy(item)
        self._previous = output.parser_process_sha256
        detail.update(worker=source, sdk=sdk['sha256'], reservation=reservation,
                      priorSha256=digest(canonical(sorted(prior))), priorCount=len(prior))
        return ('seal' if len(self._outputs) == len(self._phases) else 'join'), detail

    def _owned_capture(self, operation, rows, window):
        facts = self._host.owned_capture(self._key, operation, window)
        expected = canonical(dict(key=self._key, token=self._token, operation=operation,
                                  roots={k:[str(v),*self._owned.identities[k]] for k,v in self._owned.paths.items()},
                                  outputs=rows))
        require(type(facts) is OwnedCapture and facts.operation == operation and facts.unresolved == ()
                and type(facts.inventory) is bytes and facts.inventory == expected,
                'unattributed path, outstanding writer, incomplete or changed inventory')
        sha(facts.owner_sha256, facts.writes_sha256, facts.settlement_sha256)
        return dict(inventory=digest(expected), ownership=facts.owner_sha256,
                    writes=facts.writes_sha256, settlement=facts.settlement_sha256)

    def seal_owned_inventory(self, worker, outputs, window):
        result = self._enter(worker, 'seal', 'clean-and-invert', window, self._seal, outputs)
        self._sealed = result
        return result

    def _seal(self, outputs, window):
        require(type(outputs) is tuple and outputs == tuple(self._outputs)
                and len(outputs) == len(self._phases), 'incomplete native outputs')
        self._readback(window)
        source, local, _ = _position(self._worker, 'guard/final')
        sdk = self._sdk_data(window)
        generated = local['generated']
        require(set(generated) == {'review','temp'}, 'generated scope')
        for filename, pin in sdk['build']['pairs'].items():
            path = Path(filename)
            root, = (k for k in generated if path.is_relative_to(self._owned.paths[k]))
            row = generated[root][str(path.relative_to(self._owned.paths[root]))]
            require(row[0] == 'file' and row[3] == pin, 'worker output differs from validated build')
        self._generated = digest(canonical(generated))
        self._last_source = source
        self._clean_window = window
        rows = self._owned.seal(sdk,window)
        captured = self._owned_capture('seal',rows,window)
        return 'clean', dict(captured, source=source, sdk=sdk['sha256'], generated=self._generated,
                             phases=[p.identity for p in outputs])

    def clean_owned(self, worker, inventory, inverted, window):
        value = self._enter(worker, 'clean', 'clean-and-invert', window, self._clean, inventory, inverted)
        self._cleaned = value
        return value

    def _clean(self, inventory, inverted, window):
        sha(inventory, inverted)
        require(inventory == self._sealed == digest(self._records[-1]), 'different pre-inverse inventory')
        self._readback(window)
        source, local, git = _position(self._worker, 'clean-and-invert', inverted)
        require(decode(self._worker.material.observations[-1])['previousSha256'] == self._last_source
                and git['details']['ownedMirrorsRemoved'] is True
                and local['details']['sealedGeneratedSha256'] == self._generated
                and local['details']['inverse'] and not any(local['generated'].values())
                and all(v['files'] == 0 for v in local['tracked'].values()), 'unconfirmed source inverse')
        self._owned.source_empty()
        # Only after independent fencing, complete retention, seal readback and the worker's exact inverse.
        self._check(self._worker,'clean-and-invert',window)
        rows = self._owned.clean(window)
        captured = self._owned_capture('clean',rows,window)
        self._last_source = source
        return 'release', dict(captured, inverse=source, seal=inventory)

    def release(self, worker, cleaned, inverted_verified, window):
        return self._enter(worker, 'release', 'verify-release', window, self._release, cleaned, inverted_verified)

    def _release(self, cleaned, verified, window):
        sha(cleaned, verified)
        require(cleaned == self._cleaned == digest(self._records[-1]), 'different cleanup claim')
        self._readback(window)
        source, local, git = _position(self._worker, 'verify-release', verified)
        require(decode(self._worker.material.observations[-1])['previousSha256'] == self._last_source
                and git['details']['retainedPacksUnchanged'] is True
                and local['details']['sourceRootsEmpty'] is True and local['details']['retainedInputsMatch'] is True
                and local['details']['externalReleaseStillRequired'] is True
                and not any(local['generated'].values()) and all(v['files'] == 0 for v in local['tracked'].values()),
                'worker source or original input release mismatch')
        rows = self._owned.released(window)
        captured = self._owned_capture('release',rows,window)
        return 'released', dict(captured, source=source, cleanup=cleaned,
                                independentGuardAndUploadOutstanding=True)
