import json,os,shutil,tempfile,unittest
from pathlib import Path
from employee_net11_successor_v2 import validate
HERE=Path(__file__).resolve().parent
CANDIDATE=HERE.parent/'employee-net11-candidate-0922'
class Controls(unittest.TestCase):
    def setUp(self):
        self.owner=tempfile.TemporaryDirectory(prefix='employee-net11-v2-control-')
        self.addCleanup(self.owner.cleanup)
        t=Path(self.owner.name);self.root=t/'candidate';self.packet=t/'packet'
        shutil.copytree(CANDIDATE,self.root,ignore=shutil.ignore_patterns('.git'))
        shutil.copytree(HERE,self.packet,ignore=shutil.ignore_patterns('__pycache__'))
    def reject(self,match):
        with self.assertRaisesRegex(ValueError,match):validate(self.root,self.packet)
    def edit(self,path,fn):
        path.write_bytes(fn(path.read_bytes()))
    def test_real_exact_candidate_and_historical_controls(self):
        self.assertEqual({'result':'proposed-source-match-only','candidateRows':224,'transforms':12,'historicalControls':26,'paginationRows':88,'grants':{'executionGranted':False,'runtimeQualified':False,'sdkGranted':False}},validate(self.root,self.packet))
    def test_changed_candidate_dependency_refused(self):
        self.edit(self.root/'Directory.Build.props',lambda b:b.replace(b'10.0.16',b'10.0.17'));self.reject('candidate input drift')
    def test_unlisted_source_mutation_refused(self):
        self.edit(self.root/'Legacy.Maliev.EmployeeService.Api/Program.cs',lambda b:b+b'\n// drift');self.reject('candidate input drift')
    def test_source_path_omission_refused(self):
        (self.root/'Directory.Build.props').unlink();self.reject('complete candidate inventory')
    def test_added_source_path_refused(self):
        (self.root/'extra-source.cs').write_text('');self.reject('complete candidate inventory')
    def test_tampered_immutable_archive_refused(self):
        self.edit(self.packet/'predecessor/00.bin',lambda b:b+b'\n');self.reject('unaltered predecessor archive')
    def test_mixed_or_stale_pagination_refused(self):
        shutil.copyfile(self.root/'scripts/employee-pagination-focused-manifest.json',self.packet/'pagination-v2.json');self.reject('unreviewed pagination')
    def test_resealed_metadata_version_refused(self):
        p=self.packet/'metadata-v2.json';d=json.loads(p.read_bytes());d['exactTransforms'][0]['after']['sha256']='0'*64;p.write_text(json.dumps(d));self.reject('unreviewed metadata')
    def test_false_authority_cannot_be_changed(self):
        p=self.packet/'metadata-v2.json';d=json.loads(p.read_bytes());d['grants']['sdkGranted']=True;p.write_text(json.dumps(d));self.reject('unreviewed metadata')
    def test_historical_manifest_mutation_refused(self):
        self.edit(self.root/'scripts/employee-metadata-source-successor.json',lambda b:b+b'\n');self.reject('historical metadata bytes changed')
    def test_exact_source_symlink_refused(self):
        p=self.root/'Directory.Build.props';outside=self.packet/'outside';outside.write_bytes(p.read_bytes());p.unlink();p.symlink_to(outside);self.reject('symlink refused')
    def test_exact_source_hardlink_refused(self):
        p=self.root/'Directory.Build.props';os.link(p,self.packet/'hardlinked-file');self.reject('invalid bounded file')
if __name__=='__main__':unittest.main()
