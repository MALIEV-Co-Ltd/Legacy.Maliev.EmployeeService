"""Inert original-roster boundary tests. Synthetic records exist only in the disconnected test namespace."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import gzip
import io
import json
import os
from pathlib import Path
import shutil
import stat
from tempfile import TemporaryDirectory
from time import monotonic_ns
import unittest
from uuid import uuid5, NAMESPACE_URL
from xml.etree import ElementTree as ET
import zipfile

from . import native_receipts as capture
from . import native_outputs as files
from .native_join import NativeJoin
from .binding import Layout, bind
from .budget import Held, REQUESTS, SECOND, Window, canonical, digest, request as parse, schedule
from .child import Executable, Process
from .driver import PhaseOutput
from .material import ACTIONS, RECHECK
from .material_files import stable
from .pagination import ParserView, PRIVATE, RESULT
from .worker import WorkerLease
from .worker_evidence import evidence
from tools.EmployeeProtectedJoinV3 import phase_receiver as receiver

SEALED = Path('/sealed')
HOLD = (SEALED/'hold').read_bytes()
RETIRED = (SEALED/'retired.ids').read_bytes()
LATER = (SEALED/'later.json').read_bytes()
SPECS, PREVIOUS = receiver.plan(HOLD)
PRIOR = PREVIOUS | frozenset(json.loads(LATER)) | frozenset(RETIRED.decode().splitlines())
ROOT = 'Legacy.Maliev.EmployeeService.'
API = ROOT + 'Api'
TESTS = ROOT + 'Tests'
UTC = datetime(2026,12,27,12,0,tzinfo=timezone.utc)


def h(value):
    return digest(('inert fixture only '+str(value)).encode())


def pinned(name, pin):
    raw = (SEALED/name).read_bytes()
    if digest(raw) != pin:
        raise ValueError(name)
    return raw


def member(name, pin, path):
    with zipfile.ZipFile(io.BytesIO(pinned(name,pin))) as archive:
        return archive.read(path)


METADATA = json.loads(gzip.decompress(pinned('members.json.gz',
    'a77a447321f301dfa2c1f4a2691e785f008eb6af937d0e802969bdd013c91a5e')))['archives']
ORIGINAL = pinned('source-historical.zip','6e54b7b8fe1a700f69d67f4bad2409db3354526ed36cc2a5f3b3eaddc7627e90')
CURRENT = pinned('source-main.zip','696b17a968075c04e63accf0c86400c0254397e9550c1d11dd7e4b383fbb18b6')
XUNIT = member('adapter.nupkg','5b54674b105a5f2cbd5e6e0e67956a1b67e082d94eaa7fddbc803110e6eff2d4',
               'build/net8.0/xunit.runner.visualstudio.testadapter.dll')
TESTHOST = member('testhost.nupkg','d5cc4759cbc7443ee8ad0dc41043cfc55184913a71a26d7fce82020bd4889c9b',
                  'lib/net8.0/testhost.dll')


def write(path, data):
    path.parent.mkdir(parents=True,mode=0o700,exist_ok=True)
    with path.open('xb') as out:
        out.write(data)


def declarations(key, roster):
    """Use only the declared synthetic names and outcomes. Never translate a prior TRX into a fresh one."""
    _,lane,phase = key.split('/')
    if lane == 'pagination':
        return [(r['name'],'Passed',r['testId']) for r in roster['selected']]
    rows = roster['rows']
    if lane == 'metadata':
        if phase == 'baseline':
            return [(rows[r['r']]['name'],r['forecast'],None) for r in roster['baselineRed']]
        if phase == 'reader':
            rows = [rows[r] for r in roster['groups']['publicReader']]
        return [(r['name'],'Passed',None) for r in rows]
    return [(r['name'],r.get('baselineOutcome','Passed') if phase == 'baseline' else 'Passed',None)
            for r in rows if phase in r['phases']]


def synthetic_xml(key, roster, assembly, runtime, start, end):
    q = lambda name: receiver.NS + name
    guid = lambda label: str(uuid5(NAMESPACE_URL, 'disconnected-example.invalid/' + key + '/' + label))
    root = ET.Element(q('TestRun'),id=guid('session'),name='synthetic-unexecuted')
    ET.SubElement(root,q('Times'),creation=start,queuing=start,start=start,finish=end)
    definitions = ET.SubElement(root,q('TestDefinitions'))
    entries = ET.SubElement(root,q('TestEntries'))
    results = ET.SubElement(root,q('Results'))
    summary = ET.SubElement(root,q('ResultSummary'))
    stream = ET.SubElement(ET.SubElement(summary,q('Output')),q('StdOut'))
    stream.text = f'[xUnit.net 00:00:00.00] xUnit.net VSTest Adapter v3.1.4+50e68bbb8b (64-bit .NET {runtime})\n'
    notices = ET.SubElement(summary,q('RunInfos'))
    failed = 0
    cases = declarations(key, roster)
    for i,(name,outcome,case) in enumerate(cases):
        test = case or guid('declaration'+str(i))
        execution = guid('illustration'+str(i))
        cls, fn = name.split('(',1)[0].rsplit('.',1)
        record = ET.SubElement(definitions,q('UnitTest'),id=test,name=name,storage=str(assembly).lower())
        ET.SubElement(record,q('Execution'),id=execution)
        ET.SubElement(record,q('TestMethod'),codeBase=str(assembly),className=cls,name=fn,
                      adapterTypeName='executor://xunit/VsTestRunner3/netcore/')
        ET.SubElement(entries,q('TestEntry'),testId=test,executionId=execution)
        result = ET.SubElement(results,q('UnitTestResult'),testId=test,executionId=execution,
                               relativeResultsDirectory=execution,testName=name,startTime=start,endTime=end,
                               computerName='disconnected-unit-fixture',outcome=outcome)
        if outcome == 'Failed':
            failed += 1
            if fn == 'ConsumedField_MatchesPublicTypedReader':
                field = name.split('field: "',1)[1].split('"')[0]
                text = 'System.Text.Json.JsonException: The JSON value could not be converted to example. Path: $.'+field+' |'
            elif fn == 'OccurrenceOrder_MatchesNullIgnoringProjection':
                text = 'Assert.Equal() Failure: Example\nExpected: "first"\nActual: null'
            else:
                text = 'Assert.Throws() Failure: No exception was thrown'
            error = ET.SubElement(ET.SubElement(result,q('Output')),q('ErrorInfo'))
            ET.SubElement(error,q('Message')).text = text
            ET.SubElement(error,q('StackTrace')).text = 'inert example '+cls+'.'+fn
            notice = ET.SubElement(notices,q('RunInfo'),computerName='disconnected-unit-fixture',outcome='Error')
            ET.SubElement(notice,q('Text')).text = '[xUnit.net 00:00:00.00]     '+name+' [FAIL]'
    counts = dict.fromkeys(receiver.ZERO,'0')
    counts.update(total=str(len(cases)),executed=str(len(cases)),passed=str(len(cases)-failed),failed=str(failed))
    ET.SubElement(summary,q('Counters'),counts)
    summary.set('outcome','Failed' if failed else 'Completed')
    return ET.tostring(root)


def owned(root):
    result = {}
    for path in root.rglob('*'):
        name = str(path.relative_to(root))
        st = path.lstat()
        mode = stat.S_IMODE(st.st_mode)
        if path.is_dir():
            result[name] = ('directory',mode,stable(st))
        else:
            result[name] = ('file',mode,st.st_size,digest(path.read_bytes()),stable(st))
    return result


def scope(root, key, tools):
    review = root/'review'
    temp = root/'temp'
    predecessor = review/'employee-net10-predecessor'
    address = temp/'employee-address-input-native-678-1'
    signature = temp/'employee-signature-input-native-678-1'
    current = review/'employee-net11-candidate-v4'
    build = {'historical/address':address,'historical/signature':signature,
             'historical/metadata':predecessor/'.metadata-baseline'}.get(key,current)
    paths = dict(build=build, predecessor=predecessor, dependency=review/tools['dependencyRoot'],
                 controls=review/'employee-net11-successor-v3-0934', parser=review/'parser-source',
                 evidence=root/'evidence',compiler=root/'compiler',home=root/'home',temp=temp,
                 scratch=temp/'private-tmp',packages=root/'packages',parser_owner=root/'parser-owner',
                 selector=temp if build in (address,signature) else review,baseline_address=address,
                 baseline_signature=signature)
    for path in (review,temp,root/'mirrors',*paths.values()):
        path.mkdir(parents=True,mode=0o700,exist_ok=True)
    # Five non-executable, independently pinned archive members per version. Never stage a launcher.
    data = SEALED/'load-data'/tools['sdk']
    selected = METADATA[tools['sdk']]['files']['dotnet'][0]
    return Layout(**paths,python=Executable(Path('/never-installed/python3'),h('python')),
                  timeout=Executable(Path('/never-installed/timeout'),h('timeout')),
                  dotnet=Executable(data/'dotnet',selected),search=(Path('/never-installed'),data))


class LocalInputs:
    def __init__(self, worker):
        self.observations, self.source_observations, self.git_observations = [], [], []
        self.worker = worker
        self.generated = {'review':{},'temp':{}}

    def emit(self, operation):
        worker = self.worker
        inverse = operation == 'clean-and-invert'
        release = operation == 'verify-release'
        def previous(stream):
            return digest(stream[-1]) if stream else None
        empty = dict(review={},temp={})
        details = {}
        if inverse:
            details.update(sealedGeneratedSha256=digest(canonical(self.generated)), inverse=['fixture'])
        if release:
            details.update(sourceRootsEmpty=True, retainedInputsMatch=True, externalReleaseStillRequired=True)
        source = canonical(evidence('employee-source-operation-v1', job=worker.key,
            eventSha256=digest(canonical(worker._event)), operation=operation, originalGatesSatisfied=False,
            previousSha256=previous(self.source_observations), tracked={k:dict(files=0) for k in empty},
            generated=empty if inverse or release else self.generated, details=details))
        index = canonical(evidence('employee-disposable-git-observation-v1',job=worker.key,
            operation=operation,sourceSha256=digest(source),originalGatesSatisfied=False,scope='detached mirrors',
            previousSha256=previous(self.git_observations),
            details=dict(ownedMirrorsRemoved=inverse,retainedPacksUnchanged=release)))
        self.git_observations.append(index)
        probes = {}
        if operation in (RECHECK, ACTIONS[-1]) or operation.startswith('guard/'):
            role = worker.key.split('/')[0]
            names = ['predecessor',role+'Defaults',role+'Contracts'] + (['current'] if role=='current' else [])
            for name in names:
                observation = canonical(evidence('employee-disposable-git-observation-v1',
                    operation=operation,scope='read-only Git probes',job=worker.key,sourceSha256=digest(source),
                    previousSha256=previous(self.git_observations),originalGatesSatisfied=False,
                    details=dict(role=name,exactWorktree=True,commandPrivateNamespace=True,sourceUnchanged=True)))
                self.git_observations.append(observation)
                probes[name] = digest(observation)
        combined = canonical(evidence('worker-source-only',operation=operation,source=digest(source),
            git=digest(index), probes=probes, acquisition=digest(worker.pristine), originalGatesSatisfied=False,
            previousSha256=previous(self.observations)))
        self.observations.append(combined)
        self.source_observations.append(source)
        return digest(combined)


class Fixture:
    """An offline shape exerciser using no external adapter and no authenticated host claim."""
    def __init__(self, root, key, reference=('push','main')):
        raw = (Path('/requests')/('-'.join(reference)+'.json')).read_bytes()
        self.key = key
        self.event = dict(run=678, attempt=1, job=312, event='workflow_dispatch', head='1'*40, githubSha='1'*40,
                          contextSha256=h('synthetic'))
        self.root, self.batch, self.token = root, h('batch'), h(('token',key))
        worker = self.worker = object.__new__(WorkerLease)
        worker._r, worker._request, worker._event = parse(raw,*reference),digest(raw),self.event.copy()
        worker._started, worker.key = True,key
        worker._owner = root/'mirrors'
        worker.pristine = b'inert private worker description'
        role = key.split('/')[0]
        worker._profile = worker._r['dependencies']['profiles'][role]
        self.tools, self.plan = worker._profile['toolchain'],worker._r['selectedPlan']
        self.job = self.plan['jobs'][key]
        self.steps = worker._actions = {piece.label:piece for piece in schedule(self.plan,key)}
        self.layout = worker.layout = scope(root,key,self.tools)
        worker.material = LocalInputs(worker)
        worker.material.emit(ACTIONS[-1] if role == 'historical' else RECHECK)
        with zipfile.ZipFile(io.BytesIO(ORIGINAL)) as prior, zipfile.ZipFile(io.BytesIO(CURRENT)) as main:
            source = prior if role == 'historical' or key == 'current/pagination' else main
            parser = self.job['phases'][0]['parser']
            for name in ('path','roster'):
                path = parser[name]
                write(self.layout.parser/path, source.read(path))
            self.roster = json.loads(source.read(parser['roster']))
            self.module = source.read(parser['path'])
            self.raw_roster = source.read(parser['roster'])
            if key == 'historical/metadata':
                for name in ('Directory.Build.props','nuget.config'):
                    write(self.layout.predecessor/name,prior.read(name))
                write(self.layout.build/'nuget.config',prior.read('nuget.config'))
                write(self.layout.build/'Directory.Build.props',prior.read('scripts/dependency-predecessors/main5f-00.bin'))
        write(self.layout.selector/'global.json',worker._profile['selectorLine'].encode())
        self.args = dict(worker=worker,request=raw,hold=HOLD,retired=RETIRED,later_exclusions=LATER,
                         event=self.event,host=self,batch_sha256=self.batch,token=self.token)
        self.join = NativeJoin(**self.args)
        self.stored = {}
        self.outputs = []
        self.snap = PRIOR
        self.serial = 0
        self.change, self.transform, self.ownership = lambda x:x, lambda x:x, lambda x:x
        self.adjust_tasks = lambda x:x
        self.lost = False
        self.assembly = self.layout.build/TESTS/'bin/Release'/self.tools['tfm']/receiver.ASSEMBLY
        self.passive = h('test data').encode()

    def retain_native(self, key, action, data, window):
        self.stored[digest(data)] = data
        return digest(data)

    def read_native(self, key, identity, window):
        return b'changed' if self.lost else self.stored[identity]

    def owned_capture(self, key, operation, window):
        dirs = {k:getattr(self.layout,k) for k in files.ROOTS}
        dirs.update(review=self.layout.predecessor.parent,temp=self.layout.temp,git=self.worker._owner)
        payload = canonical(dict(key=key,token=self.token,operation=operation,
            roots={k:[str(p),p.stat().st_dev,p.stat().st_ino] for k,p in dirs.items()},
            outputs={k:owned(dirs[k]) for k in files.ROOTS}))
        return self.ownership(files.OwnedCapture(payload,operation,h('owner'),h('writes'),h('settlement'),()))

    def sdk_observations(self, key, window):
        return tuple(self.sdk)

    def reservation(self, token, phase, identity, window):
        return self.claim

    def native_capture(self, key, phase, window):
        return self.change(self.captured)

    def window(self, name):
        start = monotonic_ns()
        step = self.steps[name]
        return Window(start,start+step.seconds*SECOND,start+step.total*SECOND)

    def prepare(self):
        return self.join.prepare_native_outputs(self.worker,self.window('pre-sdk'))

    def build(self):
        write(self.layout.evidence/'sdk-version.txt',(self.tools['sdk']+'\n').encode())
        write(self.assembly,self.passive)
        write(self.assembly.with_name(capture.TESTHOST),TESTHOST)
        write(self.assembly.with_name(capture.ADAPTER),XUNIT)
        write(self.layout.packages/'fixture/1.0/inert.reference',self.passive)
        copy = 'compiler-evidence/'+API+'/'+API+'.pdb'
        write(self.layout.compiler/copy,self.passive)
        write(self.layout.home/'.nuget/NuGet/NuGet.Config',b'inert fixture')
        write(self.layout.scratch/'temporary',b'')
        write(self.layout.scratch/'nested/output',b'\x00inert')
        scope = 'review' if self.assembly.is_relative_to(self.root/'review') else 'temp'
        outputs = owned(self.root/scope)
        self.worker.material.generated[scope] = {str(self.assembly.relative_to(self.root/scope)):
                                                  outputs[str(self.assembly.relative_to(self.root/scope))]}
        version = self.tools['sdk']
        ledger = METADATA[version]['files']
        self.fingerprint = {path:data[0] for path,data in ledger.items() if path in (
            'dotnet','host/fxr/'+self.tools['runtime']+'/libhostfxr.so','sdk/'+version+'/dotnet.dll',
            'sdk/'+version+'/vstest.console.dll','sdk/'+version+'/MSBuild.dll',
            'sdk/'+version+'/Roslyn/bincore/csc.dll',
            'shared/Microsoft.NETCore.App/'+self.tools['runtime']+'/libcoreclr.so',
            'shared/Microsoft.NETCore.App/'+self.tools['runtime']+'/libhostpolicy.so')}
        self.build_call, self.build_receipt = self.process('build',None,None,0,
            b'Inert unit data\nBuild succeeded.\n0 Warning(s)\n0 Error(s)\n',h('restore'),self.window('build'))
        self.previous = h('audit')
        self.sdk = []
        for label in capture.SDK_STEPS:
            info = {}
            if label == 'prepare':
                info['archive'] = dict(sha256=self.tools['archiveSha256'],sha512=self.tools['archiveSha512'],
                                       sdk=version,runtime=self.tools['runtime'],fingerprint=self.fingerprint)
            if label in ('sdk-version','restore','build','audit'):
                info['observation'] = dict(receipt=digest(self.build_receipt) if label=='build' else h(label))
            if label == 'restore':
                info['comparison'] = dict(fullInventory=digest(canonical(owned(self.layout.packages))))
            if label == 'build':
                info['comparison'] = dict(pairs={str(self.assembly):digest(self.passive)},
                                          compilerCopies={copy:digest(self.passive)})
            if label == 'validate-audit':
                info['process'] = self.previous
            self.sdk.append(canonical(evidence('sdk-preflight-comparison',operation=label,key=self.key,
                event=digest(canonical(self.event)),request_sha256=self.worker._request,policy=h('policy'),
                previous=digest(self.sdk[-1]) if self.sdk else None,details=info)))

    def process(self, name, measure, actual, code, stdout, previous, window):
        part = self.steps[name]
        focused = name == 'parse/'+receiver.PAGINATION
        view = None
        if focused:
            path = self.layout.parser_owner / PRIVATE
            folder = path/'scripts'
            folder.mkdir(parents=True,mode=0o700)
            config = self.job['phases'][0]['parser']
            for field in ('path','roster'):
                write(path/config[field], (self.layout.parser/config[field]).read_bytes())
            view = ParserView(path,tuple(config['argv']),None)
        cmd = bind(self.worker._r,self.key,part,self.layout,self.event,actual_exit=actual,view=view)
        if focused:
            shutil.rmtree(view.cwd)
        self.serial += 1
        pid = 1000 + 10 * self.serial
        first = UTC + timedelta(seconds=10*self.serial)
        result = Process(cmd,pid,1234,(16,17),window.start+1,window.start+100,
                         first.isoformat(),(first+timedelta(seconds=5)).isoformat(),code,stdout,b'')
        expected = dict(request_sha256=self.worker._request,key=self.key,event=sorted(self.event.items()),
            layout=capture.plain(self.layout),piece=capture.plain(part),window=capture.plain(window),
            command=capture.plain(cmd),actual_exit=actual,image=list(result.image),
            delegate_image=[16,18] if cmd.delegate else None,roots=[],write_scope=[],git_scope=[],previous=previous)
        arm = dict(expected_sha256=digest(canonical(expected)),operation_sha256=h(('operation',name)),
                   armed_ns=window.start,owner=[950,1],roots=[],writable=[],git=[],namespace_sha256=h('namespace'),
                   watchdog_sha256=h('watchdog'))
        def task(i, status):
            return dict(pid=pid+i, birth_ticks=1234,parent=[pid+i-1,1234] if i else arm['owner'],
                        group=pid,session=pid,born_ns=window.start+2+i,observed_ns=window.start+8+i,
                        exited_ns=window.start+90-i,executable=capture.plain(cmd.delegate if i else cmd.program),
                        image=[16,18] if i else [16,17],status=status,provenance_sha256=h((name,'task',i)))
        tasks = [task(0,code)]
        if cmd.delegate:
            tasks.append(task(1,code))
        if part.kind == 'native':
            tasks.extend((task(2,code), task(3,0)))
            tasks = self.adjust_tasks(tasks)
        config = capture.measurement_digest(measure) if measure else h('fixture SDK')
        observation = dict(arm=arm,command=expected['command'],path=os.pathsep.join(map(str,cmd.path)),tasks=tasks,
            direct_start_utc=result.started_utc,direct_exit_utc=result.finished_utc,
            stdout=capture.plain(stdout),stderr=capture.plain(b''),closed_ns=window.start+110,
            configuration_sha256=config,coverage_sha256=digest(canonical(tasks)))
        record = dict(kind='employee-process-comparison-v1',expected=expected,observation=observation,
                      process=capture.plain(result))
        return result,canonical(record)

    def images(self,key):
        data = []
        for task in (1,2,3):
            for name,value in self.fingerprint.items():
                if Path(name).name not in ('libcoreclr.so','libhostfxr.so','libhostpolicy.so',
                                           {1:'dotnet.dll',2:'vstest.console.dll',3:''}[task]):
                    continue
                file = self.layout.dotnet.path.parent/name
                data.append(capture.Load(h((key,'task',task)),file,value,stable(file.lstat())[:2]))
        for name in (capture.TESTHOST,capture.ADAPTER,receiver.ASSEMBLY):
            file = self.assembly.with_name(name)
            data.append(capture.Load(h((key,'task',3)),file,digest(file.read_bytes()),stable(file.stat())[:2]))
        return tuple(data)

    def produce(self, *, assembly=None):
        phase = self.job['phases'][len(self.outputs)]
        key, parser = phase['identity'],phase['parser']
        status = phase['result']['exit']
        filename = phase['requested']['filename'] or 'synthetic-original.trx'
        path = self.layout.evidence/phase['requested']['resultsDirectory']/filename
        window = self.window(key)
        lower = UTC + timedelta(seconds=10*(self.serial+1)+1)
        upper = lower+timedelta(seconds=2)
        raw = synthetic_xml(key,self.roster,assembly or self.assembly,self.tools['runtime'],
                            lower.isoformat(),upper.isoformat())
        write(path,raw)
        candidate, ids, _, _ = receiver.inspect(SPECS[key],raw,expected_runtime=self.tools['runtime'],
                                               excluded=self.snap)
        native = capture.NativeInputs(h(('operation',key)),self.job['build']['sourceCommit'],path,digest(raw),
            stable(path.stat()),self.images(key),h('files'),h('environment'),h('diagnostics'),())
        native = self.transform(native)
        proc, report = self.process(key,native,None,status,b'no native execution\n',self.previous,window)
        self.fresh = ids | {digest(raw)}
        claim = dict(phase=key,identities=digest(canonical(sorted(self.fresh))),observed=len(self.fresh))
        self.claim = canonical(dict(action='reserved',batch=self.batch,key=self.token,record=claim,
                                    observed=monotonic_ns(),previous=h('prior observation')))
        original = candidate
        focused = key == receiver.PAGINATION
        if focused:
            original = dict(actualFocusedPassed=49,failed=0,skipped=0,trxSha256=digest(raw),
                  original49IdentitiesExact=True,strictTrxStructure=candidate['strictTrxStructure'],
                  behaviorHead=self.roster['behaviorHead'],githubSha=self.event['githubSha'],runId=str(self.event['run']),
                  strictRelease0WE=True,full437AcceptedByThisFocusedRun=False,consumerAccepted=False,mutantsExecuted=False)
        stdout = json.dumps(original).encode()+b'\n'
        returned = json.dumps(original,indent=2).encode() if focused else stdout
        reader = capture.ParserInputs(h(('operation','parse/'+key)),parser['sourceCommit'],self.module,
             self.raw_roster,raw,filename,status,returned,
             self.layout.parser_owner/PRIVATE/RESULT if focused else None,h('imports'),h('config'),h('diagnostic'),())
        self.worker.material.emit('inspect/'+key)
        slot = self.window('parse/'+key)
        parsed, receipt = self.process('parse/'+key,reader,status,0,stdout,digest(report),slot)
        extra = None
        if focused:
            binding = dict(self.event,buildSource=proc.command.source,controlSource=parser['sourceCommit'],
                           parserProcessSha256=digest(receipt),parserSha256=parser['sha256'],
                           manifestSha256=digest(self.raw_roster),buildSha256=digest(self.build_call.stdout),
                           trxSha256=digest(raw),receiptSha256=digest(returned))
            extra = receiver.FocusedInputs(binding,self.raw_roster,self.build_call.stdout)
        self.captured = capture.NativeCapture(self.build_receipt,report,receipt,native,reader,extra)
        out = PhaseOutput(key,self.job['build']['templateCommit'],self.build_call,proc,parsed,filename,
                          raw,returned,digest(self.build_receipt),digest(report),digest(receipt))
        return out,digest(self.claim),self.snap,slot

    def next(self):
        output,reservation,prior,window = self.produce()
        value = self.join.verify_join(self.worker,output,reservation,prior,window)
        self.outputs.append(output)
        self.previous = output.parser_process_sha256
        self.snap |= self.fresh
        return value

    def all(self):
        self.prepare()
        self.build()
        for _ in self.job['phases']:
            self.next()

    def seal(self):
        self.worker.material.emit('guard/final')
        self.cleanup = self.window('clean-and-invert')
        self.sealed = self.join.seal_owned_inventory(self.worker,tuple(self.outputs),self.cleanup)

    def invert(self):
        # The real worker handles its own source, peer and mirror inverse. Here only test-owned
        # disposable placeholder files below this fixture are removed to model the resulting tree.
        for path in (self.root/'review',self.root/'temp'):
            for child in path.iterdir():
                if child != self.layout.scratch:
                    if child.is_dir():
                        shutil.rmtree(child)
                    else:
                        child.unlink()
        self.inverted = self.worker.material.emit('clean-and-invert')

    def clean(self):
        self.cleaned = self.join.clean_owned(self.worker,self.sealed,self.inverted,self.cleanup)

    def release(self):
        verified = self.worker.material.emit('verify-release')
        return self.join.release(self.worker,self.cleaned,verified,self.window('verify-release'))


class Native(unittest.TestCase):
    def fixture(self, key='current/pagination', ref=('push','main')):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        return Fixture(Path(root.name),key,ref)

    def test_each_stage_requires_the_complete_matching_source_and_git_view(self):
        from .native_join import _position
        observed = 0
        for key in sorted({k.rsplit('/', 1)[0] for k in SPECS}):
            f = self.fixture(key)
            material = f.worker.material
            for stage in f.job['stages']:
                label = 'guard/' + stage
                with self.subTest(key=key, stage=stage):
                    expected = material.emit(label)
                    current, source, index = _position(f.worker, label, expected)
                    self.assertEqual(current, expected)
                    self.assertEqual((source['operation'], index['operation']), (label, label))
                    latest = material.git_observations.pop()
                    try:
                        with self.assertRaises(Held):
                            _position(f.worker, label, expected)
                    finally:
                        material.git_observations.append(latest)
                    with self.assertRaises(Held):
                        _position(f.worker, label, digest(material.observations[-2]))
                    observed += 1
        self.assertEqual(observed, 45)

    def test_all_original_phase_and_exit_contracts_with_inert_source_rosters(self):
        counts = [0,0,0]
        outputs = {}
        for key in sorted({k.rsplit('/',1)[0] for k in SPECS}):
            with self.subTest(key=key):
                f = self.fixture(key)
                f.all()
                f.seal()
                f.invert()
                f.clean()
                self.assertFalse(f.join.complete)
                self.assertTrue(f.release())
                self.assertTrue(f.join.complete)
                outputs.update(f.join.observations)
                for phase in f.job['phases']:
                    counts[0 if key.startswith('historical/') else 1] += phase['result']['passed']
                    counts[2] += phase['result']['failed']
                self.assertTrue(all(not any(getattr(f.layout,n).iterdir()) for n in files.ROOTS))
        self.assertEqual(counts,[834,1705,194])
        self.assertEqual(set(outputs),set(SPECS))
        result = receiver.compare(HOLD,RETIRED,outputs,later_exclusions=frozenset(json.loads(LATER)),
                                  route_seconds={k:60 if k == 'current/metadata/reader' else 120 for k in outputs})
        self.assertFalse(result['executionGranted'])
        self.assertFalse(result['provenanceVerified'])

    def ready(self, key='current/pagination'):
        f = self.fixture(key)
        f.prepare()
        f.build()
        return f

    def test_testhost_descends_from_the_credited_vstest_task(self):
        f = self.ready()
        def siblings(tasks):
            tasks[3]['parent'] = [tasks[1]['pid'],tasks[1]['birth_ticks']]
            return tasks
        f.adjust_tasks = siblings
        with self.assertRaisesRegex(Held,'testhost lineage'):
            f.next()
        self.assertFalse(f.join.complete)

    def test_reader_cannot_change_nested_data_in_a_released_comparison(self):
        f = self.fixture()
        f.all()
        f.seal()
        f.invert()
        f.clean()
        f.release()
        first = f.join.observations[receiver.PAGINATION]
        first.parser_receipt.clear()
        first.focused.origin.clear()
        result = f.join.observations[receiver.PAGINATION]
        self.assertEqual(result.parser_receipt,json.loads(f.outputs[0].receipt))
        self.assertEqual(result.focused.origin['head'],f.event['head'])

    def test_changed_host_origin_after_capture_preserves_the_confirmed_origin(self):
        f = self.fixture()
        f.all()
        f.captured.focused.origin['head'] = '2'*40
        f.seal()
        f.invert()
        f.clean()
        f.release()
        self.assertEqual(f.join.observations[receiver.PAGINATION].focused.origin['head'],f.event['head'])

    def test_selected_trigger_and_literal_result_folders(self):
        self.assertEqual(set(REQUESTS),{('push','main'),('pull_request','main'),
                                       ('pull_request','develop'),('pull_request','staging')})
        for trigger in REQUESTS:
            with self.subTest(trigger=trigger):
                f = self.fixture('historical/metadata',trigger)
                f.prepare()
                expected = {p['requested']['resultsDirectory'] for p in f.job['phases']}
                self.assertEqual(set(owned(f.layout.evidence)), expected | {'native'})
                self.assertTrue(all(v[1]==0o700 for v in owned(f.layout.evidence).values()))
                with self.assertRaises(Held):
                    f.prepare()

    def test_gaps_in_git_probes_leave_the_output_root_unopened(self):
        for role in ('current','historical'):
            with self.subTest(role=role):
                f = self.fixture(role+'/metadata')
                f.worker.material.git_observations.pop(-2)
                with self.assertRaisesRegex(Held,'missing Git checkpoint'):
                    f.prepare()
                self.assertFalse(any(f.layout.evidence.iterdir()))

    def test_no_adoption_of_foreign_outputs(self):
        f = self.fixture()
        original = f.layout.evidence/'unknown'
        write(original,b'preserve')
        with self.assertRaisesRegex(Held,'not empty'):
            f.prepare()
        self.assertEqual({original},set(f.layout.evidence.iterdir()))

    def test_loaded_image_and_every_core_member_are_bound(self):
        def wrong_digest(native):
            return replace(native,loads=native.loads[:-1]+(replace(native.loads[-1],sha256=h('other')),))
        def exchanged(native):
            return replace(native,loads=native.loads[:-1]+(replace(native.loads[-1],image=(18,1)),))
        def missing(native):
            return replace(native,loads=tuple(row for row in native.loads if row.path.name!=capture.ADAPTER))
        for transform,reason in [(wrong_digest,'foreign task'),(exchanged,'image drift'),(missing,'testhost')]:
            with self.subTest(reason=reason):
                f = self.ready()
                f.transform = transform
                with self.assertRaisesRegex(Held,reason):
                    f.next()
                self.assertFalse(f.join.complete)

    def test_native_sdk_loads_match_the_selected_file_objects(self):
        def changed(native):
            other = stable((SEALED/'members.json.gz').lstat())[:2]
            return replace(native,loads=tuple(replace(row,image=other) if row.path.name=='libcoreclr.so'
                                              else row for row in native.loads))

        def aliased(native):
            cli, = (row.image for row in native.loads if row.path.name=='dotnet.dll')
            return replace(native,loads=tuple(replace(row,image=cli) if row.path.name=='vstest.console.dll'
                                              else row for row in native.loads))

        for key in ('current/pagination','historical/metadata'):
            for transform in (changed,aliased):
                with self.subTest(key=key, transform=transform.__name__):
                    f = self.ready(key)
                    f.transform = transform
                    with self.assertRaisesRegex(Held,'image drift'):
                        f.next()
                    self.assertFalse(f.join.complete)

    def test_foreign_assembly_with_same_relative_suffix(self):
        f = self.ready()
        old = f.root/'other-checkout'/TESTS/'bin/Release'/f.tools['tfm']/receiver.ASSEMBLY
        args = f.produce(assembly=old)
        with self.assertRaisesRegex(Held,'different output root'):
            f.join.verify_join(f.worker,*args)

    def test_wrong_native_delegate_or_testhost_exit(self):
        for child,reason in [(1,'CLI delegate'),(3,'unexpected native helper exit')]:
            with self.subTest(child=child):
                f = self.ready('historical/metadata')
                def alter(tasks):
                    tasks[child]['status'] = 17
                    return tasks
                f.adjust_tasks = alter
                with self.assertRaisesRegex(Held,reason):
                    f.next()

    def test_historical_failure_requires_the_observed_vstest_exit(self):
        for key in ('historical/address','historical/metadata','historical/signature'):
            with self.subTest(job=key):
                f = self.ready(key)
                for _ in f.job['phases'][:-1]:
                    f.next()  # Preserve the successful characterizer where required.
                def successful_vstest(tasks):
                    tasks[2]['status'] = 0
                    return tasks
                f.adjust_tasks = successful_vstest
                with self.assertRaisesRegex(Held,'unexpected native helper exit'):
                    f.next()
                self.assertFalse(f.join.complete)

    def test_original_process_receipt_and_captured_input_bindings(self):
        for field in ('build_receipt','native_receipt','parser_receipt','parser','native'):
            with self.subTest(field=field):
                f = self.ready()
                if field.endswith('_receipt'):
                    f.change = lambda data:replace(data,**{field:getattr(data,field)+b'\n'})
                else:
                    f.change = lambda data:replace(data,**{field:replace(getattr(data,field),
                                                                          diagnostics_sha256=h('wrong'))})
                with self.assertRaisesRegex(Held,'process receipt|unbound loaded'):
                    f.next()

    def test_parser_requires_original_exit_and_provenance(self):
        f = self.ready('historical/address')
        f.next()  # The characterizer passes before the expected historical baseline failure.
        args = f.produce()
        out = args[0]
        self.assertEqual(out.native.actual_exit,1)
        with self.assertRaisesRegex(Held,'native or parser exit'):
            f.join.verify_join(f.worker,replace(out,native=replace(out.native,actual_exit=0)),*args[1:])
        f = self.ready()
        f.change = lambda data:replace(data,focused=replace(data.focused,
                                        origin=dict(data.focused.origin,parserProcessSha256=h('stale'))))
        with self.assertRaisesRegex(ValueError,'focused proof'):
            f.next()

    def test_changed_original_report_or_preserved_copy(self):
        for replacement in ('same-bytes','different-bytes'):
            with self.subTest(replacement=replacement):
                f = self.ready()
                args = f.produce()
                path = f.captured.native.report
                other = f.root/'replacement'
                write(other,args[0].trx if replacement=='same-bytes' else b'changed')
                os.replace(other,path)
                with self.assertRaisesRegex(Held,'report identity|direct report changed'):
                    f.join.verify_join(f.worker,*args)

    def test_exact_before_reservation_snapshot(self):
        f = self.ready()
        out,key,prior,window = f.produce()
        with self.assertRaisesRegex(Held,'missing prior'):
            f.join.verify_join(f.worker,out,key,prior-PREVIOUS,window)
        f = self.ready()
        out,key,prior,window = f.produce()
        with self.assertRaisesRegex(ValueError,'retired raw TRX'):
            f.join.verify_join(f.worker,out,key,prior|f.fresh,window)

    def test_reservation_is_a_single_durable_ordered_record(self):
        for change in ('late','another-batch','missing-execution'):
            with self.subTest(change=change):
                f = self.ready()
                out,key,prior,window = f.produce()
                claim = json.loads(f.claim)
                if change=='late':
                    claim['observed'] = window.start
                if change=='another-batch':
                    claim['batch'] = h('other')
                if change=='missing-execution':
                    claim['record']['observed'] -= 1
                f.claim = canonical(claim)
                with self.assertRaisesRegex((Held,ValueError),'reservation|reserved phase'):
                    f.join.verify_join(f.worker,out,digest(f.claim),prior,window)

    def test_previous_job_reports_cannot_be_read_as_this_phase(self):
        f = self.ready('current/metadata')
        f.next()
        out,key,prior,window = f.produce()
        with self.assertRaisesRegex(Held,'wrong phase'):
            f.join.verify_join(f.worker,f.outputs[0],key,prior,window)

    def test_sdk_history_and_version_are_rechecked(self):
        f = self.ready()
        f.sdk.pop(2)
        with self.assertRaisesRegex(Held,'complete SDK'):
            f.next()
        f = self.ready()
        (f.layout.evidence/'sdk-version.txt').write_bytes(b'changed\n')
        with self.assertRaisesRegex(Held,'output bytes'):
            f.next()

    def placed(self):
        f = self.fixture()
        f.all()
        return f

    def inverted(self):
        f = self.placed()
        f.seal()
        f.invert()
        return f

    def test_preflight_output_snapshot_and_release_have_distinct_steps(self):
        f = self.placed()
        with self.assertRaisesRegex(Held,'release required'):
            _ = f.join.observations
        self.assertEqual((f.steps['clean-and-invert'].seconds,f.steps['verify-release'].seconds),(75,45))
        wrong = f.window('clean-and-invert')
        with self.assertRaisesRegex(Held,'out-of-order'):
            f.join.clean_owned(f.worker,h('premature'),h('wrong'),wrong)
        self.assertTrue(f.captured.native.report.exists())
        with self.assertRaisesRegex(Held,'out-of-order'):
            f.seal()

    def test_missing_retained_comparison_blocks_before_deletion(self):
        f = self.inverted()
        f.lost = True
        with self.assertRaisesRegex(Held,'retained comparison changed'):
            f.clean()
        self.assertTrue(f.captured.native.report.exists())
        self.assertTrue((f.layout.scratch/'temporary').exists())
        self.assertFalse(f.join.complete)

    def test_seal_refuses_unattributed_writes_or_incomplete_host_inventory(self):
        for change in ('writer','omitted','unsettled'):
            with self.subTest(change=change):
                f = self.placed()
                if change=='writer':
                    f.ownership = lambda row:replace(row,unresolved=('scratch',))
                elif change=='omitted':
                    f.ownership = lambda row:replace(row,inventory=b'{}')
                else:
                    f.ownership = lambda row:replace(row,settlement_sha256='0'*64)
                with self.assertRaisesRegex(Held,'unattributed|missing retained'):
                    f.seal()
                self.assertTrue(f.captured.native.report.exists())

    def test_seal_joins_the_package_inventory_compiler_copy_and_parser_handoff(self):
        for kind in ('packages','compiler','parser_owner','evidence'):
            with self.subTest(kind=kind):
                f = self.placed()
                stray = getattr(f.layout,kind)/'unregistered'
                write(stray,b'unreviewed')
                with self.assertRaisesRegex(Held,'inventory|additional'):
                    f.seal()
                self.assertEqual(stray.read_bytes(),b'unreviewed')

    def test_foreign_and_aliased_files_are_never_removed(self):
        for link in ('hard','symlink','fifo'):
            with self.subTest(link=link):
                f = self.placed()
                other = f.root/'foreign'
                write(other,b'unowned')
                child = f.layout.scratch/'other'
                if link=='hard':
                    child.hardlink_to(other)
                elif link=='symlink':
                    child.symlink_to(other)
                else:
                    os.mkfifo(child)
                with self.assertRaisesRegex(ValueError,'regular unlinked'):
                    f.seal()
                self.assertEqual(other.read_bytes(),b'unowned')
                self.assertTrue(child.exists())

    def test_same_bytes_replacement_or_new_file_after_seal_prevents_any_deletion(self):
        for kind in ('foreign','substitution','addition'):
            with self.subTest(kind=kind):
                f = self.inverted()
                first = f.layout.scratch/'temporary'
                if kind=='addition':
                    other = f.layout.compiler/'last-minute'
                    write(other,b'unknown')
                else:
                    other = f.captured.native.report
                    replacement = f.root/'swapped'
                    write(replacement,other.read_bytes() if kind=='substitution' else b'unknown')
                    os.replace(replacement,other)
                with self.assertRaisesRegex(Held,'outputs changed'):
                    f.clean()
                self.assertTrue(first.exists())
                self.assertTrue(other.exists())

    def test_swapped_root_does_not_change_the_cleanup_destination(self):
        f = self.inverted()
        root = f.layout.evidence
        old = f.root/'substitute'
        root.rename(old)
        root.mkdir(mode=0o700)
        write(root/'untouched',b'foreign')
        with self.assertRaisesRegex(Held,'ownership drift'):
            f.clean()
        self.assertEqual((root/'untouched').read_bytes(),b'foreign')
        self.assertTrue((old/f.captured.native.report.relative_to(root)).exists())

    def test_source_or_git_residue_prevents_output_cleanup(self):
        for root in ('review','temp','mirrors'):
            with self.subTest(root=root):
                f = self.inverted()
                pending = f.root/root/'unresolved'
                write(pending,b'residue')
                with self.assertRaisesRegex(Held,'residue'):
                    f.clean()
                self.assertTrue(f.captured.native.report.exists())
                self.assertEqual(pending.read_bytes(),b'residue')

    def test_only_the_actual_inverse_during_the_original_cleanup_interval(self):
        for fault in ('wrong-claim','new-window','incomplete-inverse'):
            with self.subTest(fault=fault):
                f = self.inverted()
                if fault=='wrong-claim':
                    f.inverted = h('other')
                elif fault=='new-window':
                    f.cleanup = f.window('clean-and-invert')
                else:
                    f.worker.material.git_observations.pop()
                with self.assertRaisesRegex(Held,'observation|cleanup budget|ordering'):
                    f.clean()
                self.assertTrue(f.captured.native.report.exists())

    def test_new_owner_output_after_clean_or_unconfirmed_release_is_held(self):
        for problem in ('late-write','unverified','mismatched-host','lost'):
            with self.subTest(problem=problem):
                f = self.inverted()
                f.clean()
                self.assertFalse(f.join.complete)
                if problem=='late-write':
                    write(f.layout.home/'late',b'preserve')
                elif problem=='unverified':
                    f.cleaned=h('foreign')
                elif problem=='lost':
                    f.lost=True
                else:
                    f.ownership=lambda row:replace(row,operation='clean')
                with self.assertRaisesRegex(Held,'unreleased|claim|unattributed|comparison changed'):
                    f.release()
                self.assertFalse(f.join.complete)
                if problem=='late-write':
                    self.assertEqual((f.layout.home/'late').read_bytes(),b'preserve')
                with self.assertRaisesRegex(Held,'release required'):
                    _=f.join.observations
