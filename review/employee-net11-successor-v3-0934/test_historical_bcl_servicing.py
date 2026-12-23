from pathlib import Path
import os,unittest
import qualify_historical_bcl_serviced_baseline as q
class ExactDependencySecurityControls(unittest.TestCase):
    def setUp(self):
        deps=os.environ.get('EMPLOYEE_HISTORICAL_TEST_DEPS')
        if deps:
            root=Path(deps).resolve();q.dependency_inventory(root,False)
            self.raw=(root/'Legacy.Maliev.ServiceDefaults'/q.BCL_PATH).read_bytes()
        else:self.raw=Path('/tmp/employee-historical-bcl-preimage.csproj').read_bytes()
    def test_exact_transform_preserves_frozen_references_and_inverse(self):
        self.assertEqual(q.BCL_PRE,q.identity(self.raw))
        post=q.serviced_bcl(self.raw);self.assertEqual(q.BCL_POST,q.identity(post))
        self.assertEqual(self.raw,post.replace(q.BCL_LINE,b'',1))
        self.assertIn(b'Microsoft.AspNetCore.Authentication.JwtBearer" Version="10.0.12"',post)
        self.assertIn(b'System.IdentityModel.Tokens.Jwt" Version="8.23.0"',post)
    def test_resealed_or_repeated_or_changed_jwt_preimage_refused(self):
        for bad in [self.raw+b'\n',q.serviced_bcl(self.raw),self.raw.replace(b'8.23.0',b'8.25.0')]:
            with self.subTest(bad_length=len(bad)),self.assertRaises(ValueError):q.serviced_bcl(bad)
if __name__=='__main__':unittest.main()
