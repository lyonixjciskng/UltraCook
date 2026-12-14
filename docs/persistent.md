# Persistent Ultra Cook

[Русский](persistent.ru.md) · [Agent setup](../START_HERE.md) · [Portable API](maf13.md)

The [matrix](matrix.svg) decides how to execute a step. Persistent decides **which result the project needs next** and keeps track of what has been verified.

![MAF 13.2 host. The queue reserves a step, the matrix selects workers, and a completion event wakes the lead to check the result.](persistent-overview.svg)

![The lead keeps the goal and waits while a worker runs. An event wakes the active call, the host rechecks evidence, and the lead continues or requests independent review.](persistent.svg)

## A worked example

Imagine two translations of a rule catalog. You need to know whether a release can ship.

1. The lead records the requirement that both catalogs contain exactly the same unique IDs. It reserves a comparison step before any work starts.
2. The matrix can assign a count to one worker and a membership check to another. While they run, the lead waits on the original call.
3. Both counters return 62. The second check finds a substituted ID. The host checks that each result belongs to this task and this revision.
4. The lead keeps the count and returns the discrepancy for correction. After rechecking the delivered catalogs, it submits the exact revision to an independent reviewer.

To reproduce the mismatch with the [local example](../src/maf13/__main__.py), use `python -m maf13 --mismatch` after installing the Python package. It reports `catalog_mismatch` and exits with code 2 before handoff. This tests the comparison. The example uses local functions and makes no live worker calls.

## What to connect

| Capability | Supplied here | Supplied by your host |
| --- | --- | --- |
| Native collaboration | [Skill instructions](../skills/ultracook/SKILL.md) for delegation, checking and integration | Available Codex subagents, allowed inputs and the actual worker sessions |
| Step selection | [Matrix](../src/maf13/stages.py), [routing](../src/maf12/routing.py) and [team graph](../src/maf11/graph.py) | Approved worker profiles, optional selector, tools and context |
| Durable handoff | [Board](../src/maf13/board.py) with reservations, dependencies and requirements linked to accepted steps | Private state directory, trusted identity, authorization, launch and observation callbacks |
| Waiting and recovery | The board can be reopened and queried by step key | A completion signal, a waiting host, evidence of interruption and recovery rules |
| Acceptance | [AIOPS-100 validation and closeout](closeout.en.md) | An independently authorized reviewer and trusted evidence for this revision |

Keep the portable API and your host’s commands separate. The Python package installs `maf13`, `maf12`, `maf11` and `aiops`. The maintainer’s `maf persist` command, Codex hooks, decision-provider account and machine-specific state are outside this distribution.

## What happens at a checkpoint

On the maintainer’s MAF 13.2 host, a worker publishes its outcome before the waiting call returns. Windows directory notifications wake the listener. It verifies the original assignment, step result and review evidence. A live call can wait without the model scheduling repeated status requests. An app that has been closed or a conversation stopped by its owner stays stopped.

For an eligible accepted step, a selector such as Jev can recommend a next action from a small permitted set. The host sends categories and options. A local rule handles abstention or unavailability.

| Advice | Lead action |
| --- | --- |
| `advance` | Select an uncovered requirement. |
| `inspect` | Check a specific uncertainty against the source. |
| `improve` | Address a demonstrated defect within the original goal. |
| `conclude` | Check all requirements and deliverables before requesting final review. |

**When a reply disappears**, look up the original job. A late result must pass the same checks. On the maintainer’s host, one recovery attempt is possible for a confirmed, interrupted read with verified absence of side effects. An unresolved effect blocks replay and completion. The portable Board leaves those determinations to the host.

## Check your integration

Start with the [Board contract](maf13.md) and its [tests](../tests/test_maf13.py). Run the following from the repository root in an environment with the core installed.

```sh
python -m unittest discover -s tests -p test_maf13.py -k Persistent -v
```

For a live integration, supply a harmless task and one check. Observe the actual worker once, resume by the same key, and confirm the result still matches. Test a lost reply using a disposable fixture. Verify that an unresolved action cannot be issued again, an altered result cannot close the job and independent review remains mandatory where required. Report each missing component explicitly.
