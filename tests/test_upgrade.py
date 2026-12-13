"""Upgrade contract regression: no native launch or network."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from aiops100.closeout import audit_closeout, reconcile
from aiops100.validation import report_errors
from aiops100.installer import apply_install, apply_rollback, plan_install, plan_rollback


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False),encoding="utf-8")
    return hashlib.sha256(path.read_bytes()).hexdigest()


class OperationalContract(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.contract_path=self.root/"contract.json"
        self.report_path=self.root/"report.json"
        self.receipt_path=self.root/"review.json"
        self.artifact=self.root/"planning.csv"
        self.artifact.write_text("slot,room\n09:00,A\n",encoding="utf-8")
        self.contract={"schema":"aiops-task-contract/1","task_id":"local-case","revision":2,
                       "executor":"implementer","artifacts":["planning.csv"],"criteria":["usable csv"],"checks":["format"]}
        self.cp=write(self.contract_path,self.contract)
        self.close={"schema":"aiops-closeout/1","revision":2,"contract_sha256":self.cp,"executor":"implementer",
                    "report":{"task_id":"local-case","status":"COMPLETE","criteria":[{"criterion":"usable csv","result":"PASS","evidence":"verified against input"}],
                              "checks":[{"name":"format","result":"PASS","evidence":"csv readback"}],"changes":[],"limitations":[],"assumptions":[]},
                    "artifacts":[{"path":"planning.csv","sha256":hashlib.sha256(self.artifact.read_bytes()).hexdigest()}]}
        self.write_pair()

    def write_pair(self, **overrides):
        report_digest=write(self.report_path,self.close)
        self.review={"schema":"aiops-independent-review/1","task_id":"local-case","revision":2,"reviewer":"reviewer-2",
                     "contract_sha256":self.cp,"closeout_sha256":report_digest,"decision":"PASS",**overrides}
        self.rp=write(self.receipt_path,self.review)

    def verify(self):
        return audit_closeout(self.root,self.contract_path,self.cp,self.report_path,self.receipt_path,self.rp)

    def test_exact_independent_current_artifact_passes(self):
        self.assertEqual(self.verify(),[])

    def test_stale_review_and_changed_artifact_never_pass(self):
        self.artifact.write_text("changed",encoding="utf-8")
        self.assertTrue(self.verify())
        self.write_pair(revision=1)
        self.assertTrue(self.verify())

    def test_missing_file_is_not_replaced_by_text(self):
        self.artifact.unlink()
        self.assertTrue(self.verify())
        self.close["artifacts"]=[]
        self.write_pair()
        self.assertTrue(self.verify())

    def test_reviewer_and_scope_are_not_substitutable(self):
        self.write_pair(reviewer="IMPLEMENTER")
        self.assertTrue(self.verify())
        self.close["report"]["criteria"][0]["criterion"]="a different plan"
        self.write_pair()
        self.assertTrue(self.verify())

    def test_recovery_unknown_no_retry_and_replay_readonly(self):
        self.assertEqual(reconcile("unknown"),"OBSERVE_ONLY")
        self.assertEqual(reconcile("replay"),"RETURN_ORIGINAL")
        self.assertEqual(reconcile("missing_tool"),"BLOCKED")
        self.assertEqual(reconcile("keep"),"PRESERVE")

    def test_rollback_dryrun_restores_only_known_bytes(self):
        initial=b"owned prior instruction\n"
        (self.root/"AGENTS.md").write_bytes(initial)
        todo=plan_install(self.root,"en",merge=True)
        _,bk=apply_install(self.root,todo)
        restore=plan_rollback(self.root,bk)
        self.assertNotEqual((self.root/"AGENTS.md").read_bytes(),initial)
        apply_rollback(self.root,restore)
        self.assertEqual((self.root/"AGENTS.md").read_bytes(),initial)
        self.assertFalse((self.root/".aiops/INDEX.md").exists())

    def test_complete_rejects_empty_checks_without_breaking_archive_read(self):
        old = self.close["report"]
        old["checks"] = []
        self.assertTrue(report_errors(old))
        self.assertEqual(report_errors(old, legacy_shape=True), [])
        self.write_pair()
        self.assertTrue(self.verify())

    def test_new_reviewer_requires_current_pinned_receipt(self):
        prior = self.rp
        self.write_pair(reviewer="/root/independent")
        self.assertNotEqual(prior, self.rp)
        self.assertEqual(self.verify(), [])
        approved = self.rp
        self.receipt_path.write_text("changed bytes")
        self.assertTrue(self.verify())
        self.assertEqual(self.rp, approved)

    def test_later_local_edit_blocks_entire_rollback(self):
        todo = plan_install(self.root, "ru")
        _, bk = apply_install(self.root, todo, record_rollback=True)
        changed = self.root / ".aiops" / "INDEX.md"
        changed.write_text("keep later author work", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "intervening change"):
            plan_rollback(self.root, bk)
        self.assertTrue((self.root / "AGENTS.md").exists())
        self.assertEqual(changed.read_text(encoding="utf-8"), "keep later author work")
