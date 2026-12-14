# Ultra Cook 13.3 · Credits and scope

[English setup](../START_HERE.md) · [Установка на русском](start.ru.md) · [Project license](../LICENSE)

Ultra Cook 13.3 brings the ordinary host work from the maintainer's internal 13.2 R1–R3 revisions into the portable Python package. The public implementation uses an in-process dispatch handle, a verified report snapshot and host callbacks. The original host's session store, system hooks, credentials, worker grants and private task records stay outside this release. The diagrams still describe the 13.2 architecture. Earlier framework and research credits remain in the [README](../README.md#technology--acknowledgements).

## Skills and design references

- [Ultra Cook UI](../skills/ultracook-ui/SKILL.md) is the project's own Russian-language guide. The two bundled skills use the repository license.
- OpenAI's [define-goal](https://github.com/openai/skills/blob/49f948faa9258a0c61caceaf225e179651397431/skills/.curated/define-goal/SKILL.md) is optional. Its files are distributed separately under the [upstream terms](https://github.com/openai/skills/blob/49f948faa9258a0c61caceaf225e179651397431/skills/.curated/define-goal/LICENSE.txt). Ultra Cook can suggest a measurable outcome without it. Neither path authorizes creation of a persistent goal.
- [OpenAI's goal examples](https://github.com/openai/openai-cookbook/blob/70ddb44b10ae224e8ae03e4c8a046c41957a7462/examples/codex/using_goals_in_codex.ipynb) and [iterative workflows](https://github.com/openai/openai-cookbook/blob/70ddb44b10ae224e8ae03e4c8a046c41957a7462/examples/codex/iterating-development-workflows-with-codex.md) informed the scope and handoff guidance. [Iterative repair loops](https://github.com/openai/openai-cookbook/blob/70ddb44b10ae224e8ae03e4c8a046c41957a7462/examples/codex/Build_iterative_repair_loops_with_Codex.ipynb) informed the repeated-defect check.
- [OpenClaw's behavior validator](https://github.com/openclaw/agent-skills/blob/0944ef7f928923627813da3dab03e7102a59f81c/skills/behavior-validator/SKILL.md) informed the observable scenario check. [OpenAI's interface workflow](https://github.com/openai/plugins/blob/89a096c0a8e28ea159dac28ce1d2313b2045a5fa/plugins/build-web-apps/skills/frontend-app-builder/SKILL.md) and [analytics design reference](https://github.com/openai/plugins/blob/89a096c0a8e28ea159dac28ce1d2313b2045a5fa/plugins/data-analytics/src/DESIGN.md) informed the use of project references, dimensions, units and missing values.

These links credit ideas. No external skill text, templates or design assets from those references are packaged here. The original source list was collected in [Codila's post](https://x.com/0xCodila/status/2132563385200079114). The project makes no speed or cost claims from that list.

## По-русски

Публичная версия 13.3 переносит изменения обычного Ultra из локальных ревизий 13.2 R1–R3. Навык `ultracook-ui` создан в проекте. Официальный `define-goal` подключается отдельно по желанию. Ссылки выше показывают, какие материалы повлияли на правила постановки цели, передачу контекста и проверку интерфейсов. Настройки компьютера, доступы и история рабочих сеансов в поставку не входят.
