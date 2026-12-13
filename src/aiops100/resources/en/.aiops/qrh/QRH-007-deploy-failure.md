# QRH-007 — Deployment failure

Version: 1.0.0 · Status: ACTIVE

## Applicability

Deployment or post-release health check fails.

## Immediate actions

MUST Stop additional rollout; verify target and current version; do not blindly retry.

## Procedure

1. MUST Collect release logs and health signals without credentials.
2. MUST Determine blast radius and activate the approved rollback/forward-fix plan within authority.
3. MUST Verify health, version, and data integrity after recovery; escalate if restoration is not confirmed.

## Exit criteria

Healthy state verified or incident explicitly escalated.

## Evidence

Target, incident impact, recovery steps and health evidence.
