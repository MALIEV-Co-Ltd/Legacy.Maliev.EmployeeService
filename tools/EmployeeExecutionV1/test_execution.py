"""Join only the inert source boundaries. No manager, grants, commands, native parser or proof producer."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic_ns
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.EmployeeExecutionV1 import binding, budget, child, driver, material, test_material, test_pagination
from tools.EmployeeProtectedReceiptV2 import preflight as p


def private_layout(root, key):
    role, lane = key.split('/')
    paths = vars(test_material.layout(root, role, lane))
    for name in ('evidence', 'compiler', 'home', 'packages', 'parser_owner'):
        paths[name] = root / name
        paths[name].mkdir(mode=0o700)
    # No executable is present at these tokens. All comparisons end before dispatch.
    paths['search'] = (root / 'absent',)
    for name in ('python', 'timeout', 'dotnet'):
        paths[name] = child.Executable(root / 'absent' / name, '0' * 64)
    return binding.Layout(**paths)


def piece_window(piece):
    first = monotonic_ns()
    return budget.Window(first, first + piece.seconds * budget.SECOND, first + piece.total * budget.SECOND)


class ExecutionIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        requests, packet, hold, retained, pristine, retired, later = INPUTS
        cls.requests = requests
        cls.pristine = pristine
        cls.inputs = dict(packet=packet, hold=hold.read_bytes(), retired=retired.read_bytes(),
                          later_exclusions=later.read_bytes(), pristine=pristine)
        cls.source = dict(packet=packet, hold=hold.read_bytes(), public=retained / 'public',
                          peers=retained / 'peers', profile=(retained / 'profile.json').read_bytes())

    def obtain(self, root, key, event='push', branch='main'):
        data = (self.requests / (event + '-' + branch + '.json')).read_bytes()
        request = budget.request(data, event, branch)
        proposed = driver.proposal(data, event, branch, key)
        self.assertEqual(proposed.status, 'HOLD')
        inputs = driver.Inputs(request=data, **self.inputs)
        original = p.canonical(request)
        with self.assertRaisesRegex(budget.Held, 'admission absent'):
            driver.drive(inputs, event, branch, key)
        self.assertFalse(any(request['authority'].values()))
        self.assertIsNone(request['executionEvent'])
        self.assertEqual(original, p.canonical(request))
        sample = test_material.TRIGGER | {'event': event}
        state = driver._Job(proposed, inputs, SimpleNamespace(event=sample), None)
        self.assertEqual(len(state.seen), 36111)
        layout = private_layout(root, key)
        source = material.SourceMaterial(key=key, layout=layout, request=request, event=sample, **self.source)
        # This object only exposes the two source attributes. It has no approval or worker methods.
        state.lease = SimpleNamespace(layout=layout, material=source)
        return state

    def pagination(self, state, piece):
        layout = state.lease.layout
        manifest = p.decode((self.pristine / 'scripts/employee-pagination-focused-manifest.json').read_bytes())
        trx = test_pagination.synthetic_report(manifest)
        summary = dict(actualFocusedPassed=49, failed=0, skipped=0, trxSha256=p.sha(trx),
                       original49IdentitiesExact=True,
                       strictTrxStructure=dict(selectedCount=49, summaryOutcome='Completed',
                                               executionBijection=True, all13NonpassingCountersZero=True),
                       behaviorHead=manifest['behaviorHead'], githubSha=state.event['githubSha'], runId='1',
                       strictRelease0WE=True, full437AcceptedByThisFocusedRun=False, consumerAccepted=False,
                       mutantsExecuted=False)
        fixture = SimpleNamespace(build=SimpleNamespace(stdout=b'SYNTHETIC ONLY\nBuild succeeded.\n'
                                                              b'0 Warning(s)\n0 Error(s)\n'),
                                  trx_name='synthetic.invalid_2099-01-01.trx', trx=trx,
                                  prior_exclusions=frozenset(state.seen))
        with driver._handoff(state.inputs, state.event, fixture, layout) as view:
            self.assertNotIn(view.cwd, (layout.parser, layout.build, layout.predecessor, self.pristine))
            self.assertEqual(view.cwd.parent, layout.parser_owner)
            cmd = binding.bind(state.r, state.key, piece, layout, state.event, actual_exit=0, view=view)
            self.assertEqual(cmd.argv, view.argv)
            self.assertEqual(cmd.cwd, view.cwd)
            self.assertEqual(cmd.source, state.plan['subject']['parent'])
            self.assertEqual(binding.one_trx(view.cwd / 'runner-focused/native', None), (fixture.trx_name, trx))
            self.assertEqual(binding.read_exact(view.cwd / 'runner-focused/build.log'), fixture.build.stdout)
            response, stream = test_pagination.write_reply(view, summary)
            self.assertEqual(view.receive(stream, b''), response)
        self.assertEqual(list(layout.parser_owner.iterdir()), [])
        fixture.prior_exclusions |= {p.sha(trx)}
        with self.assertRaisesRegex(ValueError, 'retired raw TRX'):
            with driver._handoff(state.inputs, state.event, fixture, layout):
                self.fail('the prior raw result reached the parser')
        self.assertEqual(list(layout.parser_owner.iterdir()), [])
        return cmd

    def bind_action(self, state, piece):
        layout = state.lease.layout
        label = piece.label
        phase = state.phases.get(label.removeprefix('parse/'))
        if label == 'parse/current/pagination/candidate':
            cmd = self.pagination(state, piece)
        else:
            code = phase['result']['exit'] if piece.kind == 'parser' else None
            cmd = binding.bind(state.r, state.key, piece, layout, state.event, actual_exit=code)
        self.assertFalse(cmd.program.path.exists())
        self.assertNotIn('PATH', dict(cmd.env))
        if piece.kind in ('native', 'sdk'):
            self.assertEqual(cmd.cwd, layout.build)
            self.assertEqual(cmd.argv[:5], ('timeout', '--signal=TERM', '--kill-after=15s',
                                           f'{piece.seconds}s', 'dotnet'))
            self.assertEqual(cmd.source, state.job['build']['sourceCommit'])
            self.assertEqual(dict(cmd.env)['MalievWorkspaceRoot'], str(layout.dependency))
            self.assertEqual(dict(cmd.env)['TMPDIR'], str(layout.scratch))
            self.assertEqual(dict(cmd.env)['RUNNER_TEMP'], str(layout.temp))
        if piece.kind == 'parser':
            self.assertEqual(cmd.source, phase['parser']['sourceCommit'])
            if 'focused' not in phase['parser']:
                self.assertEqual(cmd.argv[-1], str(phase['result']['exit']))
                self.assertEqual(cmd.cwd, layout.parser)
        return cmd

    def exercise(self, event, branch, key):
        with TemporaryDirectory() as tmp:
            state = self.obtain(Path(tmp), key, event, branch)
            layout, source = state.lease.layout, state.lease.material
            commands, guards, marker = [], [], None
            for piece in budget.schedule(state.plan, key):
                label, w = piece.label, piece_window(piece)
                if label == 'acquire':
                    source.verify_pristine(w)
                elif label in (*material.ACTIONS, material.RECHECK) or label.startswith('inspect/'):
                    state.action(piece, w)
                elif label in ('pre-sdk', 'final') or label.startswith('guard/'):
                    op = label.removeprefix('guard/')
                    guard = 'test-' + op.split('/')[-1] if op in state.phases else op
                    source.verify_guard(guard, w)
                    guards.append(guard)
                elif piece.kind in ('control', 'native', 'sdk', 'parser'):
                    commands.append(self.bind_action(state, piece))
                    if label == 'restore':
                        marker = test_material.output(layout.build)
                elif label == 'clean-and-invert':
                    self.assertTrue(marker.is_file())
                    source.seal_invert_and_clean(w)
                    self.assertFalse(marker.exists())
                elif label == 'verify-release':
                    self.assertEqual(source.verify_release_and_source(w), p.sha(source.observations[-1]))
                else:
                    self.assertIn(label, ('runner-setup', 'validate-audit', 'settle', 'seal-and-upload'))
            self.assertEqual(guards, state.job['stages'])
            self.assertEqual(list(layout.predecessor.parent.iterdir()), [])
            self.assertEqual(list(layout.temp.iterdir()), [layout.scratch])
            self.assertEqual(list(layout.scratch.iterdir()), [])
            self.assertEqual(state.outputs, [])
            for i, raw in enumerate(source.observations):
                row = p.decode(raw)
                self.assertFalse(row['executionGranted'] or row['gitCustodyVerified'] or row['originalGatesSatisfied'])
                self.assertEqual(row['status'], 'HOLD')
                self.assertEqual(row['previousSha256'], p.sha(source.observations[i-1]) if i else None)
            return len(commands), len(guards)

    def test_metadata_source_preserves_exact_reviewed_build_configuration(self):
        self.assertEqual(self.exercise('push', 'main', 'historical/metadata'), (7, 6))

    def test_all_original_references_materialize_bind_and_reverse(self):
        for event, branch in budget.REQUESTS:
            raw = (self.requests / (event + '-' + branch + '.json')).read_bytes()
            plan = budget.request(raw, event, branch)['selectedPlan']
            count, guards = 0, 0
            for key in plan['jobs']:
                with self.subTest(event=event, branch=branch, key=key):
                    measured, stages = self.exercise(event, branch, key)
                    count += measured
                    guards += stages
            self.assertEqual((count, guards), (56 if event == 'push' else 57, 45))


    def test_metadata_requires_reviewed_bytes_names_and_location(self):
        key = 'historical/metadata'
        with TemporaryDirectory() as tmp:
            state = self.obtain(Path(tmp), key)
            layout, source = state.lease.layout, state.lease.material
            for piece in budget.schedule(state.plan, key):
                if piece.label == 'acquire':
                    source.verify_pristine(piece_window(piece))
                elif piece.label in material.ACTIONS:
                    state.action(piece, piece_window(piece))
                elif piece.label == 'restore':
                    break
            paths = (layout.predecessor, layout.build)
            files = {(folder, name): (folder / name).read_bytes() for folder in paths
                     for name in ('Directory.Build.props', 'nuget.config')}
            config = {('predecessor' if folder == paths[0] else 'build', name): raw
                      for (folder, name), raw in files.items()}
            selector = (layout.selector / 'global.json').read_bytes()
            source.abort(test_material.window(75))
            self.assertEqual(list(layout.predecessor.parent.iterdir()), [])
        # Probe altered copies only, after releasing the authenticated source projection.
        with TemporaryDirectory() as tmp:
            shadow = private_layout(Path(tmp), key)
            for path in (shadow.build, shadow.dependency, shadow.parser):
                path.mkdir(parents=True)
            (shadow.selector / 'global.json').write_bytes(selector)
            for (folder, name), raw in config.items():
                (getattr(shadow, folder) / name).write_bytes(raw)

            def render():
                return binding.bind(state.r, key, piece, shadow, state.event)

            self.assertEqual(render().cwd, shadow.build)
            for (folder, name), raw in config.items():
                with self.subTest(folder=folder, name=name):
                    path = getattr(shadow, folder) / name
                    path.write_bytes(raw + b'\n')
                    with self.assertRaises(budget.Held):
                        render()
                    path.unlink()
                    with self.assertRaises(budget.Held):
                        render()
                    path.write_bytes(raw)
                    link = shadow.evidence / 'config-copy'
                    link.hardlink_to(path)
                    with self.assertRaises(budget.Held):
                        render()
                    link.unlink()
            for target in (shadow.predecessor / 'directory.build.props', shadow.build / 'NuGet.Config',
                           shadow.predecessor / 'Directory.Build.targets', shadow.selector / 'nuget.config'):
                with self.subTest(target=target.name):
                    target.write_bytes(config['predecessor', 'nuget.config'])
                    with self.assertRaises(budget.Held):
                        render()
                    target.unlink()
            self.assertEqual(render().cwd, shadow.build)

    def test_other_lanes_reject_even_identical_ancestor_configuration(self):
        data = (self.requests / 'push-main.json').read_bytes()
        request = budget.request(data, 'push', 'main')
        for key in ('current/metadata', 'historical/address', 'historical/signature'):
            with self.subTest(key=key), TemporaryDirectory() as tmp:
                layout = private_layout(Path(tmp), key)
                for folder in (layout.build, layout.dependency, layout.parser):
                    folder.mkdir(parents=True)
                role = key.split('/')[0]
                selector = request['dependencies']['profiles'][role]['selectorLine']
                (layout.selector / 'global.json').write_bytes(selector.encode())
                command = next(p for p in budget.schedule(request['selectedPlan'], key) if p.label == 'restore')
                for name in ('Directory.Build.props', 'nuget.config'):
                    outside = layout.selector / name
                    outside.write_bytes((self.pristine / name).read_bytes())
                    with self.assertRaisesRegex(budget.Held, 'unreviewed configuration ancestor'):
                        binding.bind(request, key, command, layout, test_material.TRIGGER)
                    outside.unlink()

if __name__ == '__main__':
    INPUTS = tuple(map(Path, sys.argv[1:]))
    unittest.main(argv=[sys.argv[0]], verbosity=2)
