"""Direct behavior checks for the isolated, data-only Employee preflight."""
import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import unittest
import zipfile


# Only the adjacent reviewed reader is imported. The packet is never on sys.path.
spec = importlib.util.spec_from_file_location('employee_preflight', Path(__file__).with_name('preflight.py'))
reader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reader)


def changed(raw, *path, value):
    item = reader.decode(raw)
    node = item
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    return reader.canonical(item)


class PreflightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(PACKET)
        cls.config = reader.decode(Path(__file__).with_name('contract.json').read_bytes())
        fd = reader.directory(cls.root)
        try:
            cls.data = reader.read_packet(fd, cls.config)
        finally:
            os.close(fd)
        cls.review = reader.decode(cls.data['method.json'])
        cls.bindings = reader.decode(cls.data['bindings.json'])
        cls.main, cls.prior, _ = reader.comparison(cls.data, cls.config, cls.review)
        cls.policy = reader.draft_policy(cls.main, cls.prior, cls.config, cls.review)
        cls.receipt = reader.preflight(cls.root)
        cls.projection = cls.receipt['executionProjection']

    def test_matching_packet_and_receipt_are_repeatable_holds(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'review.json'
            path.write_bytes(reader.canonical(self.receipt)+b'\n')
            status, row = reader.run([self.root, path])
            self.assertEqual((2, 'HOLD'), (status, row['status']))
            self.assertTrue(reader.canonical(row) == reader.canonical(self.receipt))
            self.assertIsNone(row['ownerApproval'])
            self.assertIs(row['liveRulesChecked'], False)
            self.assertIs(row['nativeExecution'], False)
            self.assertTrue(all(v is False for v in row['authority'].values()))
            self.assertEqual(7, len(row['authority']))

    def test_two_unmeasured_tracks_preserve_the_original_matrix(self):
        tracks = self.projection['tracks']
        self.assertEqual({'current','historical'}, set(tracks))
        for role, values in [('historical', (3, 834, 194, 20)), ('current', (4, 1705, 0, 25))]:
            group = tracks[role]
            self.assertEqual(values, (len(group['jobs']), group['requiredPasses'],
                                      group['requiredClassifiedFailures'], group['guardPairsBeforeCleanup']))
            phases = [phase for job in group['jobs'].values() for phase in job['phases']]
            self.assertEqual(5, len(phases))
            self.assertTrue(all(x['measuredResult'] is None for x in phases))
            self.assertIs(group['freshExecutionRecorded'], False)
        self.assertEqual(30,len(self.projection['retained']['excludedPriorTrxSha256']))
        self.assertEqual(3,len(self.projection['retained']['originalFailureJobs']))
        self.assertEqual([],self.projection['retained']['newPhaseResults'])
        self.assertEqual({'push':238,'pullRequest':290},self.projection['contexts']['referenceInvocations'])
        self.assertEqual(72,self.projection['priorGraphs']['commonArchiveCount'])
        self.assertEqual(212,self.projection['controls']['distinctOriginalCases'])

    def test_mismatched_and_forged_output_is_rejected(self):
        raw = reader.canonical(self.receipt)
        for path,value in [
            (('status',),'PASS'), (('authority','admissionGranted'),True),
            (('executionProjection','authority','executionGranted'),0),
            (('executionProjection','subject','commit'),self.config['originalDraft']),
            (('executionProjection','finalOwnerApproval'),'synthetic'),
            (('executionProjection','retained','newPhaseResults'),['copied']),
            (('executionProjection','tracks','current','jobs','address','phases',0,'measuredResult'),614),
            (('executionProjection','tracks','historical','jobs','metadata','phases',0,'failed'),0),
            (('executionProjection','tracks','current','jobs','signature','onlyGeneratedRootsDuringBuild'),['.']),
            (('executionProjection','contexts','equivalenceApproved'),True),
        ]:
            with self.subTest(field=path), self.assertRaises(reader.Invalid):
                reader.check_receipt(self.receipt, changed(raw,*path,value=value)+b'\n')

    def test_recomputed_digest_cannot_promote_changed_projection(self):
        row = copy.deepcopy(self.receipt)
        plan = row['executionProjection']
        plan['retained']['excludedPriorTrxSha256'].pop()
        row['executionProjectionSha256'] = reader.sha(reader.canonical(plan))
        with self.assertRaises(reader.Invalid):
            reader.check_receipt(self.receipt, reader.canonical(row)+b'\n')

    def test_receipts_reject_duplicate_fields_noncanonical_numbers_and_trailing_data(self):
        for raw in (b'{"status":"HOLD","status":"PASS"}', b'{"ver":NaN}', b'{"n":1.0}', b'{}{}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                reader.decode(raw)

    def test_closed_directory_refuses_drift_links_and_resealed_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'copy'
            shutil.copytree(self.root, path)
            (path/'extra').write_bytes(b'no')
            self.assertEqual(1,reader.run([path])[0])
            (path/'extra').unlink()
            subject = path/'literal.json'
            subject.unlink()
            subject.symlink_to((self.root/'literal.json').absolute())
            self.assertEqual(1,reader.run([path])[0])
            subject.unlink()
            os.link(path/'source-graph.json',subject)
            self.assertEqual(1,reader.run([path])[0])
            subject.unlink()
            subject.write_bytes(changed(self.data['literal.json'],'ownerApproval',value=True))
            self.assertEqual(1,reader.run([path])[0])
            index = path/'index.json'
            index.unlink()
            index.write_bytes(changed((self.root/'index.json').read_bytes(),'literal.json',1,
                                      value=reader.sha(subject.read_bytes())))
            self.assertEqual(1,reader.run([path])[0])

    def test_wrong_root_and_missing_packet_have_no_success_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            alias = Path(tmp)/'alias'
            alias.symlink_to(self.root.absolute(), target_is_directory=True)
            for args in ([], [tmp], [alias], [self.root,Path(tmp)/'absent'], [self.root,'a','b']):
                code, row = reader.run(args)
                self.assertEqual((1,'INVALID'),(code,row['status']))
                self.assertTrue(all(v is False for v in row['authority'].values()))
                self.assertNotIn(tmp,json.dumps(row))

    def test_unsafe_or_unexpected_archive_members_are_refused(self):
        for name,mode in [('../escape',0o100644),('/abs',0o100644),('lane\\file',0o100644),
                          ('x//y',0o100644),('file',stat.S_IFLNK|0o777),('trap',stat.S_IFIFO|0o600)]:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf,'w') as z:
                item = zipfile.ZipInfo(name)
                item.external_attr = mode << 16
                z.writestr(item,b'x')
            with self.subTest(name=name), self.assertRaises(reader.Invalid):
                reader.unpack(buf.getvalue())

    def test_same_tree_prior_head_and_different_parent_are_refused(self):
        for field, wrong in [('commit',self.config['originalDraft']),('parent',self.config['application'])]:
            config = copy.deepcopy(self.config)
            config['subject'][field] = wrong
            with self.subTest(field=field), self.assertRaises(reader.Invalid):
                reader.comparison(self.data, config, self.review)
        bad = self.data | {'protected.commit':self.data['protected.commit']+b'\n'}
        with self.assertRaises(reader.Invalid):
            reader.comparison(bad, self.config, self.review)

    def test_controller_bytes_and_frozen_scripts_are_immutable(self):
        for name in ('pr124-offline.sh.data','pr124-profile.json.data','pr124-test_literal_main.py.data'):
            with self.subTest(name=name), self.assertRaises(reader.Invalid):
                reader.comparison(self.data | {name:self.data[name]+b'\n'},self.config,self.review)
        path = 'scripts/verify_employee_metadata_proof.py'
        with self.assertRaises(reader.Invalid):
            reader.draft_policy(self.main | {path:self.main[path]+b'\n'},self.prior,self.config,self.review)

    def test_output_paths_are_scoped_to_the_disposable_build(self):
        rows = reader.decode(self.data['tree-main.json'])['files']
        path = reader.SERVICE+'Tests/bin/Release/tests.dll'
        materialized = self.main | {path:b'build output'}
        self.assertEqual(self.config['subject']['materializedInventorySha256'],
                         reader.source_inventory(materialized, rows, generated=True))
        with self.assertRaises(reader.Invalid):
            reader.source_inventory(materialized, rows)
        for unexpected in ('obj/foo.cs',reader.SERVICE+'Tests/bin/../file','extra/file', 'README.md'):
            with self.subTest(name=unexpected), self.assertRaises(reader.Invalid):
                reader.source_inventory(materialized | {unexpected:b'drift'},rows,generated=True)

    def test_noncanonical_powershell_checkout_fails(self):
        path = 'tooling/Test-EmployeeScaffoldContract.ps1'
        rows = reader.decode(self.data['tree-main.json'])['files']
        with self.assertRaises(reader.Invalid):
            reader.source_inventory(self.main | {path:self.main[path].replace(b'\r\n',b'\n')},rows)

    def test_materialized_production_overlay_and_changed_preimage_are_refused(self):
        h = reader.decode(self.data['historical.json'])
        h['source']['address']['overlay']['Program.cs'] = {}
        with self.assertRaises(reader.Invalid):
            reader.historical_sources(h,self.prior,self.bindings,self.policy)
        path = reader.SERVICE+'Tests/'+reader.SERVICE+'Tests.csproj'
        prior = self.prior | {path:self.main[path]}
        with self.assertRaises(reader.Invalid):
            reader.historical_sources(reader.decode(self.data['historical.json']),prior,self.bindings,self.policy)

    def test_existing_scanner_approval_cannot_be_expanded_or_reordered(self):
        raw = self.main['.gitleaksignore']
        for wrong in (raw+raw.splitlines(keepends=True)[0], b''.join(reversed(raw.splitlines(keepends=True)))):
            with self.assertRaises(reader.Invalid):
                reader.scan_contract(self.data,self.main | {'.gitleaksignore':wrong},self.policy,self.review)

    def test_graph_and_sdk_data_grant_no_restore_or_execution(self):
        for name,path,value in [
            ('historical.json',('actualHistoricalRestore',),True),
            ('historical.json',('packageReconstruction','officialResolvedGraph'),True),
            ('historical.json',('nativeBaselineMaterialized',),True),
            ('toolchains.json',('SDKCommands',),1),
            ('toolchains.json',('artifacts','10.0.403','sha512'),'0'*128),
            ('source-graph.json',('protectedOrdinary','hostedResolvedPackagesVerified'),True),
            ('source-graph.json',('authority','runtimeQualified'),True)]:
            packet = self.data | {name:changed(self.data[name],*path,value=value)}
            with self.subTest(field=path), self.assertRaises(reader.Invalid):
                reader.retained_graphs(packet,self.prior,self.bindings,self.policy,self.config)

    def test_shared_package_mismatch_is_refused(self):
        g = reader.decode(self.data['source-graph.json'])
        h = reader.decode(self.data['historical.json'])
        packages = h['packageReconstruction']['packages']
        common = next(k for k,v in g['packageEvidence']['entries'].items() if k in packages and v['role']=='resolved')
        packages[common]['archiveSha512'] = '0'*128
        with self.assertRaises(reader.Invalid):
            reader.retained_graphs(self.data | {'historical.json':reader.canonical(h)},
                                   self.prior,self.bindings,self.policy,self.config)

    def test_mixed_lanes_missing_classifications_and_false_green_fail(self):
        graphs = reader.retained_graphs(self.data,self.prior,self.bindings,self.policy,self.config)
        cases = [('historical/metadata/baseline','exit',0),
                 ('historical/address/baseline','baselineFailureNoticesJoined',52),
                 ('historical/signature/baseline','categories',{'expected-address-input-rejection':53}),
                 ('current/pagination/candidate','selected',48),
                 ('current/metadata/reader','filter','FullyQualifiedName~Other'),
                 ('current/address/candidate','parser',self.review['workflows']['signature']['entry'])]
        for key,field,wrong in cases:
            review = copy.deepcopy(self.review)
            review['phases'][key][field] = wrong
            with self.subTest(key=key,field=field), self.assertRaises(reader.Invalid):
                reader.tracks(self.main, review, self.config, self.policy, graphs)

    def test_repeated_anonymous_cases_are_not_required_declarations(self):
        review = copy.deepcopy(self.review)
        direct = review['controls']['suites']['metadata']['direct']
        direct[-1] = direct[0]
        with self.assertRaises(reader.Invalid):
            reader.review_controls(self.data,self.main,review,self.bindings,self.config)

    def test_stale_and_missing_original_evidence_fail(self):
        old = reader.decode(self.data['replay.json'])
        for field, value in [('mainOriginalFailures',[]), ('ownerApproval',True),
                             ('archivedPhaseDetails',old['archivedPhaseDetails'][:-1])]:
            with self.subTest(field=field), self.assertRaises(reader.Invalid):
                reader.recorded_actions(self.data | {'replay.json':changed(self.data['replay.json'],field,value=value)},
                                        self.policy,self.config,self.review,self.bindings)
        review = copy.deepcopy(self.review)
        review['rejectFreshTrxSha256'].popitem()
        with self.assertRaises(reader.Invalid):
            reader.recorded_actions(self.data,self.policy,self.config,review,self.bindings)

    def test_duplicating_one_clean_audit_cannot_replace_a_project(self):
        line = ('The given project `'+reader.SERVICE+'Tests` has no vulnerable packages given the current sources.\n')
        with self.assertRaises(reader.Invalid):
            reader.audited_projects((line*5).encode())

    def test_census_must_match_the_exact_job_and_physical_floor(self):
        record = self.review['priorArtifacts']['17630305750']
        members = reader.unpack(self.data['artifact-17630305750.zip'])
        raw = members['audit-guard.jsonl']
        observed, receipt = raw.splitlines()
        expected = next(g for g in record['guards'] if g['stage']=='audit')
        for first,second in [
            (b'',receipt), (observed+b'\n'+observed,receipt),
            (changed(observed,'processes',0,'identity',value=None),receipt),
            (changed(observed,'processes',0,'identity',value='dotnet'),receipt),
            (changed(observed,'physicalMemFreeKiB',value=4194303),receipt),
            (observed,changed(receipt,'lane',value='signature')),
            (observed,changed(receipt,'census','unknownProcesses',value=[7])),
            (observed,changed(receipt,'sealedGrants','sdkGranted',value=True))]:
            altered = first+b'\n'+second+b'\n'
            row = dict(expected,sha256=reader.sha(altered))
            with self.assertRaises(ValueError):
                reader.check_census(altered,'address','audit',self.policy['toolchains']['historical'],
                                    row,self.config,'112')

    def test_missing_pagination_trigger_or_incorrect_rule_identity_fails(self):
        earlier = self.projection['retained']
        review = copy.deepcopy(self.review)
        review['workflows'].pop('pagination')
        with self.assertRaises(reader.Invalid):
            reader.original_contexts(self.data,self.main,review,self.config,earlier)
        cfg = copy.deepcopy(self.config)
        cfg['originalRequiredContext']['app_id'] = 46505
        with self.assertRaises(reader.Invalid):
            reader.original_contexts(self.data,self.main,self.review,cfg,earlier)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('Expected only the retained evidence directory')
    PACKET = sys.argv.pop()
    unittest.main(verbosity=2)
