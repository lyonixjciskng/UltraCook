# CHK-002 — Release gate

Version: 1.0.0 · Status: ACTIVE

## Applicability

Before deployment and before release completion.

## Mode

Challenge–Response

## Checks

- [ ] Authorized target and exact release version confirmed.
- [ ] Required CI/test/security gates passed for the release artifact.
- [ ] Recovery plan and monitoring available; required independent review recorded.
- [ ] After deployment: version, health and critical flows verified.

## Exit criteria

Record PASS, FAIL, NOT RUN or N/A with evidence or a reason for each item. An applicable FAIL or NOT RUN prevents COMPLETE. If independent review is required, self-review cannot substitute.
