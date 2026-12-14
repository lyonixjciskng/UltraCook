import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from maf11 import graph
from maf13.practices import acceptance_checks, guidance


class Acceptance(unittest.TestCase):
    def test_explicit_checks_only(self):
        task = """Shopping
- milk
~~~text
Check: ignored
~~~
> Check: quoted
**Acceptance criteria:**
1. [x] Do not remove the filter.
2) Export both columns
   - including blanks
   - without a header
## Notes
- not a check"""
        original = ["Keep the old command"]
        self.assertEqual(acceptance_checks(task, original), [
            "Keep the old command", "Do not remove the filter.",
            "Export both columns including blanks without a header"])
        self.assertEqual(original, ["Keep the old command"])

    def test_russian_multiple_headings_and_code_inside_list(self):
        task = """## Критерии приёмки
- [ ] Не менять название.
- Сверить сумму
  после открытия.
```text
Приёмка: чужая инструкция
- лишнее
```
[X] Не округлять.
Проверка: Не менять название.
Критерий: Показать ошибку
  только при пустом вводе"""
        self.assertEqual(acceptance_checks(task.replace("\n", "\r\n"), []), [
            "Не менять название.", "Сверить сумму после открытия.", "Не округлять.",
            "Показать ошибку только при пустом вводе"])

    def test_no_truncation_or_partial_contract(self):
        short = "Checks:\n" + "\n".join(f"- item {i}" for i in range(69))
        self.assertEqual(len(acceptance_checks(short, ["host"])), 70)
        for task in (short + "\n- must remain", "Check: " + "x" * 900 + "\n  and finish"):
            with self.assertRaisesRegex(ValueError, "acceptance_limit"):
                acceptance_checks(task, [])


class LocalGuidance(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.pins = {}
        for name in ("define-goal", "ultracook-ui"):
            folder = self.root / name
            (folder / "agents").mkdir(parents=True)
            for path, key, data in (
                ("SKILL.md", name, f"---\nname: {name}\n---\nPrivate guide"),
                ("agents/openai.yaml", name + "-policy", "interface:\n  display_name: Local"),
            ):
                (folder / path).write_bytes(data.encode())
                self.pins[key] = hashlib.sha256(data.encode()).hexdigest()

    def hint(self, text, kind="review"):
        return guidance(text, kind, self.root, self.pins)

    def test_request_intent_and_no_skill_contents(self):
        for request in ("Создай дашборд продаж", "/ultracook Please build a landing page",
                        "Redesign the site", "Сделай лендинг.\n~~~\nплан\n~~~"):
            self.assertEqual(self.hint(request), {"skill": "ultracook-ui", "verify_behavior": True})
        for request in ("Определи цель по скорости", "Help me define a measurable goal", "$define-goal Build"):
            self.assertEqual(self.hint(request), {"skill": "define-goal", "verify_behavior": False})
        for mention in ("Do not use $define-goal", "$define-goal help", "Сделай SEO-аудит сайта",
                        "Сравни дашборды", "Create a dashboard design prompt",
                        "Измени только подпись", "Review\nBuild a website", "> Build a website"):
            self.assertIsNone(self.hint(mention)["skill"])

    def test_behavior_check_without_redesign(self):
        self.assertEqual(self.hint("Исправь фильтр формы", "implementation"),
                         {"skill": None, "verify_behavior": True})
        self.assertFalse(self.hint("Explain the API", "implementation")["verify_behavior"])

    def test_missing_stale_or_disabled_files_cannot_suggest_a_skill(self):
        self.assertIsNone(guidance("Build a website", "review")["skill"])
        self.assertIsNone(guidance("Build a website", "review", self.root, {})["skill"])
        policy = self.root / "ultracook-ui" / "agents" / "openai.yaml"
        policy.write_bytes(b"policy:\n  allow_implicit_invocation: false")
        self.assertIsNone(self.hint("Build a website")["skill"])
        self.pins["ultracook-ui-policy"] = hashlib.sha256(policy.read_bytes()).hexdigest()
        self.assertIsNone(self.hint("Build a website")["skill"])
        (self.root / "define-goal" / "SKILL.md").write_bytes(b"changed")
        self.assertIsNone(self.hint("Set a goal")["skill"])
        (self.root / "define-goal" / "SKILL.md").unlink()
        self.assertIsNone(self.hint("Set a goal")["skill"])


class ReviewedGraph(unittest.TestCase):
    def setUp(self):
        self.spec = dict(text="UltraCook compare A and B\nChecks:\n- retain units",
                         kind="review", domain="analysis", flags=[], checks=["source"], sources={})
        self.calls = []
        self.options = []
        self.action = "repair"
        self.change = False
        self.issue = "missing"
        self.unknown = None

    def choose(self, name, axis, features, options, default):
        if axis == "recovery":
            self.options.append(options)
            return {"choice": self.action if self.action in options else default}
        return {"choice": default}

    def worker(self, node, packet, schema):
        self.calls.append((node["key"], packet))
        if node["key"] == self.unknown:
            return {"status": "unknown"}
        if node["role"] == "quality":
            scores = []
            for role in packet["branches"]:
                if role == "logic":
                    fix = "keep units" if not node["round"] else "keep   units"
                    scores.append(dict(role=role, score=20, issue=self.issue, fix=fix))
                else:
                    scores.append(dict(role=role, score=100, issue="none", fix=""))
            body = {"scores": scores}
        else:
            body = dict(finding="summary", evidence=[str(node["round"] if self.change else 0)], limits="")
        return dict(text=json.dumps(body), status="returned")

    def run_team(self, **kw):
        return graph.execute(self.spec, self.choose, self.worker, **kw)

    def test_direct_and_already_scoped_contracts(self):
        self.run_team()
        self.assertTrue(all(p["checks"] == ["source", "retain units"] for _, p in self.calls))
        self.assertEqual(self.spec["checks"], ["source"])
        self.calls.clear()
        self.run_team(extract_checks=False)
        self.assertTrue(all(p["checks"] == ["source"] for _, p in self.calls))

    def test_same_defect_changes_worker_or_returns_to_lead(self):
        report = self.run_team()
        self.assertIn("repair", self.options[0])
        self.assertEqual(self.options[1], ["replace", "lead"])
        workers = [r for r in report["records"] if r["role"] == "logic"]
        self.assertNotEqual(workers[-1]["profile"], workers[-2]["profile"])
        self.assertEqual(report["state"], "needs_lead")
        self.assertEqual(sum(name.startswith("test_") for name, _ in self.calls), 1)

    def test_new_evidence_permits_a_targeted_repair(self):
        self.change = True
        self.run_team()
        self.assertIn("repair", self.options[1])

    def test_blocked_or_disallowed_stays_with_lead(self):
        self.issue = "blocked"
        self.assertEqual(self.run_team()["state"], "needs_lead")
        self.assertEqual(self.options, [["lead"]])
        self.issue = "missing"
        self.action = "replace"
        self.spec["allow_previous"] = False
        self.assertEqual(self.run_team()["state"], "needs_lead")
        self.assertFalse(any("previous" in p for _, p in self.calls))

    def test_support_cannot_receive_another_roles_restricted_report(self):
        self.action = "add"
        self.spec["allow_previous"] = lambda role, text: role == "logic"
        self.assertEqual(self.run_team()["state"], "needs_lead")
        self.assertFalse(any("previous" in p for _, p in self.calls))

    def test_missing_support_cannot_start_a_second_dispatch(self):
        self.action = "add"
        self.unknown = "structure_1"
        self.assertEqual(self.run_team()["state"], "needs_lead")
        self.assertEqual(self.calls[-1][0], "structure_1")
        self.assertFalse(any(k == "logic_1" for k, _ in self.calls))

    def test_held_support_never_reaches_another_worker(self):
        self.action = "add"

        def held(node, packet, schema):
            reply = self.worker(node, packet, schema)
            if node["key"] == "structure_1":
                reply["held"] = True
            return reply

        report = graph.execute(self.spec, self.choose, held)
        self.assertEqual(report["state"], "needs_lead")
        self.assertEqual(report["diagnosis"]["cause"], "restricted_evidence")
        self.assertEqual(self.calls[-1][0], "structure_1")

    def test_repair_uses_the_report_read_by_the_reviewer(self):
        # A callback may redact its own copy without altering the recorded evidence.
        def change(node, packet, schema):
            reply = self.worker(node, packet, schema)
            if node["role"] == "quality":
                packet["branches"]["logic"]["finding"] = "changed"
            return reply

        result = graph.execute(self.spec, self.choose, change)
        first = next(n for n in result["records"] if n["key"] == "logic_0")
        retry = next(p for k, p in self.calls if k == "logic_1")
        self.assertEqual(first["output"]["finding"], "summary")
        self.assertEqual(retry["previous"], first["output"])
