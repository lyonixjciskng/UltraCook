# SOP-006 — Dependency change

Version: 1.0.0 · Status: ACTIVE

## Applicability

Add, remove or update a dependency.

## Objective

Make a necessary, compatible and reviewable dependency change.

## Preconditions

Identify current lockfiles, platform, licensing and dependency policies.

## Procedure

1. MUST Check whether existing tools already satisfy the requirement.
2. MUST Review upstream compatibility, provenance, license and known security concerns.
3. MUST Change only necessary manifests and lockfiles using approved package tooling.
4. MUST Verify installation/build and relevant tests; inspect transitive changes.

## Decision gates

Do not pass a required gate without its evidence. If a gate is unavailable, follow the relevant QRH; report the affected criterion.

## Recovery

QRH-001, QRH-002, QRH-013

## Exit criteria

Dependency rationale and compatibility evidence recorded.

## Evidence

Version changes, provenance, install and test results.
