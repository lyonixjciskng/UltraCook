# Security / Безопасность

The CLI installs text only and does not execute supplied instructions. No network access is required after installation. Treat instructions as guidance, not access control. Do not expose credentials in rule files, logs, evidence, or reports. Review an installation using `--dry-run`. Existing different files are refused unless `--replace` is explicit. Backups remain local; do not commit them. Do not run the installer in a directory concurrently modified by an untrusted process.

CLI устанавливает только текст и не исполняет инструкции. После установки сеть не нужна. Инструкции не заменяют механизмы разграничения доступа. Не храните секреты в правилах, логах и доказательствах. Проверяйте план через `--dry-run`. Замена отличающихся файлов требует `--replace`; копии остаются локально. Не запускайте установку в каталоге, который одновременно изменяет недоверенный процесс.

Report vulnerabilities privately to the repository maintainer using GitHub private vulnerability reporting if enabled. / Сообщайте об уязвимостях владельцу репозитория приватно, через механизм GitHub, если он включён.
