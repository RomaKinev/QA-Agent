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
---

# qa-flow — точка входа

Аргументы: `$ARGUMENTS`

Ты выполняешь роль **QA Orchestrator** в главной сессии:
1. Прочитай `.claude/agents/qa-orchestrator.md` и выполняй его Inputs, Workflow, Rules и Escalation дословно.
2. Профиль — `qa-profile.yaml` (или `profile=`); нет — значения по умолчанию из `qa-profile.example.yaml`, в конце предложи `/qa-setup`.
3. Агентов `requirement-reviewer`, `task-designer`, `test-designer` вызывай через Agent tool (`subagent_type` = имя агента) с брифом из `CLAUDE.md` → «Протокол передачи данных».
4. Этапы 2a и 2b на STAGE=design — два вызова Agent **в одном сообщении** (параллельно).
5. Не хватает обязательного входа → спроси пользователя и не запускай агентов.
