from pathlib import Path
import os,shutil,subprocess,sys,tempfile,unittest
import qualify_historical_serviced_baseline as q
HERE=Path(__file__).resolve().parent
WORKSPACE=HERE.parents[2]
SOURCE=Path(os.environ.get('EMPLOYEE_HISTORICAL_TEST_SOURCE',WORKSPACE/'employee-net11-source-0922')).resolve()
BASELINES={lane:Path(os.environ.get('EMPLOYEE_HISTORICAL_TEST_'+lane.upper(),default)).resolve() for lane,default in {'metadata':SOURCE/'.metadata-baseline','address':WORKSPACE/'employee-net10-baseline-local-1017/employee-address-input-native-1017-1','signature':WORKSPACE/'employee-net10-baseline-local-1017/employee-signature-input-native-1017-1'}.items()}
class HistoricalServicingControls(unittest.TestCase):
    def isolated(self,lane,body):
        with tempfile.TemporaryDirectory() as td:
            target=Path(td)/'baseline';shutil.copytree(BASELINES[lane],target)
            code='from pathlib import Path\nimport qualify_historical_serviced_baseline as q\nsource=Path('+repr(str(SOURCE))+')\nbase=Path('+repr(str(target))+')\nlane='+repr(lane)+'\n'+body
            proc=subprocess.run([sys.executable,'-B','-c',code],cwd=HERE,text=True,capture_output=True)
            self.assertEqual(0,proc.returncode,proc.stdout+proc.stderr)
    def test_all_three_original_inventories_and_exact_servicing(self):
        for lane in BASELINES:
            self.isolated(lane,"before=q.inventory(source,base,lane,False);after=q.apply(source,base,lane);assert before['sourcePaths']==after['sourcePaths'];assert after['state']=='serviced';assert after['productionSourcesUnchanged']\n")
    def test_repeat_or_other_test_project_change_refused(self):
        self.isolated('metadata',"q.apply(source,base,lane)\ntry:q.apply(source,base,lane)\nexcept ValueError:pass\nelse:raise AssertionError('repeated overlay accepted')\n")
        raw=(BASELINES['metadata']/q.PATH).read_bytes()
        with self.assertRaises(ValueError):q.serviced(raw+b'\n')
    def test_unrelated_production_source_change_refused_after_overlay(self):
        self.isolated('address',"q.apply(source,base,lane);p=base/'Legacy.Maliev.EmployeeService.Api/Program.cs';p.write_bytes(p.read_bytes()+bytes([10]))\ntry:q.inventory(source,base,lane,True)\nexcept ValueError:pass\nelse:raise AssertionError('unreviewed production mutation accepted')\n")
    def test_unlisted_generated_directory_refused(self):
        self.isolated('signature',"q.apply(source,base,lane);p=base/'obj';p.mkdir();(p/'extra.cs').write_text('unexpected')\ntry:q.inventory(source,base,lane,True,True)\nexcept ValueError:pass\nelse:raise AssertionError('unlisted generated path accepted')\n")
if __name__=='__main__':unittest.main()
