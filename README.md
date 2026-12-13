![MAF 11 · Codex Harness. One branch recounts the rules, the other keeps its result.](docs/flow.svg)

**Review work in parallel. Rerun only the branch that missed something. Verify the file that actually ships.**

[Русский](README.ru.md) · [Integration guide](docs/host.md) · [AIOPS-100](docs/closeout.en.md) · [Contributing](CONTRIBUTING.md) · [MIT](LICENSE)

MAF 11 coordinates up to four specialists and gives one lead control of the final change. The graph is adapted for **GPT-6.3 Astra** and **GPT-6.2 Sol** profiles. AIOPS-100 ties the task, artifact and review to one revision.

## Reproduce a stale release note

The first AIOPS-100 catalog contained **58** rules. Version 1.1 added **4**. A release note that still says “58” can pass a check against the old list. The example runs two local counters against the bundled English and Russian catalogs and deliberately gives one the old filter.

Use a fresh Python 3.12+ virtual environment. The example runs offline after installation and needs no API key.

```sh
python -m pip install .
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

In [two real maintenance tasks](docs/field-notes.md), the host reran just the logic check in one case and returned restricted evidence to the lead in the other. A separate reviewer accepted both final outputs.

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
