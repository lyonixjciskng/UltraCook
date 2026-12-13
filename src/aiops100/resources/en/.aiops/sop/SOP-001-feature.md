# SOP-001 — Feature implementation

Version: 1.1.0 · Status: ACTIVE

## Applicability

A requested new feature or behavior.

## Objective

Implement the approved behavior with compatible interfaces.

## Preconditions

Read applicable instructions; identify target users, boundaries and acceptance criteria.

## Procedure

1. MUST Inspect existing components and relevant tests; identify reuse opportunities.
2. MUST Define testable acceptance criteria, including relevant failure paths and compatibility.
3. MUST Select the smallest maintainable design. Escalate material product ambiguity.
4. MUST Implement complete behavior in scope. Add or update regression tests.
5. MUST Run focused tests, then relevant integration or user-flow checks. Review the diff.

## Decision gates

Freeze the original required outputs and checks before building. For delegated work, assign implementation and independent acceptance separately. Do not equate compilation or a description with the requested deliverable.

Do not pass a required gate without its evidence. If a gate is unavailable, follow the relevant QRH; report the affected criterion.

## Recovery

QRH-001, QRH-012

## Exit criteria

All mandatory criteria verified; existing behavior preserved.

## Evidence

Criteria-to-evidence mapping, changed files, check results.
