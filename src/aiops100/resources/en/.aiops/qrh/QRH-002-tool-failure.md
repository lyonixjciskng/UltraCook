# QRH-002 — Tool unavailable

Version: 1.1.0 · Status: ACTIVE

## Applicability

Tool errors, missing capability or unavailable service.

## Immediate actions

MUST Stop relying on unavailable capability; preserve work.

## Procedure

Do not simulate an unavailable required tool and call it the real path. Use a manual fallback only if the task contract authorizes it and equivalent evidence can be observed. Otherwise mark that criterion BLOCKED and continue independent work.

1. MUST Read error details; distinguish authorization, configuration, network and capability limits.
2. MUST For transient errors, retry only within a bounded safe policy.
3. MUST Use an authorized alternative with equivalent evidence, or classify blocked checks.

## Exit criteria

Capability restored or affected work marked blocked/unverified.

## Evidence

Tool, actual error, attempted alternative and residual limitation.
