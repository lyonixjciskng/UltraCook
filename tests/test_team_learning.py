import unittest
from maf11.memory import History
from maf11.storage import Ephemeral

class Experience(unittest.TestCase):
    def setUp(self):
        self.db=Ephemeral()
        self.a=History(self.db,"one","review","research")
        self.b=History(self.db,"two","review","research")
        self.f=dict(role="logic",stage="dispatch",issue="none")
        self.row=dict(axis="assignment",key="logic_0_model",choice="sol_high",**self.f)
        self.report=dict(votes=[self.row],state="ready",records=[dict(
            key="logic_0",role="logic",outcome="returned",score=94,issue="none",evidence="e"*64)])
    def test_assessed_experience_changes_and_is_scoped(self):
        for i in range(4):
            self.a.record(str(i),self.report,"accepted","a"*64)
            self.a.record(str(i),self.report,"accepted","a"*64)
        self.assertEqual(self.a.compare("assignment",self.f,["sol_high"])["sol_high"]["n"],4)
        self.assertEqual(self.a.compare("assignment",self.f,["sol_high"])["sol_high"]["band"],"proven")
        self.assertEqual(self.b.compare("assignment",self.f,["sol_high"])["sol_high"]["n"],0)
    def test_unknown_or_missing_evidence_does_not_count(self):
        self.a.record("1",self.report,"unknown","b"*64)
        self.a.record("2",dict(self.report,records=[]),"accepted","b"*64)
        self.assertEqual(self.a.compare("assignment",self.f,["sol_high"])["sol_high"]["n"],0)
    def test_no_blame_for_unrelated_rejection(self):
        self.a.record("3",self.report,"rejected","b"*64)
        self.assertEqual(self.a.compare("assignment",self.f,["sol_high"])["sol_high"]["n"],0)
    def test_repair_does_not_erase_defect(self):
        self.report["records"][0].update(score=23,issue="missing")
        for i in range(3):self.a.record(str(i),self.report,"accepted","b"*64)
        self.assertEqual(self.a.compare("assignment",self.f,["sol_high"])["sol_high"]["band"],"weak")
    def test_restricted_access_is_not_model_failure(self):
        self.report["records"][0].update(score=25,issue="blocked")
        self.a.record("held",self.report,"accepted","c"*64)
        self.assertEqual(self.a.compare("assignment",self.f,["sol_high"])["sol_high"]["n"],0)
if __name__=="__main__":unittest.main()
