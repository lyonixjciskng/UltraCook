# Changelog

## Unreleased

- Add a project-scoped [Codex skill](skills/ultracook/SKILL.md) and an optional [two-file installer](tools/install_skill.py) with preview and collision checks.
- Add [agent setup](START_HERE.md) in English and Russian, a native-worker check and the [Persistent Ultra Cook architecture](docs/persistent.md). The portable Python and Rust APIs are unchanged.

## Ultra Cook · MAF 12 · 12.1.0rc1

- Add a [per-stage matrix](docs/maf12.md) with scoped history and four modes. The host can offer Freehand, Guided, Structured and Swarm as capabilities allow.
- Add an isolated shell adapter, a portable Persistent board and case-bound recovery checks. Models, credentials and guest images stay outside the package.
- Keep the `maf11` imports and command for existing integrations. Use `maf12` to try the new stage runner.

## MAF 11 · native extension

- Add a locked [Rust workspace](rust/README.md) with nine tools and a Python adapter. The optional native review checks a correction against the source bytes and rejects a stale file.
- Support workspace builds and isolated data directories for memory and experiments. Reject incomplete connector claims and mismatched completions.
- Document component origins, integration boundaries, and startup and verification steps for agents.

## Ultra Cook · MAF 11 · 11.0.0rc1

- Compare four [context strategies](docs/context.md) on the same catalogs. Inspect both stage inputs in the offline HTML report.

- Extract the portable team graph and project history from the Codex host.
- Include the pinned AIOPS-100 verifier, CLI and bilingual procedures.
- Add an offline release inventory example with selective correction and timeout handling.
- Add a persistent callback journal, explicit pause and resume, and a process-exit regression test.
- Document the [development history](docs/history.md), including two partially recovered candidates.

# AIOPS-100 history

## 1.1.0rc1 — 1.1 Release candidate
- Require an observed PASS check for COMPLETE, with explicit archival shape-only reading.
- Bind the current task, artifact bytes and separately supplied review in verify-closeout.
- Keep same-ID recovery safe on KEEP, replay, unknown effect and rejected review.
- Add scoped project rollback with dry-run, preserving unrelated or independently changed files.
- Add original-v1 deterministic comparison. This does not measure live agent behavior.

## 1.0.0a1 — 1.0 Draft
- Initial bilingual operational standard, modular procedures, recovery reference, checklists and skills.
- JSON Schema validation, bundle checks and collision-safe installation CLI.
- GitHub Actions test matrix and local test suite.
- Draft: no claim of aviation certification or empirically established agent compliance.
