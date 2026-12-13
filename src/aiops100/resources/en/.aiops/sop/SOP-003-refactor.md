# SOP-003 — Behavior-preserving refactor

Version: 1.0.0 · Status: ACTIVE

## Applicability

Requested internal restructuring.

## Objective

Improve maintainability without unintended contract changes.

## Preconditions

Identify public contracts, callers and baseline checks.

## Procedure

1. MUST Record baseline tests and existing failures before changes.
2. MUST Define invariants; seek authorization for contract or scope expansion.
3. MUST Make small coherent changes; keep behavior changes separate.
4. MUST Run regression and compatibility checks; inspect diff for unrelated edits.

## Decision gates

Do not pass a required gate without its evidence. If a gate is unavailable, follow the relevant QRH; report the affected criterion.

## Recovery

QRH-001, QRH-010

## Exit criteria

Invariants verified; any authorized behavior changes documented.

## Evidence

Baseline and final checks, invariant list, diff summary.
