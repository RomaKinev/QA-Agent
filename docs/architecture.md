# Архитектура мультиагентной QA-системы

Декомпозиция исходных Agent Instructions ([lessons/lesson-07/AGENT.source.md](lessons/lesson-07/AGENT.source.md)) на четыре агента Claude Code.

## Агенты и ответственность
| Агент | Файл | Скилл | Отвечает за | Пишет во внешние системы |
|---|---|---|---|---|
| QA Orchestrator | `.claude/agents/qa-orchestrator.md` | `qa-flow` (вход) | входы, порядок этапов, контроль Quality Gates, диалог с пользователем, `run-log.md`, `summary.md` | нет |
| Requirement Reviewer | `.claude/agents/requirement-reviewer.md` | `requirement-review` | реестр `REQ-n`, проблемы `ISS-n`, Gate 1 | нет (только чтение Confluence) |
| Task Designer | `.claude/agents/task-designer.md` | `task-design` | задачи Jira, AC, трассировка, Gate 2a | Jira — только STAGE=create после «да» |
| Test Designer | `.claude/agents/test-designer.md` | `test-design` | тестовая модель, покрытие, Gate 2b | Qase — только STAGE=create после «да» |

Что ушло из исходной инструкции куда:
| Раздел AGENT.md | Куда |
|---|---|
| Role, Responsibility | роль каждого агента в его файле |
| Scope, Constraints, Tools | `CLAUDE.md` (общие правила) + `tools` / `disallowedTools` в frontmatter агентов |
| Inputs, Workflow, Escalation, summary | `qa-orchestrator.md` |
| Artifacts, Context Management | `CLAUDE.md` |
| Quality Gates | критерии — в скиллах (Completion Criteria), контроль — оркестратор |
| Failure Behaviour | ретраи — в агентах-исполнителях, остановка и эскалация — оркестратор |

## Флоу
```
/qa-flow <source> <JIRA> <QASE> [epic] [coverage]
        │
        ▼
 qa-orchestrator ── run-log.md
        │ STAGE=review
        ▼
 requirement-reviewer ──► 01_requirements_review.md ──► HANDOFF
        │
  Gate 1 (оркестратор перепроверяет)
        │ FAIL → эскалация, summary FAILED
        │ PASS / PASS WITH NOTES
        ├──────────── STAGE=design (параллельно, оба только от 01) ───────────┐
        ▼                                                                      ▼
 task-designer: задачи T-n → REQ                               test-designer: кейсы TC-n → REQ
 02_jira_tasks.md + jira-issues.json                           03_test_model.md + qase-cases.json
        └───────────────────────────────┬──────────────────────────────────────┘
               Gate 2a / 2b + связность REQ (до 2 итераций с FIX_NOTES)
                                        │
               превью → «да» пользователя (Jira, Qase, LINK_POLICY)
                                        │
            STAGE=create Jira ── task-designer ──► ключи в 02 / Publication
                                        │  (только после завершения)
            STAGE=create Qase ── test-designer: REQ → T-n → ключ, ссылка кладётся в кейс при создании
                                        │
                                   Final Gate → summary.md
```

## Где описана каждая операция
| Операция | Скилл | Агент-исполнитель | Оркестратор |
|---|---|---|---|
| Анализ требований, реестр REQ / ISS | requirement-review | — | — |
| Получение страницы Confluence / файла | — | requirement-reviewer | — |
| Проектирование задач / кейсов, шаблоны | task-design / test-design | — | — |
| Критерии качества содержания (Gate — design) | ✓ | самопроверка через скилл | независимая перепроверка |
| Поиск дубликатов в Jira / Qase | — | task-designer / test-designer | показывает в превью |
| Подтверждение пользователя | — | — | ✓ (единственное место) |
| Порядок create: Jira → Qase | — | — | ✓ |
| Создание объектов, ретраи | — | ✓ | — |
| Связь кейс → задача Jira | трассировка на REQ | test-designer (при create) | `LINK_POLICY` |
| Проверка созданного чтением по ID | — | ✓ (`Publication`) | Final Gate по `Publication` |
| run-log, summary | — | — | ✓ |

## Почему так
- **Оркестратор — главная сессия.** В Claude Code subagent не может запускать другие subagent'ы, поэтому оркестратор работает в главном потоке (`/qa-flow` или `claude --agent qa-orchestrator`), а исполнители — subagent'ы.
- **Human-in-the-loop только у оркестратора.** Subagent не общается с пользователем, поэтому этапы 2a/2b разделены на `design` (без записи) и `create` (только `APPROVED`).
- **Параллельно — только проектирование.** Design 2a и 2b независимы (оба от `01`, связь через `REQ`). Создание последовательное: Jira, затем Qase, потому что кейс нельзя дополнить ссылкой после создания.
- **Скилл = методика, агент = операции.** Подтверждение, создание и проверка описаны только в агентах; скилы переиспользуемы вне флоу (например, «просто спроектируй кейсы»).
- **Данные передаются файлами.** Агенты обмениваются артефактами в `artifacts/<source-id>/`, а в контекст оркестратора попадает только короткий `HANDOFF` — контекст не засоряется.
- **Минимальные права.** Каждый агент видит только свои инструменты: reviewer не видит Jira/Qase, task-designer — Confluence/Qase, test-designer — Confluence/Jira (`disallowedTools` по имени MCP-сервера).
- **Offline-режим.** Пока MCP не подключены, флоу работает на файле из `fixtures/` и формирует payload'ы, которые потом создаются через MCP без повторного проектирования.

## Проверка флоу
1. `./scripts/validate-structure.sh` — структура, frontmatter, связи агент → скилл.
2. `/qa-flow fixtures/requirements/SHOP-promo-codes.md SHOP SHOP` — ожидается:
   - Gate 1 `PASS WITH NOTES`: противоречие «скидка ≤ 50%» (§2.9) vs `VIP60` 60% (табл. 4), неоднозначность «быстро» (§5.1), неполнота «ограничено» (§5.2);
   - `02`, `03`, payload'ы созданы, у каждого Ready-`REQ` есть задача и positive/negative кейсы, у границ 4/16 символов и минимальной суммы — boundary;
   - `summary.md` со статусом `PARTIAL` (Blocked-требования + offline).
