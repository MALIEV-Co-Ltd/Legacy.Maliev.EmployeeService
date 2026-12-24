import unittest
from deny_only_controller import BASE,REPO,BASE_BRANCH,HEAD_BRANCH,PREFIX,WORKFLOW,validate_event,verify_closed_additions
class ControllerControls(unittest.TestCase):
    def event(self):
        return {"pull_request":{"base":{"sha":BASE,"ref":BASE_BRANCH,"repo":{"full_name":REPO}},"head":{"sha":"fixture","ref":HEAD_BRANCH,"repo":{"full_name":REPO}}}}
    def test_positive_event(self):validate_event(self.event(),"fixture")
    def test_wrong_base(self):
        e=self.event();e["pull_request"]["base"]["sha"]="wrong"
        with self.assertRaises(ValueError):validate_event(e,"fixture")
    def test_fork(self):
        e=self.event();e["pull_request"]["head"]["repo"]["full_name"]="fork/repo"
        with self.assertRaises(ValueError):validate_event(e,"fixture")
    def test_wrong_branch(self):
        e=self.event();e["pull_request"]["head"]["ref"]="main"
        with self.assertRaises(ValueError):validate_event(e,"fixture")
    def test_wrong_head(self):
        with self.assertRaises(ValueError):validate_event(self.event(),"other")
    def test_positive_changes(self):verify_closed_additions(["A\t"+WORKFLOW,"A\t"+PREFIX+"packet-manifest.json","A\t"+PREFIX+"a"],{"a":"digest"})
    def test_changed_original(self):
        with self.assertRaises(ValueError):verify_closed_additions(["M\tscripts/employee_dependency_profile.py"],{})
    def test_missing_packet(self):
        with self.assertRaises(ValueError):verify_closed_additions(["A\t"+WORKFLOW],{"a":"digest"})
    def test_extra_file(self):
        with self.assertRaises(ValueError):verify_closed_additions(["A\t"+WORKFLOW,"A\t"+PREFIX+"packet-manifest.json","A\textra"],{})
if __name__=="__main__":unittest.main(verbosity=2)
