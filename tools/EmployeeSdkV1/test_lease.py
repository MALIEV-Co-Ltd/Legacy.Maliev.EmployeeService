"""Use the detached Employee source lease and sealed process serializer for synthetic comparisons only."""
from dataclasses import replace
import gzip
from pathlib import Path
import os
from tempfile import TemporaryDirectory
from time import monotonic_ns
import unittest
import zipfile

from tools.EmployeeExecutionV1 import binding, budget, child, process_custody as pc
from tools.EmployeeExecutionV1.worker import WorkerLease
from tools.EmployeeExecutionV1.worker_evidence import ReaderInputs
from tools.EmployeeProtectedReceiptV2 import preflight as p
from tools.EmployeeSdkV1 import (SdkObservation, LoadedFile, SourcePolicy, SdkPreflight,
        sdk_configuration_digest, version_command, version_window)
from tools.EmployeeSdkV1 import catalog, observations, signing
from tools.EmployeeSdkV1.test_sdk import (REJECT, R, PACKET, REQUEST, EVENT, ASSETS, allowance, local_layout)

ROOT = Path('/sdk')
LEDGER = p.decode(gzip.decompress(Path('/archives/members.json.gz').read_bytes()))['archives']['11.0.100']
TRUST = SourcePolicy(ASSETS, '1'*64, '2'*64, '3'*64, '4'*64)
META = dict(sdk='11.0.100',runtime='11.0.0')
KEY = 'current/address'


def fixture_layout(root):
    layout = local_layout(root,KEY)
    tool = child.Executable(ROOT/'dotnet',LEDGER['files']['dotnet'][0])
    return replace(layout,dotnet=tool,search=(ROOT,Path('/usr/bin')))


def pair(path):
    info = path.stat()
    return info.st_dev,info.st_ino


def file_view(pid,birth,relative):
    path = ROOT / relative
    return LoadedFile(pid,birth,path,pair(path),catalog.member(LEDGER,relative)[1])


def inert_version(layout,cmd,window):
    """Only example values. There is no custody backend, accepted status, persisted process or real SDK run."""
    started = monotonic_ns()
    pid,birth = 17,131
    body = b'11.0.100\n'
    identity = pair(ROOT/'dotnet')
    times = ('2026-12-30T00:00:00+00:00','2026-12-30T00:00:01+00:00')
    process = child.Process(cmd,pid,birth,identity,started,monotonic_ns(),*times,0,body,b'')
    source = tuple(sorted(catalog.essentials('11.0.100','11.0.0','cli')))
    view = tuple(file_view(pid,birth,n) for n in source)
    selector = layout.selector/'global.json'
    cfg = ((selector,budget.digest(selector.read_bytes())),)
    projection = SdkObservation(b'',view,cfg,(),'5'*64,'6'*64,TRUST.source_policy_sha256,TRUST.sdk_custody_sha256)
    step = budget.Piece(5,'sdk-version',75,'version',15)
    expected = pc.Expectation(budget.digest(REQUEST),KEY,tuple(sorted(EVENT.items())),layout,step,window,
                             cmd,None,identity,None,(),(layout.scratch,layout.home),(),None)
    arm = pc.Arm(expected.sha256,'7'*64,started,(1,7),(),(),(),'8'*64,'9'*64)
    task = pc.Task(pid,birth,arm.owner,pid,pid,started,started,process.finished_ns,
                   cmd.program,identity,0,'a'*64)
    report = pc.Observation(arm,cmd,os.pathsep.join(map(str,cmd.path)),(task,),*times,body,b'',monotonic_ns(),
                            sdk_configuration_digest(projection),pc.task_digest((task,)))
    receipt = pc.receipt_bytes(expected,process,report)
    return process,budget.digest(receipt),replace(projection,process_receipt=receipt)


class Observer(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.layout = fixture_layout(Path(tmp.name))

    def test_original_loaded_files_and_mixed_compiler(self):
        # Reuse the real names and hashes in earlier standalone observations. Physical identities here
        # are for the current read-only comparison only, never a replay of the previous process.
        for label,src,location,valid in (('restore','fifth-current/restore.external.json','/sdk',True),
                                         ('build','fifth-current/build.external.json','/sdk',True),
                                         ('build','sixth-current/aliasbuild.external.json','/mixed',False)):
            prior = p.decode((Path('/input')/src).read_bytes())
            tasks,images = [dict()], []
            for item in prior['processes']:
                exe = ROOT / Path(item['executable']).relative_to(location)
                tasks.append(dict(pid=item['pid'],birth_ticks=item['startTicks'],
                             image=list(pair(exe)),executable=dict(path=str(exe),sha256=prior['images'][item['executable']])))
                for name in item['paths']:
                    path = ROOT / Path(name).relative_to(location)
                    image = pair(path) if path.exists() else (1,1)
                    images.append(LoadedFile(item['pid'],item['startTicks'],path,image,prior['images'][name]))
            def read(files):
                return observations.check_loads(tuple(files),tasks,self.layout,label,LEDGER,META)
            if valid:
                values = read(images)
                self.assertEqual(values['compiler'], int(label=='build'))
                for items in (images[:-1],images+[images[0]], [replace(images[0],image=(1,1))]+images[1:]):
                    with self.assertRaises(REJECT):
                        read(items)
            else:
                self.assertTrue(any('11.0.1/' in str(x.path) for x in images))
                with self.assertRaises(REJECT):
                    read(images)

    def test_unchanged_process_receipt_cannot_attest_replaced_configuration(self):
        cfg = self.layout.selector/'global.json'
        cfg.write_bytes(b'inert\n')
        tool = self.layout.dotnet
        cmd = child.Command('sdk-version',('dotnet','--version'),self.layout.build,tool,self.layout.search,(),'1'*40)
        w = version_window(allowance(),guard_ns=monotonic_ns())
        proc,identity,row = inert_version(self.layout,cmd,w)
        def check(data):
            return observations.process_join(data,identity,proc,w,budget.digest(REQUEST),KEY,EVENT,self.layout)
        check(row)
        for edited in (replace(row,files=row.files[:-1]),replace(row,configurations=()),replace(row,imports_sha256='f'*64),
                       replace(row,process_receipt=row.process_receipt+b' ')):
            with self.assertRaises(REJECT):
                check(edited)

    def test_active_peer_selector_or_missing_actual_source_is_rejected(self):
        selector = self.layout.selector/'global.json'
        peer = self.layout.dependency/'Legacy.Maliev.ServiceDefaults/global.json'
        data = SdkObservation(b'',(),((selector,'7'*64),),(),'5'*64,'6'*64,TRUST.source_policy_sha256,TRUST.sdk_custody_sha256)
        allowed = {str(selector):'7'*64,str(peer):'8'*64}
        observations.check_configurations(data,TRUST,'sdk-version',KEY,self.layout,allowed)
        with self.assertRaises(REJECT):
            observations.check_configurations(data,TRUST,'restore',KEY,self.layout,allowed)
        with self.assertRaises(REJECT):
            modified = replace(data,configurations=data.configurations+((peer,'8'*64),))
            observations.check_configurations(modified,TRUST,'sdk-version',KEY,self.layout,allowed)

    def test_primary_signature_content_must_correspond_to_the_signed_archive(self):
        path = Path('/input/packages/xunit/2.9.3/xunit.2.9.3.nupkg')
        verifier = signing.PrimaryIntegrity()
        with zipfile.ZipFile(path)as archive:
            signature = archive.read('.signature.p7s')
        content,_ = verifier.primary(signature)
        changed = signature.replace(content, content[:1]+b'!'+content[2:],1)
        for value in (changed,signature[:-2],signature+b'!'):
            with self.assertRaises(REJECT):
                verifier.primary(value)

    def test_no_certificate_or_source_witness_from_archive_hash(self):
        fact = signing.PackageFact('package','source','1'*64,'hash','2'*64,'3'*64,'4'*64)
        missing = signing.SignatureRecord(fact,TRUST.signing_policy_sha256,'','')
        for rows in ((),(missing,),(replace(missing,signature_proof_sha256='7'*64),)):
            with self.assertRaises(REJECT):
                observations.check_signatures(rows,TRUST,{'package':fact})


class OfflineLease(unittest.TestCase):
    def test_current_source_version_and_fresh_restore_preflight_only(self):
        with TemporaryDirectory()as td:
            root = Path(td)
            layout = fixture_layout(root)
            owner = root/'mirrors'
            owner.mkdir(mode=0o700)
            contents = dict(packet=PACKET,hold=Path('/vault/hold').read_bytes(),public=Path('/input/held/public'),
                            peers=Path('/input/held/peers'),profile=Path('/input/held/profile.json').read_bytes())
            worker = WorkerLease(key=KEY,request=REQUEST,event=EVENT,layout=layout,material_inputs=contents,
                                 git_owner=owner,git_vault=Path('/git-vault'),
                                 reader_inputs=ReaderInputs(Path('/archives'),Path('/archives/members.json.gz')))
            sdk = SdkPreflight(worker,request=REQUEST,event=EVENT,policy=TRUST)
            for piece in budget.schedule(R['selectedPlan'],KEY):
                first = monotonic_ns()
                w = budget.Window(first,first+piece.seconds*budget.SECOND,first+piece.total*budget.SECOND)
                if piece.label=='runner-setup':
                    continue  # No runner or setup claim is made by this source-only fixture.
                if piece.label=='acquire':
                    worker.verify_pristine(w)
                    worker.material.verify_pristine(w)
                elif piece.kind=='control':
                    worker.control_view(binding.bind(R,KEY,piece,layout,EVENT),w)
                elif piece.label=='recheck-predecessor-and-dependencies':
                    worker.material.verify_action(piece.label,w)
                elif piece.label=='pre-sdk':
                    sdk.prepare(w)
                    with self.assertRaises(REJECT):
                        version_command(worker,w)
                    worker.material.verify_guard('pre-sdk',w)
                    guard = monotonic_ns()
                    cmd = version_command(worker,w)
                    sub = version_window(w,guard_ns=guard)
                    proc,identity,observation = inert_version(layout,cmd,sub)
                    (layout.evidence/'sdk-version.txt').write_bytes(proc.stdout)
                    sdk.version(proc,identity,observation,w,sub,guard_ns=guard)
                elif piece.label=='guard/restore':
                    worker.material.verify_guard('restore',w)
                elif piece.label=='restore':
                    command = binding.bind(R,KEY,piece,layout,EVENT)
                    sdk.before(command,w)
                    self.assertFalse(sdk.complete)
                    self.assertEqual([p.decode(x)['operation'] for x in sdk.observations],
                                     ['prepare','sdk-version','before/restore'])
                    self.assertTrue(all(not p.decode(x)['executionGranted'] for x in sdk.observations))
                    with self.assertRaises(REJECT):
                        sdk.before(command,w)
                    worker.material.abort(allowance(75))
                    break
                else:
                    self.fail('unexpected position')
            self.assertEqual(p.decode(worker.material.observations[-1])['operation'],'aborted')
            self.assertFalse(any(owner.iterdir()))
            self.assertFalse(any(layout.predecessor.parent.iterdir()))
