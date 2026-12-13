# QRH-011 — Ambiguous external operation

Version: 1.1.0 · Status: ACTIVE

## Applicability

External side-effecting operation times out or has unknown result.

## Immediate actions

MUST Do not retry until prior outcome is established or duplication is safely prevented.

## Procedure

Look up the original operation and exact claim/receipt. KEEP and identical replay read the existing state without allocating, writing, or launching again. A timeout, missing reply, process restart or expired lease does not prove the action never happened. If the runtime cannot prove no external effect or enforce the existing authorized idempotency key, leave UNKNOWN and do not retry.

1. MUST Record operation ID, target and available response, without sensitive values.
2. MUST Query authorized status or use an existing idempotency mechanism; distinguish pending, failed, completed and unknown.
3. MUST Retry only if authorized and demonstrably safe; otherwise report unknown and escalate.

## Exit criteria

Outcome verified or unresolved operation explicitly marked unknown.

## Evidence

Operation reference, status evidence and retry decision.
