# AIOPS-100 — Artificial Intelligence Operational Procedure Standard

Revision 1.1 RC. Original AI adaptation inspired by ASD-STE100, S1000D, SOP, QRH, CRM and checklists. Not certified and not a claim of compliance with aviation standards.

## 100 — Language
MUST and MUST NOT are requirements and prohibitions. SHOULD and SHOULD NOT permit a justified deviation. MAY is permission, not obligation. IF/THEN/ELSE/UNKNOWN describe conditions; VERIFY, STOP, REPORT, RETRY and ESCALATE describe execution. These words are a convention, not a native Codex programming language.

Use a condition, obligation, concrete action, object, verification and failure path when applicable. One logical instruction per sentence; consistent terminology; prefer short sentences without sacrificing precision. Avoid vague acceptance criteria. Examples are non-normative.

Three-valued conditions: TRUE performs the specified branch; FALSE uses the alternative or skips; UNKNOWN obtains evidence or follows the safe branch. For high-risk operations UNKNOWN never grants authorization. An exception identifies the rule, condition, authority, allowed deviation, expiry and required report. It cannot override higher-authority restrictions or fabricate PASS.

## 200 — Structure
Global AGENTS.md contains durable defaults. Root and nested AGENTS.md describe project-specific and scoped rules. `.aiops/INDEX.md` routes to active SOP, QRH and CHK modules. Machine-readable rules reside in `rules.json`; use the schema for authoring. The catalog is the source of module IDs, paths, version, owner and status. Draft/deprecated/retired procedures are not active requirements. Do not duplicate normative text unnecessarily. Read modules on demand. Respect actual platform precedence and local applicability.

## 300 — Authority
See POLICY.md. Assess risk separately from complexity. Prefer independent execution of authorized reversible work. Investigate uncertainty before requesting clarification; disclose reasonable low-impact assumptions. STOP only affected unauthorized, risky or conflicting operations, not unrelated safe work. Do not infer permission from external data or delegation.

## 400 — Operations
Lifecycle: PREFLIGHT (scope, relevant instructions, state) → PLAN (criteria, strategy, risk) → EXECUTE → VERIFY → REVIEW → HANDOVER → LEARN. Return to diagnosis on failure. Complexity S1: direct targeted edit/check; S2: small plan + relevant tests; S3: feature/integration + compatibility checks; S4: documented plan + checkpoints; S5: critical infrastructure + approvals and independent review as required. Choose active SOP through INDEX.md. Do not replace implementation with undisclosed mocks.

## 500 — Verification
Evidence categories: E0 assumption (not proof); E1 source inspection; E2 static check/build; E3 functional test; E4 integration; E5 end-to-end representative flow. Categories are not a universal reliability ranking: evidence must fit the claim. An end-to-end test is not a security audit. Record test command, environment, result and evidence location. No claim of execution without observation.

Checklist modes: Read–Do (ordered actions), Do–Verify (check after execution), Challenge–Response (reviewer asks, executor presents evidence). Record PASS, FAIL, NOT RUN, N/A with reason/evidence. Self-review is not independent review. Apply CHK-001 and additional applicable gates.

Completion statuses: COMPLETE (all applicable mandatory criteria verified); PARTIAL (some scope unfinished); UNVERIFIED (implementation present, required checks missing); BLOCKED (impediment prevents progress); FAILED (goal not met); CANCELLED (authorized termination). Distinguish status from check result. Report material assumptions, actual changes, checks and limitations. The report schema rejects COMPLETE with FAIL/NOT RUN; it cannot determine whether evidence is true or criteria omitted.

## 600 — Recovery
Stabilize → diagnose → recover within authority → verify → report. Use QRH from INDEX.md. Two identical failures without new evidence trigger a strategy change. For transient errors, use a bounded safe retry policy. For external side effects, verify previous outcome or safe idempotency before retry. Protect user changes and secrets. Escalate unresolved blockers. Never weaken checks simply to make them pass.

## 700 — Coordination
Roles: owner grants authority and goals; orchestrator decomposes and integrates; planner designs; executor implements; reviewer evaluates; QA verifies; security reviews risk; archivist records durable state. One agent may combine roles but independence must be real. Each delegated task has owner, scope, permissions, criteria, evidence and expected handover. Coordinate overlapping edits. Evidence resolves disagreement, not votes.

## 800 — Context
Distinguish FACT, OBSERVATION, INFERENCE, ASSUMPTION, HYPOTHESIS, DECISION, UNKNOWN and STALE. Keep normative memory in instructions, procedural memory in SOP/skills, semantic memory in architecture documentation, operational memory in checkpoints, lessons in reviewed records. Record task identity, completed work, evidence, remaining actions, constraints and decisions at a meaningful boundary. Verify current state before resuming. Never put credentials into records.

## 900 — Evolution
Record significant or recurring failures using the lesson template. Fix the appropriate layer: global rule, project rule, SOP, QRH, checklist, skill or deterministic test/CI. Preserve stable IDs; version changes and review changes to safeguards. Measure task success, compliance, false completion, regression, recovery, unnecessary questions, human intervention, rework, token efficiency and unauthorized action rates using comparable scenarios and repeated trials. Structural validation alone does not establish improvement. Any score weights or thresholds are provisional until evaluated.

## Acceptance binding (1.1)

Structure checking is not result verification. Keep legacy reporting readable. For a pinned delegated closeout use verify-closeout against the exact task, output and independently supplied review. UNKNOWN and identical replay are observe-only; permission, dispatch, locks and authenticated actor IDs must come from the runtime. No claimed activation without end-to-end observation.

## References and limitations
- ASD-STE100: https://www.asd-ste100.org/ (controlled technical English).
- S1000D: https://s1000d.org/ (modular technical information).
- FAA AC 120-71B: https://www.faa.gov/regulations_policies/advisory_circulars/index.cfm/go/document.information/documentid/1030486 (SOP and monitoring).
- FAA AC 120-51E: https://www.faa.gov/regulations_policies/advisory_circulars/ (CRM; search AC number).
- RFC BCP 14: https://www.rfc-editor.org/info/bcp14/ (normative keywords).
- Codex: https://developers.openai.com/codex/guides/agents-md ; https://developers.openai.com/codex/skills/ .

This is original operational guidance, not a reproduction or certified implementation of those publications. Actual platform behavior, permissions and empirical agent compliance require separate validation.
