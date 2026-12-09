<div align="center">

# 🤖 QA-Agent

**Мультиагентная QA-система на Claude Code**

Требования → ревью → задачи Jira + тестовая модель Qase → Quality Gates → отчёт

![Claude Code](https://img.shields.io/badge/Claude_Code-agents_%2B_skills-D97757?logo=anthropic&logoColor=white)
![Agents](https://img.shields.io/badge/agents-4-6f42c1)
![Skills](https://img.shields.io/badge/skills-4-2ea44f)
![Mode](https://img.shields.io/badge/mode-offline-lightgrey)
![MCP](https://img.shields.io/badge/MCP-coming_soon-orange)
![Course](https://img.shields.io/badge/курс-QAI-blue)

</div>

---

## 📌 О проекте

Учебный проект курса **QAI**. QA-агент, разбитый на специализированных агентов, берёт требования из Confluence (или из локального файла), находит в них противоречия и пробелы, проектирует задачи для разработки и тестовую модель, а перед записью во внешние системы просит подтверждение у человека.

Проект дописывается от урока к уроку — история изменений в разделе **Roadmap** ниже.

## ✨ Возможности

- 🔍 **Ревью требований** — реестр `REQ-n`, проблемы `ISS-n` (противоречия, неоднозначности, пробелы, риски) с severity и вопросами к BA / PO / Dev
- 🧩 **Задачи Jira** — Context / Scope / AS IS / TO BE и критерии приемки Given / When / Then с трассировкой на требования
- 🧪 **Тестовая модель Qase** — техники тест-дизайна (EP, BVA, таблица решений, переходы состояний, pairwise), positive / negative / boundary кейсы, матрица покрытия
- 🚦 **Quality Gates** между этапами — оркестратор перепроверяет каждый гейт по артефакту
- 🙋 **Human-in-the-loop** — ничего не создаётся в Jira / Qase без явного «да»
- 🔗 **Трассировка** `REQ → задача → кейс` — ссылка на задачу кладётся в кейс в момент создания
- 📴 **Offline-режим** — работает без MCP: требования из файла, объекты Jira / Qase готовятся как payload

## 🧠 Как это работает

```mermaid
flowchart TD
    U([👤 /qa-flow]) --> O{{🎯 qa-orchestrator}}
    O -->|STAGE=review| R[🔍 requirement-reviewer]
    R --> A1[(01_requirements_review.md)]
    A1 --> G1{Gate 1}
    G1 -->|FAIL| X([⛔ эскалация · summary FAILED])
    G1 -->|PASS · design ‖| T[🧩 task-designer]
    G1 -->|PASS · design ‖| D[🧪 test-designer]
    T --> A2[(02_jira_tasks.md)]
    D --> A3[(03_test_model.md)]
    A2 & A3 --> G2{Gate 2a / 2b}
    G2 --> H([🙋 подтверждение пользователя])
    H -->|1. create| J[(Jira)]
    J -->|2. create · ключи задач в кейсах| Q[(Qase)]
    Q --> S[📄 summary.md · Final Gate]
```

> Проектирование задач и кейсов идёт **параллельно** (оба работают только от `01`), а создание — **последовательно**: сначала Jira, потом Qase, потому что кейс нельзя дополнить ссылкой на задачу после создания.

## 👥 Агенты

| Агент | Роль | Скилл | Пишет во внешние системы |
|---|---|---|---|
| 🎯 `qa-orchestrator` | порядок этапов, контроль Quality Gates, подтверждение, `summary.md` | `qa-flow` | — |
| 🔍 `requirement-reviewer` | анализ требований, реестр `REQ` / `ISS`, Gate 1 | `requirement-review` | — (только чтение Confluence) |
| 🧩 `task-designer` | задачи Jira, AC, трассировка, Gate 2a | `task-design` | Jira, после «да» |
| 🧪 `test-designer` | тестовая модель, покрытие, Gate 2b | `test-design` | Qase, после «да» |

### Разделение ответственности

| Слой | Отвечает за | Не делает |
|---|---|---|
| 📘 **Скилл** | методика: как анализировать и проектировать, шаблоны, критерии качества содержания | не вызывает Jira / Qase / Confluence, не создаёт, не спрашивает пользователя |
| 🛠️ **Агент-исполнитель** | операции с инструментами: дубликаты, создание, проверка по ID, ретраи | не общается с пользователем |
| 🎯 **Оркестратор** | порядок, параллельность, подтверждение, перепроверка гейтов, отчёт | не проектирует, не пишет в Jira / Qase сам |

## 📂 Структура проекта

```text
QA-Agent/
├── 📄 README.md                         ← вы здесь
├── 📄 CLAUDE.md                         общие правила для всех агентов, протокол HANDOFF
├── ⚙️ .mcp.json.example                 шаблон подключения Confluence / Jira / Qase
├── 🙈 .gitignore
│
├── 📁 .claude/                          конфигурация Claude Code
│   ├── ⚙️ settings.json                 права: запись только в artifacts/
│   ├── 📁 agents/                       🤖 агенты
│   │   ├── qa-orchestrator.md           🎯 управление флоу и Quality Gates
│   │   ├── requirement-reviewer.md      🔍 этап 1 — ревью требований
│   │   ├── task-designer.md             🧩 этап 2a — задачи Jira
│   │   └── test-designer.md             🧪 этап 2b — тестовая модель Qase
│   └── 📁 skills/                       📘 скилы (методика)
│       ├── 📁 qa-flow/
│       │   └── SKILL.md                 ▶️ точка входа /qa-flow
│       ├── 📁 requirement-review/
│       │   ├── SKILL.md
│       │   └── 📁 references/
│       │       ├── checklist.md         чек-лист ревью требования
│       │       └── report-template.md   шаблон отчёта 01
│       ├── 📁 task-design/
│       │   ├── SKILL.md
│       │   └── 📁 references/
│       │       └── jira-task-template.md
│       └── 📁 test-design/
│           ├── SKILL.md
│           └── 📁 references/
│               ├── qase-case-template.md
│               └── techniques.md        техники тест-дизайна
│
├── 📁 artifacts/                        📦 результаты прогонов: artifacts/<source-id>/
├── 📁 fixtures/
│   └── 📁 requirements/
│       └── SHOP-promo-codes.md          учебная страница требований (с ловушками)
├── 📁 docs/
│   ├── architecture.md                  🏗️ архитектура и потоки данных
│   ├── mcp-setup.md                     🔌 план подключения MCP
│   └── 📁 lessons/
│       └── 📁 lesson-07/                материалы урока 7: ДЗ, методичка, исходная инструкция
└── 📁 scripts/
    └── validate-structure.sh            ✅ проверка агентов, скилов и связей
```

## 🚀 Быстрый старт

**1. Клонировать**
```bash
git clone https://github.com/RomaKinev/QA-Agent.git && cd QA-Agent
```

**2. Проверить структуру**
```bash
./scripts/validate-structure.sh
```

**3. Запустить флоу на учебных требованиях**
```bash
claude "/qa-flow fixtures/requirements/SHOP-promo-codes.md SHOP SHOP"
```

Формат команды:
```text
/qa-flow <confluence-url | page-id | путь.md> <JIRA_KEY> <QASE_CODE> [epic] [low|normal|high]
```
Альтернатива — сделать оркестратор главным агентом сессии: `claude --agent qa-orchestrator`.

## 📦 Артефакты прогона

Всё складывается в `artifacts/<source-id>/`:

| Файл | Автор | Содержимое |
|---|---|---|
| `01_requirements_review.md` | 🔍 requirement-reviewer | реестр `REQ-n`, проблемы `ISS-n`, вопросы, риски, Gate 1 |
| `02_jira_tasks.md` | 🧩 task-designer | задачи, AC, трассировка, ключи Jira, Gate 2a |
| `03_test_model.md` | 🧪 test-designer | техники, кейсы, матрица покрытия, ID Qase, Gate 2b |
| `payloads/*.json` | 🧩 🧪 | тела запросов на создание — готовы для MCP |
| `run-log.md` | 🎯 orchestrator | журнал вызовов агентов, гейтов и решений |
| `summary.md` | 🎯 orchestrator | итоговый отчёт и Final Gate |

## 🚦 Quality Gates

| Gate | Когда | Ключевые критерии |
|---|---|---|
| **1** · Requirements | после ревью | все требования в реестре, у каждого `Ready` / `Blocked`, у каждого `Blocked` есть вопрос |
| **2a** · Jira | после проектирования задач | каждое `Ready`-требование покрыто задачей, у каждой задачи есть проверяемые AC |
| **2b** · Qase | после тест-дизайна | на каждое `Ready`-требование ≥1 positive и ≥1 negative, boundary для границ, техника указана |
| **Final** | в конце | создано = подтверждено, ID перепроверены чтением, все проблемы в `summary.md` |

Не пройден → до 2 итераций исправления → эскалация человеку.

## 🔌 Режимы работы

| Режим | Источник требований | Jira / Qase |
|---|---|---|
| 📴 `offline` *(сейчас)* | локальный `.md` из `fixtures/` | payload'ы в `artifacts/`, ID = `PENDING-MCP` |
| 🌐 `online` | страница Confluence | создание через MCP после подтверждения |

Как подключить MCP — [docs/mcp-setup.md](docs/mcp-setup.md).

## 🗺️ Roadmap

| Урок | Статус | Что сделано |
|---|---|---|
| 07 | ✅ | Agent Instructions и скилы `requirement-review`, `task-design`, `test-design` |
| 08 | ✅ | мультиагентная система: 4 агента, протокол `HANDOFF`, Quality Gates у оркестратора, offline-режим |
| — | 🔜 | подключение MCP Confluence / Jira / Qase и online-прогон |
| — | 🔜 | прогон флоу на учебных требованиях и разбор результатов |

## 📚 Документация

- 📄 [CLAUDE.md](CLAUDE.md) — общие правила, протокол передачи данных, разделение ответственности
- 🏗️ [docs/architecture.md](docs/architecture.md) — архитектура, флоу, где описана каждая операция
- 🔌 [docs/mcp-setup.md](docs/mcp-setup.md) — подключение внешних инструментов
- 🎓 [docs/lessons/](docs/lessons/) — материалы уроков

---

<div align="center">
<sub>Учебный проект курса QAI · сделано с Claude Code</sub>
</div>
