# MAF 12 host guide

The public package exposes a stage runner, the existing team graph, a replaceable evidence store, an isolated guest adapter and a persistent board. It leaves authentication, authorizations, real worker sessions and acceptance with the host. A clean install does not modify existing Codex projects, hooks or credentials.

## Use the stage runner

```python
from maf11.storage import Ephemeral
from maf12 import Matrix

matrix = Matrix(Ephemeral(), "catalog", "review", "research")

def worker(job):
    if job["stage"] == "collect":
        return {"finding": job["sources"]["document"].strip()}
    found = job["previous"]["finding"]
    if found != "blue":
        raise ValueError("unexpected_value")
    return {"finding": found, "checks": {"c1": "Read the expected value."}}

result = matrix.run(["collect", "verify_logic", "independent"],
                    "Read the label", ["The label is blue"],
                    sources={"document": "blue"}, worker=worker)
assert [r["mode"] for r in result["stages"]] == ["guided", "structured", "structured"]
assert result["state"] == "pending_review"
```

- **Host policy.** Classify the task first. Pass `protected=True` to keep it with the lead. Only supply authorized sources, callbacks and capabilities. The host must enforce isolation and limits independently of model output.
- **Mode selection.** Pass `choose(packet)` to return one of the offered modes. The packet carries the stage, choices, outcome bands and whether a previous result exists. No paths, prompts, source contents or project name go to this callback. For Jev, map these fields to one bounded decision with the available mode labels in [routing.py](../src/maf12/routing.py). The provider account, cost limits and fallback policy belong to the host. A bad choice is rejected before that stage starts.
- **History.** Without a selector, the local policy uses comparable past outcomes. Replace `Ephemeral()` with [SQLiteMemory](../src/maf11/storage.py) using an absolute path outside the repository. Only after an independently verified outcome may the host call `matrix.book.record(case, stage, mode, outcome, witness)`. Use the original case ID, an observed mode and an authenticated evidence digest. The digest format alone cannot authenticate a review. Repeated observations for the same case and stage cannot add votes.
- **Worker output.** A worker returns a nonempty `finding`. Structured stages and all `verify_*` stages require a `checks` object with one observation under each of `c1`, `c2` and so on. The host checks substance. A structural match cannot approve the artifact.
- **Swarm.** Supply the [team selector and invocation callbacks](host.md) as `select` and `invoke`. The stage runner can then call the original graph. Escalations return to the lead. The host owns real file writes and handles any unknown outcome before a retry.
- **Completion.** A successful run stops at `pending_review`. A partial run needs the lead. `independent` and `independent_plus` are final handoff markers only. Obtain the actual independent review using the [closeout protocol](closeout.en.md).

## Freehand

[Microsoft FreeHand](https://github.com/microsoft/FreeHand) inspired the control loop. The [MAF 12 adaptation](../src/maf12/freehand.py) supports a single shell callback. It starts a fresh request with the task and checks, the latest command output, the worker’s editable notes, and a time and usage meter. The host can keep an immutable log outside this view. This does not edit the transcript of the user's main chat.

Pass both `model(index, prompt)` and `shell(command, files)` to offer the mode. The first call supplies a nonempty command. Later calls may either request another command or return an empty command, a finding, evidence and limits. A shell returns `status`, `stdout` and `notes`. The optional `persist(stage, index, event)` callback can retain observations before the next request. Treat all output as untrusted. Never connect model commands to an unrestricted login shell.

The optional [Windows adapter](../src/maf12/guest.py) boots a disposable Linux VM with no network or host drive attached. To use it, provision a trusted read-only directory with QEMU for Windows under `qemu/` including its runtime libraries and `share/`, an x86-64 Linux kernel named `kernel`, Alpine `busybox` and its matching `ld-musl-x86_64.so.1`. Its `assets.json` maps each relative file name except itself to a lowercase SHA-256. Supply the manifest digest from a trusted source separate from this directory. No executable images are distributed here. The CLI's optional guest case runs a fixed local count in this VM and makes no live model call.

```sh
python -m maf12 --guest-dir TRUSTED_DIRECTORY --guest-sha256 TRUSTED_MANIFEST_DIGEST
```

## Persistent

Create a private job directory per parent. [Board](../src/maf12/board.py) takes its resolved path, an owner, a single-use launch function, an observation function and a mandatory `authorize` callback.

- The owner specifies `parent` (32 lower-case hex characters), `session_id` and `turn_id` (canonical UUIDs), absolute `workspace`, integer `revision`, and the booleans `protected` and `writable`. Derive these from verified host state.
- `authorize(task, check, outputs, profile)` must explicitly allow the exact assignment. The host checks the policy again before disclosing inputs or writing files. Outputs are a contract, not a filesystem sandbox.
- `dispatch(key, task, check, after=..., outputs=..., profile=...)` reserves before calling `start(spec)`. Keep `fingerprint(spec)` as the assignment binding. The same key and assignment read the original. A conflict or unresolved step stops new work. A launch callback must not reenter the board while it holds the lock.
- `observe(key)` returns no value for an unavailable result, or a record with its binding and state. Only return accepted after the host verifies the exact review and artifact. Return the original case ID, trusted review digest in `witness`, text in `result`, and its UTF-8 digest in `sha256`. Reopening a job must preserve its owner and check the same evidence.
- `status`, `control` and `finish` support recovery. Never retry an uncertain operation merely because a process restarted. The [contract tests](../tests/test_maf12.py) include a timeout, a late result, a changed artifact, a private task and an unsafe output.

A real deployment supplies its own provider bindings, desktop hooks, independent review channel and guest assets. See the [field notes](field-notes.md) for what was observed on the maintainer’s installation.
