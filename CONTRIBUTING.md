# Contributing / Вклад в проект

Install locally: `python -m pip install -e .`. Run `aiops validate-bundle` and `python -m unittest discover -s tests -v`.

Maintain semantic parity across `resources/en` and `resources/ru`. Never reuse a rule/module ID. Explain normative changes, add a regression test where possible, update CHANGELOG, and request review before reducing safeguards. Do not commit local backup files or credentials.

Сохраняйте смысловое соответствие русской и английской редакций. Не переиспользуйте ID. Обосновывайте нормативные изменения, добавляйте регрессионные тесты, обновляйте CHANGELOG и запрашивайте ревью перед ослаблением ограничений. Не включайте локальные резервные копии и секреты.
