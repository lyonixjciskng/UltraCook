# What the maintainer tested

On 13 December 2026 the maintainer's Codex host ran a controlled example and two previously encountered tasks on the same MAF 11 build. It requested GPT-6.3 Astra for the lead. The observed specialist and branch-review slots used GPT-6.2 Sol at medium effort. Each run had overlapping specialist activity. The lead read the team report in all three runs.

| Case | What the graph observed | How the work finished |
| --- | --- | --- |
| Frame-count comparison, controlled example | The reviewer flagged missing support in the test branch. Only that branch ran again. The structure branch ran once. | A second check cleared the branch. The lead delivered the result. |
| Source verification | One finding could be reviewed only for structure. | The graph returned the content check to the lead. |
| Evidence selection | One finding had restricted coverage. Another was blocked. | The graph returned both issues to the lead. |

The host recorded separate final reviews for these three outputs. In each case the final answer's SHA-256 matched the accepted artifact. Earlier iterations also produced a blocked run and an unverified run. These are engineering observations from one installation. We have no public adoption statistics or comparative model benchmark to report.

## Reproduce the mechanisms

- Run `python -m maf11 --case repair` to inspect targeted correction with the bundled catalogs.
- Run `python -m maf11 --case timeout` to observe the stop condition. Exit code 2 is expected.
- See [the partial-coverage test](../tests/test_harness.py) for a perfect score that still cannot authorize a content review.
- See [the closeout tests](../tests/test_upgrade.py) for a file edited after review and a receipt for a different revision.

The reproducible examples use local functions. The controlled host trials used separate Codex sessions. Raw prompts, branch drafts and reviewer records remain private. These observations come from the December 13 trial build. The portable package has its own test suite and includes subsequent graph revisions.
