# Give this page to your agent

[Русский](docs/start.ru.md) · [Read the skill](skills/ultracook/SKILL.md) · [How Persistent works](docs/persistent.md)

> Set up Ultra Cook in my current project. Use the Codex workers I already have. Ask only for missing decisions. Show me what actually runs before we add any other services.

The link gives an agent the setup instructions. Tell it which project to use if the current folder is ambiguous. A link alone grants no permission to change files or contact a provider.

## For the agent doing the setup

Speak the user's language. Start with the smallest setup that can run a real task.

### 1. Discover what is available

Read the target project's rules and identify its root. Inspect the tools available in this session for native Codex delegation, waiting for results, installed skills and any existing coordinator. Use the host's skill list first. Check for an existing `ultracook` at both project and user scope. Respect existing settings and keep a working installation intact.

If the host offers native Codex subagents, use them automatically for independent work. The instruction in the [skill](skills/ultracook/SKILL.md) requests delegation. The host supplies the workers, identity, model defaults and permissions. You can start with one lead and native workers. A separate account, model router and Python package are optional.

### 2. Ask only what changes the next step

| When something is missing | Ask in one short message |
| --- | --- |
| Ambiguous target | “Which project should get Ultra Cook?” Suggest the current project. |
| A different copy exists | “Keep the current version or review the differences?” Keep it by default. |
| No native worker tool and the task needs parallel work | “Use the lead alone, or which approved executor can I use?” |
| The task depends on a skill you cannot find | “Which folder or installed skill should I use for this part?” Ask for its location only. |
| External execution is needed | “Which provider, data and spending limit are approved?” Start with no external execution. |
| The user needs a durable queue or independent acceptance | “Which host provides the queue and who can verify the result?” Explain any missing capability. |

Skip questions already answered by the environment or the user. Never ask for credentials in chat. Keep a working native setup while optional integrations are undecided.

### 3. Install in one project

Use a reviewed checkout or extracted archive of [Ultra Cook](https://github.com/lyonixjciskng/UltraCook). Pick the target root explicitly. From the Ultra Cook source directory, preview the two files using Python 3.12 or later.

```sh
python tools/install_skill.py --project "/path/to/your/project"
```

Replace the example path with the actual directory. If the owner has authorized this installation, apply the same plan.

```sh
python tools/install_skill.py --project "/path/to/your/project" --apply
python tools/install_skill.py --project "/path/to/your/project" --check
```

The [installer](tools/install_skill.py) copies the skill into `.agents/skills/ultracook/` in that project. It checks both files, recognizes an identical install and stops on a conflicting destination. The skill is plain text. The installer leaves global settings, project rules, hooks and provider configuration alone.

**Optional UI skill and upgrades.** Add `--with-ui` to preview, apply and check both skills. To update a stock 13.2 installation and add [Ultra Cook UI](skills/ultracook-ui/SKILL.md), use the new source checkout. Omit `--with-ui` throughout for the base skill alone.

```sh
python tools/install_skill.py --project "/path/to/your/project" --upgrade --with-ui
python tools/install_skill.py --project "/path/to/your/project" --upgrade --with-ui --apply
python tools/install_skill.py --project "/path/to/your/project" --with-ui --check
```

The installer checks all selected destinations before it writes. An upgrade requires an exact match to the two original 13.2.0 files. A customized or incomplete copy stops the operation. Compare the differences before deciding what to keep. Avoid concurrent edits during installation. `--check` reads each selected file and reports its SHA-256 after matching it against the reviewed source. It exits with code 2 on failure.

**Without Python.** Unpack the skills ZIP outside the project. Copy the `ultracook` folder and optionally `ultracook-ui` into `.agents/skills/` in your project. Each folder contains `SKILL.md` and `agents/openai.yaml`. Stop if a target folder exists or a link redirects it. Compare each copy against the reviewed original.

### 4. Prove it works

Open the target project in Codex. Check that the enabled skill resolves to the intended folder. If it has not appeared, reload the project or restart Codex. In the desktop app select Ultra Cook from the slash menu. The explicit skill mention is `$ultracook`.

With permission to use native workers, try this small read-only task. Subagents consume usage on the user's existing plan.

```text
$ultracook Compare A = [oak, elm, ash] with B = [oak, elm, yew].
Use two native subagents in parallel. One checks the counts and the other
checks membership. Wait for both. Report the difference and what ran.
```

Each list has three entries. Only A contains `ash`. Only B contains `yew`. Verify two distinct worker returns in the session activity and reconcile their findings. A correct answer from one lead proves only the calculation. If delegation is unavailable, state that fact and keep the result. If usage requires a new purchase or additional access, stop at the relevant boundary.

Report the installed path, invocation, workers actually observed, result and any missing capability. For the user's next task, take the instruction after the command or recover the unfinished goal in that conversation.

### 5. Add only what the task needs

- **Interface design.** For a new interface or a requested redesign, select `$ultracook-ui`. The bundled guide is written in Russian. Use the user's language. Check the project's `DESIGN.md`, test the main interaction, keyboard navigation and a failure state, then repeat the affected flow after fixing it. For a small fix keep the approved design.
- **Goal definition.** If the user asks for help setting a goal, use [OpenAI's define-goal](https://github.com/openai/skills/blob/49f948faa9258a0c61caceaf225e179651397431/skills/.curated/define-goal/SKILL.md) when available. It is a separate, optional skill. If the owner explicitly requests installation, use `$skill-installer define-goal` in Codex and verify the installed skill. Try `$define-goal Help me define a measurable checkout goal. Draft only.` Without it, agree on the result, evidence and stopping condition directly. Only create a persistent goal when explicitly requested.
- [Portable Python core](docs/maf13.md) — run the local examples and wire a selector and worker callbacks.
- [Persistent Ultra Cook](docs/persistent.md) — connect a real host for durable state, wake events, recovery and independent review.
- [Compatibility and contributor rules](AGENTS.md) — keep project-specific customization in the host.

To undo this installation, first compare each selected file with the originals. With permission remove only the unchanged copies created here. Preserve user edits and unrelated skills.

[Codex skills](https://developers.openai.com/codex/skills/) · [Native subagents](https://developers.openai.com/codex/subagents/) · [Desktop slash commands](https://learn.chatgpt.com/docs/reference/slash-commands)
