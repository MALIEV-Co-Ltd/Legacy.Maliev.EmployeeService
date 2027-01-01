"""Disconnected comparison tests. Only the fixed Python child below can start. No SDK or Employee command runs."""
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timezone
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic_ns, sleep
import sys
import unittest
from zipfile import ZipFile

from . import process_custody as c
from . import child, driver
from .binding import bind, descriptor
from .budget import Held, Piece, REQUESTS, SECOND, Window, digest, request, schedule
from .child import Process, Command, Executable
from .pagination import ParserView, PRIVATE, RESULT

PY=Executable(Path('/usr/bin/python3.13'),'889c603f0d17cb54060951bcf4c4f9b8c9ebd9e52b392c70209bbb9755d797d9')
TIME=Executable(Path('/usr/bin/timeout'),'6ca1891dfc0b05d7680770c2884c0391b92467c7bb6500a5c84677e6481739f1')
PROBE="""import os, time, sys
with open('temporary-pid','w') as f:
    f.write(str(os.getpid()))
os.rename('temporary-pid','ready')
end=time.monotonic()+3
while time.monotonic()<end and not os.path.exists('continue'):
    time.sleep(.001)
if not os.path.exists('continue'):
    sys.exit(9)
sys.stdout.buffer.write(b'example\\x00out')
sys.stderr.buffer.write(b'example\\x00err')
sys.exit(7)"""
FIXED_ARGV=('python3','-I','-B','-S','-c',PROBE)


def safety(name,args):
    if name in ('os.exec','os.fork','os.posix_spawn','os.system','socket.connect'):
        raise RuntimeError('unexpected host operation')
    if name=='subprocess.Popen' and (args[0]!=str(PY.path) or tuple(args[1])!=FIXED_ARGV):
        raise RuntimeError('only the fixed synthetic child is permitted')


def h(text):
    return digest(('synthetic:'+str(text)).encode())


def now():
    return datetime.now(timezone.utc).isoformat()


def window(piece):
    start=monotonic_ns()
    return Window(start,start+piece.seconds*SECOND,start+piece.total*SECOND)


EVENT=dict(run=678,attempt=1,job=990,event='workflow_dispatch',head='a'*40,
           githubSha='a'*40,contextSha256=h('test only'))
SEALED=Path('/sealed')
REQUESTS_ROOT=Path('/requests')


def original(reference):
    filename='-'.join(reference)+'.json'
    raw=(REQUESTS_ROOT/filename).read_bytes()
    return raw,request(raw,*reference)


def layout(root,name):
    role,lane=name.split('/')
    review=root/'review'
    temp=root/'temp'
    prior=review/'employee-net10-predecessor'
    addr=temp/'employee-address-input-native-678-1'
    sign=temp/'employee-signature-input-native-678-1'
    current=role=='current'
    build=review/'employee-net11-candidate-v4' if current else {
        'metadata':prior/'.metadata-baseline','address':addr,'signature':sign}[lane]
    peer=review/('candidate-dependencies' if current else 'historical-dependencies')
    opts=dict(build=build,dependency=peer,predecessor=prior,controls=review/'employee-net11-successor-v3-0934',
              parser=review/'parser-source',evidence=root/'evidence',compiler=root/'compiler',home=root/'home',
              temp=temp,scratch=temp/'private-tmp',packages=root/'packages',
              selector=review if current or lane=='metadata' else temp,parser_owner=root/'parser-owner',
              baseline_address=addr,baseline_signature=sign)
    for path in opts.values():
        path.mkdir(parents=True,exist_ok=True,mode=0o700)
    # This token is deliberately absent. No SDK path is inspected or executed by these Python fixtures.
    absent=Executable(Path('/absent-no-sdk/dotnet'),h('absent SDK'))
    return c.Layout(**opts,python=PY,timeout=TIME,dotnet=absent,search=(Path('/usr/bin'),))


def inputs(config,plan,name):
    # Only original Python and roster bytes are needed for descriptor hashing.
    output={}
    with ZipFile(SEALED/'source-historical.zip') as z:
        for key in plan['reference']['sequence'][name]:
            for path in plan['reference']['calls'][key]['modules']:
                if name.startswith('historical/'):
                    raw=(SEALED/('112-'+Path(path).stem+'.source.txt')).read_bytes()
                    output[config.controls/Path(path).name]=raw
                else:
                    output[config.predecessor/path]=z.read(path)
        for phase in plan['jobs'][name]['phases']:
            parser=phase['parser']
            folder=config.parser_owner/PRIVATE if 'focused' in parser else config.parser
            for field in ('path','roster'):
                output[folder/parser[field]]=z.read(parser[field])
    for path,raw in output.items():
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(raw)


def arm(expected):
    return c.Arm(expected.sha256,h(('operation',expected.sha256)),monotonic_ns(),c._owner(),expected.roots,
                 expected.write_scope,expected.git_scope,h('synthetic namespace'),h('synthetic watchdog'))


def coverage(tasks):
    return digest(c.canonical(c._plain(tasks)))


def projection(expected,armed,pid=781123):
    """Typed synthetic data only, kept in memory. Never emit a provider or operation evidence file."""
    first=monotonic_ns()
    start=now()
    born=monotonic_ns()
    birth=345678
    observed=monotonic_ns()
    task=c.Task(pid,birth,armed.owner,pid,pid,born,observed,monotonic_ns(),expected.command.program,
                expected.image,0,h(('unexecuted',pid)))
    left=now()
    result=Process(expected.command,pid,birth,expected.image,first,monotonic_ns(),start,now(),
                   0,b'out',b'err')
    report=c.Observation(armed,expected.command,'/usr/bin',(task,),start,left,b'out',b'err',
                         monotonic_ns(),h('synthetic settings'),coverage((task,)))
    return result,report


class FixtureHost:
    def __init__(self):
        self.failed=[]
        self.saved=[]
        self.seen=[]
        self.arm_transform=self.report_transform=lambda value:value
        self.lost=False
        self.suppress=False

    @contextmanager
    def observe(self,expected,window):
        self.seen.append(expected)
        self.arm=self.arm_transform(arm(expected))
        try:
            yield self
        except RuntimeError:
            if not self.suppress:
                raise

    def finish(self,process):
        return self.report_transform(self.report)

    def retain(self,expected,process,report,window):
        raw=c.receipt_bytes(expected,process,report)
        self.saved.append(raw)
        return h('uncertain') if self.lost else digest(raw)

    def refuse(self,expected,window):
        self.failed.append((expected,window))


class Custody(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.key='current/address'
        self.raw,self.r=original(('push','main'))
        self.plan=self.r['selectedPlan']
        self.layout=layout(self.root,self.key)
        inputs(self.layout,self.plan,self.key)
        self.first=next(p for p in schedule(self.plan,self.key) if p.kind=='control')
        self.cmd=bind(self.r,self.key,self.first,self.layout,EVENT)

    def pair(self):
        host=FixtureHost()
        unit=c.ProcessCustody(request=self.raw,key=self.key,event=EVENT,layout=self.layout,host=host)
        return host,unit

    def compare(self,host,unit,*,changed=None):
        with unit.supervise(self.cmd,window(self.first),piece=self.first) as proof:
            result,host.report=projection(host.seen[-1],host.arm)
            return proof.verify(result if changed is None else changed(result))

    def test_all_original_command_placements_and_parser_pairs(self):
        totals=[]
        for reference in REQUESTS:
            raw,r=original(reference)
            plan=r['selectedPlan']
            phase_count=control_count=sdk_count=test_count=0
            for key,job in plan['jobs'].items():
                with TemporaryDirectory() as root:
                    config=layout(Path(root),key)
                    inputs(config,plan,key)
                    host=FixtureHost()
                    unit=c.ProcessCustody(request=raw,key=key,event=EVENT,layout=config,host=host)
                    self.assertFalse(unit.complete)
                    with self.assertRaises(Held):
                        driver.drive(driver.Inputs(raw,b'',b'',b'',Path(root),Path(root)),*reference,key)
                    phases={p['identity']:p for p in job['phases']}
                    for part in schedule(plan,key):
                        if part.kind=='control':
                            cmd=bind(r,key,part,config,EVENT)
                            self.assertEqual(child._inspect(cmd),child._identity(PY.path,PY.sha256))
                            with unit.supervise(cmd,window(part),piece=part) as witness:
                                result,host.report=projection(host.seen[-1],host.arm,781001+control_count)
                                self.assertEqual(witness.verify(result),digest(host.saved[-1]))
                            control_count+=1
                        elif part.kind=='parser':
                            phase=phases[part.label.removeprefix('parse/')]
                            actual=phase['result']['exit']
                            parser=phase['parser']
                            view=(ParserView(config.parser_owner/PRIVATE,tuple(parser['argv']),None)
                                  if 'focused' in parser else None)
                            cmd=bind(r,key,part,config,EVENT,view=view,actual_exit=actual)
                            c._pair_parser(part,(phase['identity'],actual),actual,view,config,cmd)
                            with self.assertRaises(Held):
                                c._pair_parser(part,(phase['identity'],actual),1-actual,view,config,cmd)
                            if view is not None:
                                with self.assertRaises(Held):
                                    c._pair_parser(part,(phase['identity'],actual),actual,
                                                   replace(view,cwd=config.parser),config,cmd)
                                writers,_=c._paths(config,key,job,part,True)
                                self.assertIn(view.cwd/RESULT,writers)
                            phase_count+=1
                        elif part.kind in ('sdk','native'):
                            argv,_,_=descriptor(job,plan['reference'],part)
                            self.assertEqual(argv[:5],['timeout','--signal=TERM','--kill-after=15s',
                                                       f'{part.seconds}s','dotnet'])
                            writers,git=c._paths(config,key,job,part,False)
                            self.assertEqual(git,())
                            self.assertNotIn(config.build,writers)
                            self.assertNotIn(config.dependency,writers)
                            self.assertEqual(part.label=='build',config.compiler in writers)
                            if part.kind=='native':
                                test_count+=1
                                self.assertIn(config.evidence/phases[part.label]['requested']['resultsDirectory'],writers)
                            else:sdk_count+=1
                    self.assertFalse(host.failed)
                    self.assertFalse(unit.complete)
            self.assertEqual((phase_count,test_count,sdk_count),(10,10,21))
            totals.append((reference,control_count))
        print('descriptor-only control counts',totals)

    def test_exact_control_then_refuse_replay(self):
        host,unit=self.pair()
        self.assertEqual(self.compare(host,unit),digest(host.saved[-1]))
        self.assertFalse(unit.complete)
        with self.assertRaises(Held):
            self.compare(host,unit)
        self.assertEqual(len(host.seen),1)
        self.assertEqual(len(host.failed),1)

    def test_closed_or_duplicate_verification_does_not_succeed(self):
        host,unit=self.pair()
        with self.assertRaises(Held):
            with unit.supervise(self.cmd,window(self.first),piece=self.first) as witness:
                result,host.report=projection(host.seen[-1],host.arm)
                witness.verify(result)
                with self.assertRaises(Held):witness.verify(result)
        with self.assertRaises(Held):witness.verify(result)
        with self.assertRaises(Held):self.compare(host,unit)
        self.assertEqual(len(host.failed),1)

    def test_unsuccessful_or_lost_acknowledgement_cannot_resume(self):
        for label in ('no-call','suppressed','wrong-receipt','malformed'):
            host,unit=self.pair()
            host.suppress=True
            host.lost=label=='wrong-receipt'
            with self.subTest(label=label),self.assertRaises(Held):
                with unit.supervise(self.cmd,window(self.first),piece=self.first) as witness:
                    if label=='suppressed':
                        raise RuntimeError('lost direct child')
                    if label=='wrong-receipt':
                        result,host.report=projection(host.seen[-1],host.arm)
                        witness.verify(result)
                    if label=='malformed':
                        result,host.report=projection(host.seen[-1],host.arm)
                        with self.assertRaises(Held):witness.verify(replace(result,stdout=b'drift'))
            self.assertEqual(len(host.failed),1)
            with self.assertRaises(Held):self.compare(host,unit)


    def test_invalid_arm_cannot_yield_a_lease(self):
        changes=[
            lambda a:replace(a,namespace_sha256='0'*64),
            lambda a:replace(a,watchdog_sha256='0'*64),
            lambda a:replace(a,armed_ns=1),
            lambda a:replace(a,expected_sha256=h('wrong')),
            lambda a:replace(a,owner=(99999999,1)),
            lambda a:replace(a,writable=(*a.writable,self.root)),
            lambda a:replace(a,git=(*a.git,self.layout.compiler)),
            lambda a:replace(a,roots=tuple(reversed(a.roots))),
        ]
        for index,change in enumerate(changes):
            host,unit=self.pair()
            host.arm_transform=change
            with self.subTest(index=index),self.assertRaises(Held):
                with unit.supervise(self.cmd,window(self.first),piece=self.first):
                    self.fail('foreign namespace reached the process')
            self.assertEqual(len(host.failed),1)
            self.assertEqual(host.saved,[])

    def test_argv_environment_and_exact_source_checked_before_dispatch(self):
        for modified in [replace(self.cmd,argv=(*self.cmd.argv,'--extra')),
                         replace(self.cmd,env=(*self.cmd.env,('PYTHONPATH','/tmp'))),
                         replace(self.cmd,cwd=self.layout.build),
                         replace(self.cmd,program=TIME),
                         replace(self.cmd,path=(*self.cmd.path,Path('/tmp'))),
                         replace(self.cmd,max_stream=4194304),
                         replace(self.cmd,source='b'*40)]:
            host,unit=self.pair()
            with self.subTest(field=modified.label),self.assertRaises(Held):
                with unit.supervise(modified,window(self.first),piece=self.first):
                    self.fail('changed command reached the process')
            self.assertFalse(host.seen)
            self.assertEqual(len(host.failed),1)

    def test_changes_while_arming_never_reach_dispatch(self):
        for change in ('compiler','scratch','module','interrupted'):
            host,unit=self.pair()
            slot=window(self.first)

            def prepare(armed):
                if change=='module':
                    (self.cmd.cwd/self.cmd.argv[2]).write_bytes(b'changed in synthetic fixture')
                elif change=='interrupted':
                    with self.assertRaises(Held):
                        with unit.supervise(self.cmd,slot,piece=self.first):
                            self.fail('concurrent operation reached dispatch')
                else:
                    root=getattr(self.layout,change)
                    root.rename(self.root/('prior-'+change))
                    root.mkdir(mode=0o700)
                return armed

            host.arm_transform=prepare
            with self.subTest(change=change),self.assertRaises(Held):
                with unit.supervise(self.cmd,slot,piece=self.first):
                    self.fail('changed operation reached dispatch')
            self.assertEqual(len(host.failed),1)
            self.assertFalse(host.saved)
            self.assertFalse(unit.complete)
            if change=='module':
                inputs(self.layout,self.plan,self.key)

    def test_original_file_and_root_cannot_change_during_observation(self):
        for drift in ('file','root'):
            host,unit=self.pair()
            with self.subTest(drift=drift),self.assertRaises(Held):
                with unit.supervise(self.cmd,window(self.first),piece=self.first) as witness:
                    result,host.report=projection(host.seen[-1],host.arm)
                    witness.verify(result)
                    if drift=='file':
                        path=next(self.layout.predecessor.rglob('test_*.py'))
                        path.write_bytes(b'changed in private synthetic fixture')
                    else:
                        target=self.layout.compiler
                        target.rename(target.with_name('earlier'))
                        target.mkdir(mode=0o700)
            self.assertEqual(len(host.failed),1)
            if drift=='file':inputs(self.layout,self.plan,self.key)

    def test_direct_pid_parent_group_birth_stream_and_utc_are_bound(self):
        host,unit=self.pair()
        expected=unit._expect(self.cmd,window(self.first),self.first,None,None)
        active=arm(expected)
        proc,obs=projection(expected,active)
        root,=obs.tasks
        c.compare(expected,active,proc,obs)
        for field,value in [('pid',True),('kernel_start_ticks',2),('image',(1,1)),
                            ('started_ns',1),('finished_ns',expected.window.term),
                            ('actual_exit',False),('stdout',proc.stderr),('stderr',b''),
                            ('finished_utc',proc.started_utc),('started_utc','2026-01-01T00:00:00')]:
            with self.subTest(field=field),self.assertRaises(Held):
                c.compare(expected,active,replace(proc,**{field:value}),obs)
        for field,value in [('parent',(171,1)),('group',11),('session',11),('executable',TIME),
                            ('provenance_sha256','0'*64),('status',7),('observed_ns',1)]:
            altered=(replace(root,**{field:value}),)
            with self.subTest(field=field),self.assertRaises(Held):
                c.compare(expected,active,proc,replace(obs,tasks=altered,coverage_sha256=coverage(altered)))

    def test_coverage_cannot_lose_a_child_or_introduce_an_orphan(self):
        _,unit=self.pair()
        expected=unit._expect(self.cmd,window(self.first),self.first,None,None)
        active=arm(expected)
        proc,obs=projection(expected,active)
        root,=obs.tasks
        helper=replace(root,pid=root.pid+1,parent=(root.pid,root.birth_ticks),
                       provenance_sha256=h('nested helper'))
        tasks=(root,helper)
        complete=replace(obs,tasks=tasks,coverage_sha256=coverage(tasks))
        c.compare(expected,active,proc,complete)
        with self.assertRaises(Held):
            c.compare(expected,active,proc,replace(complete,tasks=(root,)))
        for invalid in [
            tasks+(helper,), (root,replace(helper,parent=(root.pid,root.birth_ticks+1))),
            (root,replace(helper,provenance_sha256=root.provenance_sha256)),
            (root,replace(helper,exited_ns=complete.closed_ns+1)),
            (root,replace(helper,born_ns=1))
        ]:
            with self.assertRaises(Held):
                c.compare(expected,active,proc,replace(complete,tasks=invalid,coverage_sha256=coverage(invalid)))

    def test_delegate_requires_its_own_matching_direct_exec(self):
        # Comparison of typed observation data only. The executable is absent and never launched.
        _,unit=self.pair()
        basis=unit._expect(self.cmd,window(self.first),self.first,None,None)
        command=replace(self.cmd,argv=('timeout','--signal=TERM','--kill-after=15s','120s','dotnet','test'),
                        program=TIME,delegate=self.layout.dotnet,max_stream=4194304)
        expected=replace(basis,command=command,image=(192,511),delegate_image=(192,512))
        active=arm(expected)
        proc,obs=projection(expected,active)
        root,=obs.tasks
        with self.assertRaises(Held):
            c.compare(expected,active,proc,obs)
        nested=replace(root,pid=root.pid+1,parent=(root.pid,root.birth_ticks),executable=command.delegate,
                       image=expected.delegate_image,provenance_sha256=h('delegate'))
        tasks=(root,nested)
        c.compare(expected,active,proc,replace(obs,tasks=tasks,coverage_sha256=coverage(tasks)))
        changed=(root,replace(nested,image=root.image))
        with self.assertRaises(Held):
            c.compare(expected,active,proc,replace(obs,tasks=changed,coverage_sha256=coverage(changed)))

        # GNU timeout waits for one command. Preserve both successful and classified
        # failing results, and permit helpers launched by the delegated command.
        helper=replace(nested,pid=nested.pid+1,parent=(nested.pid,nested.birth_ticks),
                       provenance_sha256=h('testhost'))
        for code in (0,1):
            family=(replace(root,status=code),replace(nested,status=code),helper)
            c.compare(expected,active,replace(proc,actual_exit=code),
                      replace(obs,tasks=family,coverage_sha256=coverage(family)))
        for reason,rows in (
            ('failed delegate',(root,replace(nested,status=1))),
            ('unattributed failure',(replace(root,status=1),nested)),
            ('delegate outlived timeout',(root,replace(nested,exited_ns=root.exited_ns+1))),
            ('two immediate children',(root,nested,replace(helper,parent=nested.parent))),
        ):
            with self.subTest(reason=reason),self.assertRaises(Held):
                c.compare(expected,active,replace(proc,actual_exit=rows[0].status),
                          replace(obs,tasks=rows,closed_ns=monotonic_ns(),coverage_sha256=coverage(rows)))

    def test_real_unprivileged_fixed_child_has_the_observed_image_birth_and_streams(self):
        # This isolated child has no subject path, SDK, authority, network or external inputs.
        # Inspect only the pid written by this child, within the fresh test PID namespace.
        # No allocation census, supervisor provenance, operating system guarantee or grant.
        with TemporaryDirectory() as name:
            root=Path(name)
            cmd=Command('synthetic-only',FIXED_ARGV,root,PY,(Path('/usr/bin'),),
                        (('LANG','C.UTF-8'),('TZ','UTC')),h('synthetic source'))
            part=Piece(1,cmd.label,6,'control',1)
            interval=window(part)
            image=child._inspect(cmd)
            expected=c.Expectation(h('unrelated source'),self.key,tuple(sorted(EVENT.items())),
                                   self.layout,part,interval,cmd,None,image,None,
                                   (c._root(root),),(root,),(),None)
            active=arm(expected)
            observed={}
            failures=[]

            def watch():
                try:
                    while monotonic_ns()<interval.term and not (root/'ready').is_file():
                        sleep(.001)
                    pid=int((root/'ready').read_text())
                    self.assertGreater(pid,1)
                    folder=Path('/proc')/str(pid)
                    fields=(folder/'stat').read_bytes().rsplit(b') ',1)[1].split()
                    self.assertEqual(int(fields[1]),os.getpid())
                    self.assertEqual((int(fields[2]),int(fields[3])),(pid,pid))
                    self.assertEqual(tuple((folder/'cmdline').read_bytes()[:-1].decode().split('\0')),cmd.argv)
                    self.assertEqual((folder/'cwd').resolve(strict=True),root)
                    self.assertEqual((folder/'exe').resolve(strict=True),PY.path)
                    environment=dict(x.split('=',1) for x in (folder/'environ').read_bytes()[:-1].decode().split('\0'))
                    self.assertEqual(environment,dict(cmd.env)|{'PATH':'/usr/bin'})
                    stat=(folder/'exe').stat()
                    observed.update(pid=pid,birth=int(fields[19]),image=(stat.st_dev,stat.st_ino),
                                    mono=monotonic_ns(),utc=now())
                except BaseException as exc:
                    failures.append(exc)
                finally:
                    (root/'continue').write_bytes(b'continue')

            thread=Thread(target=watch)
            thread.start()
            try:
                process=child._child(cmd,interval,lambda *args:failures.append(args))
            finally:
                thread.join(timeout=8)
            self.assertFalse(thread.is_alive())
            self.assertEqual(failures,[])
            self.assertEqual((process.pid,process.kernel_start_ticks,process.image),
                             (observed['pid'],observed['birth'],observed['image']))
            self.assertEqual((process.actual_exit,process.stdout,process.stderr),(7,b'example\x00out',b'example\x00err'))
            self.assertLessEqual(process.started_ns,observed['mono'])
            self.assertLessEqual(observed['mono'],process.finished_ns)
            # Synthetic comparison bounds use the launcher's measured interval. These are not
            # independent kernel start and exit events and cannot enroll any Employee execution.
            row=c.Task(observed['pid'],observed['birth'],active.owner,observed['pid'],observed['pid'],
                       process.started_ns,observed['mono'],process.finished_ns,PY,observed['image'],7,h('synthetic trace'))
            report=c.Observation(active,cmd,'/usr/bin',(row,),observed['utc'],process.finished_utc,
                                 b'example\x00out',b'example\x00err',monotonic_ns(),h('test settings'),coverage((row,)))
            c.compare(expected,active,process,report)


    def test_focused_parser_reaches_the_supervisor_with_the_original_view_and_exit(self):
        from types import SimpleNamespace
        name='current/pagination'
        with TemporaryDirectory() as folder:
            bound=layout(Path(folder),name)
            inputs(bound,self.plan,name)
            pieces=schedule(self.plan,name)
            part=next(p for p in pieces if p.kind=='parser')
            phase,=self.plan['jobs'][name]['phases']
            view=ParserView(bound.parser_owner/PRIVATE,tuple(phase['parser']['argv']),None)
            observed=[]

            @contextmanager
            def stop(command,slot,**kwargs):
                observed.append((command,slot,kwargs))
                raise Held('stop before direct launch')
                yield

            code=phase['result']['exit']
            state=SimpleNamespace(r=self.r,key=name,event=EVENT,native=SimpleNamespace(actual_exit=code),
                                  lease=SimpleNamespace(layout=bound,supervise=stop))
            slot=window(part)
            with self.assertRaisesRegex(Held,'stop before direct launch'):
                driver._Job.invoke(state,part,slot,view=view)
            expected=bind(self.r,name,part,bound,EVENT,view=view,actual_exit=code)
            self.assertEqual(observed,[(expected,slot,dict(piece=part,actual_exit=code,view=view))])

    def test_pid_birth_pair_cannot_be_reused_by_another_control(self):
        name='current/pagination'
        with TemporaryDirectory() as folder:
            bound=layout(Path(folder),name)
            inputs(bound,self.plan,name)
            first,second,*_=[p for p in schedule(self.plan,name) if p.kind=='control']
            host=FixtureHost()
            unit=c.ProcessCustody(request=self.raw,key=name,event=EVENT,layout=bound,host=host)
            for index,part in enumerate((first,second)):
                cmd=bind(self.r,name,part,bound,EVENT)
                if index:
                    with self.assertRaises(Held):
                        with unit.supervise(cmd,window(part),piece=part) as witness:
                            process,host.report=projection(host.seen[-1],host.arm)
                            witness.verify(process)
                else:
                    with unit.supervise(cmd,window(part),piece=part) as witness:
                        process,host.report=projection(host.seen[-1],host.arm)
                        witness.verify(process)
            self.assertEqual(len(host.saved),1)
            self.assertEqual(len(host.failed),1)


    def test_historical_bcl_requires_both_detached_peer_views_before_dispatch(self):
        name='historical/address'
        with TemporaryDirectory() as folder:
            bound=layout(Path(folder),name)
            inputs(bound,self.plan,name)
            host=FixtureHost()
            unit=c.ProcessCustody(request=self.raw,key=name,event=EVENT,layout=bound,host=host)
            for idx,part in enumerate(p for p in schedule(self.plan,name) if p.kind=='control'):
                cmd=bind(self.r,name,part,bound,EVENT)
                if part.label.endswith('/90/0'):
                    host.arm_transform=lambda a:replace(a,git=tuple(x for x in a.git if x.name!=c.CONTRACTS))
                    with self.assertRaises(Held):
                        with unit.supervise(cmd,window(part),piece=part):
                            self.fail('BCL control reached its child without both peer Git views')
                    self.assertEqual(len(host.failed),1)
                    return
                with unit.supervise(cmd,window(part),piece=part) as witness:
                    result,host.report=projection(host.seen[-1],host.arm,77889+idx)
                    witness.verify(result)
            self.fail('missing BCL control in the frozen schedule')

    def test_focused_parser_needs_its_exact_writable_destination_and_private_parent(self):
        name='current/pagination'
        with TemporaryDirectory() as folder:
            bound=layout(Path(folder),name)
            inputs(bound,self.plan,name)
            part=next(p for p in schedule(self.plan,name) if p.kind=='parser')
            job=self.plan['jobs'][name]
            phase,=job['phases']
            view=ParserView(bound.parser_owner/PRIVATE,tuple(phase['parser']['argv']),None)
            code=phase['result']['exit']
            cmd=bind(self.r,name,part,bound,EVENT,view=view,actual_exit=code)
            writes,git=c._paths(bound,name,job,part,True)
            expected=c.Expectation(digest(self.raw),name,tuple(sorted(EVENT.items())),bound,part,window(part),
                                   cmd,code,child._inspect(cmd),None,c._outer(bound),writes,git,None)
            active=arm(expected)
            c._arm(expected,active)
            for missing in (bound.parser_owner,view.cwd/RESULT):
                with self.subTest(path=missing.name),self.assertRaises(Held):
                    c._arm(expected,replace(active,writable=tuple(x for x in writes if x!=missing)))

    def test_overlapping_lifetimes_cannot_share_a_pid(self):
        _,unit=self.pair()
        expected=unit._expect(self.cmd,window(self.first),self.first,None,None)
        active=arm(expected)
        proc,obs=projection(expected,active)
        root,=obs.tasks
        helper=replace(root,pid=root.pid+1,parent=(root.pid,root.birth_ticks),provenance_sha256=h('fork'))
        duplicate=replace(helper,birth_ticks=helper.birth_ticks+1,provenance_sha256=h('impossible second lifetime'))
        tasks=(root,helper,duplicate)
        with self.assertRaises(Held):
            c.compare(expected,active,proc,replace(obs,tasks=tasks,coverage_sha256=coverage(tasks)))
