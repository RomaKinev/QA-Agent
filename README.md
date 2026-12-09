<div align="center">

# 🤖 QA-Agent

**Мультиагентная QA-система на Claude Code**

Требования → ревью → задачи в трекере + тестовая модель в TMS → Quality Gates → отчёт

Для любой команды: Jira · Qase · TestRail · Confluence · свой адаптер

![Claude Code](https://img.shields.io/badge/Claude_Code-agents_%2B_skills-D97757?logo=anthropic&logoColor=white)
![Agents](https://img.shields.io/badge/agents-4-6f42c1)
![Skills](https://img.shields.io/badge/skills-5-2ea44f)
![Adapters](https://img.shields.io/badge/adapters-7-0969da)
![Mode](https://img.shields.io/badge/mode-online_%7C_offline-lightgrey)
![Course](https://img.shields.io/badge/курс-QAI-blue)

</div>

---

## 📌 О проекте

Учебный проект курса **QAI**. QA-агент, разбитый на специализированных агентов, берёт требования из Confluence (или из локального файла), находит в них противоречия и пробелы, проектирует задачи для разработки и тестовую модель, а перед записью во внешние системы просит подтверждение у человека.

Проект — **шаблон репозитория**: команда форкает его, запускает `/qa-setup` и получает агента под свои трекер, TMS, поля, шаблоны и язык — без правки агентов и скилов.

Проект дописывается от урока к уроку — история изменений в разделе **Roadmap** ниже.

## ✨ Возможности

- 🔍 **Ревью требований** — реестр `REQ-n`, проблемы `ISS-n` (противоречия, неоднозначности, пробелы, риски) с severity и вопросами к BA / PO / Dev
- 🧩 **Задачи** (Jira или markdown) — Context / Scope / AS IS / TO BE и критерии приемки Given / When / Then с трассировкой на требования
- 🧪 **Тестовая модель** (Qase, TestRail или markdown) — техники тест-дизайна (EP, BVA, таблица решений, переходы состояний, pairwise), positive / negative / boundary кейсы, матрица покрытия
- 🚦 **Quality Gates** между этапами — оркестратор перепроверяет каждый гейт по артефакту
- 🙋 **Human-in-the-loop** — ничего не создаётся в трекере / TMS без явного «да»
- 🔗 **Трассировка** `REQ → задача → кейс` — ссылка на задачу кладётся в кейс в момент создания
- 🧷 **Профиль команды** — `qa-profile.yaml`: проекты, обязательные поля, свои шаблоны задачи и кейса, доменный чек-лист, язык, пороги гейтов; `/qa-setup` заполняет его сам
- 🔌 **Адаптеры** — Confluence, file, Jira, Qase, TestRail, markdown; своя система = один файл в `adapters/`
- 🌍 **Любой язык** — артефакты на языке требований (или заданном), ID и гейты — латиницей
- 📴 **Offline-режим** — для каждой системы отдельно: нет MCP → нейтральный payload, который можно создать позже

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
    T --> A2[(02_tasks.md)]
    D --> A3[(03_test_model.md)]
    A2 & A3 --> G2{Gate 2a / 2b}
    G2 --> H([🙋 подтверждение пользователя])
    H -->|1. create| J[(Трекер · adapters/tracker)]
    J -->|2. create · ключи задач в кейсах| Q[(TMS · adapters/tms)]
    Q --> S[📄 summary.md · Final Gate]
```

> Проектирование задач и кейсов идёт **параллельно** (оба работают только от `01`), а создание — **последовательно**: сначала трекер, потом TMS, потому что кейс нельзя дополнить ссылкой на задачу после создания.

## 👥 Агенты

| Агент | Роль | Скилл | Пишет во внешние системы |
|---|---|---|---|
| 🎯 `qa-orchestrator` | порядок этапов, контроль Quality Gates, подтверждение, `summary.md` | `qa-flow` | — |
| 🔍 `requirement-reviewer` | анализ требований, реестр `REQ` / `ISS`, Gate 1 | `requirement-review` | — (только чтение источника) |
| 🧩 `task-designer` | задачи, AC, трассировка, Gate 2a | `task-design` | трекер, после «да» |
| 🧪 `test-designer` | тестовая модель, покрытие, Gate 2b | `test-design` | TMS, после «да» |

Мастер `/qa-setup` (скилл `qa-setup`) настраивает профиль команды.

### Разделение ответственности

| Слой | Отвечает за | Не делает |
|---|---|---|
| 📘 **Скилл** | методика: как анализировать и проектировать, шаблоны по умолчанию, критерии качества содержания | не знает, какие системы у команды; не создаёт, не спрашивает пользователя |
| 🔌 **Адаптер** | особенности системы: инструменты, маппинг полей, дубликаты, проверка, ограничения | без методики и решений |
| 🧷 **Профиль** | особенности команды: проекты, поля, шаблоны, язык, пороги | без логики |
| 🛠️ **Агент-исполнитель** | выполняет адаптер: режим, дубликаты, создание, проверка по ID, ретраи | не общается с пользователем |
| 🎯 **Оркестратор** | профиль, порядок, параллельность, подтверждение, перепроверка гейтов, отчёт | не проектирует, не пишет в трекер / TMS сам |

## 📂 Структура проекта

```text
QA-Agent/
├── 📄 README.md                         ← вы здесь
├── 📄 CLAUDE.md                         общие правила для всех агентов, протокол HANDOFF
├── 🧷 qa-profile.example.yaml           профиль команды по умолчанию (свой — qa-profile.yaml)
├── ⚙️ .mcp.json.example                 шаблон подключения Confluence / Jira / Qase / TestRail
├── 🙈 .gitignore
│
├── 📁 adapters/                         🔌 работа с конкретными системами
│   ├── README.md                        контракт адаптера и как добавить свой
│   ├── 📁 source/                       confluence.md · file.md
│   ├── 📁 tracker/                      jira.md · markdown.md
│   └── 📁 tms/                          qase.md · testrail.md · markdown.md
│
├── 📁 .claude/                          конфигурация Claude Code
│   ├── ⚙️ settings.json                 права: запись только в artifacts/
│   ├── 📁 agents/                       🤖 агенты
│   │   ├── qa-orchestrator.md           🎯 управление флоу и Quality Gates
│   │   ├── requirement-reviewer.md      🔍 этап 1 — ревью требований
│   │   ├── task-designer.md             🧩 этап 2a — задачи
│   │   └── test-designer.md             🧪 этап 2b — тестовая модель
│   └── 📁 skills/                       📘 скилы
│       ├── 📁 qa-flow/                  ▶️ точка входа /qa-flow
│       ├── 📁 qa-setup/                 🧷 мастер профиля /qa-setup
│       ├── 📁 requirement-review/       SKILL.md + checklist.md, report-template.md
│       ├── 📁 task-design/              SKILL.md + task-template.md
│       └── 📁 test-design/              SKILL.md + case-template.md, techniques.md
│
├── 📁 artifacts/                        📦 результаты прогонов: artifacts/<source-id>/
├── 📁 fixtures/requirements/            учебные требования (с ловушками)
├── 📁 docs/                             architecture.md · mcp-setup.md · lessons/
└── 📁 scripts/
    └── validate-structure.sh            ✅ проверка агентов, скилов, адаптеров и профиля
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

**3. Запустить флоу на учебных требованиях** (без профиля и MCP — всё offline)
```bash
claude "/qa-flow fixtures/requirements/SHOP-promo-codes.md"
```

**4. Настроить под свою команду**
```bash
claude "/qa-setup"
```
Мастер выберет трекер / TMS / источник, найдёт MCP-инструменты, прочитает типы задач, обязательные поля и секции и запишет `qa-profile.yaml` — его стоит закоммитить в форк команды.

Формат команды:
```text
/qa-flow <url | page-id | путь> [tracker=KEY] [tms=CODE] [epic=KEY] [coverage=low|normal|high] [lang=auto|ru|en]
```
Аргументы перекрывают профиль. Альтернатива — сделать оркестратор главным агентом сессии: `claude --agent qa-orchestrator`.

### Что настраивается в профиле
| Что | Поле | Пример |
|---|---|---|
| Системы | `source/tracker/tms.adapter` | `confluence` · `jira` · `testrail` |
| Проекты | `tracker.project`, `tms.project`, `tms.section` | `SHOP`, `12`, `345` |
| Задача | `issue_type`, `summary_format`, `components`, `custom_fields`, `max_ac_per_task` | `Task`, обязательное поле «Team» |
| Свои шаблоны | `tracker.template`, `tms.template` | `team/templates/task.md` |
| Ревью | `review.extra_checklist`, `review.ready_threshold` | доменный чек-лист (финтех, медицина), `0.7` |
| Тест-дизайн | `coverage`, `link_policy`, `tms.priority_map` | `high`, `hold` |
| Язык | `language` | `auto` · `en` |

## 📦 Артефакты прогона

Всё складывается в `artifacts/<source-id>/`:

| Файл | Автор | Содержимое |
|---|---|---|
| `01_requirements_review.md` | 🔍 requirement-reviewer | реестр `REQ-n`, проблемы `ISS-n`, вопросы, риски, Gate 1 |
| `02_tasks.md` | 🧩 task-designer | задачи, AC, трассировка, ключи трекера, Gate 2a |
| `03_test_model.md` | 🧪 test-designer | техники, кейсы, матрица покрытия, ID в TMS, Gate 2b |
| `payloads/tasks.json`, `cases.json` | 🧩 🧪 | нейтральные тела на создание — адаптер переводит в поля системы |
| `run-log.md` | 🎯 orchestrator | журнал вызовов агентов, гейтов и решений |
| `summary.md` | 🎯 orchestrator | итоговый отчёт и Final Gate |

## 🚦 Quality Gates

| Gate | Когда | Ключевые критерии |
|---|---|---|
| **1** · Requirements | после ревью | все требования в реестре, у каждого `Ready` / `Blocked`, у каждого `Blocked` есть вопрос |
| **2a** · Tasks | после проектирования задач | каждое `Ready`-требование покрыто задачей, у каждой задачи есть проверяемые AC |
| **2b** · Tests | после тест-дизайна | на каждое `Ready`-требование ≥1 positive и ≥1 negative, boundary для границ, техника указана |
| **Final** | в конце | создано = подтверждено, ID перепроверены чтением, все проблемы в `summary.md` |

Не пройден → до `gates.max_fix_iterations` (2) итераций исправления → эскалация человеку. Порог Gate 1 — `review.ready_threshold`.

## 🔌 Режимы работы

Режим определяется **для каждой системы отдельно**: например, Confluence и Jira — online, а TMS ещё не подключена.

| Режим | Когда | Что происходит |
|---|---|---|
| 🌐 `online` | инструменты адаптера есть в сессии | поиск дублей, создание после «да», проверка чтением по ID |
| 📴 `offline` | адаптер `markdown` или нет MCP | нейтральный payload в `artifacts/`, ID = `PENDING-MCP` |

Как подключить MCP и добавить свою систему — [docs/mcp-setup.md](docs/mcp-setup.md), [adapters/README.md](adapters/README.md).

## 🗺️ Roadmap

| Урок | Статус | Что сделано |
|---|---|---|
| 07 | ✅ | Agent Instructions и скилы `requirement-review`, `task-design`, `test-design` |
| 08 | ✅ | мультиагентная система: 4 агента, протокол `HANDOFF`, Quality Gates у оркестратора, offline-режим |
| — | ✅ | универсализация: профиль команды + `/qa-setup`, адаптеры Confluence / file / Jira / Qase / TestRail / markdown, язык прогона |
| — | 🔜 | online-прогон через MCP Confluence / Jira / TestRail |
| — | 🔜 | прогон флоу на учебных требованиях и разбор результатов |

## 📚 Документация

- 📄 [CLAUDE.md](CLAUDE.md) — общие правила, протокол передачи данных, разделение ответственности
- 🏗️ [docs/architecture.md](docs/architecture.md) — архитектура, флоу, где описана каждая операция
- 🔌 [docs/mcp-setup.md](docs/mcp-setup.md) — подключение внешних инструментов
- 🧩 [adapters/README.md](adapters/README.md) — контракт адаптера, как добавить свою систему
- 🧷 [qa-profile.example.yaml](qa-profile.example.yaml) — все настройки команды с комментариями
- 🎓 [docs/lessons/](docs/lessons/) — материалы уроков

---

<div align="center">
<sub>Учебный проект курса QAI · сделано с Claude Code</sub>
</div>
