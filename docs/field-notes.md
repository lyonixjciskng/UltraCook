# How the maintainer uses the harness

## MAF 12 · 14 December 2026

On the maintainer’s installation, a calculation requested in ordinary language went through Freehand, Guided and Structured before an independent review. The selector used the authorized fallback when the primary account had insufficient balance. A shell command ran inside a disposable Linux VM. A separate table check selected Swarm and sent one branch back twice. Those are behavior checks on individual tasks, not comparative performance measurements.

A Persistent lead assigned a calculation to an ordinary worker, read the checked result and closed the queue. The parent and child had separate reviews. A fully read-only coordinator could not write the queue lock. The successful run used the existing profile with journal write access.

The public [stage runner](maf12.md) uses host callbacks. The included CLI exercises local catalog data. It does not configure a live account.

## MAF 11 · original trials

The maintainer ran two previously encountered tasks on the same MAF 11 build in Codex on 13 December 2026. The host requested GPT-6.3 Astra for the lead. The observed specialist and branch-review slots used GPT-6.2 Sol at medium effort. The lead read the team report in both runs.

## What happened when the reviewer found a gap

| Observation | Check a conclusion against dated sources | Select evidence from a collection |
| --- | --- | --- |
| First pass | Logic and sources ran in parallel | Sources and tests ran in parallel |
| Time both specialists were active | 15.0 seconds | 12.5 seconds |
| Branch review | The logic branch missed a detail. The source check passed. | One branch was blocked. The reviewer could see only a structural summary of the other. |
| Next action | Rerun logic once, then check both findings again | Return the unresolved checks to the lead |
| Specialist and branch-review sessions | 5 | 3 |
| Final output | Accepted after separate review | Accepted after separate review |

The overlap is the intersection of observed execution intervals. It does not measure time saved. The host matched the SHA-256 of each delivered answer to its separately reviewed artifact. All eight specialist and branch-review sessions were archived. The session counts exclude the lead and the final reviewer.

## When a team is unnecessary

A short arithmetic task stayed with the lead and passed final review. A protected task stayed local and skipped both team dispatch and the external reviewer. Its status remained `unverified` because no independent reviewer had seen the content.

Earlier trial builds also produced blocked and unverified outcomes. These observations describe one installation. We have no public adoption statistics or comparative model benchmark to report.

## Reproduce the mechanisms

- Run `python -m maf11 --case repair` to inspect targeted correction with the bundled catalogs.
- Run `python -m maf11 --case timeout` to observe the stop condition. Exit code 2 is expected.
- See [the partial-coverage test](../tests/test_harness.py) for a perfect score that still cannot authorize a content review.
- See [the closeout tests](../tests/test_upgrade.py) for a file edited after review and a receipt for a different revision.

The reproducible examples use local functions. The host trials used separate Codex sessions. Raw prompts, drafts, credentials and reviewer records remain private. The portable package has its own test suite.
