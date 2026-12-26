---
name: qa-flow
description: >-
  Запуск мультиагентного QA-флоу: ревью требований → задачи в трекере + тестовая
  модель в TMS → Quality Gates → summary.md. Системы и параметры команды берутся из
  qa-profile.yaml. Use when: «/qa-flow», «запусти QA-флоу», «прогони требования
  через агентов».
argument-hint: "<url | page-id | path> [tracker=KEY] [tms=CODE] [epic=KEY] [coverage=low|normal|high] [lang=ru|en|auto] [profile=path]"
disable-model-invocation: true
allowed-tools: Read, Write, Edit, Glob, Grep, Agent, AskUserQuestion
hooks:
  PreToolUse:
    - matcher: "*"
      hooks:
        - type: command
          command: "python3 \"$CLAUDE_PROJECT_DIR/scripts/qa-flow-guard.py\""
  PostToolUse:
    - matcher: "Write"
      hooks:
        - type: command
          command: 'f="$CLAUDE_PROJECT_DIR/scripts/component-versions.py"; [ -f "$f" ] && python3 "$f" --hook; exit 0'
---

# qa-flow — точка входа

Аргументы: `$ARGUMENTS`

Ты выполняешь роль **QA Orchestrator** в главной сессии:
1. Прочитай `.claude/agents/qa-orchestrator.md` и выполняй его Inputs, Workflow, Rules и Escalation дословно.
2. Профиль — `qa-profile.yaml` (или `profile=`); нет — значения по умолчанию из `qa-profile.example.yaml`, в конце предложи `/qa-setup`.
3. Агентов `requirement-reviewer`, `task-designer`, `test-designer` вызывай через Agent tool (`subagent_type` = имя агента) с брифом из `CLAUDE.md` → «Протокол передачи данных».
4. Этапы 2a и 2b на STAGE=design — два вызова Agent **в одном сообщении** (параллельно).
5. Не хватает обязательного входа → спроси пользователя и не запускай агентов.
6. Инструменты — только из `tools:` агента qa-orchestrator. На время прогона их держит хук `scripts/qa-flow-guard.py`: Bash, веб, почта, чужие MCP и запись вне каталога артефактов отклоняются до вызова. Отказ хука — не ошибка, которую надо обойти: продолжай разрешёнными инструментами.
7. Если Glob недоступен, следующий свободный `run_id` определяй чтением: `Read <artifacts_dir>/<source-id>/<YYYYMMDD>-01/run-log.md`, затем `-02` и т.д. — первый номер, где файла нет. Дата — сегодняшняя дата из контекста сессии.
8. Версии компонентов для `run-log.md` и `summary.md` — из `VERSION` и `versions.yaml` (шаг 0 Workflow). Файл `versions.json` (полный манифест с git-коммитом) в каталоге прогона создаёт PostToolUse-хук `scripts/component-versions.py --hook` сразу после записи `run-log.md` — сам его не пиши.
