"""Behavior controls using retained read-only evidence. No manufactured observations."""
from datetime import datetime, timedelta, timezone, tzinfo
import os
from xml.etree import ElementTree as ET
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from tools.EmployeeProtectedReceiptV2 import preflight as reader
from tools.EmployeeProtectedJoinV3 import compare_v1 as compare
from tools.EmployeeProtectedJoinV3 import trigger_equivalence_v1 as trigger
from tools.EmployeeProtectedJoinV3 import phase_receiver as native


class Comparison(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        config = reader.read_file(Path(reader.__file__).with_name('contract.json'),32768)
        reader.require(reader.sha(config)==reader.CONTRACT,'prior contract')
        fd = reader.directory(PACKET)
        try:
            packet = reader.read_packet(fd,reader.decode(config))
        finally:
            os.close(fd)
        cls.hold = reader.read_file(Path(HOLD),128*1024)
        cls.method = packet['method.json']
        cls.plan, cls.review, cls.phases, cls.exclusions = trigger.projection(cls.hold,cls.method)
        cls.archives = [reader.unpack(raw) for name,raw in packet.items() if name.startswith('artifact-')]
        cls.push = trigger.reference_calls(cls.plan,cls.review,'push','main')
        cls.pr = trigger.reference_calls(cls.plan,cls.review,'pull_request','main')
        cls.additional = trigger.additional_calls(cls.plan,cls.review)
        # Actual retained source declarations only. Do not bind them to a fresh execution.
        files = reader.unpack(packet['source-main.zip'], source=True)
        draft = 'review/employee-net11-successor-v3-0934/employee-admission-policy-v1-draft.json'
        cls.draft_policy = reader.sha(files[draft])
        reader.require(cls.draft_policy==cls.plan['retainedDraftPolicySha256'], 'prior draft policy')
        integrated = '.github/workflows/employee-adopted-policy-v1-draft-integration.yml'
        wrappers = {'historical': packet['112-workflow.source.txt'], 'current': files[integrated]}
        cls.wrappers = wrappers
        cls.metadata_source = files[cls.plan['contexts']['focused']['metadata']['path']]
        cls.route, cls.direct = {}, {}
        for role, raw in wrappers.items():
            line, = [line for line in raw.decode().splitlines() if 's dotnet test ' in line]
            cls.route[role] = tuple(line.split()[:6])
        for name, spec in cls.phases.items():
            lane = name.split('/')[1]
            binding = cls.plan['contexts']['focused'][lane]
            raw = files[binding['path']]
            reader.require(reader.sha(raw)==binding['sha256'], 'source workflow')
            line = raw.decode().splitlines()[spec['sourceLine']-1]
            reader.require(' --filter "'+spec['filter']+'" ' in line, 'native selector')
            cls.direct[name] = tuple(line.split()[:6])


    def test_native_timeout_preserves_source_and_tighter_route_limits(self):
        # Compare literal source declarations, never claimed command observations.
        self.assertIsNone(self.plan['newPolicyDigest'])
        wrappers = {name:self.route[name.split('/')[0]] for name in self.phases}
        caps = {name:int(command[3][:-1]) for name,command in wrappers.items()}
        self.assertEqual({600}, set(caps.values()))
        route = compare.RouteLimits(self.draft_policy, caps)
        reviewed = compare.checked_route(route, self.plan['retainedDraftPolicySha256'])
        original = {name:spec['nativeTimeoutSeconds'] for name,spec in self.phases.items()}
        self.assertEqual(10, len(original))
        for name,seconds in original.items():
            self.assertEqual(str(seconds)+'s', self.direct[name][3])
        native.check_timeouts(self.hold, original, self.direct)
        # Take the stricter of the two original direct declarations for each phase.
        bounded = {name:self.direct[name] if seconds<=caps[name] else wrappers[name]
                   for name,seconds in original.items()}
        native.check_timeouts(self.hold, reviewed, bounded)
        self.assertEqual([180,300,300,300,300,540,540,600,600,600],
                         sorted(int(prefix[3][:-1]) for prefix in bounded.values()))
        for name,seconds in original.items():
            with self.subTest(phase=name):
                if seconds==caps[name]:
                    native.check_timeouts(self.hold, reviewed, {**bounded,name:wrappers[name]})
                    continue
                longer = wrappers[name] if seconds<caps[name] else self.direct[name]
                with self.assertRaisesRegex(ValueError, 'outside phase limit'):
                    native.check_timeouts(self.hold, reviewed, {**bounded,name:longer})

    def test_native_timeout_requires_complete_policy_and_canonical_declarations(self):
        caps = {name:spec['nativeTimeoutSeconds'] for name,spec in self.phases.items()}
        name = 'current/metadata/reader'
        route = compare.RouteLimits(self.draft_policy, caps)
        with self.assertRaisesRegex(ValueError,'route limit policy'):
            compare.checked_route(route, self.plan['methodAddendumSha256'])
        with self.assertRaisesRegex(ValueError,'route limit policy'):
            compare.checked_route(None, self.draft_policy)
        for wrong in (None, {k:v for k,v in caps.items() if k!=name}, {**caps,'unexpected':600},
                      {**caps,name:0}, {**caps,name:True}, {**caps,name:180.0}):
            with self.assertRaises(ValueError):
                native.check_timeouts(self.hold, wrong, self.direct)
        for wrong in (None, {k:v for k,v in self.direct.items() if k!=name}, {**self.direct,'extra':()}):
            with self.assertRaisesRegex(ValueError, 'all ten timeout declarations'):
                native.check_timeouts(self.hold, caps, wrong)
        prefix = self.direct[name]
        for value in ('0s', '0180s', '181s', '180', '3m', '180s\n', '๑๘๐s', True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                native.check_timeouts(self.hold, caps, {**self.direct,name:prefix[:3]+(value,)+prefix[4:]})
        for wrong in (None, list(prefix), prefix[:-1], prefix+('extra',),
                      ('timeout','--signal=KILL')+prefix[2:], prefix[:2]+('--kill-after=30s',)+prefix[3:],
                      prefix[:-1]+('run',)):
            with self.assertRaisesRegex(ValueError, 'native timeout declaration'):
                native.check_timeouts(self.hold, caps, {**self.direct,name:wrong})

    def shared_limits(self):
        # Literal earlier wrapper declarations. The two wrappers are not fresh runs.
        groups = compare.layout(self.plan)
        job_minutes, placements, caps, bounded = {}, {}, {}, {}
        for role, raw in self.wrappers.items():
            lines = raw.decode().splitlines()
            index, = [i for i,line in enumerate(lines) if 's dotnet test ' in line]
            step = max(i for i in range(index) if lines[i].startswith('      - name: '))
            job = max(i for i in range(step) if lines[i].startswith('    timeout-minutes: '))
            limit, = [int(line.split()[-1]) for line in lines[step:index]
                      if line.startswith('        timeout-minutes: ')]
            ordinal = 1+sum(line.startswith('      - name: ') for line in lines[job:index])
            self.assertEqual((25,11), (int(lines[job].split()[-1]),limit))
            for key, names in groups.items():
                if key.split('/')[0]!=role:
                    continue
                job_minutes[key] = int(lines[job].split()[-1])
                for name in names:
                    placements[name] = (ordinal,limit)
                    caps[name] = int(self.route[role][3][:-1])
                    bounded[name] = min((self.direct[name],self.route[role]),key=lambda p:int(p[3][:-1]))
        return caps, bounded, job_minutes, placements

    def test_shared_native_limits_reveal_metadata_shortfall(self):
        caps, bounded, jobs, steps = self.shared_limits()
        review = native.timeout_budget(self.hold,caps,bounded,jobs,steps)
        self.assertEqual('HOLD',review['status'])
        self.assertIs(False,review['executionGranted'])
        self.assertEqual(set(jobs),set(review['jobs']))
        for key,names in compare.layout(self.plan).items():
            job = review['jobs'][key]
            step, = job['steps'].values()
            self.assertEqual(names,step['phases'])
            self.assertEqual((1500,660),(job['seconds'],step['seconds']))
            self.assertEqual(job['nativeSeconds'],step['nativeSeconds'])
            self.assertEqual(job['remainingSeconds']-15*len(names),job['afterGraceSeconds'])
            if key=='current/metadata':
                self.assertEqual((720,-60,-90),(step['nativeSeconds'],step['remainingSeconds'],
                                                step['afterGraceSeconds']))
            elif key in ('historical/address','historical/signature'):
                self.assertEqual((600,60,30),(step['nativeSeconds'],step['remainingSeconds'],
                                              step['afterGraceSeconds']))
            else:
                self.assertGreater(step['afterGraceSeconds'],0)

    def test_split_steps_keep_job_deadline_and_original_order(self):
        caps, bounded, jobs, steps = self.shared_limits()
        key = 'current/metadata'
        first, second = compare.layout(self.plan)[key]
        ordinal, _ = steps[first]
        # The pinned focused workflow gives these commands separate four- and ten-minute steps.
        lines = self.metadata_source.decode().splitlines()
        for i,name in enumerate((first,second)):
            line = self.phases[name]['sourceLine']
            value = next(s for s in reversed(lines[:line]) if s.startswith('        timeout-minutes: '))
            steps[name] = (ordinal+i,int(value.split()[-1]))
        measured = native.timeout_budget(self.hold,caps,bounded,jobs,steps)['jobs'][key]
        self.assertEqual([240,600],[v['seconds'] for v in measured['steps'].values()])
        self.assertEqual([45,45],[v['afterGraceSeconds'] for v in measured['steps'].values()])
        self.assertEqual((780,750),(measured['remainingSeconds'],measured['afterGraceSeconds']))
        # A shorter outer job still has its own deficit even with adequate steps.
        job = native.timeout_budget(self.hold,caps,bounded,{**jobs,key:12},steps)['jobs'][key]
        self.assertEqual((0,-30),(job['remainingSeconds'],job['afterGraceSeconds']))
        steps[first],steps[second] = steps[second],steps[first]
        with self.assertRaisesRegex(ValueError,'step order'):
            native.timeout_budget(self.hold,caps,bounded,jobs,steps)

    def test_budget_requires_complete_consistent_native_limits(self):
        caps, bounded, jobs, steps = self.shared_limits()
        key = 'current/metadata'
        first, second = compare.layout(self.plan)[key]
        n, minutes = steps[first]
        for bad in (None,{}, {**jobs,'unknown':25},{**jobs,key:False},{**jobs,key:0},{**jobs,key:'25'}):
            with self.assertRaises(ValueError):
                native.timeout_budget(self.hold,caps,bounded,bad,steps)
        for bad in (None,{}, {**steps,'unknown':(n,minutes)}):
            with self.assertRaises(ValueError):
                native.timeout_budget(self.hold,caps,bounded,jobs,bad)
        for pair in (None, (n,), (n,minutes+1), (1,minutes), (True,minutes), (n,0), (n,True), (n,11.0)):
            with self.assertRaises(ValueError):
                native.timeout_budget(self.hold,caps,bounded,jobs,{**steps,second:pair})
        with self.assertRaisesRegex(ValueError,'outside phase limit'):
            native.timeout_budget(self.hold,caps,{**bounded,first:self.route['current']},jobs,steps)

    def test_preflight_cannot_supply_a_custody_map(self):
        with self.assertRaisesRegex(ValueError,'map shape'):
            compare.compare(self.hold,self.method,b'',later_exclusions=frozenset(),
                            scope=self.hold, scope_sha256=reader.sha(self.hold), observations={})
        with self.assertRaisesRegex(ValueError,'custody map digest'):
            compare.check_scope(self.plan,self.hold,reader.sha(self.method))

    def test_changed_method_or_legacy_projection_cannot_set_a_different_plan(self):
        for hold, method in ((self.hold+b' ',self.method),(self.hold,self.method+b' ')):
            with self.assertRaises(ValueError):
                trigger.projection(hold,method)

    def test_seven_jobs_preserve_the_ten_ordered_phases(self):
        groups = compare.layout(self.plan)
        self.assertEqual(7,len(groups))
        self.assertEqual(10,sum(map(len,groups.values())))
        self.assertEqual(set(self.phases),{n for seq in groups.values() for n in seq})
        self.assertEqual(('current/metadata/reader','current/metadata/candidate'),groups['current/metadata'])
        for lane in ('signature','address'):
            name = 'historical/'+lane
            self.assertEqual((name+'/characterizer', name+'/baseline'),groups[name])

    def test_reference_trigger_includes_both_pr_pagination_calls(self):
        for event,branches,count in (('push',['main'],238),('pull_request',['main','develop','staging'],290)):
            seen = set()
            for target in branches:
                mapped = trigger.reference_calls(self.plan,self.review,event,target)
                self.assertEqual(count,sum(len(c.names) for c in mapped.values()))
                self.assertEqual(212,len({n for c in mapped.values() for n in c.names}))
                prints = {c.fingerprint() for c in mapped.values()}
                self.assertEqual(len(prints),len(mapped))
                self.assertTrue(prints.isdisjoint(seen))
                seen.update(prints)
        a,b = self.pr['metadata/63/pagination'],self.pr['pagination/51/pagination']
        self.assertEqual(a.names,b.names)
        self.assertNotEqual(a.fingerprint(),b.fingerprint())
        self.assertNotIn(b.key,self.push)
        self.assertNotEqual(a.fingerprint(),self.push[a.key].fingerprint())

    def test_inapplicable_main_or_draft_triggers_do_not_count(self):
        for event,branch in [('push','develop'),('push','staging'),('pull_request','release'),
                             ('workflow_dispatch','main'),('pull_request','refs/heads/main')]:
            with self.assertRaises(ValueError):
                trigger.reference_calls(self.plan,self.review,event,branch)

    def test_pull_request_base_commit_is_required_even_without_a_run_link(self):
        pr = dict(number=17,base='main',head='candidate',head_sha='a'*40,head_repo_id=7,
                  created_at='2026-01-01T00:00:00Z',closed_at=None)
        flow = dict(event='pull_request',branch=pr['head'],head=pr['head_sha'],
                    pullRequest=dict(number=pr['number'],base=pr['base']),
                    definition={'on':{'pull_request':{'branches':['main']}}})
        run = dict(created_at='2026-01-01T00:00:05Z',head_repo={'id':7},pull_requests=[])
        linked = pr|{'base_sha':'b'*40}
        compare.compare_transport(flow,run,linked)
        for change in ({},{'base_sha':'invalid'},{'base_sha':'0'*40}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                compare.compare_transport(flow,run,pr|change)

        link = dict(number=pr['number'],ref=pr['base'],head=pr['head_sha'],branch=pr['head'],base=linked['base_sha'])
        run_with_link = run|{'pull_requests':[link]}
        compare.compare_transport(flow,run_with_link,linked)
        with self.assertRaisesRegex(ValueError,'recorded PR link'):
            compare.compare_transport(flow,run_with_link,pr|{'base_sha':'c'*40})

    def test_standalone_and_imported_controls_keep_their_origin(self):
        dependency = self.additional['dependency']
        self.assertEqual(26,len(dependency.names))
        self.assertEqual(18,sum(len(c.names) for k,c in self.additional.items() if k!='dependency'))
        for key in ('metadata/62/metadata','metadata/63/pagination'):
            row = self.push[key]
            self.assertEqual(2,len(row.modules))
            self.assertTrue(dependency.modules.items() <= row.modules.items())
            self.assertTrue(set(dependency.names) < set(row.names))
            self.assertNotEqual(row.fingerprint(),dependency.fingerprint())
        self.assertEqual(6,len({c.fingerprint() for k,c in self.additional.items() if k!='dependency'}))

    def test_relabelled_aggregate_cannot_supply_declaration_provenance(self):
        call = self.push['address/54/address']
        # A list of the expected labels omits the actual source of every observation.
        missing = [dict(id=label,outcome='success') for label in call.names]
        with self.assertRaises(ValueError):
            trigger.compare_case_rows(call,missing)

    def test_direct_script_requires_its_own_module_and_origin(self):
        a = self.push['address/54/address']
        b = self.push['signature/172/signature']
        file_a, = a.modules
        file_b, = b.modules
        for name in a.names:
            suffix = name.split('.',1)[1]
            self.assertIn(file_b.split('/')[-1][:-3]+'.'+suffix,b.names)
            reported = '__main__.'+suffix
            self.assertEqual(name,trigger.declaration_id(a,reported,file_a))
            for label,source in [(reported,file_b),(name,file_a),(reported,'./'+file_a)]:
                with self.assertRaises(ValueError):
                    trigger.declaration_id(a,label,source)

    def test_dependency_imports_keep_their_original_module(self):
        dependency = self.additional['dependency']
        imported, = dependency.modules
        for call in [dependency,self.push['metadata/62/metadata'],self.push['metadata/63/pagination']]:
            for label in dependency.names:
                self.assertEqual(label,trigger.declaration_id(call,label,imported))
                local = '__main__.' + label.split('.',1)[1]
                with self.assertRaises(ValueError):
                    trigger.declaration_id(call,local,imported)

    def test_equal_counts_cannot_hide_a_different_declaration_or_a_repeat(self):
        call = self.push['address/54/address']
        trigger.compare_declarations(call,self.review['controls']['suites']['address']['direct'])
        for names in (self.push['signature/172/signature'].names,call.names[1:]+call.names[1:2],
                      call.names[1:],call.names+call.names[:1]):
            with self.assertRaises(ValueError):
                trigger.compare_declarations(call,names)

    def test_equal_sized_suite_and_event_substitutions_and_bad_exits_are_refused(self):
        call = self.push['address/54/address']
        # Deliberately incomplete observations, each must stop at its first discrepancy.
        missing = dict(callSha256=call.fingerprint(),modules=call.modules,invocationSha256=None,exit=None,cases=None)
        for other in (self.push['signature/172/signature'],self.pr[call.key]):
            with self.assertRaisesRegex(ValueError,'control origin'):
                trigger.compare_call(call,missing|{'callSha256':other.fingerprint()})
        with self.assertRaisesRegex(ValueError,'module digests'):
            trigger.compare_call(call,missing|{'modules':self.push['signature/172/signature'].modules})
        for status in (None,1,False,'0'):
            with self.assertRaisesRegex(ValueError,'process status'):
                trigger.compare_call(call,missing|{'exit':status})

    def test_skips_expected_failures_and_extra_discoveries_do_not_count(self):
        call = self.additional['dependency']
        for outcome in ('skipped','failure','error','expectedFailure','unexpectedSuccess',None):
            file, = call.modules
            rows = [dict(id=name,source=file,outcome=outcome) for name in call.names]
            with self.assertRaisesRegex(ValueError,'control outcome'):
                trigger.compare_case_rows(call,rows)
            for changed in (rows[1:],rows+rows[:1]):
                with self.assertRaisesRegex(ValueError,'control coverage'):
                    trigger.compare_case_rows(call,changed)

    def test_original_count_only_archives_never_supply_invocation_outcomes(self):
        checked = []
        for entries in self.archives:
            if 'historical-controls.json' in entries:
                report = reader.decode(entries['historical-controls.json'])
                row = next(c for c in self.push.values() if c.key.endswith('/'+report['lane']))
                aggregate = report.get('historicalControls',report)['phaseControls']
                field = 'historicalSourceControls' if report['lane']=='pagination' else 'historicalParserControls'
                self.assertEqual(len(row.names),aggregate[field])
                with self.assertRaisesRegex(ValueError,'measurement shape'):
                    trigger.compare_call(row,aggregate)
                checked.append(report['lane'])
        self.assertEqual(8,len(checked))

    def test_pr_needs_a_second_invocation_and_all_lanes_need_their_controls(self):
        for event in (self.pr,self.push):
            calls = event | self.additional
            placement = {k:'current/'+k.split('/')[-1] for k in event}
            placement.update({k:k.rsplit('/',1)[0] for k in self.additional if k!='dependency'})
            placement.update(dependency='current/metadata')
            compare.check_placements(self.plan,calls,placement)
            for k,v in [('dependency','historical/address'),('historical/address/79','historical/signature'),
                        ('metadata/62/metadata','current/pagination'),('address/54/address','current/signature')]:
                with self.assertRaises(ValueError):
                    compare.check_placements(self.plan,calls,placement|{k:v})
            special = placement|{'metadata/63/pagination':'current/metadata'}
            if event is self.push:
                with self.assertRaisesRegex(ValueError,'uncovered projected lane'):
                    compare.check_placements(self.plan,calls,special)
            else:
                compare.check_placements(self.plan,calls,special)
            for k in list(placement):
                with self.assertRaises(ValueError):
                    compare.check_placements(self.plan,calls,{j:v for j,v in placement.items() if k!=j})

    def retained_phase(self):
        originals = next(iter(self.review['priorArtifacts'].values()))['phases']
        identity, record = next(iter(originals.items()))
        raw = next(data for files in self.archives for name,data in files.items()
                   if name.endswith('.trx') and reader.sha(data)==record['trxSha256'])
        return self.phases[identity],ET.fromstring(raw)

    def test_trx_requires_one_test_project_output(self):
        spec, root = self.retained_phase()
        original = ET.tostring(root)
        for change in ('project', 'output', 'mixed roots', 'storage'):
            definitions = ET.fromstring(original)
            rows = definitions.findall('{*}TestDefinitions/{*}UnitTest')
            for row in (rows if change in ('project','output') else rows[:1]):
                method = row.find('{*}TestMethod')
                path = Path(method.attrib['codeBase'])
                parts = list(path.parts)
                if change == 'project':
                    parts[-5] = 'Other.Tests'
                elif change == 'output':
                    parts[-4] = 'obj'
                else:
                    parts.insert(-5,'other-checkout')
                changed = str(Path(*parts))
                if change != 'storage':
                    method.set('codeBase',changed)
                row.set('storage',changed.lower())
            with self.subTest(change=change), self.assertRaisesRegex(ValueError,'test assembly'):
                native.inspect(spec,ET.tostring(definitions))

    def test_trx_requires_one_nonempty_host_for_cases_and_notices(self):
        spec, root = self.retained_phase()
        case = root.find('{*}Results/{*}UnitTestResult')
        notice = root.find('{*}ResultSummary/{*}RunInfos/{*}RunInfo')
        for row in (case, notice):
            host = row.attrib['computerName']
            for replacement in (None,host+'-other'):
                if replacement is None:
                    del row.attrib['computerName']
                else:
                    row.set('computerName',replacement)
                with self.subTest(tag=row.tag,missing=replacement is None), self.assertRaisesRegex(ValueError,'test host'):
                    native.inspect(spec,ET.tostring(root))
                row.set('computerName',host)
        for row in root.iter():
            if 'computerName' in row.attrib:
                row.set('computerName',' ')
        with self.assertRaisesRegex(ValueError,'test host'):
            native.inspect(spec,ET.tostring(root))

    def test_original_failure_notice_shape(self):
        spec, root = self.retained_phase()
        parent = root.find('{*}ResultSummary')
        group = parent.find('{*}RunInfos')
        notice = group.find('{*}RunInfo')
        text = notice.find('{*}Text')
        for target, tag in ((parent,'RunInfos'), (group,'Message'), (notice,'Message'), (text,'Message')):
            extra = ET.SubElement(target,native.NS+tag)
            with self.subTest(target=target.tag,tag=tag), self.assertRaises(ValueError):
                native.inspect(spec,ET.tostring(root))
            target.remove(extra)

    def test_original_result_output_cardinality(self):
        spec, root = self.retained_phase()
        passed = next(row for row in root.find('{*}Results') if row.get('outcome')=='Passed')
        while len(passed.findall('{*}Output')) < 2:
            ET.SubElement(passed,native.NS+'Output')
        with self.assertRaises(ValueError):
            native.inspect(spec,ET.tostring(root))

    def test_original_phase_element_limit(self):
        spec, root = self.retained_phase()
        for _ in range(30001 - sum(1 for _ in root.iter())):
            ET.SubElement(root,native.NS+'Note')
        with self.assertRaises(ValueError):
            native.inspect(spec,ET.tostring(root))

    def test_trx_requires_the_reported_runtime_for_its_track(self):
        spec, root = self.retained_phase()
        stdout = root.find('{*}ResultSummary/{*}Output/{*}StdOut')
        version = '10.0.16' if spec['identity'].startswith('historical/') else '11.0.1'
        other = '11.0.1' if version == '10.0.16' else '10.0.16'
        self.assertIn('.NET ' + version + ')', stdout.text)
        stdout.text = stdout.text.replace('.NET ' + version + ')', '.NET ' + other + ')')
        with self.assertRaisesRegex(ValueError, 'reported runtime'):
            native.inspect(spec, ET.tostring(root))

    def test_archived_runtime_is_distinct_from_the_isolated_projection(self):
        tracks = reader.decode(self.hold)['executionProjection']['tracks']
        reports = {reader.sha(raw):raw for files in self.archives for name,raw in files.items()
                   if name.endswith('.trx')}
        counts = {'current':0, 'historical':0}
        for archive in self.review['priorArtifacts'].values():
            for key, result in archive['phases'].items():
                spec, raw = self.phases[key], reports.pop(result['trxSha256'])
                track = key.split('/')[0]
                historical = track == 'historical'
                reported = '10.0.16' if historical else '11.0.1'
                projected = tracks[track]['toolchain']['runtime']
                with self.subTest(track=track):
                    actual = native.inspect(spec, raw, expected_runtime=reported)
                    self.assertEqual(actual[0]['trxSha256'],result['trxSha256'])
                    with self.assertRaisesRegex(ValueError, 'reported runtime'):
                        native.inspect(spec, raw, expected_runtime=projected)
                counts[track] += 1
        self.assertEqual(reports, {})
        self.assertEqual(counts, {'historical':5, 'current':10})

    def test_missing_or_conflicting_adapter_report(self):
        spec, root = self.retained_phase()
        output = root.find('{*}ResultSummary/{*}Output')
        stdout = output.find('{*}StdOut')
        prior = stdout.text
        first, rest = prior.split('\n',1)
        for altered in (rest, first+'\n'+prior, prior.replace('64-bit','32-bit',1),
                        prior.replace('v3.1.4+', 'v3.1.5+',1), prior.replace(')', '-preview)',1)):
            stdout.text = altered
            with self.subTest(), self.assertRaises(ValueError):
                native.inspect(spec, ET.tostring(root))
        stdout.text = prior
        output.append(ET.fromstring(ET.tostring(stdout)))
        with self.assertRaises(ValueError):
            native.inspect(spec, ET.tostring(root))
        output.clear()
        with self.assertRaises(ValueError):
            native.inspect(spec, ET.tostring(root))

    def test_session_output_must_be_unique_and_in_the_summary(self):
        spec, root = self.retained_phase()
        summary = root.find('{*}ResultSummary')
        output = summary.find('{*}Output')
        first = output.find('{*}StdOut').text.splitlines()[0]
        other = next(entry for entry in self.phases if entry.split('/')[0] != spec['identity'].split('/')[0])
        prior = next(a['phases'][other] for a in self.review['priorArtifacts'].values()
                     if other in a['phases'])
        raw = next(data for files in self.archives for name,data in files.items()
                   if name.endswith('.trx') and reader.sha(data)==prior['trxSha256'])
        current = ET.fromstring(raw)
        opposite = current.find('{*}ResultSummary/{*}Output/{*}StdOut').text.splitlines()[0]
        self.assertNotEqual(first, opposite)
        for parent, name in ((output,'StdErr'), (root,'Output'), (root,'StdOut'), (summary,'StdErr')):
            stream = ET.SubElement(parent, native.NS+name)
            line = ET.SubElement(stream, native.NS+'StdOut') if name=='Output' else stream
            line.text = opposite
            with self.subTest(field=name), self.assertRaises(ValueError):
                native.inspect(spec, ET.tostring(root))
            parent.remove(stream)

        counters = summary.find('{*}Counters')
        stdout = output.find('{*}StdOut')
        for node, field in ((summary,'text'), (counters,'text'), (counters,'tail'),
                            (output,'text'), (stdout,'tail'), (output,'tail')):
            previous = getattr(node, field)
            setattr(node, field, opposite)
            with self.subTest(element=node.tag, field=field), self.assertRaises(ValueError):
                native.inspect(spec, ET.tostring(root))
            setattr(node, field, previous)

        stderr = ET.SubElement(output, native.NS+'StdErr')
        stderr.text = 'ordinary diagnostics'
        native.inspect(spec, ET.tostring(root))
        for parent, name in ((output,'StdErr'), (stderr,'Line')):
            extra = ET.SubElement(parent, native.NS+name)
            extra.text = 'more diagnostics'
            with self.subTest(field=name), self.assertRaises(ValueError):
                native.inspect(spec, ET.tostring(root))
            parent.remove(extra)

        self.check_notice_output(self.phases[other], current, first)

    def check_notice_output(self, spec, current, first):
        # Successful notices may report diagnostics, including adapter names.
        group = ET.SubElement(current.find('{*}ResultSummary'), native.NS+'RunInfos')
        host = current.find('{*}Results/{*}UnitTestResult').get('computerName')
        info = ET.SubElement(group, native.NS+'RunInfo', computerName=host, outcome='Information')
        for notice in (None, 'VSTest Adapter diagnostics'):
            info.text = notice
            with self.subTest(scalar=notice):
                native.inspect(spec, ET.tostring(current))
        info.text = first
        with self.subTest(notice='direct'), self.assertRaises(ValueError):
            native.inspect(spec, ET.tostring(current))
        info.text = None
        line = ET.SubElement(info, native.NS+'Text')
        line.text = 'ordinary diagnostics'
        detail = ET.SubElement(info, native.NS+'Text')
        detail.text = 'more diagnostics'
        native.inspect(spec, ET.tostring(current))
        for node, field in ((info,'text'), (detail,'text'), (line,'tail')):
            saved = getattr(node, field)
            setattr(node, field, first)
            with self.subTest(notice=node.tag, field=field), self.assertRaises(ValueError):
                native.inspect(spec, ET.tostring(current))
            setattr(node, field, saved)
        ET.SubElement(line, native.NS+'Line')
        with self.subTest(notice='nested'), self.assertRaises(ValueError):
            native.inspect(spec, ET.tostring(current))

    def test_trx_rejects_reversed_session_and_case_by_one_tick(self):
        spec,root = self.retained_phase()
        times = root.find('{*}Times')
        left,right = (datetime.fromisoformat(times.get(k)) for k in ('start','finish'))
        middle = (left+(right-left)/2).astimezone(timezone.utc).isoformat(timespec='microseconds')[:26]
        for element,early,late in [(times,'creation','queuing'),
                                   (root.find('.//{*}UnitTestResult'),'startTime','endTime')]:
            saved = element.attrib.copy()
            element.set(early,middle+'2Z')
            element.set(late,middle+'1Z')
            with self.subTest(field=early),self.assertRaises(ValueError):
                native.inspect(spec,ET.tostring(root))
            element.attrib = saved

    def test_observed_process_must_cover_last_trx_tick(self):
        spec,root = self.retained_phase()
        times = root.find('{*}Times')
        limit = datetime.fromisoformat(times.get('finish')).astimezone(timezone.utc)+timedelta(seconds=1)
        times.set('finish',limit.isoformat(timespec='microseconds')[:26]+'1Z')
        raw = ET.tostring(root)
        receipt,_,start,end = native.inspect(spec,raw)
        def observe(stop):
            item = native.Observation(raw,receipt,spec['exit'],spec['parserSha256'],spec['rosterSha256'],
                                      spec['filter'],start,stop)
            native.match_observation(item,receipt,start,end)
        with self.assertRaisesRegex(ValueError,'outside observed phase'):
            observe(limit)
        observe(limit+timedelta(microseconds=1))

    def test_trx_accepts_only_valid_dotnet_offsets_and_exact_time_order(self):
        parse = native.stamp
        reference = parse('2026-01-02T00:00:00.1234560Z')
        self.assertEqual(reference,parse('2026-01-02T14:00:00.123456+14:00'))
        self.assertEqual(reference,parse('2026-01-01T10:00:00.123456-14:00'))
        self.assertEqual(parse('2026-01-02T01:00:00.1+01:00'),parse('2026-01-02T00:00:00.1000000Z'))
        for offset in ('+14:01','-14:59','+15:00','-23:59','+06:60','-00:99'):
            with self.subTest(offset=offset),self.assertRaises(ValueError):
                parse('2026-01-02T00:00:00'+offset)
        self.assertLess(reference,parse('2026-01-02T01:00:00.1234561+01:00'))

    def repeated_hour(self,minutes):
        # A backward transition repeats local times, even with the same tzinfo object.
        class BackwardShift(tzinfo):
            def utcoffset(self,value):
                return timedelta(minutes=0 if value.fold else minutes)

            def dst(self,value):
                return timedelta(0)
        return BackwardShift()

    def test_process_interval_uses_elapsed_time_in_a_repeated_hour(self):
        steps = {i:dict(started_at='2026-01-02T'+a+'Z',completed_at='2026-01-02T'+b+'Z',conclusion='success')
                 for i,a,b in [(1,'00:58:00','00:59:00'),(2,'00:59:00','01:01:00'),(3,'01:01:00','01:02:00')]}
        for minutes in (30,60):
            zone = self.repeated_hour(minutes)
            before = datetime(2026,1,2,1,minutes-1,50,tzinfo=zone,fold=0)
            after = datetime(2026,1,2,1,0,10,tzinfo=zone,fold=1)
            with self.subTest(shift=minutes),self.assertRaisesRegex(ValueError,'native interval'):
                compare.check_phase_window(steps,2,after,before)
            with self.subTest(valid=minutes):
                compare.check_phase_window(steps,2,before,after)

    def test_control_placement_in_a_repeated_hour_uses_utc_order(self):
        for minutes in (30,60):
            zone = self.repeated_hour(minutes)
            first = tuple(datetime(2026,1,2,1,minutes-1,n,tzinfo=zone,fold=0) for n in (20,30))
            second = tuple(datetime(2026,1,2,1,0,n,tzinfo=zone,fold=1) for n in (5,10))
            with self.subTest(shift=minutes),self.assertRaisesRegex(ValueError,'control order'):
                compare.check_order({'source/1/check':second,'source/2/check':first})
            with self.subTest(valid=minutes):
                compare.check_order({'source/1/check':first,'source/2/check':second})

    def test_parsers_may_be_interleaved_or_replayed_in_phase_order(self):
        # Each number denotes a microsecond in the same rounded job step.
        base = datetime(2026,1,2,tzinfo=timezone.utc)
        def windows(*pairs):
            return [(base+timedelta(microseconds=a),base+timedelta(microseconds=b)) for a,b in pairs]
        tests = windows((0,10),(20,30))
        digest = '2026-01-02T00:00:00.0000500Z'
        for first in ((10,20),(30,40)):
            compare.check_parser_order(tests,windows(first,(40,50)),digest)
        for invalid in (((10,21),(40,50)),((18,34),(40,50)),((41,48),(31,39)),((30,42),(41,48))):
            with self.subTest(parsers=invalid),self.assertRaises(ValueError):
                compare.check_parser_order(tests,windows(*invalid),digest)

    def test_parser_cannot_finish_one_tick_after_digest(self):
        start = datetime(2026,1,2,tzinfo=timezone.utc)
        boundary = start+timedelta(seconds=1)
        end = boundary+timedelta(microseconds=1)
        with self.assertRaisesRegex(ValueError,'parser after upload digest'):
            compare.check_parser_order([(start,boundary)],[(boundary,end)],'2026-01-02T00:00:01.0000009Z')

    def test_pagination_binds_declaring_type_and_method_separately(self):
        spec = self.phases[native.PAGINATION]
        reports = {reader.sha(raw):raw for files in self.archives for path,raw in files.items()
                   if path.endswith('.trx')}
        hashes = [a['phases'][native.PAGINATION]['trxSha256'] for a in self.review['priorArtifacts'].values()
                  if native.PAGINATION in a['phases']]
        self.assertEqual(len(hashes),2)
        for digest in hashes:
            root = ET.fromstring(reports[digest])
            native.inspect(spec,ET.tostring(root))
            method = root.find('{*}TestDefinitions/{*}UnitTest/{*}TestMethod')
            namespace, declaring_type = method.attrib['className'].rsplit('.',1)
            # Preserve the qualified display name, test ID, outcome and all joins.
            method.set('className',namespace)
            method.set('name',declaring_type+'.'+method.attrib['name'])
            with self.subTest(digest=digest), self.assertRaisesRegex(ValueError,'test name or outcome'):
                native.inspect(spec,ET.tostring(root))

    def test_pagination_summary_cannot_replace_the_focused_report(self):
        spec = self.phases['current/pagination/candidate']
        checked = 0
        for archive in self.archives:
            if 'fresh-v4-current-proof.json' not in archive:
                continue
            prior = reader.decode(archive['fresh-v4-current-proof.json'])
            candidate = prior['currentReceipts']['candidate']
            if 'strictTrxStructure' not in candidate:
                continue
            raw = archive['candidate/candidate.trx']
            projection, _, lower, upper = native.inspect(spec, raw)
            self.assertEqual(projection, candidate)
            self.assertIs(prior['originalFocusedGateSatisfied'], False)
            self.assertIn(candidate['trxSha256'], self.exclusions)
            # Compare the actual old object at the recorded TRX bounds only.
            # The merged summary omits the original run, event and build assertions.
            item = native.Observation(raw, candidate, spec['exit'], spec['parserSha256'],
                                      spec['rosterSha256'], spec['filter'], lower, upper)
            with self.subTest(index=checked), self.assertRaises(ValueError):
                native.match_observation(item, projection, lower, upper)
            checked += 1
        self.assertEqual(2, checked)

    def test_archived_phase_inventory_is_retired_and_denied(self):
        rows = [raw for entries in self.archives for path,raw in entries.items() if path.lower().endswith('.trx')]
        self.assertEqual(15,len(rows))
        self.assertEqual(30,len(self.exclusions))
        self.assertTrue({reader.sha(raw) for raw in rows} < self.exclusions)
        with self.assertRaisesRegex(ValueError,'all ten phases'):
            native.compare(self.hold,b'',{},later_exclusions=frozenset())


if __name__ == '__main__':
    PACKET, HOLD = sys.argv[1:]
    unittest.main(argv=sys.argv[:1],verbosity=2)
