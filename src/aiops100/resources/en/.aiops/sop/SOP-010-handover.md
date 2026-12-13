# SOP-010 — Task handover and continuation

Version: 1.1.0 · Status: ACTIVE

## Applicability

Task delegation, session boundary or partial completion.

## Objective

Enable continuation without redoing verified work.

## Preconditions

Identify owner, task ID, scope and current state.

## Procedure

1. MUST Record completed work, actual evidence and current changes; do not store credentials.
2. MUST Record outstanding criteria, risks, blockers and next concrete action.
3. MUST Specify branch/commit or other stable state reference and permissions.
4. MUST Receiver verifies current state before continuing; reconcile drift using QRH-006 or QRH-010.

## Decision gates

Do not pass a required gate without its evidence. If a gate is unavailable, follow the relevant QRH; report the affected criterion.

## Recovery

QRH-006, QRH-010

## Exit criteria

Handoff includes original task ID, revision, approved scope, artifact pins, executed versus pending work, verifier and next safe action. Unknown operations stay read-only during handoff; do not generate a new ID just to escape an unresolved state.

Receiver has enough evidence to resume safely.

## Evidence

Checkpoint, next action, evidence references, owner.
