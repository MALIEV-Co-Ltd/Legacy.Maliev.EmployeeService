"""Compare retained control records only. No execution receipt or workflow is constructed."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path, PurePosixPath
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from tools.EmployeeProtectedReceiptV2 import preflight as reader
from tools.EmployeeProtectedJoinV3 import trigger_equivalence_v1 as trigger
from tools.EmployeeProtectedJoinV3 import unittest_output as output
from tools.EmployeeProtectedJoinV3 import compare_v1 as batch
from tools.EmployeeProtectedJoinV3.compare_v1 import Process


def packet_data(path):
    config = reader.read_file(Path(reader.__file__).with_name('contract.json'),32768)
    reader.require(reader.sha(config)==reader.CONTRACT,'original contract')
    fd = reader.directory(path)
    try:
        return reader.read_packet(fd,reader.decode(config))
    finally:
        os.close(fd)


def local_rows(named):
    """Map the printed names in an unchanged reference log to the existing five-field input."""
    row = reader.decode(named.record)
    locations = {PurePosixPath(p).stem:p for p in named.modules}
    if row['command'][2] in named.modules:
        locations['__main__'] = row['command'][2]
    cases = []
    for line in (named.stdout or named.stderr).decode('ascii').splitlines():
        if line.endswith(') ... ok'):
            label = line.split(' (',1)[1].split(')',1)[0]
            cases.append(dict(id=label,source=locations[label.split('.')[0]],outcome='success'))
    return dict(callSha256=row['callSha256'], invocationSha256=named.process.identity, exit=row['exit'],
                modules={p:reader.sha(v) for p,v in named.modules.items()}, cases=cases)


def arguments(item):
    """Retained fields for negative comparisons only. Never assign external provenance."""
    row = reader.decode(item.record)
    return output.Invocation(item.process,tuple(row['command']),item.modules,item.stdout,item.stderr,
                             row['stdout'],row['stderr'],row['exit'])


class Output(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        packet = packet_data(PACKET)
        plan,review,_,_ = trigger.projection(reader.read_file(HOLD,128*1024),packet['method.json'])
        cls.plan = plan
        cls.hold, cls.method = reader.read_file(HOLD,128*1024),packet['method.json']
        cls.calls = {}
        extra = trigger.additional_calls(plan,review)
        for batch,event in [('pinned-a','pull_request'),('pinned-push','push'),('current-a','pull_request')]:
            cls.calls[batch] = trigger.reference_calls(plan,review,event,'main') | {'dependency':extra['dependency']}
        cls.calls['servicing-b'] = {k:v for k,v in extra.items() if k.startswith('historical/')}
        cls.sources,cls.views = {},{}
        for batch in cls.calls:
            if batch=='servicing-b':
                entries = reader.decode(packet['tree-112.json'])['files']
                cls.sources[batch] = {p:packet['112-'+PurePosixPath(p).stem+'.source.txt'] for p in entries
                                      if PurePosixPath(p).name.startswith('test_historical_')}
                cls.views[batch] = None
            else:
                tag = 'main' if batch=='current-a' else 'historical'
                cls.sources[batch] = reader.unpack(packet['source-'+tag+'.zip'],source=True)
                cls.views[batch] = (tag,reader.decode(packet['tree-'+tag+'.json'])['commit'])
        index = reader.read_file(CAPTURE/'SHA256SUMS',1024*1024)
        reader.require(reader.sha(index)==INDEX_SHA256, 'reference manifest')
        cls.digests = {k.removeprefix('./'):v for v,k in (r.split('  ',1) for r in index.decode().splitlines())}

    def read(self,batch,call,suffix):
        folder = batch+'/'+call.key.replace('/','-')+suffix+'/'
        def read(name):
            data = (CAPTURE/(folder+name)).read_bytes()
            self.assertEqual(reader.sha(data),self.digests[folder+name])
            return data
        body = read('process.json')
        row = reader.decode(body)
        process = Process(self.digests[folder+'process.json'],datetime.fromisoformat(row['started']),
                          datetime.fromisoformat(row['completed']))
        sources = {p:self.sources[batch][p] for p in call.modules}
        return output.Observation(process,body,read('stdout'),read('stderr'),sources)

    def pair(self,key,batch='pinned-a'):
        call = self.calls[batch][key]
        first = self.read(batch,call,'' if batch=='servicing-b' else '-original')
        if batch=='servicing-b' or key.endswith('/pagination'):
            return call,first,None
        return call,self.read(batch,call,'-verbose'),first

    def compare(self,call,named,original,proof=None,batch='pinned-a'):
        return output.compare_control(call,proof if proof is not None else local_rows(named),named,
                                      original=original,source=self.views[batch])

    def test_source_discovery_roles_include_repeated_guard_and_verification_calls(self):
        slots = output.projection_slots(self.plan)
        self.assertEqual(49,len(slots))
        for lane in ('metadata','address','signature','pagination'):
            rows = [(key.split('/',1)[1],step) for key,step in slots.items()
                    if key.startswith(lane+'/')]
            phases = ['reader','candidate'] if lane=='metadata' else ['candidate']
            self.assertEqual(rows,[
                ('controls/source',7),('controls/application',7),('controls/clean-source',7),
                ('controls/lane-source',7),('integration-test/positive',8),('guard/pre-sdk',11),
                ('guard/restore',12),('guard/build',13),('guard/audit',14),
                *[('guard/test-'+phase,15) for phase in phases],('guard/final',16),('verify/source',17)])
        self.assertNotIn('dependency',slots)
        self.assertEqual(26,len(self.calls['pinned-a']['dependency'].names))

    def test_source_discovery_inventory_never_uses_one_control_as_many(self):
        _,named,original = self.pair('dependency')
        slots = output.projection_slots(self.plan)
        exe = sys.executable
        # Use the original dot stream as an incomplete synthetic example. No job is created.
        item = arguments(original)
        direct = replace(item,command=(exe,)+item.command[1:])
        reused = dict.fromkeys(slots,direct)
        options = dict(collection_sha256=reader.sha(original.record),expected_sha256=reader.sha(named.record),
                       executables=dict.fromkeys(self.plan['tracks']['current']['jobs'],exe),
                       reserved=frozenset())
        def check(rows,reason,**change):
            with self.assertRaisesRegex(ValueError,reason):
                output.compare_projection_discoveries(self.hold,self.method,rows,**(options|change))
        check({'dependency':direct},'discovery inventory')
        check({**reused,'extra':direct},'discovery inventory')
        check(reused,'reused discovery')
        check(reused,'reused discovery',reserved=frozenset({direct.process.identity}))
        check(reused,'discovery launchers',executables={})
        check(reused,'observed sys.executable',executables=dict.fromkeys(options['executables'],'python3'))
        first = next(iter(reused))
        check({**reused,first:item},'observed control command')
        check({**reused,first:replace(direct,exit_code=False)},'control exit')
        check({**reused,first:replace(direct,command=direct.command+('-v',))},'observed control command')
        check({**reused,first:replace(direct,stderr=named.stderr,
                                      stderr_sha256=reader.sha(named.stderr))},'original count observation')

    def test_source_discoveries_in_a_lane_must_follow_call_order(self):
        _,named,original = self.pair('dependency')
        exe = sys.executable
        item = arguments(original)
        first = replace(item,command=(exe,)+item.command[1:])
        rows = dict.fromkeys(output.projection_slots(self.plan),first)
        second = list(rows)[1]
        # Distinct synthetic label with overlapping time bounds from the retained interval.
        rows[second] = replace(first,process=replace(first.process,identity=named.process.identity))
        with self.assertRaisesRegex(ValueError,'discovery order'):
            output.compare_projection_discoveries(self.hold,self.method,rows,
                collection_sha256=reader.sha(original.record),expected_sha256=reader.sha(named.record),
                executables=dict.fromkeys(self.plan['tracks']['current']['jobs'],exe),reserved=frozenset())

    def test_retained_frozen_batches_keep_named_and_count_only_roles_separate(self):
        seen = set()
        for batch,expected in [('pinned-a',(104,212,212)),('pinned-push',(52,212,212)),('servicing-b',(18,0,0))]:
            direct = verbose = counts = 0
            for key in self.calls[batch]:
                call,named,original = self.pair(key,batch)
                result = self.compare(call,named,original,batch=batch)
                self.assertTrue(result.local_only)
                if original is None:
                    self.assertEqual((result.named_role,result.activities),('named-original',(named.process,)))
                    direct += result.named_count
                else:
                    self.assertEqual((result.named_role,result.activities),
                                     ('verbose-companion',(original.process,named.process)))
                    verbose += result.named_count
                counts += result.count_only
                for proc in result.activities:
                    self.assertNotIn(proc.identity,seen)
                    seen.add(proc.identity)
            self.assertEqual((direct,verbose,counts),expected)
        self.assertEqual(len(seen),25)

    def test_same_33_names_cannot_reuse_the_other_stderr(self):
        call,named,original = self.pair('address/54/address')
        _,other,_ = self.pair('signature/172/signature')
        with self.assertRaises(ValueError):
            self.compare(call,replace(named,stderr=other.stderr),original,local_rows(named))

    def test_same_script_push_stream_cannot_replace_pr_observation(self):
        call,named,original = self.pair('metadata/62/metadata')
        _,push,_ = self.pair(call.key,'pinned-push')
        with self.assertRaises(ValueError):
            self.compare(call,replace(named,stderr=push.stderr),original,local_rows(named))

    def test_pagination_is_original_stdout_and_keeps_the_two_calls_distinct(self):
        call,named,_ = self.pair('metadata/63/pagination')
        _,other,_ = self.pair('pagination/51/pagination')
        proof = local_rows(named)
        for changed in (replace(named,stdout=other.stdout),replace(named,record=other.record),
                        replace(named,stdout=named.stderr,stderr=named.stdout)):
            with self.subTest(),self.assertRaises(ValueError):
                self.compare(call,changed,None,proof)

    def test_imports_require_declaring_bytes_and_recorded_path(self):
        call,named,original = self.pair('metadata/62/metadata')
        values = local_rows(named)
        entries = [v for v in values['cases'] if v['source']!=call.script]
        self.assertEqual(len(entries),26)
        other = entries[0]['source']
        with self.assertRaises(ValueError):
            self.compare(call,replace(named,modules={**named.modules,other:named.modules[call.script]}),original,values)
        entries[0]['source'] = call.script
        with self.assertRaises(ValueError):
            self.compare(call,named,original,values)

    def test_observed_process_identity_requires_the_unchanged_record(self):
        call,named,original = self.pair('signature/172/signature')
        with self.assertRaises(ValueError):
            self.compare(call,replace(named,record=named.record+b'\n'),original,local_rows(named))

    def test_named_and_count_process_intervals_cannot_move(self):
        call,named,original = self.pair('address/54/address')
        for item in (named,original):
            wrong = replace(item,process=replace(item.process,start=item.process.start+timedelta(microseconds=1)))
            with self.subTest(),self.assertRaises(ValueError):
                self.compare(call,wrong if item is named else named,wrong if item is original else original,
                             local_rows(named))

    def test_complete_other_process_cannot_supply_companion_origin(self):
        call,named,original = self.pair('address/54/address')
        _,_,other = self.pair(call.key,'pinned-push')
        with self.assertRaises(ValueError):
            self.compare(call,named,other)

    def test_original_dots_and_verbose_are_independent_observations(self):
        call,named,original = self.pair('dependency')
        proof = local_rows(named)
        for a,b in ((named,None),(original,named),(original,None),(named,named)):
            with self.subTest(),self.assertRaises(ValueError):
                self.compare(call,a,b,proof)

    def test_local_discovery_never_identifies_the_interpreter(self):
        call,named,original = self.pair('dependency')
        proof = local_rows(named)
        self.assertEqual(self.compare(call,named,original).launcher,'python3-reference')
        with self.assertRaises(ValueError):
            output.compare_invocations(call,proof,named,original=original,executable=sys.executable)
        for path in (None,'python3',sys.executable):
            with self.subTest(),self.assertRaises(ValueError):
                output.compare_invocations(call,proof,arguments(named),original=arguments(original),executable=path)

    def test_measured_argv_modules_process_digests_and_exit_must_agree(self):
        call,named,original = self.pair('address/54/address')
        _,other,_ = self.pair('signature/172/signature')
        inv,alternate = arguments(named),arguments(other)
        for change in (dict(command=alternate.command),dict(command=inv.command[:-1]),dict(exit_code=False),
                       dict(modules=alternate.modules),dict(process=alternate.process),dict(exit_code=1),
                       dict(stdout_sha256=inv.stderr_sha256),dict(stderr=alternate.stderr)):
            with self.subTest(field=next(iter(change))),self.assertRaises(ValueError):
                output.compare_invocations(call,local_rows(named),replace(inv,**change),original=arguments(original))

    def test_repeated_case_skip_bad_footer_and_merged_logs_are_rejected(self):
        call,named,original = self.pair('metadata/62/metadata')
        inv = arguments(named)
        raw = inv.stderr
        first,second = raw.splitlines()[:2]
        for bad in (raw.replace(first,second,1),raw.replace(b' ... ok',b' ... skipped',1),raw[:-1],
                    raw.replace(b'Ran 120 tests',b'Ran 119 tests'),raw+raw):
            invalid = replace(inv,stderr=bad,stderr_sha256=reader.sha(bad))
            with self.subTest(),self.assertRaises(ValueError):
                output.compare_invocations(call,local_rows(named),invalid,original=arguments(original))

    def test_original_process_has_its_own_distinct_earlier_activity(self):
        call,named,original = self.pair('signature/172/signature')
        inv = arguments(original)
        for proc in (replace(inv.process,identity=named.process.identity),
                     replace(inv.process,end=named.process.end)):
            with self.subTest(),self.assertRaisesRegex(ValueError,'distinct ordered'):
                output.compare_invocations(call,local_rows(named),arguments(named),original=replace(inv,process=proc))

    def test_original_count_stream_cannot_be_replaced(self):
        call,named,original = self.pair('metadata/62/metadata')
        _,_,other = self.pair(call.key,'pinned-push')
        with self.assertRaises(ValueError):
            self.compare(call,named,replace(original,stderr=other.stderr))

    def test_utc_activity_identity_and_exact_interval(self):
        _,a,b = self.pair('signature/172/signature')
        p = a.process
        zone = timezone(timedelta(hours=7))
        output.bind_activity(p,replace(p,start=p.start.astimezone(zone),end=p.end.astimezone(zone)))
        for wrong in (replace(p,identity=b.process.identity),replace(p,end=p.end+timedelta(microseconds=1)),
                      replace(p,start=p.start.replace(tzinfo=None)),replace(p,start=p.end)):
            with self.subTest(),self.assertRaises(ValueError):
                output.bind_activity(p,wrong)

    def batch_inputs(self, key):
        # Exercise a single join on the captured local observations. There is no hosted job or map.
        call, named, original = self.pair(key)
        proof = local_rows(named)
        items = ([original] if original is not None else []) + [named]
        records = tuple(item.process for item in items)
        control = batch.Control(arguments(named),arguments(original) if original is not None else None)
        context = dict(reference=self.views['pinned-a'], collection='local-transcripts')
        def captured(item, step, role):
            row = reader.decode(item.record)
            digest = reader.sha(reader.canonical(dict(
                contextSha256=reader.sha(reader.canonical(context)), callSha256=row['callSha256'], step=step,
                role=role, invocationSha256=reader.sha(item.record), start=row['started'], end=row['completed'],
                command=row['command'], modules=proof['modules'], exit=row['exit'],
                stdoutSha256=row['stdout'], stderrSha256=row['stderr'])))
            return dict(invocationSha256=item.process.identity,step=step,observationSha256=digest)
        trace = captured(named,3,'named-original' if original is None else 'verbose-companion')
        trace.update(member=key,original=captured(original,2,'count-only') if original is not None else None)
        return call, context, trace, proof, control, records

    def test_independent_activity_for_each_command(self):
        for key in ('address/54/address','signature/172/signature','metadata/63/pagination'):
            with self.subTest(key=key):
                args = self.batch_inputs(key)
                observed = []
                actual = batch.join_control(*args,lambda *values:observed.append(values),4)
                expected = args[-1]
                self.assertEqual(actual,(expected[0].start,expected[-1].end))
                self.assertEqual(observed,[(p,p.identity,i,4) for i,p in enumerate(expected,4-len(expected))])

    def test_batch_keeps_original_order_and_separate_observations(self):
        call,ctx,trace,proof,measured,records = self.batch_inputs('signature/172/signature')
        def refusal(*values):
            with self.assertRaises(ValueError):
                batch.join_control(call,*values,proof,measured,records,lambda *args:None,5)
        refusal(dict(ctx,collection='other'),trace)
        refusal(ctx,dict(trace,step=4))
        refusal(ctx,dict(trace,original=None))
        refusal(ctx,dict(trace,original=dict(trace['original'],step=4)))
        refusal(ctx,dict(trace,original=dict(trace['original'],observationSha256=trace['observationSha256'])))
        with self.assertRaisesRegex(ValueError,'control identity or interval'):
            batch.join_control(call,ctx,trace,proof,measured,records[::-1],lambda *args:None,4)

    def test_batch_observation_digest_also_binds_the_independent_stream_digest(self):
        args = self.batch_inputs('address/54/address')
        other = self.batch_inputs('signature/172/signature')
        named = args[4].named
        stream = other[4].named.stderr
        self.assertNotEqual(named.stderr,stream)
        swapped = replace(named,stderr=stream,stderr_sha256=reader.sha(stream))
        with self.assertRaisesRegex(ValueError,'control observation digest'):
            batch.join_control(*args[:4],replace(args[4],named=swapped),args[5],lambda *args:None,4)

    def test_batch_rejects_local_record_in_place_of_an_observed_invocation(self):
        args = self.batch_inputs('metadata/63/pagination')
        _,local,_ = self.pair('metadata/63/pagination')
        with self.assertRaisesRegex(ValueError,'independent invocation required'):
            batch.join_control(*args[:4],batch.Control(local),args[5],lambda *args:None,4)
        with self.assertRaisesRegex(ValueError,'extraneous count observation'):
            call,ctx,trace,*rest = args
            batch.join_control(call,ctx,dict(trace,original={}),*rest,lambda *args:None,4)

    def test_step_numbers_cannot_hide_a_control_overlapping_native_start(self):
        # These are relative time bounds for a deliberately incomplete first phase.
        # Both control intervals come from the same retained local run.
        call,ctx,trace,proof,measured,records = self.batch_inputs('address/54/address')
        original, named = records
        first = named.end - timedelta(microseconds=1)
        finish = named.end + timedelta(seconds=2)
        def bounds(a,b):
            return dict(conclusion='success', started_at=a.isoformat(timespec='seconds'),
                        completed_at=b.isoformat(timespec='seconds'))
        steps = {2:bounds(original.start,original.end),3:bounds(named.start,named.end),4:bounds(first,finish)}
        spec = dict(steps=[dict(run='timing only') for _ in steps])
        phase = batch.phase.Observation(b'',{},1,'','','',first,finish)
        item = batch.Evidence(source=b'',run={},pull_request=None,job={},upload={},artifact={},archive=b'',
                              context=ctx,phases={'first':phase}, parser_processes={'first':None},
                              control_processes={call.key:records},control_invocations={call.key:measured})
        reg = dict(phases={'first':dict(step=4,trx='first/test.trx',receipt='',parserStep=4,
                                        parserProcessSha256='')},controls={call.key:trace},uploadStep=5)
        members = {call.key:reader.canonical(proof),'first/test.trx':b'incomplete'}
        with self.assertRaisesRegex(ValueError,'control overlaps native phase'):
            batch.join_members(('first',),reg,item,spec,steps,members,{},{},set(),calls={call.key:call})

    def test_current_failures_stay_separate_from_the_predecessor(self):
        passed = refused = 0
        for key in self.calls['current-a']:
            call,named,original = self.pair(key,'current-a')
            _,old,_ = self.pair(key)
            if key in ('address/54/address','signature/172/signature'):
                passed += self.compare(call,named,original,batch='current-a').named_count
                with self.assertRaises(ValueError):
                    self.compare(call,named,original)
            else:
                for item in (named,original):
                    if item is not None:
                        self.assertEqual(reader.decode(item.record)['exit'],1)
                        refused += 1
                with self.assertRaisesRegex(ValueError,'control exit'):
                    self.compare(call,named,original,local_rows(old),batch='current-a')
        self.assertEqual((passed,refused),(66,6))


if __name__=='__main__':
    PACKET,HOLD,CAPTURE = map(Path,sys.argv[1:4])
    INDEX_SHA256 = sys.argv[4]
    unittest.main(argv=[sys.argv[0],*sys.argv[5:]],verbosity=2)
