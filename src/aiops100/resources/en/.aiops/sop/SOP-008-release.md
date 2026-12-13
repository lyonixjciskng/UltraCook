# SOP-008 — Release and deployment

Version: 1.1.0 · Status: ACTIVE

## Applicability

An authorized release or deployment is requested.

## Objective

Deploy the intended version to the authorized environment and verify it.

## Preconditions

Verify target, release identity, approval, monitoring and recovery plan.

## Procedure

1. MUST Run required build, test and security gates; record artifact identity.
2. MUST Apply CHK-002; confirm deployment permissions and target.
3. MUST Deploy through the approved release mechanism. Do not repeat ambiguous operations blindly.
4. MUST Check deployed version, health and representative user flows; compare to baseline.

## Decision gates

A staged file or installer PASS is not active deployment. Verify the authorized target, active version, a normal client action and rollback readback; if unable, report the exact narrower result without inventing activation.

Do not pass a required gate without its evidence. If a gate is unavailable, follow the relevant QRH; report the affected criterion.

## Recovery

QRH-007, QRH-011, QRH-004

## Exit criteria

Target version and health verified; failure invokes recovery.

## Evidence

Version, environment, approvals, CI and post-deploy observations.
