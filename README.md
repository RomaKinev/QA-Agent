# QA-Agent

Учебная мультиагентная QA-система на **Claude Code**: ревью требований → задачи Jira → тестовая модель Qase с Quality Gates между этапами и итоговым отчётом.

Проект развивается по урокам курса QAI: каждый урок добавляет новые возможности агентов и скилов.

## Агенты
| Агент | Что делает | Скилл |
|---|---|---|
| `qa-orchestrator` | ведёт флоу, контролирует Quality Gates, получает подтверждение пользователя, пишет `summary.md` | `qa-flow` (точка входа) |
| `requirement-reviewer` | анализ требований: реестр `REQ-n`, проблемы `ISS-n`, Gate 1 | `requirement-review` |
| `task-designer` | задачи Jira с AC Given/When/Then | `task-design` |
| `test-designer` | тестовая модель Qase: positive / negative / boundary | `test-design` |

Скилы содержат только методику, агенты-исполнители — операции с инструментами, оркестратор — порядок, подтверждение и контроль. Подробно — [docs/architecture.md](docs/architecture.md), правила для агентов — [CLAUDE.md](CLAUDE.md).

## Быстрый старт
```bash
./scripts/validate-structure.sh                                  # проверка структуры
claude "/qa-flow fixtures/requirements/SHOP-promo-codes.md SHOP SHOP"   # офлайн-прогон
```
Результаты прогона — в `artifacts/<source-id>/`.

Сейчас флоу работает в режиме `offline` (требования из файла, объекты Jira/Qase готовятся как payload). Подключение Confluence, Jira и Qase через MCP — [docs/mcp-setup.md](docs/mcp-setup.md).

## Структура
```
.claude/agents/        агенты
.claude/skills/        скилы (SKILL.md + references/)
.claude/settings.json  права проекта
artifacts/             результаты прогонов
fixtures/requirements/ учебные требования
docs/                  архитектура, MCP, материалы уроков
scripts/               проверки
```

## История по урокам
| Урок | Что добавлено |
|---|---|
| 07 | Agent Instructions и скилы `requirement-review`, `task-design`, `test-design` — [docs/lessons/lesson-07](docs/lessons/lesson-07) |
| 08 | мультиагентная система в Claude Code: декомпозиция на 4 агента, протокол `HANDOFF`, Quality Gates у оркестратора, офлайн-режим |
