# How Ultra Cook grew out of a failed run

On 17 November 2026, an external operation ended with an unknown outcome. Repeating it could have done the work twice. That failure shaped a question we still test today. **When the lead comes back, how does it know what already ran?**

Three days later the local harness passed all 31 checks in its test report. Live inference remained unavailable. That distinction now shows up in the graph. A score for structure alone cannot approve a branch whose content the reviewer could not inspect.

The first integration used Microsoft Agent Framework. The portable implementation now runs its own Python graph. These are milestones reconstructed from local manifests and maintenance notes. The public Git history starts with the portable extraction.

## From a project trial to a persistent lead

| Stage | Change or observation | Matched code files | Inventory Δ |
| --- | --- | ---: | ---: |
| **Base** | **One way in.** The first inventory pins the project dispatcher, execution code and checks. It has no V1 tag. | 64 / 64 | — |
| **V2** | **A result can come back.** A separate acceptance module appears. A reviewer can return a specific result for correction. | 61 / 65 | 1 / 3 / 0 |
| **V3** | **A trial that stalled.** Two slow starts produced no worker results. The trial was rolled back and the startup path became the next target. | 64 / 65 | 0 / 4 / 0 |
| **V4** | **Load on demand.** The task entry changed to defer SDK loading. The pilot also checked invalid selection fields. | 65 / 65 | 0 / 2 / 0 |
| **V5** | **What did the worker read?.** The only changed file in the inventory was the acceptance module. It checks which reads produced the evidence. | 65 / 65 | 0 / 1 / 0 |
| **V6** | **Preserve the first attempt.** The execution module gained a correction path that keeps earlier evidence intact. | 65 / 65 | 0 / 1 / 0 |
| **V7** | **Recover the same task.** A supervised revision path recovered a result after a missed stop event. The project dispatcher was switched after review. | 65 / 65 | 0 / 1 / 0 |
| **MAF 8** | **Across projects.** A shared dispatcher routes existing task IDs back to their original readers. Its base digest points to V7. | 24 / 24 | — |
| **MAF 9** | **Track each decision.** The shared package gained a task ledger, a plan and an experience adapter. The manifest now tracks a smaller set of components. | 16 / 16 | 5 / 7 / 16 |
| **MAF 10** | **Choose at each step.** The matrix weighs workflow, tools and workers using comparable outcomes. A routing recommendation still needs execution evidence. | 27 / 27 | 12 / 6 / 0 |
| **MAF 11** | **Repair one branch.** Specialists work in parallel. Review can return just one branch. The lead integrates the result and a separate reviewer checks it. | 35 / 35 | 8 / 6 / 0 |
| **11 + Persistent** | **Remember what ran.** A long-running lead assigns one step at a time. An unknown outcome blocks automatic reissue. The portable example demonstrates recovery at the callback level. | 44 / 44 | 9 / 5 / 0 |

## Reading the evidence

- The first row is the unnumbered baseline. V2 through V7 are local candidates. Several were rolled back. MAF 8 through 11 and the Persistent extension use a different packaging layout.
- **Matched code files** counts SHA-256 matches against local Python, PowerShell, MJS and Rust source entries outside hidden and dependency folders. A gap means that exact source was unavailable in the inspected locations.
- **Inventory Δ** is added / changed / removed paths across the full file lists. A change of packaging resets the comparison. Counts say nothing about quality or lines of code.
- Each of the five later manifests records its predecessor digest back to V7. The [sanitized index](history.json) reports local measurements. Private source trees and trial records stay with the maintainer. These measurements do not establish adoption or an independent audit.

## MAF 12 · routing the work one step at a time

The next release added [four execution modes and a persistent queue](maf12.md). Earlier snapshots in the table cover the development of MAF 11. The native extension and stage runner have a separate, public Git history.

## Check the idea yourself

Run the [examples](../README.md) or inspect the [process-exit regression test](../tests/test_journal.py). The [field notes](field-notes.md) describe two live maintenance trials and what they did and did not verify.

The portable [context experiment](context.md) compares four ways to prepare inputs for two successive stages. A live evaluation of skill selection and task quality is a separate milestone.
