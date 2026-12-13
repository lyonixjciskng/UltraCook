# AIOPS-100 1.1: verify delivery, not a message about delivery

## Use on an isolated project
Run python -m aiops100 via an environment with the declared jsonschema dependency, or use aiops from an installed package.

1. aiops init PROJECT --lang en --merge --record-rollback --dry-run. Review the paths. Existing different managed files are not changed unless explicitly selected; updating v1 managed files requires a separately reviewed --replace plan. Never select install-global for this pilot.
2. Repeat that project-local command without --dry-run only if authorized. Run aiops validate PROJECT. Repeating the same install keeps identical bytes. Backups and originals are project-local.
3. aiops rollback PROJECT --backup TAG --dry-run lists the scope. Only an authorized --apply restores or removes matching managed bytes. A file changed since installation blocks rollback before writing. KEEP files, other project files, backup files and empty directories are not removed. A historical backup without .rollback.json is an operator restore source, not a verified automatic rollback. This does not claim a multi-file cross-crash transaction; restore old/after states only, and leave unknown files untouched.

## Closeout / operator trust

- At start the operator or permitted runtime freezes a contract (schema aiops-task-contract/1): task_id, revision, executor, required criteria and checks, and exact artifacts as paths relative to a scoped root (empty only for truly read-only work). Criteria/check names are distinct, exact keys. Record its raw-file SHA-256 outside the authors' control.
- The executor supplies aiops-closeout/1 with revision, contract_sha256, executor, original-format report, artifacts [{path,sha256}]. The report requires at least one successful observed check for COMPLETE even without closeout. A check text is an observation claim, not an authenticated log.
- The separately assigned reviewer reads current artifact bytes and checks the original criteria. The reviewer produces aiops-independent-review/1 (task_id, revision, reviewer, contract_sha256, closeout_sha256, decision). The operator obtains the receipt's SHA-256 from the trusted review channel, not from the implementer or the file it purports to authorize.
- Run: aiops verify-closeout CLOSEOUT.json --root OUTPUT_ROOT --contract CONTRACT.json --contract-sha256 EXPECTED_CONTRACT_SHA --review REVIEW.json --review-sha256 EXPECTED_REVIEW_SHA.
- The verifier only reads. Fail if actor labels conflict, task/criteria/checks differ, required artifact is absent, modified, aliased or undeclared, or reviewer receipt does not bind this exact current closeout. When the contract says artifact, an explanation, empty file or transcript is not a substitute. Retain the same task ID on correction, advance revision, and obtain new independent observation. The required artifact and original rubric do not shrink.
- aiops validate-report defaults to distinct criteria and at least one PASS check for COMPLETE, but it does not verify claims. --legacy-shape reads historical reports for diagnosis only. Keep report schema and command compatibility for old evidence with explicit legacy opt-in. Never use shape PASS as release acceptance.

## Recovery and runtime

aiops recovery keep|replay|unknown|missing_tool|review_failed is a disposition lookup, not a launcher. KEEP leaves accepted files intact, replay returns the original state, UNKNOWN is observe-only. Missing required tool means BLOCKED unless a same-scope authorized equivalent can be verified. Recovery uses the same ID and exact original operation/receipt. An expired lease, absent response or restart alone does not permit retry.

These rules cannot authenticate an actor, mint approval, create a lease, prevent an actual race, start work, prove a remote operation did not happen, or test real user-visible behavior. Harness/platform must provide those facts. The CLI verifies consistency of provided bytes and pins only. SHA-256 is not an identity signature. File checks are snapshots, not sandboxing or a lock.
