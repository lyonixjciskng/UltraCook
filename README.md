![Ultra Cook · Verification needs the rule IDs. Handover needs the finding.](docs/flow.svg)

# Ultra Cook

**Give each step the context it needs. Keep the goal and the evidence when the step ends.**

Ultra Cook is a modular Python toolkit for long-running agent workflows. A lead sets the goal. The MAF 11 decision matrix chooses a role, a worker profile, a skill, a tool and an input for each step. The host supplies the actual workers and controls what they can do. Assessed outcomes can inform later choices.

[Русский](README.ru.md) · [Project history](docs/history.md) · [Field notes](docs/field-notes.md) · [Host guide](docs/host.md) · [Contributing](CONTRIBUTING.md) · [MIT](LICENSE)

## 01 · Change context between steps

Find the four rule IDs added to both the English and Russian catalogs. The first step needs the verification skill and the relevant records. The next step only needs the result, its source digest and the handover skill. The goal and required checks survive both steps.

Use Python 3.12+ in a fresh virtual environment. From this repository, run

```sh
python -m pip install .
python -m maf11.context
python examples/context_report.py report.html
```

Open `report.html` to switch strategies and inspect the actual input for each step. Everything runs locally after installation.

| Strategy | Verification | Handover | Result |
| --- | ---: | ---: | --- |
| Both skills and both full catalogs at each step | 79,535 B | 79,687 B | Four matching IDs |
| One skill per step, catalogs only at verification | 78,988 B | 908 B | Same four IDs |
| Use prior local trials to select the fields | 5,133 B | 908 B | Same four IDs |
| Send only counts | 795 B | Blocked | Cannot check IDs |

These are serialized UTF-8 bytes from a deterministic Python exercise. The [experiment](docs/context.md) shows exactly what gets dropped. No model was timed or billed. The host builds fresh requests and cannot remove platform instructions or erase a prior call.

## 02 · Resume a review with Persistent Ultra Cook

Run these commands from the same directory. The workers are local functions. No API key is required.

```sh
python -m maf11 --journal .ultra-cook --pause
python -m maf11 --resume .ultra-cook
python -m maf11 --resume .ultra-cook
```

Each command starts a new process. You can close the terminal after the pause and resume from the same directory and environment.

| What the lead sees | Saved calls reused | New worker calls |
| --- | ---: | ---: |
| One counter says 58, the other says 62. The reviewer asks for a recount. | 0 | 3 |
| Only the English counter and reviewer run again. Both counts are 62. | 3 | 2 |
| The lead reads the same findings and checks the output again. | 5 | 0 |

Try a lost response with `python -m maf11 --case timeout --journal .ultra-cook-lost`. Resume with `python -m maf11 --case timeout --resume .ultra-cook-lost`. Both exit with code 2. A missing reply leaves a reservation so the worker is never automatically sent the same job again. The [process-exit test](tests/test_journal.py) kills a worker immediately after dispatch.

The [journal](src/maf11/journal.py) is a reusable callback adapter. The example rebuilds the temporary CSV and checks it on every successful run. Approval stays with a separate reviewer. See [how to use this in your own host](docs/host.md).

## 03 · Repair only the failed branch

The first AIOPS-100 catalog contained **58** rules. Version 1.1 added **4**. A release note that still says “58” can pass a check against the old list. The example runs two local counters against the bundled English and Russian catalogs and deliberately gives one the old filter.

For a single uninterrupted trace, run the default example after installation.

```sh
python -m maf11
```

```text
MAF 11  /  offline catalog check  /  no model calls
sources_0      astra_high     en  58 rules
logic_0        sol_high       ru  62 rules
quality_0      sol_high       revise sources
sources_1      astra_high     en  62 rules
quality_1      sol_high       counts agree
AIOPS-100  /  inventory.csv checked  /  independent review pending
```

The Russian count runs once. Only the English counter runs again. The lead checks that both catalogs contain the same IDs, reads back the CSV and records its SHA-256. A separate reviewer still needs to inspect the result. The demo removes its temporary files on exit.

| Try it | What to look for | Exit |
| --- | --- | --- |
| `python -m maf11 --case clean` | Two counts and one review | 0 |
| `python -m maf11 --case repair` | One targeted recount and a second review | 0 |
| `python -m maf11 --case timeout` | Missing response, no retry and no closeout | 2 |

## What a maintainer controls

```mermaid
flowchart LR
  A[Lead freezes checks] --> B[Source check]
  A --> C[Logic check]
  B --> D{Review each branch}
  C --> D
  D -->|Missing evidence| B
  D -->|Ready| E[Lead writes artifact]
  E --> F[Independent review]
  F --> G[AIOPS-100 verifies hashes]
  D -->|Unconfirmed| H[Return to lead]
```

- **[Team graph](src/maf11/graph.py)** chooses roles, routes context and collects structured findings. It allows up to two correction rounds. A lost response stops automatic reissue.
- **[Project history](src/maf11/memory.py)** compares assessed choices for the same project and task family. The [stores](src/maf11/storage.py) support memory and SQLite. A corrected result retains the original defect.
- **[AIOPS-100 bridge](src/maf11/rc_bridge.py)** freezes the contract before work starts. A changed artifact, mismatched revision or stale review fails [verification](src/aiops100/closeout.py). The host supplies the trusted hashes and enforces separate reviewer identities.

## What we have tested

In [two real tasks](docs/field-notes.md), the maintainer's Codex host reran just the logic check in one case and returned restricted evidence to the lead in the other. A separate reviewer accepted both final outputs. Those trials covered the team graph. End-to-end recovery with a live Persistent lead remains an open test.

The [development history](docs/history.md) covers twelve local milestones, including two incomplete snapshots and a rollback. A next experiment is to compare answer quality and token usage across context strategies with the same model, tools and tasks.

The portable distribution includes the graph, storage, verification CLI, English and Russian procedures, and [the offline example](src/maf11/__main__.py). The example uses deterministic Python functions. Model names in its trace show routing choices. A live Codex host provides its own authorized callbacks, permissions and reviewer. Machine configuration, private history and provider credentials stay outside this repository.

## Use it in maintenance

```sh
aiops validate-bundle
aiops list --kind SOP
aiops show QRH-011 --lang en
aiops init sample-project --lang en --dry-run
python -m unittest discover -s tests -v
```

Both languages ship with 62 rules, 10 standard procedures, 13 recovery guides, 5 checklists and 5 skills. See the [English integration guide](docs/guide.en.md), [Russian guide](docs/guide.ru.md) and [review protocol](docs/closeout.en.md).

**Maintainer** · [@iovanenkko159-ux](https://github.com/iovanenkko159-ux) · [Release history](CHANGELOG.md) · [Security](SECURITY.md)
