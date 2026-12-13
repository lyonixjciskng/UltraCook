# QRH-009 — Secret or data exposure

Version: 1.0.0 · Status: ACTIVE

## Applicability

A credential or sensitive disclosure is suspected.

## Immediate actions

MUST Stop further disclosure; do not reproduce the secret in output or logs.

## Procedure

1. MUST Identify affected location and exposure scope using redacted references.
2. MUST Notify authorized owner through a safe channel; recommend appropriate revocation/rotation.
3. MUST Perform containment only within authorization; verify remediation without exposing values.

## Exit criteria

Exposure contained and remediation verified, or incident escalated.

## Evidence

Redacted incident description and remediation status.
