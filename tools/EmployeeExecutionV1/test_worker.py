"""Direct source-worker behavior using retained, digest-bound input files in private namespaces."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic_ns
import gzip
import sys
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.EmployeeProtectedReceiptV2 import preflight as p
from tools.EmployeeExecutionV1.binding import Layout, bind
from tools.EmployeeExecutionV1.budget import Held, SECOND, Window, request, schedule
from tools.EmployeeExecutionV1.child import Executable
from tools.EmployeeExecutionV1.material_inputs import DEFAULTS
from tools.EmployeeExecutionV1.worker import WorkerLease
from tools.EmployeeExecutionV1.worker_evidence import EvidenceReaders, ReaderInputs, audit, build
from tools.EmployeeExecutionV1.worker_restore import prior_assets, fresh_assets

EVENT = dict(run=1, attempt=2, job=3, event='push', head='1'*40, githubSha='1'*40, contextSha256='2'*64)
SOURCES = dict(packet=Path('/vault/inputs'), hold=Path('/vault/hold').read_bytes(), public=Path('/held/public'),
               peers=Path('/held/peers'), profile=Path('/held/profile.json').read_bytes())
READERS = ReaderInputs(Path('/sdk'), Path('/sdk/members.json.gz'))


def allowance(seconds=25, grace=0):
    start = monotonic_ns()
    return Window(start, start+seconds*SECOND, start+(seconds+grace)*SECOND)


def make(root, key, reference='push-main'):
    role, lane = key.split('/')
    raw = (Path('/requests')/(reference + '.json')).read_bytes()
    ref = 'push' if reference == 'push-main' else 'pull_request'
    r = request(raw, ref, reference.split('-')[-1])
    review, temp = root/'review', root/'temp'
    extra = {name:root/name for name in ('evidence', 'home', 'compiler', 'packages', 'parser_owner')}
    for folder in (review, temp, temp/'private-tmp', root/'mirrors', *extra.values()):
        folder.mkdir(mode=0o700)
    predecessor = review/'employee-net10-predecessor'
    address = temp/'employee-address-input-native-1-2'
    signature = temp/'employee-signature-input-native-1-2'
    active = review/'employee-net11-candidate-v4'
    if role == 'historical':
        active = {'metadata':predecessor/'.metadata-baseline', 'address':address, 'signature':signature}[lane]
    sdk = r['dependencies']['profiles'][role]['toolchain']['sdk']
    launcher = p.decode(gzip.decompress(READERS.member_ledger.read_bytes()))['archives'][sdk]['files']['dotnet'][0]
    # Only a proposed location and actual catalog digest. Nothing is installed at the selected path.
    tools = {name:Executable(Path('/not-installed')/name, launcher if name == 'dotnet' else '0'*64)
             for name in ('dotnet','python','timeout')}
    layout = Layout(build=active, predecessor=predecessor, controls=review/'employee-net11-successor-v3-0934',
                    parser=review/'parser-source', baseline_address=address, baseline_signature=signature,
                    selector=review if role == 'current' or lane == 'metadata' else temp, temp=temp,
                    dependency=review/('historical-dependencies' if role == 'historical' else 'candidate-dependencies'),
                    scratch=temp/'private-tmp', search=(Path('/not-installed'),), **extra, **tools)
    return WorkerLease(key=key, request=raw, event=EVENT, layout=layout, material_inputs=SOURCES,
                       git_owner=root/'mirrors', git_vault=Path('/git-vault'), reader_inputs=READERS), r


def perform(lease, r, *, cancel=False):
    key = lease.key
    layout = lease.layout
    source = lease.material
    for piece in schedule(r['selectedPlan'], key):
        w = allowance(piece.seconds, piece.grace)
        label = piece.label
        if label == 'acquire':
            lease.verify_pristine(w)
            source.verify_pristine(w)
        elif label in ('prepare-and-verify-three','apply-test-overlay','apply-dependency-overlay',
                       'recheck-predecessor-and-dependencies') or label.startswith('inspect/'):
            source.verify_action(label,w)
            if cancel and label == 'apply-dependency-overlay':
                source.abort(allowance(75))
                return
        elif piece.kind == 'control':
            cmd = bind(r,key,piece,layout,EVENT)
            lease.control_view(cmd,w)
        elif label in ('pre-sdk','final'):
            source.verify_guard(label,w)
        elif label.startswith('guard/'):
            op = label.removeprefix('guard/')
            stage = 'test-' + op.rsplit('/', 1)[1] if '/' in op else op
            source.verify_guard(stage,w)
        elif label == 'clean-and-invert':
            source.seal_invert_and_clean(w)
        elif label == 'verify-release':
            source.verify_release_and_source(w)
        elif label == 'restore':
            output = layout.dependency/DEFAULTS/'src'/DEFAULTS/'obj'/'synthetic.txt'
            output.parent.mkdir()
            output.write_text('Inert generated file. No actual process.')
        # All other steps remain unapplied. No child, original control, SDK, service or native call.


class WorkerBehavior(unittest.TestCase):
    def create(self, key):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lease, self.r = make(self.root,key)
        self.worker = self.lease.material

    def test_historical_original_paths_and_inverse_under_frozen_limits(self):
        self.create('historical/metadata')
        perform(self.lease,self.r)
        records = [p.decode(raw) for raw in self.worker.git_observations]
        changed, = [v['details']['overlay'] for v in records if 'overlay' in v['details']]
        restored, = [v['details']['inverse'] for v in records if 'inverse' in v['details']]
        self.assertEqual(changed['rawIndexSha256'],restored['rawIndexSha256'])
        self.assertEqual(restored['unstaged'],[])
        self.assertEqual(list((self.root/'mirrors').iterdir()),[])
        self.assertEqual(list((self.root/'review').iterdir()),[])
        self.assertEqual(p.decode(self.worker.observations[-1])['operation'],'verify-release')

    def test_current_source_and_probes_confer_no_authority(self):
        self.create('current/metadata')
        perform(self.lease,self.r)
        self.assertTrue(all(p.decode(v)['executionGranted'] is False for v in self.worker.observations))
        self.assertEqual(list((self.root/'review').iterdir()),[])
        with self.assertRaises(Held):
            self.lease.supervise(None,allowance())
        with self.assertRaises(Held):
            self.lease.guard('post-cleanup',allowance())

    def test_missing_control_view_prevents_next_source_transition(self):
        self.create('current/address')
        w = allowance()
        self.lease.verify_pristine(w)
        self.worker.verify_pristine(w)
        with self.assertRaises(Held):
            self.worker.verify_action('recheck-predecessor-and-dependencies', allowance(20))

    def test_same_counter_control_view_cannot_replace_a_second_scheduled_call(self):
        self.create('current/pagination')
        w = allowance()
        self.lease.verify_pristine(w)
        self.worker.verify_pristine(w)
        step = next(x for x in schedule(self.r['selectedPlan'],self.lease.key) if x.kind == 'control')
        cmd = bind(self.r,self.lease.key,step,self.lease.layout,EVENT)
        self.lease.control_view(cmd, allowance(step.seconds,step.grace))
        with self.assertRaises(Held):
            self.lease.control_view(cmd, allowance(step.seconds,step.grace))

    def test_window_cannot_be_reissued_or_expanded(self):
        self.create('current/signature')
        with self.assertRaises(Held):
            self.lease.verify_pristine(allowance(26))
        with self.assertRaises(Held):
            self.lease.verify_pristine(allowance(25))

    def test_same_clock_acquisition_is_mandatory(self):
        self.create('current/address')
        self.lease.verify_pristine(allowance())
        with self.assertRaises(Held):
            self.worker.verify_pristine(allowance())
        self.assertEqual(list((self.root/'review').iterdir()),[])

    def test_aborted_source_inverse_stays_incomplete(self):
        self.create('historical/signature')
        perform(self.lease,self.r,cancel=True)
        self.assertTrue(p.decode(self.worker.observations[-1])['incomplete'])
        self.assertEqual(list((self.root/'mirrors').iterdir()),[])
        with self.assertRaises(Held):
            self.worker.verify_guard('pre-sdk',allowance(90))

    def test_missing_fresh_restore_cannot_borrow_retained_coverage(self):
        self.create('historical/address')
        with self.assertRaises((OSError,p.Invalid)):
            fresh_assets(self.lease.readers,self.lease.key,self.lease.layout,allowance())


class ReaderBehavior(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = Path('/requests/push-main.json').read_bytes()
        cls.readers = EvidenceReaders(SOURCES['packet'],READERS,request(raw,'push','main'))

    def test_real_archives_bind_ledger_without_installation(self):
        for role,files in (('current',4185),('historical',4907)):
            values = self.readers.sdk(role,allowance())
            self.assertEqual(values['members']['files'],files)
            self.assertFalse(values['actualProcessVerified'] or values['installed'])

    def test_original_full_logs_preserve_release_and_peer_scope(self):
        roles = []
        for f in sorted(SOURCES['packet'].glob('artifact-*.zip')):
            with zipfile.ZipFile(f) as z:
                if 'audit.log' not in z.namelist():
                    continue
                result = self.readers.archived(z.read('sdk-version.txt'),z.read('build.log'),z.read('audit.log'))
                roles.append(result['role'])
                self.assertFalse(result['restoreDemonstrated'])
                self.assertEqual(list(result['build']['configurations'].values()).count('Release'),5)
                self.assertEqual(result['build']['configurations'][DEFAULTS],'Debug')
                self.assertEqual(len(result['audit']['projects']),5)
        self.assertEqual((roles.count('historical'),roles.count('current')),(3,8))

    def test_diagnostics_and_wrong_framework_in_genuine_logs_refuse(self):
        with zipfile.ZipFile(SOURCES['packet']/'artifact-17630305750.zip') as z:
            previous = z.read('audit.log')
            lines = previous.splitlines()
            for altered in (previous+b'NuGet audit failed.\n', b'\n'.join(lines[:-1]+[lines[-2]]),
                            previous.replace(b'api.nuget.org',b'example.invalid')):
                with self.assertRaises(p.Invalid):
                    audit(altered)
            with self.assertRaises((p.Invalid,ValueError)):
                build(z.read('build.log'),'net11.0')

    def test_prior_graph_requires_distinct_assets_and_real_packages(self):
        files = {f.stem:f.read_bytes() for f in Path('/prior/assets').iterdir()}
        result = prior_assets(self.readers,files,Path('/prior/packages'),allowance())
        self.assertEqual((result['projects'],result['packages'],result['referenceDownloads'],
                          result['selectedMembers']),(7,155,2,344))
        self.assertEqual(result['signedArchives'],157)
        self.assertFalse(result['independentSignatureTrustVerified'] or result['restoreProcessVerified'])
        with self.assertRaises(p.Invalid):
            prior_assets(self.readers,files | {DEFAULTS:next(v for k,v in files.items() if k!=DEFAULTS)},
                         Path('/prior/packages'),allowance())


if __name__ == '__main__':
    unittest.main(verbosity=2)
