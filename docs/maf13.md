# Ultra Cook 13.1 · portable host guide

[Install the Codex skill](../START_HERE.md) · [Persistent diagram](persistent.md) · [MAF 12 API](maf12.md) · [Team graph](host.md)

Use the skill for native Codex delegation. The Python core is for a host that wants to route stages, account for coverage and compare assessed outcomes. The host owns authentication, scopes, executor permissions and independent review. The examples below use local functions.

## Run both controls

Use a fresh Python 3.12+ environment in the source checkout or extracted release.

```sh
python -m pip install .
python -m maf13
python -m maf13 --mismatch
```

The first run checks the two bundled catalogs. It reports 62 unique IDs in each and ends at independent review pending. The second keeps the counts equal but changes one ID. It must report `catalog_mismatch`, print `NEEDS_LEAD` and exit 2. Neither run needs a model account.

## Give each stage a bounded view

```python
from maf11.storage import Ephemeral
from maf13 import Matrix

matrix = Matrix(Ephemeral(), "tutorial", "review", "research")

def worker(job):
    assert job["sources"] == {"S1": "1: blue"}
    if job["stage"] == "collect":
        return {"finding": job["sources"]["S1"].split(": ", 1)[1]}
    if job["previous"] != "blue":
        raise ValueError("unexpected_label")
    return {"finding": "blue", "checks": {"c1": "Read blue on line 1."}}

report = matrix.run(["collect", "verify_logic", "independent"],
                    "Read the label", ["The label is blue"],
                    sources={"label": "blue"}, skill="test_first", worker=worker)
assert report["state"] == "pending_review"
assert report["coverage"]["sources"] == ["S1"]
assert report["usage"]["tokens"] is None
```

- **Classify first.** Set `protected=True` to keep work with the lead. Allow only content that all selected workers may receive. The portable core accepts strings, opens no source paths and cannot infer disclosure rights.
- **Trace the handoff.** Source IDs follow the insertion order of the original mapping. `prepare(sources, checks)` freezes that mapping. `view(plan, stage, index, role)` ranks and pages the data. A single source over 12,000 UTF-8 bytes is withheld. The 16,000-byte budget includes the numbered text, indexes, escaping and selected checks. Measure the goal, earlier finding, method and runtime separately.
- **Check actual coverage.** The worker receives `sources`, `source_coverage` and `checks`. The stage's observation keys `c1` through `cN` refer to that page. The corresponding original check numbers are in `records[].inputs.checks`. A partial page can be completed in later stages. Any remaining gap requires the lead. Delivery alone cannot establish that the answer is correct.
- **Choose a procedure.** Pass a reviewed [method alias](../src/maf13/procedures.py) via `skill`. This supplies short actions, criteria and pitfalls. Paths, local credentials and arbitrary skill files stay outside the method registry.

## Select and measure

Supply optional `profiles` as approved aliases and a `choose(packet)` callback. For a stage or assignment decision, return one entry from `packet["options"]`. The local default uses assessed outcomes. For equivalent quality with enough observations it can compare retries, token usage and elapsed time. The selector receives labels and categories. Use aliases that are safe to disclose.

- **Guided and Structured** use `worker(job)`. A structured or verification stage must return an observation for each visible check. A missing observation stops the sequence.
- **Swarm** requires both `select` and `invoke` from the [team contract](host.md). The selector receives cost bands for team width and worker assignments. Enforce the permitted model set in the host adapter. Each branch has a separate role. Corrections can target one branch.
- **Freehand** requires an isolated `shell(command, files)` and `model(index, prompt, profile)`. Use the [guest interface](maf12.md#freehand). A file present in a guest is recorded separately from data passed to an analyst. Never execute untrusted model commands on the host.

A trusted worker or model adapter may append an `observation` object containing a unique worker session in `thread`, a SHA-256 digest of independently observed execution in `evidence`, plus `usage_tokens` and `startup_ns` when measured. For Swarm, pass the corresponding validated metadata directly in the invocation result. Never accept these fields from the model's answer. Keep reports in a private location.

Use `matrix.book.record(case, report, witness, assessments=...)` only after verifying the execution and the separate review. Each assessment links the exact record `key` and `evidence` to a review `witness` and an `outcome` of `accepted`, `reworked` or `rejected`. A final pass cannot supply individual ratings. The host is responsible for trust. A digest alone cannot authenticate a review. See the [history tests](../tests/test_maf13_history.py) for binding, replay, repair and cost examples.

For durable history use `maf11.storage.SQLiteMemory` with an absolute path outside the repository. [compare](../src/maf13/measure.py) compares measured rows by cohort and trial. Use the same input and success criteria. The result is a signal for the host, never an automatic deployment.

## Keep a requirement open until the matching result arrives

`maf13.Board` extends the [portable queue](maf12.md#persistent) with a fixed, nonempty `requirements` mapping. Use a private board directory and trusted owner metadata. A changed manifest needs a new board. Keep the same manifest across revisions of one board. Prior revisions cannot close new requirements.

```python
from maf13 import Board

def open_job(directory, owner, launch, observe, authorize):
    return Board(directory, owner, launch, observe, authorize=authorize,
                 requirements={"count": "Count rule IDs", "members": "Compare all IDs"})

def start_count(board):
    return board.dispatch("inventory", "Count both catalogs",
                          "Verify the two counts", covers=["count"])
```

The host receives the bound `criteria` in the assignment. Its authorization callback sees the expanded check before dispatch. Preserve the assignment fingerprint. In addition to the evidence required by MAF 12, an accepted observation must supply `covers` as the sorted list of keys verified for that assignment. Validate the output files and reviewer identity before returning this observation. Do not copy requested coverage into an acceptance record without verification.

Check `board.status()["coverage"]["missing"]` and route uncovered work separately. The example still needs `members`. `finish()` reopens the evidence under the board lock. A lost reply, changed result or incomplete set of requirements blocks closure. The independent final decision stays with the host. See [Persistent tests](../tests/test_maf13.py).

[The maintainer's MAF 13.2 host](persistent.md) adds event-driven waiting, recovery and continuation advice. The release includes the portable 13.1 package and a project-local skill. It does not install a private host, provider, VM, account or system hook.
