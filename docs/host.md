# Connecting a host

MAF 11 separates assignment, invocation and final approval. The portable core works with plain Python callbacks. The included [example](../src/maf11/__main__.py) exercises both callbacks without an account.

## Route a task

```python
from maf11 import graph

spec = dict(text="Compare release counts", kind="review", domain="research",
            flags=["compare"], parallel=True, protected=True,
            sources={}, checks=["counts match the release catalog"])

def forbidden(*args):
    raise AssertionError("A protected task must stay with the lead")

report = graph.execute(spec, forbidden, forbidden)
assert report["state"] == "solo" and report["records"] == []
```

Set `protected` in the trusted host before invoking the graph. Use that flag for private tasks and any disallowed transfer. Strip secrets and limit input before preparing the packet. Language heuristics alone cannot enforce access control.

| Callback | Contract |
| --- | --- |
| `select(name, axis, features, options, default)` | Return a dict with `choice` from `options`. The graph passes categories to this callback. It can run concurrently. |
| `invoke(node, packet, schema)` | Return `{"status": "returned", "text": json.dumps(answer)}` for observed work. Validate the response against the supplied schema. Raise on timeout. |
| Specialist | Return `finding`, `evidence` as a list of strings, and `limits`. Treat all output as untrusted. |
| Quality role | Return `scores` with exactly one entry per branch. Provide `role`, integer `score` from 0 to 100, `issue` and `fix`. Scores below 70 require a named issue. |

The allowed effort profiles are `high` and `max` for `gpt-6.3-astra`, and `medium`, `high` and `max` for `gpt-6.2-sol`. The quality role chooses between the two lower Sol efforts. These are routing labels from the Codex host. Check that the selected profile is available in your runtime before invoking it. Apply timeouts, tool restrictions and cost controls there. The core cannot terminate a callback that never returns.

If a reviewer can see only a structural summary for a branch, the host must redact the content before sending the packet and return that role in the top-level `held` list alongside `status` and `text`. The graph marks the observation `structure_only`, discards its score and returns the decision to the lead. See the [regression test](../tests/test_harness.py).

Only the lead writes files. Run live workers in separately restricted sessions. A Python callback in the same process has the permissions of that process. The host must persist dispatch identity before invoking a service and reconcile any uncertain outcome before a new invocation.

## Resume an interrupted review

Use the [journal](../src/maf11/journal.py) with deterministic local routing. Create one private directory per job. Bind the input bytes, revision and policy version to that job. For example, given your own `spec`, `select` and `invoke` callbacks

```python
from pathlib import Path
from maf11.journal import Journal

job = {"spec": spec, "policy": "v1", "input": input_sha256, "revision": 1}
run = Journal(Path(".ultra-cook-review"), job, resume=resume_requested)
report = run.execute(spec, select, invoke)
```

- Start with `resume_requested=False`. In a new process, pass `True` for the same job and directory. A missing directory stops the resume. If the contents change, reconcile the original operation before considering a new revision.
- The selector runs again and must return the same choices. Use a single lead and local, deterministic decisions. The journal saves worker reservations before dispatch and compares the node, packet and schema before replaying a reply. An unanswered reservation blocks reopening. Inspect it using the original provider's record. Never delete the journal to retry an uncertain operation.
- The journal stores JSON replies in plaintext. Keep the directory out of version control and outside worker access. Digests catch accidental changes. A trusted host controls permissions and reviewer identity.
- Treat replayed results as prior evidence. The report sets overlap to `None` if any callback was reused. The host still needs to reconstruct and check the artifact, enforce its own write rules and obtain independent approval. The journal covers graph callbacks only. External side effects require their own operation tracking.

## Hand off a file

1. Call `rc_bridge.make_contract(records, task_id, executor, criteria, filename)` before execution. Store the returned digest outside the writer's reach. Keep records separate from output.
2. On `needs_lead` inspect the failed branches. On `solo` the lead handles the work. On `ready` the lead checks the findings, writes one UTF-8 artifact and runs the required checks.
3. Call `rc_bridge.make_closeout(records, output, contract_sha, observations)` with one observed result per criterion. Preserve the digest of that closeout.
4. A separately authorized reviewer inspects the exact artifact and closeout. Obtain the digest of `review.json` through that trusted channel. Call `rc_bridge.verify(records, output, contract_sha, review_sha)`. See the [wire format](closeout.en.md).
5. Only after an assessed outcome may the host call `History.record`. Use a distinct project scope and a trusted evidence digest. The history API expects the host to authenticate it.

## Source boundaries

The graph comes from the MAF 11 team runtime. History and its two stores use the same event keys and comparison logic as the host. The bridge imports AIOPS-100 from the sibling package. Its seven-file integrity check uses the original AIOPS-100 1.1.0rc1 Git blobs, revision `7bd4d27214459080049fc2407cbd5858876bbfcb`. Preserve LF endings on checkout. Updating those files requires reviewing the source and updating the pin deliberately.

The distribution includes the AIOPS-100 Python package and `aiops` command. Use an isolated environment to avoid conflicts with an existing standalone installation.
