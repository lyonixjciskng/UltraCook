# SOP-009 — Independent review

Version: 1.1.0 · Status: ACTIVE

## Applicability

Review of a change or delegated result.

## Objective

Identify substantive defects and verify acceptance evidence.

## Preconditions

Obtain task requirements, base/head diff and relevant instructions.

## Procedure

1. MUST Review scope, correctness, security, compatibility and test coverage.
2. MUST Reproduce suspected defects where feasible. Cite file/line and impact.
3. MUST Check evidence against actual criteria; distinguish defects from preferences.
4. MUST Classify findings and request correction of blocking issues. Do not claim independence if reviewing own work.

## Decision gates

Review the original contract and actual output bytes from the current revision. Freeze task ID, revision, criterion set, executor and artifact hashes. A separate reviewer produces an observation bound to those pins. A missing reviewer, FAIL, stale PASS or untrusted actor claim cannot pass. Record the defect and return it for same-ID repair; re-test the corrected revision independently.

Do not pass a required gate without its evidence. If a gate is unavailable, follow the relevant QRH; report the affected criterion.

## Recovery

QRH-001, QRH-012

## Exit criteria

Review decision, findings and remaining uncertainties recorded.

## Evidence

Diff identity, findings, reproduction and review disposition.
