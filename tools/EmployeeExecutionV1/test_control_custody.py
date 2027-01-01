"""In-memory, explicitly synthetic tests. No subject imports, child, enrollment or evidence emission."""
from dataclasses import replace
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic_ns
import unittest
import zipfile

from . import control_inputs as loads
from . import control_custody as c
from . import process_custody as kernel
from . import test_process_custody as base
from .binding import bind
from .budget import Held, REQUESTS, canonical, digest, schedule
from .child import Executable, Process

h = base.h
HOLD = Path('/sealed/hold').read_bytes()
METHOD = Path('/sealed/method.json').read_bytes()
DEFAULT = ('push', 'main')
GIT = Executable(Path('/usr/bin/git'), '356db14e102d68a1a37d8a1ac577dfd678d45d46e92f468bef8b7154e7bfdc60')
OLDER = {'test_historical_servicing_overlay': 'test_historical_servicing_overlay',
         'test_historical_bcl_servicing': 'test_historical_bcl_servicing',
         'qualify_historical_serviced_baseline': 'common', 'qualify_historical_bcl_serviced_baseline': 'parser'}


def originals(packet):
    def archive(name, pin):
        raw = (packet / name).read_bytes()
        if digest(raw) != pin:
            raise ValueError('unbound fixture archive')
        return zipfile.ZipFile(io.BytesIO(raw))
    prior = archive('source-historical.zip', '6e54b7b8fe1a700f69d67f4bad2409db3354526ed36cc2a5f3b3eaddc7627e90')
    main = archive('source-main.zip', '696b17a968075c04e63accf0c86400c0254397e9550c1d11dd7e4b383fbb18b6')
    result = {}
    for stem in loads.PINS:
        scripts = 'scripts/' + stem + '.py'
        if stem in OLDER:
            data = (packet / ('112-' + OLDER[stem] + '.source.txt')).read_bytes()
        elif scripts in prior.namelist():
            data = prior.read(scripts)
        else:
            data = main.read('review/employee-net11-successor-v3-0934/' + stem + '.py')
        if digest(data) != loads.PINS[stem]:
            raise ValueError('fixture source drift')
        result[stem] = data
    for path in ('Directory.Build.props', 'nuget.config', 'scripts/dependency-predecessors/main5f-00.bin',
                 'scripts/dependency-predecessors/main5f-11.bin', 'scripts/dependency-predecessors/main5f-12.bin'):
        result[path] = prior.read(path)
    result['Defaults'] = (packet / 'Defaults.csproj').read_bytes()
    return result


DATA = originals(Path('/sealed'))


def stage(layout, key, profile):
    def write(path, raw):
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(raw)
    for name in loads.PINS:
        root = layout.controls if name in OLDER or name in loads.BASE else layout.predecessor / 'scripts'
        write(root / (name + '.py'), DATA[name])
    for n in (11, 12):
        path = f'scripts/dependency-predecessors/main5f-{n}.bin'
        write(layout.predecessor / path, DATA[path])
    write(layout.selector / 'global.json', profile['selectorLine'].encode())
    if key == 'historical/metadata':
        for folder in (layout.predecessor, layout.build):
            write(folder / 'nuget.config', DATA['nuget.config'])
        write(layout.predecessor / 'Directory.Build.props', DATA['Directory.Build.props'])
        write(layout.build / 'Directory.Build.props', DATA['scripts/dependency-predecessors/main5f-00.bin'])
    if key.startswith('historical/'):
        write(layout.dependency / loads.DEFAULTS / loads.BCL_PROJECT, DATA['Defaults'])


def rows(call, role):
    # Synthetic values deliberately do not contain any earlier run or log bytes.
    cases, lines = [], []
    for dotted in call.names:
        name, cls, method = dotted.split('.')
        path, = (p for p in call.modules if Path(p).stem == name)
        label = '__main__' if path == call.script else name
        printed = '.'.join((label, cls, method))
        cases.append(dict(id=printed, source=path, outcome='success'))
        lines.append(f'{method} ({printed}) ... ok\n')
    text = '.' * len(cases) if role == 'count-only' else ''.join(lines)
    text += '\n' + '-' * 70 + f'\nRan {len(cases)} tests in 0.125s\n\nOK\n'
    streams = (text.encode(), b'') if call.key.endswith('/pagination') else (b'', text.encode())
    return cases, streams


class Fixture(base.FixtureHost):
    def __init__(self, root, key, ref=DEFAULT):
        super().__init__()
        self.key = key
        self.raw, self.r = base.original(ref)
        self.plan = self.r['selectedPlan']
        self.ref = self.plan['reference']
        self.profile = self.r['dependencies']['profiles'][key.split('/')[0]]
        self.layout = base.layout(root, key)
        stage(self.layout, key, self.profile)
        self.context = dict(run=678, attempt=1, job=990, lane=key, policySha256=h('policy'),
                            executionSha256=h('execution'), laterExclusionsSha256=h('later'),
                            controller='1' * 40, workflowSha256=h('workflow'), workflowProjectionSha256=h('wf'),
                            trigger=dict(event=ref[0], branch=ref[1]), projectionSha256=self.plan['projectionSha256'],
                            subject=self.plan['subject'], toolchain=self.profile['toolchain'])
        self.event = dict(base.EVENT, contextSha256=digest(canonical(self.context)))
        self.arguments = dict(request=self.raw, key=key, event=self.event, layout=self.layout, host=self)
        self.unit = c.ControlCustody(**self.arguments, hold=HOLD, method=METHOD)
        self.processes = kernel.ProcessCustody(**self.arguments)
        pieces = schedule(self.plan, key)
        self.controls = [piece for piece in pieces if piece.kind == 'control']
        self.pre, = (piece for piece in pieces if piece.label == 'pre-sdk')
        self.counter = 0
        self.records = []
        self.change = self.config = self.tools = self.streams = lambda x: x
        self.lost_control = False
        self.images = lambda t: t

    def retain_control(self, key, raw, window):
        self.records.append(json.loads(raw))
        return h('lost') if self.lost_control else digest(raw)

    def prepare_tools(self, key, inventory, window):
        profile, tools = self.profile, self.profile['toolchain']
        self.inventory = json.loads(inventory)
        return self.tools(c.ToolReview(
            digest(inventory), h('policy'), digest(canonical(profile)), profile['selectorSha256'],
            tools['archiveSha256'], tools['archiveSha512'], tools['archiveBytes'], tools['sdk'], tools['runtime'],
            self.r['dependencies']['scannerContractSha256'], profile['scannerToolchain'],
            self.plan['originalObligations']['originalObligationsSha256'], h('equivalence'),
            h('pair decision') if self.inventory['paired'] else None, h('scan'), h('installation'),
            h('trust'), h('config'), h('python')))

    def control_capture(self, identity, window):
        return self.change(self.capture)

    def _child_projection(self, expected, call, pid, task, started):
        config = self.layout
        family = call.key.split('/')[-1]
        imports, helpers, projections, children = [], [], [], []
        stem = Path(next(iter(call.modules))).stem
        parent = (pid, 345678)
        settings = self.profile['toolchain']

        def static(owner, names, scripts=True):
            root = config.predecessor / 'scripts' if scripts else config.controls
            for name in names:
                imports.append(loads.Load(owner, name, root / (name + '.py'), DATA[name]))

        def helper(args, binary, stdout=b''):
            index = len(children)
            ident = h((task, 'helper', index))
            origin = monotonic_ns()
            info = binary.path.stat()
            children.append(kernel.Task(pid + 1 + index, 990, parent, pid, pid, origin, origin,
                                        monotonic_ns(), binary, (info.st_dev, info.st_ino), 0, ident))
            helpers.append(loads.Helper(ident, config.controls, args, stdout, b''))
            return ident

        def project(owner, count):
            for _ in range(count):
                root = config.predecessor.parent / (loads.PREFIX + 'sample' + str(len(projections)))
                projections.append(loads.Projection(owner, root, monotonic_ns(), monotonic_ns(), loads.HISTORY))
            return root

        for path in call.modules:
            file = Path(path)
            origin = config.controls / file.name if call.key.startswith('historical/') else config.predecessor / path
            imports.append(loads.Load(task, '__main__' if call.script == path else file.stem, origin, DATA[file.stem]))
        if family == '79':
            static(task, loads.BASE + (loads.OVERLAY,), False)
            for lane, tail in loads._scripts(DATA[stem]):
                target = config.scratch / ('tmp' + str(len(children))) / 'baseline'
                program = ('from pathlib import Path\nimport qualify_historical_serviced_baseline as q\n'
                           f'source=Path({str(config.predecessor)!r})\nbase=Path({str(target)!r})\n'
                           f'lane={lane!r}\n' + tail)
                child = helper((str(config.python.path), '-B', '-c', program), config.python)
                static(child, loads.BASE + (loads.OVERLAY,), False)
                static(child, loads.COMMON)
                if lane != 'metadata':
                    static(child, (loads.ADDRESS,))
                if lane == 'signature':
                    static(child, (loads.SIGNATURE,))
                project(child, 3)
                children[-1] = replace(children[-1], exited_ns=monotonic_ns())
        elif family == '90':
            static(task, loads.BASE + (loads.BCL,), False)
            for _ in range(2):
                for name, key in ((loads.DEFAULTS, 'serviceDefaults'), (loads.CONTRACTS, 'compatibilityContracts')):
                    args = ('git', '-C', str(config.dependency / name))
                    helper(args + ('rev-parse', 'HEAD'), GIT, (settings[key] + '\n').encode())
                    helper(args + ('status', '--porcelain', '--untracked-files=all'), GIT)
                    if key == 'serviceDefaults':
                        helper(args + ('show', 'HEAD:' + loads.BCL_PROJECT), GIT, DATA['Defaults'])
        else:
            static(task, loads.COMMON)
            if family in ('metadata', 'pagination', 'dependency'):
                for name in ('address', 'signature'):
                    root = config.scratch / ('employee-dependency-control-' + name) / 'source/scripts'
                    imports.append(loads.Load(task, '_dependency_address_current', root / (loads.ADDRESS + '.py'),
                                              DATA[loads.ADDRESS]))
                imports.append(loads.Load(task, '__main__', root / (loads.SIGNATURE + '.py'), DATA[loads.SIGNATURE]))
            if family in loads.OLD:
                root = project(task, 2)
                alias, stem, n, _ = loads.OLD[family]
                imports.append(loads.Load(task, alias, root / 'scripts' / (stem + '.py'),
                                          DATA['scripts/dependency-predecessors/main5f-' + n + '.bin']))
            if family in ('address', 'signature'):
                static(task, (loads.ADDRESS,))
            if family == 'signature':
                static(task, (loads.SIGNATURE,))
        control = self.config(loads.Configuration(
            self.arm.operation_sha256, digest(loads.transient_policy(expected.command, self.layout)),
            self.layout.python.sha256, h('policy'), h('runtime'), h('diagnostics'), (),
            str(self.layout.python.path) if family == 'dependency' else None,
            tuple(imports), tuple(helpers), tuple(projections)))
        direct = kernel.Task(pid, 345678, self.arm.owner, pid, pid, started, started, monotonic_ns(),
                             self.layout.python, expected.image, 0, task)
        return control, (direct, *self.images(children))

    def capture_next(self):
        piece = self.controls[self.counter]
        self.counter += 1
        pid = 99000 + self.counter * 50
        slot, index = piece.label.removeprefix('control/').rsplit('/', 1)
        call = self.unit._calls[slot]
        role = self.ref['calls'][slot]['invocations'][int(index)]['role']
        command = bind(self.r, self.key, piece, self.layout, self.event)
        cases, streams = rows(call, role)
        out, err = self.streams(streams)
        window = base.window(piece)
        with self.processes.supervise(command, window, piece=piece) as witness:
            expected = self.seen[-1]
            begin, stamp = monotonic_ns(), base.now()
            settings, tasks = self._child_projection(expected, call, pid, h(('pid', pid)), begin)
            end = base.now()
            result = Process(command, pid, 345678, expected.image, begin, monotonic_ns(), stamp, end, 0, out, err)
            self.report = kernel.Observation(self.arm, command, '/usr/bin', tasks, stamp, end, out, err,
                                             monotonic_ns(), digest(loads.configuration_bytes(settings)),
                                             kernel.task_digest(tasks))
            identity = witness.verify(result)
        process = c.batch.Process(identity, kernel._clock(stamp), kernel._clock(end))
        modules = {n: DATA[Path(n).stem] for n in call.modules}
        invocation = c.output.Invocation(process, command.argv, modules, out, err, digest(out), digest(err), 0)
        metric = c.batch.invocation_digest(call, self.context, piece.step, role, invocation)
        proof = member = None
        if role != 'count-only':
            member = self.ref['calls'][slot]['member']
            proof = canonical(dict(callSha256=call.fingerprint(), invocationSha256=identity,
                                   exit=0, cases=cases, modules=call.modules))
        view = h(('probe', piece.label))
        self.capture = c.ControlCapture(expected, self.report, settings, view, canonical(self.context),
                                        process, piece.step, role, metric, member, proof)
        return result, identity, window, view

    def next(self):
        result, identity, window, view = self.capture_next()
        return self.unit.verify_control(result, identity, window, source_view=view)

    def all(self):
        while self.counter < len(self.controls):
            self.next()

    def prepare(self):
        return self.unit.verify_controls_and_prepare_tools(base.window(self.pre))


class Controls(unittest.TestCase):
    def job(self, key='current/address', reference=DEFAULT):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Fixture(Path(folder.name), key, reference)

    def test_exact_mapping_four_references_seven_jobs_and_sixty_three_commands(self):
        data = Path('/sealed/mapping.json').read_bytes()
        self.assertEqual(digest(data), '8b24652f67402ec47b3c4e7fa632cf3c02d198d40d1ba415d2f65dce3ac59fec')
        mapping = json.loads(data)
        total, slots, pairs, jobs = 0, 0, 0, 0
        for ref in REQUESTS:
            approved = mapping['projections']['-'.join(ref)]
            count, paired = 0, 0
            for key in approved['jobs']:
                with self.subTest(reference=ref, key=key):
                    f = self.job(key, ref)
                    f.all()
                    self.assertFalse(f.unit.complete)
                    f.prepare()
                    self.assertTrue(f.unit.complete)
                    keys = f.inventory['slots']
                    self.assertEqual(keys, f.ref['sequence'][key])
                    self.assertEqual(f.inventory['commands'], [digest(canonical(row)) for row in f.records[:-1]])
                    self.assertEqual(f.inventory['originalObligations']['earlierDependencyDiscoveries'], 49)
                    self.assertEqual([row['label'] for row in f.records], [p.label for p in f.controls] + ['pre-sdk'])
                    count += sum(len(f.unit._calls[slot].names) for slot in keys)
                    paired += len(f.inventory['paired'])
                    slots += len(keys)
                    jobs += 1
                    total += len(f.controls)
            self.assertEqual((count, paired), (approved['invocations'] + 44, 4))
            pairs += paired
        self.assertEqual((total, slots, pairs, jobs), (63, 47, 16, 28))

    def test_count_only_is_pending_until_distinct_verbose_review(self):
        job = self.job()
        job.next()
        self.assertIsNone(job.records[0]['proofSha256'])
        self.assertFalse(job.unit.complete)
        with self.assertRaises(Held):
            job.prepare()
        with self.assertRaises(Held):
            job.next()
        job = self.job()
        job.all()
        self.assertEqual(job.records[1]['trace']['original'], job.records[0]['trace'])
        self.assertNotEqual(job.records[0]['trace']['invocationSha256'], job.records[1]['trace']['invocationSha256'])
        job.tools = lambda t: replace(t, companion_review_sha256=None)
        with self.assertRaises(Held):
            job.prepare()

    def test_named_count_and_individual_results(self):
        for replace_stream in (lambda x: (x[1], b''), lambda x: (b'warning\n', x[1]),
                               lambda x: (b'', x[1][1:]), lambda x: (b'', x[1].replace(b'OK\n', b'OK\n\n'))):
            job = self.job()
            job.streams = replace_stream
            with self.assertRaises(ValueError):
                job.next()
        job = self.job()
        job.next()
        job.streams = lambda s: (s[0], s[1].replace(b'... ok', b'... skipped', 1))
        with self.assertRaises(ValueError):
            job.next()

    def test_pagination_requires_stdout_and_exact_archived_reader(self):
        job = self.job('current/pagination')
        job.next()
        job.next()
        job.streams = lambda s: (b'', s[0])
        with self.assertRaises(ValueError):
            job.next()
        job = self.job('current/metadata')
        job.config = lambda cfg: replace(cfg, imports=cfg.imports[:-1] +
                                         (replace(cfg.imports[-1], source=DATA[loads.META]),))
        with self.assertRaises(Held):
            job.next()

    def test_discovery_binds_its_wrapper_and_loaded_fixture_copies(self):
        for change in (lambda t: replace(t, wrapper_executable='python3'),
                       lambda t: replace(t, imports=t.imports[:-1]),
                       lambda t: replace(t, imports=t.imports + (t.imports[0],)),
                       lambda t: replace(t, imports=(replace(t.imports[0], name='__main__'),) + t.imports[1:]),
                       lambda t: replace(t, imports=t.imports[:-1] + (replace(t.imports[-1],
                                                                      path=Path('/tmp/replacement.py')),))):
            job = self.job('current/pagination')
            job.config = change
            with self.assertRaises(Held):
                job.next()

    def test_historical_overlay_exact_helpers_body_and_temporary_predecessor(self):
        for change in (
            lambda t: replace(t, helpers=t.helpers[:-1]),
            lambda t: replace(t, helpers=(replace(t.helpers[0], argv=(*t.helpers[0].argv[:3], 'pass\n')),) +
                                         t.helpers[1:]),
            lambda t: replace(t, helpers=(replace(t.helpers[0], stderr=b'unexpected\n'),) + t.helpers[1:]),
            lambda t: replace(t, projections=t.projections[:-1]),
            lambda t: replace(t, projections=(replace(t.projections[0], inventory_sha256=h('wrong')),) +
                                             t.projections[1:]),
            lambda t: replace(t, projections=(replace(t.projections[0], root=Path('/tmp/unscoped')),) +
                                             t.projections[1:])):
            job = self.job('historical/address')
            job.config = change
            with self.assertRaises(Held):
                job.next()

    def test_bcl_requires_original_git_results_and_unmodified_peer(self):
        for index, value in ((0, b'other head\n'), (1, b' M source\n'), (2, b'changed project'), (9, b'ignored\n')):
            job = self.job('historical/signature')
            job.next()
            job.config = lambda t: replace(t, helpers=t.helpers[:index] +
                                           (replace(t.helpers[index], stdout=value),) + t.helpers[index+1:])
            with self.assertRaises(Held):
                job.next()
        job = self.job('historical/metadata')
        job.next()
        (job.layout.dependency / loads.DEFAULTS / loads.BCL_PROJECT).write_bytes(b'changed')
        with self.assertRaises(Held):
            job.next()

    def test_temporaries_do_not_grant_parent_writes_and_must_be_gone(self):
        for reference in REQUESTS:
            _, request = base.original(reference)
            for key in request['selectedPlan']['jobs']:
                job = self.job(key, reference)
                for piece in job.controls:
                    cmd = bind(job.r, job.key, piece, job.layout, job.event)
                    policy = json.loads(loads.transient_policy(cmd, job.layout))
                    writes, _ = kernel._paths(job.layout, key, job.plan['jobs'][key], piece, False)
                    self.assertNotIn(job.layout.predecessor.parent, writes)
                    expected = 18 if piece.label.endswith('/79/0') else (
                        2 if '/62/' in piece.label or piece.label.endswith('/pagination/0') else 0)
                    self.assertEqual(policy['count'], expected)
                    self.assertEqual(policy['root'], str(job.layout.predecessor.parent) if expected else None)
                    self.assertEqual(policy['prefix'], loads.PREFIX if expected else None)
        job = self.job('current/metadata')
        (job.layout.predecessor.parent / (loads.PREFIX + 'orphan')).mkdir()
        with self.assertRaises(Held):
            job.next()

    def test_exact_declaring_module_and_named_member_of_same_source(self):
        for change in (
            lambda t: replace(t, member='controls/signature/172/signature.json'),
            lambda t: replace(t, proof=t.proof.replace(b'address_input', b'signature_input')),
            lambda t: replace(t, proof=t.proof.replace(b'"exit":0', b'"exit":false')),
            lambda t: replace(t, proof=t.proof.replace(b'"exit":0', b'"exit":0,"exit":0')),
            lambda t: replace(t, registered=replace(t.registered, identity=h('other'))),
            lambda t: replace(t, observation_sha256=h('same labels, other source'))):
            job = self.job()
            job.next()
            job.change = change
            with self.assertRaises((Held, ValueError)):
                job.next()

    def test_independent_source_observation_and_step_binding(self):
        for change in (
            lambda t: replace(t, source_view=h('other git observation')),
            lambda t: replace(t, expected=replace(t.expected, previous=h('prior'))),
            lambda t: replace(t, role='named-original'),
            lambda t: replace(t, step=t.step + 1),
            lambda t: replace(t, context=b'{}'),
            lambda t: replace(t, observation=replace(t.observation, stderr=b'other')),
            lambda t: replace(t, configuration=replace(t.configuration, runtime_files_sha256=h('drift'))),
            lambda t: replace(t, proof=b'{}')):
            job = self.job()
            job.change = change
            with self.assertRaises((Held, ValueError)):
                job.next()
            with self.assertRaises(Held):
                job.prepare()
        job = self.job()
        result, identity, window, view = job.capture_next()
        with self.assertRaises(Held):
            job.unit.verify_control(result, h('replaced receipt'), window, source_view=view)

    def test_configuration_and_diagnostics_preserve_current_refusals(self):
        for change in (
            lambda t: replace(t, unexpected_diagnostics=('warning',)),
            lambda t: replace(t, transient_policy_sha256=h('expanded')),
            lambda t: replace(t, python_configuration_sha256='0' * 64),
            lambda t: replace(t, diagnostics_sha256=''),
            lambda t: replace(t, operation_sha256=h('other')),
            lambda t: replace(t, python_sha256=h('other'))):
            job = self.job()
            job.config = change
            with self.assertRaises(Held):
                job.next()
        job = self.job()
        (job.layout.predecessor / 'scripts/employee_dependency_profile.py').write_bytes(b'other')
        with self.assertRaises(Held):
            job.next()

    def test_tool_review_and_selector_require_actual_unchanged_role(self):
        for field, value in (('archive_sha512', 'f' * 128), ('archive_bytes', True), ('sdk', '11.0.101'),
                             ('runtime', '10.0.14'), ('selector_sha256', h('selector')),
                             ('policy_sha256', h('wrong policy')), ('scan_review_sha256', None),
                             ('scanner_contract_sha256', h('scanner')), ('scanner_toolchain', 'other'),
                             ('archive_trust_sha256', ''), ('original_obligations_sha256', h('subset')),
                             ('inventory_sha256', h('other')), ('equivalent_controls_review_sha256', None)):
            job = self.job()
            job.all()
            job.tools = lambda t: replace(t, **{field: value})
            with self.assertRaises(Held):
                job.prepare()
            self.assertFalse(job.unit.complete)
        job = self.job()
        job.all()
        (job.layout.selector/'global.json').write_bytes(b'{}')
        with self.assertRaises(Held):
            job.prepare()

    def test_independent_retention_missing_replay_and_interruptions_are_terminal(self):
        job = self.job()
        job.lost_control = True
        with self.assertRaises(Held):
            job.next()
        job = self.job()
        result, identity, window, view = job.capture_next()
        job.unit.verify_control(result, identity, window, source_view=view)
        with self.assertRaises(Held):
            job.unit.verify_control(result, identity, window, source_view=view)

        def interrupted(item):
            raise KeyboardInterrupt

        job = self.job()
        job.change = interrupted
        with self.assertRaises(KeyboardInterrupt):
            job.next()
        with self.assertRaises(Held):
            job.next()
        job = self.job()
        job.all()
        job.prepare()
        with self.assertRaises(Held):
            job.prepare()
        self.assertFalse(job.unit.complete)

    def test_unrecognized_reference_and_altered_original_receipts(self):
        job = self.job()
        for raw, hold, method in ((job.raw + b' ', HOLD, METHOD), (job.raw, HOLD + b'\n', METHOD),
                                  (job.raw, HOLD, METHOD + b' ')):
            with self.assertRaises(Held):
                c.ControlCustody(**dict(job.arguments, request=raw), hold=hold, method=method)

    def test_exact_historical_helper_invocation(self):
        job = self.job('historical/address')
        # Retain the exact externally observed absolute launcher in every isolated overlay command.
        job.config = lambda t: replace(t, helpers=(replace(t.helpers[0], argv=('/usr/bin/../bin/python3.13',
                                                                               *t.helpers[0].argv[1:])),)
                                       + t.helpers[1:])
        with self.assertRaises(Held):
            job.next()

    def test_private_restore_requires_original_fresh_build_location(self):
        job = self.job()
        job.all()
        (job.layout.packages/'prior-restore').mkdir()
        with self.assertRaises(Held):
            job.prepare()

    def test_original_python_helper_requires_observed_interpreter_image(self):
        job = self.job('historical/metadata')
        job.images = lambda rows: [replace(rows[0], image=(42, 42)), *rows[1:]]
        with self.assertRaises(Held):
            job.next()
