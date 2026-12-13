# CHK-003 — Security review

Version: 1.0.0 · Status: ACTIVE

## Applicability

When changing authentication, sensitive data, dependencies or external integrations.

## Mode

Do–Verify

## Checks

- [ ] Access scope and trust boundaries reviewed.
- [ ] Input validation, authorization and error paths checked where applicable.
- [ ] Secrets excluded from code, logs, evidence and output.
- [ ] External effects and dependency provenance assessed; required checks recorded.

## Exit criteria

Record PASS, FAIL, NOT RUN or N/A with evidence or a reason for each item. An applicable FAIL or NOT RUN prevents COMPLETE. If independent review is required, self-review cannot substitute.
