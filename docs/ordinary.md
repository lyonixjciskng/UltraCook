# Ordinary Ultra · 13.3

[Русский](ordinary.ru.md) · [Install or upgrade](../START_HERE.md) · [Host guide](maf13.md) · [Persistent](persistent.md)

## Try a real comparison

From a clean source checkout in a fresh Python 3.12+ environment, run

```sh
python -m pip install .
python -m maf13 --ordinary
python -m maf13 --ordinary --mismatch
```

The [example](../src/maf13/ordinary_demo.py) compares two lists containing duplicates. The lead makes its own reference set while a worker computes the answer. A different stage recounts from the original values and checks the proposed result. Both paths should find 2 and 3. In the last command one value is deliberately removed. Expect `NEEDS_LEAD`, `comparison_mismatch` and exit 2. These are local functions. No provider is called.

## Submit once

```python
from maf11.storage import Ephemeral
from maf13 import Matrix

def worker(job):
    if job["stage"] == "compare":
        return {"finding": str(len(set([2, 2, 3])))}
    assert int(job["previous"]) == len(dict.fromkeys([2, 2, 3]))
    return {"finding": "2", "checks": {"c1": "Recounted distinct keys."}}

matrix = Matrix(Ephemeral(), "tutorial", "review", "rows")
goal = "/ultracook Compare counts for [2,2,3].\nChecks:\n- Ignore duplicates."
handle = matrix.submit(["compare", "calculate", "verify_recompute", "independent"],
                       goal, [], worker=worker)
reference = len({2, 3})  # independent work by the lead
report = handle.join()
assert report["state"] == "pending_review"
assert report["coverage"]["missing_checks"] == []
assert int(report["stages"][-1]["result"]["finding"]) == reference
```

The [handle](../src/maf13/ordinary.py) belongs to one process and one dispatch. Windows waits for the worker thread to terminate. A bounded threading event covers other platforms and native wait failures. Event delivery prompts a check of the operation ID and full report digest. The digest checks the in-process snapshot. The host authenticates the worker and evidence.

- `join()` retains checks, coverage, findings, exceptions, evidence, repairs and review state. `join(full=True)` reads a separate copy including selection details and traces. Keep the full report private for assessment. Neither read starts more work.
- A short `join(timeout=...)` may return `pending`. After the original 420-second budget without a result the state is `unconfirmed`. A timeout leaves the worker running. Retain the same handle and reconcile any late reply. Never resubmit to discover what happened.
- The host bounds each callback, enforces scope and controls external effects. For process restarts use a [durable board](persistent.md). `pending_review` hands the result to the lead for independent review. An actual reviewer must check the final deliverable.

## Which steps can share work

An explicit Ultra comparison in a short, self-contained review can group operations such as comparison, calculation, an edge check and synthesis. The [eligibility rules](../src/maf13/inline.py) require a shared input, no attached sources or prior result, and a separate `verify_recompute` followed by `independent` or `independent_plus`. The report lists the original operations in `inline_group`. The worker receives the grouped instructions and the verifier receives the original request. Leave grouping off for dependencies, file operations or side effects. Pass `group_comparisons=False` to opt out. Synchronous `run` preserves its previous stage sequence by default.

## Checks and transfer

Use a heading such as **Acceptance criteria**, **Checks** or **Критерии приёмки** followed by numbered items, bullets or checkboxes. Nested details stay with their parent. A checked box still requires evidence. Negations remain in the text. Fenced code cannot add checks. More than 69 distinct extracted items or an item over 900 characters stops the handoff. The original host checks retain their order.

When the latest output and the same review defect repeat for a role, the graph offers a different executor profile or escalation. Blocked, held and unconfirmed work returns to the lead. Only the host can enforce a distinct worker identity. Worker-supplied evidence and limits are claims. The verified observation digest is a separate field.

For a short follow-up, pass `prior=PriorResult(case, revision, text)` explicitly and construct `Matrix(..., session=...)` with a trusted session ID and a project scope that identifies the workspace. The host authenticates the link to the current request. Its `read_receipt(case)` must return the trusted terminal record with the same `case`, integer `revision`, `project`, `session`, `state="accepted"`, `protected=False`, the result's UTF-8 `sha256` and the independent review digest in `witness`. Digests are lowercase SHA-256. No chat history is searched.

`allow_previous(stage, mode, text)` is a trusted **local** check. Return exactly `True` only for an authorized transfer to that stage. Denial prevents profile selection and worker calls. Freehand rechecks its working prompt. Swarm also checks repair payloads. Treat the prior answer as data and do not infer new criteria from it. Keep private work with the lead by setting `protected=True` before calling the matrix.

## Optional lead guidance

[Check the installation](../START_HERE.md) against a trusted release. Pass the absolute project skills directory as `skills_root`. Supply `pins` with the approved digests for `ultracook-ui` (SKILL.md) and `ultracook-ui-policy` (agents/openai.yaml), or the equivalent pair for an independently reviewed `define-goal`. Never derive trust from an unchecked destination. Call `guidance(goal, kind, skills_root, pins)` before work or inspect the report's `local` field. Missing, changed or disabled files suppress the recommendation. The lead must check actual availability and permissions before use. A recommendation creates no goal, tool grant or external call.
