# AIOPS-100 integration guide (EN)

## 1. Select the right layer

Global AGENTS.md holds durable behavior. Project AGENTS.md routes work into modules and holds project-specific commands. Add nested AGENTS.md files when scope-specific conventions are necessary. Codex discovers instructions according to its actual configuration and working directory; `AGENTS.override.md` supersedes AGENTS.md in the same directory. The extra `.aiops` files are not automatically system instructions. The project AGENTS.md explicitly routes to them, and project-local skills live under `.agents/skills`. If a client does not discover skills, read the modules directly. Check current Codex documentation: https://developers.openai.com/codex/guides/agents-md and https://developers.openai.com/codex/skills/ .

## 2. Install and customize

Install via `python -m pip install .` from the repository root. Use `aiops init PROJECT --lang en --dry-run` before actual installation; use `--merge` for existing AGENTS.md. Edit project-specific context and commands to match your repository. Keep active instructions concise; add domain-specific SOP or QRH via catalog and index, preserving stable IDs. New modules must use the appropriate ID pattern, heading structure, metadata and links. The standard's core IDs are required for this version's validator. Review deliberate deviations as policy changes, not incidental edits.

The installer refuses different existing files by default, creates missing files, and keeps identical files. `--merge` preserves bytes outside one delimited AGENTS.md block and backs up changed originals. It refuses conflicts in other managed files. `--replace` backs up and replaces all differing managed files, including AGENTS.md; it may remove custom instructions from the active file, so review carefully. Neither option deletes unrelated files. Preflight checks conflicts before writing; writes are not a multi-file transaction. A disk or process failure may leave a partial installation. The CLI reports partial writes and backup path; inspect and rerun after resolving the cause. Restore specific files from the backup only after reviewing the diff. Avoid concurrent changes, especially by untrusted processes. Symlinks/junctions inside managed target paths are refused where detectable; the CLI is not a hostile filesystem sandbox.

## 3. Author a rule

Use normative operators, trigger, scope, action, evidence and recovery. Example (non-executed):

```json
{
  "id": "AIO-555",
  "title": "Verify affected workflow",
  "version": "1.0.0",
  "status": "ACTIVE",
  "scope": ["frontend"],
  "trigger": "An interaction has changed.",
  "requirement": "MUST",
  "action": "Execute the affected interaction in a representative environment.",
  "verify": "Record the observed UI state and actual result.",
  "on_failure": "Report NOT RUN or FAIL; do not declare COMPLETE.",
  "recovery": ["QRH-012"]
}
```

Save as `rule.json`; run `aiops validate-rule rule.json`. To add it to a project, append to `.aiops/rules.json` and run `aiops validate PROJECT`. Read `.aiops/STANDARD.md` for authority, conditions, exception fields, complexity, risk, evidence, recovery, collaboration and context rules. `validate-rule` resolves recovery IDs against the bundled catalog; `validate PROJECT` also supports additional correctly cataloged active QRH modules.

## 4. Operational example

For a requested API bug fix, inspect current instructions and scope, choose SOP-002, reproduce the failure, test a cause hypothesis, implement the minimal fix, run the original scenario and related regressions. If the test fails, apply QRH-001. If two identical attempts fail without new evidence, use QRH-008. Apply CHK-001; use CHK-003 for security-sensitive behavior. Record a report using the template in `.aiops/templates/report.example.json`; never copy its example results as evidence. `aiops validate-report REPORT.json` checks the report structure and status consistency. If required tests cannot run, use UNVERIFIED or another accurate incomplete status.

## 5. Project-specific enforcement

AGENTS.md guides a model; enforcement belongs to permissions and CI. Add branch protection, secret scanning, project-specific tests and required review gates through authorized GitHub settings. Validate the instruction bundle in CI if the package is installed: `aiops validate .`. Do not rely on a rule to constrain tools that actually grant unrestricted access. Use independent review where required.

## 6. Evaluate effectiveness

Select representative scenarios (feature, bug, missing tool, conflict, uncertain external operation). Record baseline with existing instructions, then use the same scenarios and model/tool setup with AIOPS-100. Repeat trials; compare verified success, false completion, regressions, recoveries, intervention, unauthorized attempts and cost. Review findings and propose changes using the lesson template. This draft is not yet empirically validated across models or live Codex sessions.
