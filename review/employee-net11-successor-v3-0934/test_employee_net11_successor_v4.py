import os, shutil, tempfile, unittest
from pathlib import Path
from employee_net11_successor_v4 import validate, HERE
CANDIDATE=Path(os.environ.get('EMPLOYEE_V4_CANDIDATE', HERE.parent/'employee-net11-candidate-v4'))
class Controls(unittest.TestCase):
    def setUp(self):
        self.owner=tempfile.TemporaryDirectory(prefix='employee-net11-v4-control-')
        self.addCleanup(self.owner.cleanup); self.root=Path(self.owner.name)/'candidate'
        shutil.copytree(CANDIDATE,self.root,ignore=shutil.ignore_patterns('.git'))
        self.exception=self.root/'.gitleaksignore'
    def reject(self,match):
        with self.assertRaisesRegex(ValueError,match):validate(self.root)
    def test_exact_source(self):
        result=validate(self.root)
        self.assertEqual((result['candidateRows'],result['approvedFingerprintCount']), (225,13))
        self.assertTrue(all(x is False for x in result['grants'].values()))
    def test_unapproved_extra_fingerprint(self):
        self.exception.write_bytes(self.exception.read_bytes()+b'\nnot-approved\n');self.reject('exact approved')
    def test_missing_fingerprint(self):
        self.exception.write_bytes(b'\n'.join(self.exception.read_bytes().splitlines()[:-1])+b'\n');self.reject('exact approved')
    def test_wrong_fingerprint(self):
        data=self.exception.read_bytes();self.exception.write_bytes(bytes([data[0]^1])+data[1:]);self.reject('exact approved')
    def test_broad_exception(self):
        self.exception.write_bytes(b'*\n');self.reject('exact approved')
    def test_missing_policy(self):
        self.exception.unlink();self.reject('exact 225-path inventory')
    def test_unlisted_path(self):
        (self.root/'gitleaks.toml').write_text('');self.reject('exact 225-path inventory')
    def test_different_source(self):
        p=self.root/'Directory.Build.props';p.write_bytes(p.read_bytes()+b'\n');self.reject('candidate input drift')
    def test_missing_original_path(self):
        (self.root/'Directory.Build.props').unlink();self.reject('exact 225-path inventory')
    def test_unsafe_symlink(self):
        src=self.exception.read_bytes();self.exception.unlink()
        p=Path(self.owner.name)/'out';p.write_bytes(src);self.exception.symlink_to(p);self.reject('symlink refused')
    def test_hardlink(self):
        os.link(self.exception,Path(self.owner.name)/'out');self.reject('invalid bounded file')
    def test_executable_exception(self):
        self.exception.chmod(0o755);self.reject('exact approved')
    def test_changed_mode_in_original(self):
        p=self.root/'Directory.Build.props';p.chmod(0o755);self.reject('candidate input drift')
if __name__=='__main__':unittest.main()
