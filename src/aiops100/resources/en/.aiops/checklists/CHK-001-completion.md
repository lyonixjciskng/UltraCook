# CHK-001 — Definition of Done

Version: 1.1.0 · Status: ACTIVE

## Applicability

Before declaring a task complete.

## Mode

Do–Verify

## Checks

- [ ] The inspected artifact is exactly the expected output, not a plan or description. Required independent acceptance is bound to this task ID, current revision, original criteria and artifact hashes. A legacy structural PASS does not authenticate evidence.

- [ ] All mandatory acceptance criteria mapped to observed evidence.
- [ ] Final diff/output reviewed; unrelated changes preserved.
- [ ] Required checks run; failures and NOT RUN explicitly reported.
- [ ] No undisclosed mock, placeholder, missing artifact or missing functionality.
- [ ] Documentation, limits, assumptions and delivery location reported.

## Exit criteria

Record PASS, FAIL, NOT RUN or N/A with evidence or a reason for each item. An applicable FAIL or NOT RUN prevents COMPLETE. If independent review is required, self-review cannot substitute.
