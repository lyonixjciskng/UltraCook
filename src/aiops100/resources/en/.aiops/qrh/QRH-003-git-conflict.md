# QRH-003 — Git conflict

Version: 1.0.0 · Status: ACTIVE

## Applicability

Merge/rebase conflict or divergent branch.

## Immediate actions

MUST Do not force-push, reset or discard unrelated changes.

## Procedure

1. MUST Inspect status, conflict markers, base and both sides of affected changes.
2. MUST Resolve only conflicts with understood intent; escalate incompatible product decisions.
3. MUST Review resolved diff, run affected tests, and continue only the authorized Git operation.

## Exit criteria

Conflicts resolved without loss, or preserved and escalated.

## Evidence

Branch state, affected paths, resolution and tests.
