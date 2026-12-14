![/Ultra Cook · A decision matrix for every step. Self-directed. Self-improving. Built without Claude.](docs/ultra-cook.png)

I started using AI in September, and this is how I thought it worked.

**Describe the idea well = get a good result.**

In reality, I had to sit there the whole time keeping an eye on what the agent was doing. I had to pick the workflow and the skills for it, break the task down myself and split the work among subagents.

I built my own pipeline and started pulling skills, tools and all kinds of shit out of Reels. I kept collecting them, hoping the agent would pick up these fucking amazing new tools whenever it needed them.

Then I gave it another task, and the result wasn’t any better.

So I went to see which skills the agent had picked. I’d specifically told it to choose the skills it needed from my very long list.

And which one did it pick?

**None.**

Right around then, I came across models built for decision-making.

And I thought, *if the agent will do literally anything to avoid using these skills, why the fuck not have a separate model pick them before every task?*

That’s how the first version of MAF came about. It was just **a list of skills and Jev**.

<details>
<summary>How one choice grew into a matrix</summary>

I was still spelling out the workflow, which model to use, how much reasoning to give it and who should review the result. I wanted to automate those choices, make the work faster and better, and keep the cost of choosing close to zero.

I wanted it to learn from the outcomes. I think of it as tuning the harness. Models come and go. I want to keep the skills, the memory and the experience that make the next choice better. That’s why I’ve tried to make each part replaceable.

That’s what excites me about Persistent mode. In my experience, it’s a much stronger orchestrator than executor. I want the lead conversation to hold the goal and decide **what to tackle next**. MAF figures out **how to get it done**.

The idea is to move the individual routing decisions, execution details and review rounds out of the lead’s context. I want it to get the findings it needs to keep going. My goal is to finish the work faster with less supervision.

</details>

### Why Ultra Cook?

The name started as a joke. I’d seen the xQc *“Start mega cooking”* meme, and I’m a big fan of Ultra reasoning mode. In the middle of working on the latest version of MAF, I typed this in the chat…

> Mega cooking isn't enough.<br>
> **We need ultra cookin'.**

You’re looking at the result.

I spent all three months yelling at the agents just like before, trying to get them to do their jobs.

Now I can just type **“ultra cook”**.

## Give your agent one link

Copy this into the chat where you want to use Ultra Cook.

```text
Set up Ultra Cook in this project. Use my native Codex workers first.
Ask only for missing decisions, then show me one verified example.
https://github.com/lyonixjciskng/UltraCook/blob/main/START_HERE.md
```

The [`/ultracook` skill](skills/ultracook/SKILL.md) works with the native subagents your Codex session can use. The [installer](tools/install_skill.py) previews the two core files. Add `--with-ui` for the optional [interface guide](skills/ultracook-ui/SKILL.md). [Check or upgrade an installation](START_HERE.md).

| What you want | Where to start |
| --- | --- |
| Use the command in your project | [Install and try it with two native workers](START_HERE.md) |
| Run a local example without a model account | [Try the Python core](docs/maf13.md) |
| Connect a durable queue and completion events | [Persistent Ultra Cook](docs/persistent.md) |

## Ultra Cook 13.3 · One goal, a different mode at each step

Start ordinary work once with `Matrix.submit`. While the team works, the lead can check a different part of the task. Call `join()` when you need the evidence. A short comparison can share one pass over the inputs. A separate recount checks the result before independent review.

In 13.3, explicit checklists in English and Russian become individual checks. If a role repeats the same finding and defect, the graph offers a different executor or returns the problem to the lead. A follow-up can use a prior answer only when the host verifies its source and allows that transfer. [How ordinary runs work](docs/ordinary.md) · [Что изменилось по-русски](docs/ordinary.ru.md)

Ultra Cook now makes a fresh choice before each eligible step. A team can investigate a problem in parallel, a single specialist can draft a fix, and a structured check can catch an omission. The lead keeps the goal and owns the final change.

| Mode | How it works |
| --- | --- |
| **Freehand** | A worker proposes one isolated shell command at a time. It can rewrite its working notes between calls. |
| **Guided** | One worker receives the goal, checks, admitted sources and previous finding. |
| **Structured** | The worker returns an observation for every check. A missing observation stops the sequence. |
| **Swarm** | The team graph assigns independent roles, reviews their work and reruns the branch that needs repair. |

From a fresh virtual environment in the repository root, try the local example.

```sh
python -m pip install .
python -m maf13
python -m maf13 --ordinary
python -m maf13 --persistent
python -m maf13 --mismatch
```

The last command substitutes a different rule ID while keeping the counts equal. Exit code 2 is expected. All examples run without model calls.

[Connect the stage selector, Freehand and Persistent](docs/maf13.md) · [Agent instructions](AGENTS.md) · [Test cases](tests/test_maf13.py)

Ultra Cook tracks **which sources reached each worker**, how many tokens a step used and which requirements are still open. The selector considers quality before cost and keeps missing measurements unknown. [Release notes](CHANGELOG.md) · [API guide](docs/maf13.md) · [Nine Rust modules](rust/README.md)

## What ships here

Ultra Cook is the portable core of MAF 13.3, a modular system for Codex. The diagram shows the full workflow. For each step the matrix considers **who should act, what they need to see and how the work will be checked**. It can leave a simple job with the lead or split a larger job across specialists.

[Русский](README.ru.md) · [Twelve milestones](docs/history.md) · [Field notes](docs/field-notes.md) · [Connect a host](docs/host.md) · [Contributing](CONTRIBUTING.md) · [MIT](LICENSE)

![The matrix selects a workflow, team, model, reasoning effort, context, skills, tools, checks and review. Prior outcomes inform future choices.](docs/matrix.svg)

The [portable graph](src/maf11/graph.py) chooses roles, model and reasoning profiles, inputs, skills, tools and corrective actions from the options the host allows. For example, a source check can start with documents. A correction can prioritize the earlier finding and the requested fix. The [host](docs/host.md) connects actual workers, supplies the workflow and enforces independent acceptance.

The [memory module](src/maf11/memory.py) records how choices worked out on comparable tasks. A selector can use that evidence next time without retraining the model.

## Persistent Ultra Cook

The lead keeps the goal. The matrix decides how to execute one step. The lead sleeps while the worker runs. A completion event wakes the lead, and Jev recommends whether to continue, recheck, improve or send the result for independent review.

![MAF 13.2 host. The queue reserves a step, the matrix selects workers, and a completion event wakes the lead to check the result.](docs/persistent-overview.svg)

![Persistent Ultra Cook. The lead reserves a step, waits for a result, verifies it and either continues or requests an independent final review.](docs/persistent.svg)

For example, one worker might compare the number of rules in two catalogs. Another finds that a rule was replaced even though the counts match. The lead keeps the valid count and sends the membership discrepancy back for correction.

**What ships here.** The [Persistent board](src/maf13/board.py) tracks coverage, waits for events, checks recovery evidence and [recommends a next step](src/maf13/progress.py). Your host supplies worker access, observation and independent review. Jev is optional. [Try the local example](docs/persistent.md).

## What the skill does

- **`/ultracook`** picks up the unfinished task in the current conversation. If the goal is ambiguous, the agent asks one question.
- **`/ultracook` followed by a task** gives Codex the assignment directly. For independent work it requests native subagents in parallel, checks their returns and integrates the result. A simple task can stay with the lead.
- **With a connected Persistent host**, the lead tracks requirements across steps and waits for each result. A suggestion to finish still needs verification. If the host is missing, the agent tells you what is available.

In the desktop app select **Ultra Cook** from the slash menu. You can also mention **`$ultracook`** explicitly. [Read the skill](skills/ultracook/SKILL.md) · [Set up a project](START_HERE.md) · [Agent instructions](AGENTS.md)

## What happens on a real task

In one [maintenance trial](docs/field-notes.md), two specialists checked the reasoning and the sources behind a dated claim. The source check passed. The logic check missed a detail. The lead sent just that branch back, kept the source finding and delivered the corrected answer for separate review.

The [team graph](src/maf11/graph.py), [choice history](src/maf11/memory.py), [journal](src/maf11/journal.py) and [verification bridge](src/maf11/rc_bridge.py) are included here. The maintainer's live Codex sessions, Jev routing service and private project history stay on the host. You can connect your own selector, worker and memory store.

## Run the Rust modules with Python

The [Rust workspace](rust/README.md) contains nine local tools. Python coordinates the team. Rust handles versioned memory, routing, context assembly, experiments and validation. Installing the Python package alone leaves the native tools unbuilt.

Use a fresh virtual environment that meets the [Python requirement](pyproject.toml) and a current stable Rust toolchain. Run the following from the repository root.

```sh
python -m pip install .
cargo build --manifest-path rust/Cargo.toml --workspace --locked
python examples/native_review.py
```

A cinema updates its fallback player from 2 to 3. Rust memory retrieves the new revision. The router checks the selected source. The context builder verifies the bytes before the Python graph compares the quote with the original line. Run `python examples/native_review.py --stale` to substitute the old file. The expected result is `source_sha_mismatch` and exit code 2. Both runs use local fixtures.

## Technology & acknowledgements

Ultra Cook connects step-by-step routing, replaceable worker and memory interfaces, targeted corrections and artifact verification. The following projects shaped different parts of that work.

| Project | Where it contributed |
| --- | --- |
| [Microsoft FreeHand](https://github.com/microsoft/FreeHand) | Inspired the single-shell loop, editable notes and usage meter. [Our implementation](src/maf12/freehand.py) keeps the task and checks separate from the editable notes. |
| [Microsoft Agent Framework](https://github.com/microsoft/agent-framework) | The first local integration used its Python SDK for agent workflows. This edition runs the [Ultra Cook graph](src/maf11/graph.py). |
| [Harness² · Google Research](https://github.com/google-research/harness2) | Inspired the comparison of candidate workflows against a baseline. Our [Rust experiment runner](rust/experiments/src/main.rs) tests a change and exercises rollback on local fixtures. |
| [Elephant-Goldfish Model · Google](https://github.com/google/elephant-goldfish-model) | Informed the development practice of pairing a lead that retains context with a fresh reviewer. |
| [Semantica](https://github.com/semantica-agi/semantica) | An early memory pilot used it to represent decisions and their sources as a graph. The [bundled memory tool](rust/memory/src/main.rs) runs locally in Rust. |
| [LangGraph](https://github.com/langchain-ai/langgraph) | Used in separate worker and checkpoint experiments. |
| [Jev · TypeSafe](https://openrouter.ai/typesafe) | A decision model used by the maintainer’s host. The open graph accepts a [selector callback](docs/host.md). |
| [AIOPS-100](src/aiops100/closeout.py) | Bundled verification code and bilingual procedures. The [bridge](src/maf11/rc_bridge.py) ties the task, artifact and review to one revision. |

The local examples use the bundled AIOPS-100 code and require no hosted model or external orchestration service. See the [Python dependencies](pyproject.toml), [Rust lockfile](rust/Cargo.lock) and [license notices](LICENSE).

## 01 · Run the underlying MAF 11 team graph

From the repository root in a fresh Python 3.12+ virtual environment, install the package. The examples use local Python workers and need no API key.

```sh
python -m pip install .
python -m maf11
```

The first AIOPS-100 catalog contained **58** rules. Version 1.1 added **4**. A release note that still says “58” can pass a check against the old list. The example runs two local counters against the bundled English and Russian catalogs and deliberately gives one the old filter.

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

## 02 · Resume a review in another process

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

## What a maintainer controls

- **[Team graph](src/maf11/graph.py)** chooses roles, routes context and collects structured findings. It allows up to two correction rounds. A lost response stops automatic reissue.
- **[Project history](src/maf11/memory.py)** compares assessed choices for the same project and task family. The [stores](src/maf11/storage.py) support memory and SQLite. A corrected result retains the original defect.
- **[AIOPS-100 bridge](src/maf11/rc_bridge.py)** freezes the contract before work starts. A changed artifact, mismatched revision or stale review fails [verification](src/aiops100/closeout.py). The host supplies the trusted hashes and enforces separate reviewer identities.

## What we have tested

In [two real tasks](docs/field-notes.md), the maintainer's Codex host reran just the logic check in one case and returned restricted evidence to the lead in the other. A separate reviewer accepted both final outputs. Those trials covered the team graph. A later host trial completed one live Persistent assignment and separate reviews of the child and parent. Recovery from arbitrary outages is still an open test.

The [development history](docs/history.md) covers twelve local milestones, including two incomplete snapshots and a rollback.

The portable distribution includes stage routing, the graph, storage, verification CLI, English and Russian procedures, and [the offline example](src/maf11/__main__.py). The example uses deterministic Python functions. Model names in its trace show routing choices. A live Codex host provides its own authorized callbacks, permissions and reviewer. Machine configuration, private history and provider credentials stay outside this repository.

## Use it in maintenance

```sh
aiops validate-bundle
aiops list --kind SOP
aiops show QRH-011 --lang en
aiops init sample-project --lang en --dry-run
python -m unittest discover -s tests -v
```

Both languages ship with 62 rules, 10 standard procedures, 13 recovery guides, 5 checklists and 5 skills. See the [English integration guide](docs/guide.en.md), [Russian guide](docs/guide.ru.md) and [review protocol](docs/closeout.en.md).

**Maintainer** · [@lyonixjciskng](https://github.com/lyonixjciskng) · [Release history](CHANGELOG.md) · [Security](SECURITY.md)
## Next research step

Can a live agent load a skill only when needed and release its instructions once the step is complete? The goal is to preserve the user’s constraints and verified findings while minimizing the instructions carried into each new step. A separate [local experiment](docs/context.md) compares input shapes. Whether this works inside a running Codex conversation, and how it affects quality and token use, remains open.

<p align="right"><sub>* Built without Claude</sub></p>
