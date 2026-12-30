"""Synthetic inputs and unchanged public data only. This harness cannot start a child program."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic_ns
from types import SimpleNamespace
import json
import os
import sys
import unittest


def no_process(tag, args):
    if tag in ('subprocess.Popen','os.posix_spawn') and MODE=='integrated' and args[0] in ('/usr/bin/git','/usr/bin/bwrap'):
        return
    if tag.startswith(('subprocess.', 'socket.', 'os.exec','os.system','os.spawn','os.fork','os.posix_spawn')):
        raise RuntimeError('offline comparison only')


if __name__ == '__main__':
    sys.addaudithook(no_process)
    sys.modules['tools.EmployeeSdkV1.test_sdk'] = sys.modules[__name__]
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.EmployeeExecutionV1 import binding, budget, child, material, material_inputs
from tools.EmployeeExecutionV1.worker_evidence import projects, ReaderInputs, EvidenceReaders, PROJECTS
from tools.EmployeeExecutionV1.worker_restore import _check_assets
from tools.EmployeeProtectedReceiptV2 import preflight as p
from tools.EmployeeSdkV1 import configuration, restore, version

MODE = sys.argv.pop() if __name__=='__main__' else None
REQUEST = Path('/requests/push-main.json').read_bytes()
R = budget.request(REQUEST, 'push', 'main')
PACKET = Path('/vault/inputs')
READERS = EvidenceReaders(PACKET, ReaderInputs(Path('/archives'), Path('/archives/members.json.gz')), R)
EVENT = dict(run=1, attempt=2, job=3, event='push', head='1'*40, githubSha='1'*40, contextSha256='2'*64)
ASSETS = Path('/input/assets')
REJECT = (p.Invalid, budget.Held, OSError, ValueError)


def local_layout(root, key):
    role, lane = key.split('/')
    review, temp = root/'review', root/'temp'
    extra = {name:root/name for name in ('evidence', 'home', 'compiler', 'packages', 'parser_owner')}
    for folder in (review, temp, temp/'private-tmp', *extra.values()):
        folder.mkdir(mode=0o700)
    predecessor = review/'employee-net10-predecessor'
    address = temp/'employee-address-input-native-1-2'
    signature = temp/'employee-signature-input-native-1-2'
    active = review/'employee-net11-candidate-v4'
    if role == 'historical':
        active = {'metadata':predecessor/'.metadata-baseline', 'address':address, 'signature':signature}[lane]
    tools = {name:child.Executable(Path('/not-installed')/name, '1'*64)
             for name in ('dotnet','python','timeout')}
    return binding.Layout(build=active, predecessor=predecessor, controls=review/'employee-net11-successor-v3-0934',
                          parser=review/'parser-source', baseline_address=address, baseline_signature=signature,
                          selector=review if role == 'current' or lane == 'metadata' else temp, temp=temp,
                          dependency=review/('historical-dependencies' if role == 'historical' else 'candidate-dependencies'),
                          scratch=temp/'private-tmp', search=(Path('/not-installed'),), **extra, **tools)


def allowance(seconds=90):
    start = monotonic_ns()
    return budget.Window(start, start+seconds*budget.SECOND, start+seconds*budget.SECOND)


def projection(name, layout):
    ref = READERS.graph['protectedLocalGraph'][name]
    return restore.current_projection(name, (ASSETS/(name+'.json')).read_bytes(), ref, layout)


class RestoreMapping(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.layout = local_layout(Path(tmp.name), 'current/metadata')
        self.name = p.SERVICE + 'Tests'
        self.row = projection(self.name, self.layout)
        self.source = self.row['project']['restore']

    def read(self, name, row):
        raw = p.canonical(row)
        if MODE == 'prior':
            return _check_assets(raw, name, projects(self.layout.build, self.layout.dependency), self.layout.packages,
                                 READERS.graph['protectedLocalGraph'][name], False, {}, set())
        return restore.checked_asset(READERS, 'current/metadata', self.layout, name, raw, ASSETS, {}, set())

    def reject(self):
        with self.assertRaises(REJECT):
            self.read(self.name, self.row)

    def test_every_existing_asset_record_maps_to_the_correct_sibling_root(self):
        for name in PROJECTS:
            self.read(name, projection(name, self.layout))

    def test_missing_project_reference(self):
        refs = self.source['frameworks']['net11.0']['projectReferences']
        refs.pop(next(iter(refs)))
        self.reject()

    def test_copied_cli_configuration_chain(self):
        self.source['configFilePaths'][-1] = '/job/home/.nuget/NuGet/NuGet.Config'
        self.reject()

    def test_sibling_cannot_borrow_build_root_nuget(self):
        self.name = material_inputs.DEFAULTS
        self.row = projection(self.name, self.layout)
        self.row['project']['restore']['configFilePaths'].insert(1, str(self.layout.build/'nuget.config'))
        self.reject()

    def test_later_runtime_graph(self):
        self.row['project']['frameworks']['net11.0']['runtimeIdentifierGraphPath'] = \
            '/sdk/sdk/11.0.101/PortableRuntimeIdentifierGraph.json'
        self.reject()

    def test_unrelated_direct_constraints(self):
        self.row['projectFileDependencyGroups']['net11.0'].append('Foreign >= 1.0.0')
        self.reject()

    def test_unreviewed_declared_file(self):
        self.row['libraries']['xunit/2.9.3']['files'].append('lib/extra.dll')
        self.reject()

    def test_previously_held_target_drift(self):
        self.row['targets']['net11.0']['xunit/2.9.3']['dependencies'].popitem()
        self.reject()


class Settings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kw = dict(request=R, packet=PACKET, hold=Path('/vault/hold').read_bytes(),
                      public=Path('/input/held/public'), peers=Path('/input/held/peers'),
                      profile=Path('/input/held/profile.json').read_bytes())

    def allocate(self, key):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        layout = local_layout(Path(tmp.name), key)
        src = material.SourceMaterial(key=key, event=EVENT, layout=layout, **self.kw)
        src.verify_pristine(allowance(25))
        for action in material.ACTIONS if key.startswith('historical/') else (material.RECHECK,):
            src.verify_action(action, allowance(8 if 'prepare' in action else 6))
        src.verify_guard('pre-sdk',allowance())
        profile = R['dependencies']['profiles'][key.split('/')[0]]
        return layout, profile

    def test_both_selectors_and_all_three_historical_configurations(self):
        for key in ('current/pagination','historical/metadata','historical/address','historical/signature'):
            layout, profile = self.allocate(key)
            configs = configuration.configuration(key, layout, profile, require_user=False)
            self.assertEqual(len(configs), 11 if key == 'historical/metadata' else 9)
            for name in PROJECTS:
                paths = configuration.config_paths(key, layout, name)
                self.assertTrue(all(p in configs for p in paths[:-1]))
            configuration.fresh_outputs(layout)
            cmd = version._bound(R, key, layout, EVENT)
            self.assertEqual(cmd.argv, ('dotnet', '--version'))
            self.assertIsNone(cmd.delegate)
            self.assertNotIn('GITHUB_ACTIONS',dict(cmd.env))
            self.assertNotIn('UseLocalMalievDependencies',dict(cmd.env))
            self.assertEqual(cmd.cwd, layout.build)
            inactive = layout.dependency/material_inputs.DEFAULTS/'global.json'
            inactive.write_bytes((layout.selector/'global.json').read_bytes())
            with self.assertRaises(REJECT):
                configuration.configuration(key,layout,profile,require_user=False)

    def test_unknown_nested_config_and_reused_project_directories(self):
        key = 'current/address'
        layout, profile = self.allocate(key)
        ref = projects(layout.build,layout.dependency)[material_inputs.CONTRACTS]
        (ref.parent/'Nuget.CONFIG').write_text('<configuration/>')
        with self.assertRaises(REJECT):
            configuration.configuration(key,layout,profile,require_user=False)
        (layout.build/(p.SERVICE+'Domain')/'obj').mkdir()
        with self.assertRaises(REJECT):
            configuration.fresh_outputs(layout)

    def test_empty_public_home_only(self):
        good = (b'<?xml version="1.0" encoding="utf-8"?>\n<configuration>\n  <packageSources>\n'
                b'    <add key="nuget.org" value="https://api.nuget.org/v3/index.json" protocolVersion="3" />\n'
                b'  </packageSources>\n</configuration>')
        configuration._user_source(good)
        for raw in (good.replace(b'api.nuget.org',b'example.invalid'), good.replace(b'"3"',b'"2"'),
                    good.replace(b'</configuration>', b'<disabledPackageSources/></configuration>')):
            with self.assertRaises(REJECT):
                configuration._user_source(raw)

    def test_restore_lines_reject_previous_or_partial_calls(self):
        key = 'current/metadata'
        with TemporaryDirectory()as td:
            layout = local_layout(Path(td),key)
            rows = ['  Determining projects to restore...'] + [
                '  Restored '+str(path)+' (in 1.55 sec).'for path in projects(layout.build,layout.dependency).values()]
            restore.restore_output(('\n'.join(rows)+'\n').encode(),layout)
            for other in (rows[:-1],rows+['Unauthorized'],rows[:-1]+[rows[1]],rows[:-1]+['Already up-to-date.']):
                with self.assertRaises(REJECT):
                    restore.restore_output(('\n'.join(other)+'\n').encode(),layout)


class Version(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        binary = child.Executable(Path('/absent/dotnet'), '1'*64)
        self.command = child.Command('sdk-version', ('dotnet','--version'), self.root, binary,
                                     (Path('/absent'),), (), '1'*40)
        self.parent = allowance()
        self.guard = monotonic_ns()
        self.sub = version.version_window(self.parent, guard_ns=self.guard)
        self.proc = child.Process(self.command, 2, 3, (4,5), self.sub.start, monotonic_ns(),
                                  '2026-12-30T00:00:00+00:00','2026-12-30T00:00:01+00:00',0,b'11.0.100\n',b'')
        self.file = self.root/'sdk-version.txt'
        self.file.write_bytes(self.proc.stdout)

    def inspect(self, process, role='current', sub=None):
        raw = version._result(process,'2'*64,self.command,self.parent,sub or self.sub,self.guard,role,self.root)
        self.assertFalse(p.decode(raw)['executionGranted'])

    def test_current_and_historical_separate(self):
        self.inspect(self.proc)
        self.file.write_bytes(b'10.0.403\n')
        self.inspect(replace(self.proc,stdout=self.file.read_bytes()),'historical')

    def test_reject_mismatched_or_extra_sdk_and_preserve_failure(self):
        for data in (b'11.0.101\n',b'11.0.100\n\n',b'11.0.100',b'10.0.403\n'):
            self.file.write_bytes(data)
            with self.assertRaises(REJECT):
                self.inspect(replace(self.proc,stdout=data))
        self.file.write_bytes(self.proc.stdout)
        for proc in (replace(self.proc,stderr=b'warning'),replace(self.proc,actual_exit=127),
                     replace(self.proc,actual_exit=False),replace(self.proc,pid=0),
                     replace(self.proc,command=replace(self.command,argv=('dotnet','--info')))):
            with self.assertRaises(REJECT):
                self.inspect(proc)

    def test_guard_grace_and_cutoff_preserved(self):
        for c in (replace(self.sub,start=self.guard-1),replace(self.sub,term=self.sub.term+1),
                  replace(self.sub,stop=self.sub.stop+1)):
            with self.assertRaises(REJECT):
                self.inspect(self.proc,sub=c)
        now = monotonic_ns()
        for parent in (allowance(91),allowance(89),
                       budget.Window(now-77*budget.SECOND, now+13*budget.SECOND,now+13*budget.SECOND)):
            with self.assertRaises(REJECT):
                version.version_window(parent,guard_ns=monotonic_ns())

    def test_no_replaced_link_or_different_version_file(self):
        self.file.write_bytes(b'11.0.101\n')
        with self.assertRaises(REJECT):
            self.inspect(self.proc)
        self.file.write_bytes(self.proc.stdout)
        os.link(self.file,self.root/'alias')
        with self.assertRaises(REJECT):
            self.inspect(self.proc)


if __name__=='__main__':
    if MODE == 'claims':
        from tools.EmployeeSdkV1.test_archives import claims
        claims(READERS,allowance(170))
        raise SystemExit(0)
    cases = [RestoreMapping] if MODE=='prior' else [RestoreMapping, Version, Settings]
    if MODE=='integrated':
        from tools.EmployeeSdkV1.test_lease import Observer, OfflineLease
        cases = [Observer, OfflineLease]
    suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(c) for c in cases)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
