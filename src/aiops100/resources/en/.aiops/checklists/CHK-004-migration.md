# CHK-004 — Migration gate

Version: 1.0.0 · Status: ACTIVE

## Applicability

Before executing a data/schema migration.

## Mode

Read–Do

## Checks

- [ ] Confirm environment, scope and required authorization.
- [ ] Confirm appropriate backup and tested restoration/forward-fix strategy.
- [ ] Rehearse using safe representative data; verify invariants.
- [ ] Execute only authorized migration; verify schema, data and clients.

## Exit criteria

Record PASS, FAIL, NOT RUN or N/A with evidence or a reason for each item. An applicable FAIL or NOT RUN prevents COMPLETE. If independent review is required, self-review cannot substitute.
