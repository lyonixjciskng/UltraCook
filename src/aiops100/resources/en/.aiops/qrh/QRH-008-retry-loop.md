# QRH-008 — Repeated failure loop

Version: 1.0.0 · Status: ACTIVE

## Applicability

Two identical failed attempts without new evidence, or explicit budget exhausted.

## Immediate actions

MUST Stop identical retries; preserve diagnostic state.

## Procedure

1. MUST Compare error signatures and identify unchanged assumptions.
2. MUST Select a different diagnostic strategy that can produce new evidence.
3. MUST If no meaningful next action remains, checkpoint and report the blocker.

## Exit criteria

New evidence enables progress or work is blocked.

## Evidence

Attempts, error signatures, changed strategy, remaining blocker.
