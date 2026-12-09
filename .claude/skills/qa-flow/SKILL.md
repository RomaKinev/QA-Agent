---
name: qa-flow
description: >-
  Запуск мультиагентного QA-флоу: ревью требований → задачи Jira + тестовая модель
  Qase → Quality Gates → summary.md. Use when: «/qa-flow», «запусти QA-флоу»,
  «прогони требования через агентов».
argument-hint: "<confluence-url | page-id | path.md> <JIRA_KEY> <QASE_CODE> [epic] [low|normal|high]"
disable-model-invocation: true
allowed-tools: Read, Write, Edit, Glob, Grep, Agent, AskUserQuestion
---

# qa-flow — точка входа

Аргументы: `$ARGUMENTS`
Порядок: источник, ключ Jira, код Qase, epic (необязательно), coverage (необязательно, `normal`).

Ты выполняешь роль **QA Orchestrator** в главной сессии:
1. Прочитай `.claude/agents/qa-orchestrator.md` и выполняй его Workflow, Rules и Escalation дословно.
2. Агенты `requirement-reviewer`, `task-designer`, `test-designer` вызывай через Agent tool (`subagent_type` = имя агента) с брифом из `CLAUDE.md` → «Протокол передачи данных».
3. Этап 2a и 2b на STAGE=design — два вызова Agent **в одном сообщении** (параллельно).
4. Не хватает обязательного аргумента → спроси пользователя и не запускай агентов.
