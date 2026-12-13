# Research prototype · Which context belongs in the next step?

This optional experiment explores a future direction for the matrix. After installing the package, run `python -m maf11.context` for the comparison or `python examples/context_report.py report.html` to create a local report. This runs outside a live Codex session.

The experiment uses the [English](../src/aiops100/resources/en/.aiops/rules.json) and [Russian](../src/aiops100/resources/ru/.aiops/rules.json) catalogs and asks for the IDs introduced in version 1.1.0. It compares records for equality by ID and version across languages. It does not judge the translations.

## Inspect the boundary

```sh
python -m maf11.context --mode learned --show
python -m maf11.context --mode counts
python -m maf11.context --mode learned --mismatch
```

The first command prints the two input objects. The others should exit with code 2. Sending just the counts loses the identifiers. Changing one identifier keeps the counts equal but breaks the match. Both failures stop before handover.

The [packet builder](../src/maf11/context.py) creates a new object for each step. The host chooses the stage. Verification gets the actual text of the bundled verification skill. Handover gets the handover skill instead. It retains the goal, constraints, count, new IDs and a SHA-256 digest of the complete source data. The host checks that digest and recomputes the expected result before handover. The catalogs remain available to the host if another step needs them.

## What changes with experience

With no observations the selector uses full records. To calibrate it, the demo first checks the older 1.0.0 subset three ways. Complete records and ID/version pairs preserve the answer. Counts alone fail. Each result enters an isolated in-memory store. The existing [History](../src/maf11/memory.py) component compares outcomes within the same project and task family. The smaller input wins a tie. The selector then faces the complete catalog, including four added rules.

This is local calibration on a single task family. It uses no private project history, remote selector or API call. The calibration itself costs local CPU time. The byte totals cover the two downstream inputs, excluding calibration, outputs and the host's data reads. The displayed JSON is indented for reading. Measurements use compact sorted JSON in UTF-8.

## Where the matrix fits

| Component | Portable implementation | What a live integration supplies |
| --- | --- | --- |
| Lead | [Bounded team graph](../src/maf11/graph.py) | Goal, task boundaries and authorized actions |
| Choices | A selector callback takes available options | A deterministic policy or a decision model such as Jev |
| Experience | [Memory or SQLite](../src/maf11/storage.py) | Project scope and evidence of assessed outcomes |
| Step input | Role-specific skill and data selection in this experiment | Permitted sources and a new request boundary |
| Execution | Local Python callbacks | Actual model, tool and skill execution |
| Review | [AIOPS-100 bridge](../src/maf11/rc_bridge.py) | A separately authorized reviewer and trusted evidence |

The demo supplies skill text but Python evaluates the data. A smaller host-controlled request does not establish that a live model will answer equally well. A long-running conversation can retain earlier messages. This experiment does not attempt to alter system instructions, erase past events, control server-side caching or measure billing.

A useful live comparison would hold model, tools and task constant, randomize input strategies, and track correct answers, missed constraints, retries, billed tokens and elapsed time. The [regression tests](../tests/test_context.py) cover loss of evidence, out-of-date sources and scope isolation.
