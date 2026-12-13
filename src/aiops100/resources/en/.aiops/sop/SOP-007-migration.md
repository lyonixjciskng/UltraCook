# SOP-007 — Data or schema migration

Version: 1.0.0 · Status: ACTIVE

## Applicability

A schema/data migration is requested.

## Objective

Preserve data integrity while transitioning schema or data.

## Preconditions

Verify environment identity, authorization, backup/restore strategy and expected impact.

## Procedure

1. MUST Inspect current schema, affected data, clients and invariants.
2. MUST Prepare migration and validation; define recovery or forward-fix strategy.
3. MUST Rehearse in a representative non-production environment with safe data.
4. MUST Before production, obtain required authorization and use CHK-004.
5. MUST Execute only in the authorized environment; verify integrity and application compatibility.

## Decision gates

Do not pass a required gate without its evidence. If a gate is unavailable, follow the relevant QRH; report the affected criterion.

## Recovery

QRH-004, QRH-011, QRH-007

## Exit criteria

Migration and integrity verified; unresolved risks escalated.

## Evidence

Environment, authorization record, rehearsal, counts/invariants, recovery status.
