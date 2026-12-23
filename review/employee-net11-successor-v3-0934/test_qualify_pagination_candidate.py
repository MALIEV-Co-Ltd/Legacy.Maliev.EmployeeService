from pathlib import Path
import shutil,tempfile,unittest
from qualify_pagination_candidate import check_source,historical_controls,observed_set,plan
HERE=Path(__file__).resolve().parent
CANDIDATE=HERE.parent/'employee-net11-candidate-0934'
class SupplementalControls(unittest.TestCase):
    def setUp(self):
        self.owner=tempfile.TemporaryDirectory(prefix='employee-pagination-wrapper-test-')
        self.addCleanup(self.owner.cleanup)
        self.root=Path(self.owner.name)/'candidate'
        shutil.copytree(CANDIDATE,self.root,ignore=shutil.ignore_patterns('.git'))
    def test_clean_exact_source_and_frozen_parser_controls(self):
        self.assertEqual(52,historical_controls(self.root)['historicalSourceControls'])
        self.assertEqual(49,plan()['lanes'][0]['proposedNativePhases'][0]['expectedPassed'])
    def test_only_bounded_generated_directories_allowed(self):
        d=self.root/'Legacy.Maliev.EmployeeService.Api'/'obj';d.mkdir();(d/'generated.cs').write_text('generated')
        self.assertEqual(224,check_source(self.root)['candidateRows'])
        extra=self.root/'obj';extra.mkdir();(extra/'unreviewed.cs').write_text('unexpected')
        with self.assertRaisesRegex(ValueError,'unknown generated path'):check_source(self.root)
    def test_tracked_source_drift_refused_after_generated_build_outputs(self):
        d=self.root/'Legacy.Maliev.EmployeeService.Tests'/'bin';d.mkdir();(d/'output.dll').write_bytes(b'not a real DLL')
        p=self.root/'Directory.Build.props';p.write_bytes(p.read_bytes()+b'\n')
        with self.assertRaisesRegex(ValueError,'candidate input drift'):check_source(self.root)
    def test_generated_directory_symlink_refused(self):
        t=Path(self.owner.name)/'outside';t.mkdir()
        (self.root/'Legacy.Maliev.EmployeeService.Api'/'obj').symlink_to(t,target_is_directory=True)
        with self.assertRaisesRegex(ValueError,'generated directory symlink'):observed_set(self.root)
if __name__=='__main__':unittest.main()
