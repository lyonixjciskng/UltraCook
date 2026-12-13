# SOP-002 — Bug investigation and repair

Version: 1.1.0 · Status: ACTIVE

## Applicability

Reported or observed defect.

## Objective

Correct the cause, not merely the symptom.

## Preconditions

Obtain expected behavior, observed behavior and relevant access.

## Procedure

1. MUST Reproduce the defect when feasible. Record exact conditions and baseline.
2. MUST Collect logs and trace the affected path; redact sensitive data.
3. MUST Form a falsifiable hypothesis and test it against evidence.
4. MUST Add a regression test when feasible; confirm it fails for the expected reason before the fix.
5. MUST Fix the cause. Run the original scenario, regression checks and relevant surrounding tests.

## Decision gates

A repair keeps the task ID and acceptance criteria. Changed output advances the revision and invalidates earlier PASS. Preserve the prior accepted result until the revised result is independently verified when required.

Do not pass a required gate without its evidence. If a gate is unavailable, follow the relevant QRH; report the affected criterion.

## Recovery

QRH-001, QRH-008

## Exit criteria

Original defect no longer occurs under verified conditions; unresolved reproduction limits disclosed.

## Evidence

Baseline, reproduction, root cause evidence, before/after checks.
