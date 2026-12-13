# QRH-001 — Test failure

Version: 1.0.0 · Status: ACTIVE

## Applicability

A required check fails.

## Immediate actions

MUST Preserve failure output; do not mark PASS or disable the check.

## Procedure

1. MUST Identify the failing assertion, command, environment and expected result.
2. MUST Distinguish pre-existing failures from introduced failures using safe baseline evidence.
3. MUST Test a root-cause hypothesis, fix the cause in scope, rerun relevant checks.

## Exit criteria

PASS observed or failure classified with blocker.

## Evidence

Command, output summary, baseline comparison, rerun result.
