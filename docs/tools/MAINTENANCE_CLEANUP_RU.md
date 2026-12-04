# Maintenance And Cleanup

Порядок проверки кэшей, очистки Python и рабочей папки System Manager.

Все поля операций — в справочнике команд `docs\COMMANDS_RU.md`; в окне это `СИСТЕМА -> ОЧИСТКА`.

## Главное Правило

Cleanup-команды должны удалять только свой scope. Если непонятно, что попадёт в scope, сначала запускай audit/dry-run/status.

Не используй cleanup как repair, если цель - понять проблему. Сначала диагностика, потом удаление.

## Кэши

**Замерить кэши** показывает объём временных файлов старше суток, `pip`, `npm`, `NuGet` и медиакэша Adobe. Сверь список, прежде чем выбрать **Очистить кэши**. Windows Temp требует прав администратора.

## Python Nuke

`Python NUKE full` удаляет распространённые Python installs, launchers, Store Python/AppX, pip cache/config, env vars, PATH entries и uninstall registry entries.

`Python NUKE, keep winget` пропускает winget uninstall pass, но остальные cleanup-шаги могут остаться destructive.

Команда не должна трогать project venvs и сам tool folder. После реального nuke лучше reboot перед новой установкой Python.

Проверяй особенно:

- `python.exe` в PATH;
- Python Launcher;
- Store aliases;
- pip/pipx/uv/conda следы;
- user/system env vars.

## Clear Workspace

`Clear workspace` удаляет только файлы внутри managed workspace folder проекта.

Это не general-purpose delete. Если операция хочет удалить путь вне workspace, это bug или неверный параметр.

Перед очисткой:

1. Папки `input` и `output` программы очищает кнопка с корзиной у строк ИСТОЧНИК и НАЗНАЧЕНИЕ (`Очистить I/O`) — только после подтверждения; выбранные в строках чужие папки она не трогает.
2. Проверь log.
3. Не используй абсолютные старые пути с чужих дисков как fallback.

## Smoke

Минимальная проверка:

```text
Measure caches           -> показывает размеры и путь каждого кэша
Python nuke dry run      -> перечисляет targets без удаления
Clear workspace          -> target path внутри managed workspace
```
