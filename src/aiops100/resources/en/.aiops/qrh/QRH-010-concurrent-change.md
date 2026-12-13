# QRH-010 — Unexpected file change

Version: 1.0.0 · Status: ACTIVE

## Applicability

A file changed unexpectedly during work.

## Immediate actions

MUST Pause edits to affected paths; do not overwrite or revert them.

## Procedure

1. MUST Inspect status/diff and compare to the observed baseline.
2. MUST Determine overlap and reconcile only changes whose intent is clear.
3. MUST Coordinate ownership or escalate conflicting intent; retest after integration.

## Exit criteria

User changes preserved and safe integration confirmed.

## Evidence

Paths, observed changes, reconciliation and tests.
