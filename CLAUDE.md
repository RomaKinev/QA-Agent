# QAI-07 — мультиагентная QA-система (Claude Code)

Система берёт требования (Confluence или локальный файл), проводит их ревью, затем параллельно проектирует задачи Jira и тестовую модель Qase, контролирует Quality Gates и пишет итоговый отчёт.
Подробная архитектура — [docs/architecture.md](docs/architecture.md).

## Структура проекта
```
QAI-07/
├── CLAUDE.md                     # этот файл — общие правила для всех агентов
├── .claude/
│   ├── settings.json             # права доступа проекта
│   ├── agents/                   # специализированные агенты (subagents)
│   │   ├── qa-orchestrator.md        # управление флоу и Quality Gates
│   │   ├── requirement-reviewer.md   # этап 1 → скилл requirement-review
│   │   ├── task-designer.md          # этап 2a → скилл task-design
│   │   └── test-designer.md          # этап 2b → скилл test-design
│   └── skills/
│       ├── qa-flow/              # точка входа: /qa-flow
│       ├── requirement-review/   # SKILL.md + references/
│       ├── task-design/
│       └── test-design/
├── artifacts/<source-id>/        # результаты прогонов (01, 02, 03, summary, payloads)
├── fixtures/requirements/        # учебные страницы требований для офлайн-прогона
├── docs/                         # архитектура, план подключения MCP, материалы уроков
└── scripts/validate-structure.sh # проверка целостности агентов и скилов
```

## Запуск
- `/qa-flow <confluence-url | page-id | путь к файлу> <JIRA_KEY> <QASE_CODE> [epic] [low|normal|high]`
- пример офлайн: `/qa-flow fixtures/requirements/SHOP-promo-codes.md SHOP SHOP`
- альтернатива: `claude --agent qa-orchestrator` — главная сессия сразу работает как оркестратор.

## Режимы источников и инструментов
| Режим | Когда | Источник требований | Jira / Qase |
|---|---|---|---|
| `offline` | MCP не подключены (сейчас) | локальный `.md` из `fixtures/` | объекты не создаются; готовые payload'ы пишутся в `artifacts/<id>/payloads/`, ID = `PENDING-MCP` |
| `online` | подключены MCP `confluence`, `jira`, `qase` | страница Confluence | создание после подтверждения пользователя, проверка чтением по ID |

Режим определяет оркестратор: источник — путь к файлу **или** нужных MCP-инструментов нет → `offline`. Ожидаемые имена MCP-серверов — [docs/mcp-setup.md](docs/mcp-setup.md).

## Общие правила (для всех агентов)
- Только информация из источника. Пробел или противоречие → `ISS-n` + вопрос, не догадка. Предположение помечается «предположение, требует подтверждения».
- Не изменять и не удалять существующие задачи Jira, кейсы и сьюты Qase, страницы Confluence; не комментировать и не менять статусы.
- Перед созданием — поиск дубликатов (по названию и по ID источника).
- Ничего не создавать во внешних системах без явного «да» пользователя на пакет. Спрашивает **только оркестратор**: subagent не общается с пользователем.
- Без конфиденциальных данных (пароли, токены, ПДн) в артефактах и внешних системах; тестовые данные синтетические.
- Файлы пишутся только в `artifacts/<source-id>/`. Артефакт предыдущего этапа не перезаписывается — только дополняется ID.
- Ретраи внешних вызовов: не более 3 (пауза 2 → 5 → 10 с), затем стоп и отчёт, что создано, а что нет.

## Артефакты прогона — `artifacts/<source-id>/`
| Файл | Пишет | Содержимое |
|---|---|---|
| `01_requirements_review.md` | requirement-reviewer | реестр `REQ-n`, проблемы `ISS-n`, вопросы, риски, Gate 1 |
| `02_jira_tasks.md` | task-designer | задачи, AC, трассировка, ключи Jira, Gate 2a |
| `03_test_model.md` | test-designer | техники, кейсы, матрица покрытия, ID Qase, Gate 2b |
| `payloads/jira-issues.json`, `payloads/qase-cases.json` | task-/test-designer | тела запросов на создание (готовы для MCP) |
| `run-log.md` | qa-orchestrator | журнал: вызовы агентов, гейты, решения пользователя |
| `summary.md` | qa-orchestrator | итоговый отчёт, Final Gate |

`<source-id>` — ID страницы Confluence, для файла — имя файла без расширения. Каждый артефакт начинается с блока `Source` (ID / путь + версия) и заканчивается блоком `Quality Gate`.

## Разделение ответственности
Каждая операция описана ровно в одном месте:
| Кто | Отвечает за | Не делает |
|---|---|---|
| **Скилл** (`.claude/skills/*`) | методика: как проанализировать / спроектировать, шаблоны, правила содержания, критерии качества содержания (Gate *— design*) | не вызывает Jira / Qase / Confluence, не ищет дубликаты, не создаёт, не спрашивает пользователя |
| **Агент-исполнитель** (`requirement-reviewer`, `task-designer`, `test-designer`) | операции с инструментами своего этапа: получение источника, поиск дубликатов, создание, проверка созданного чтением по ID, ретраи, связь кейс → задача, раздел `Publication` | не общается с пользователем, не решает, что создавать |
| **Оркестратор** (`qa-orchestrator`) | порядок этапов, параллельность, подтверждение пользователя, `LINK_POLICY`, независимая перепроверка гейтов, Final Gate, `run-log.md`, `summary.md` | не проектирует, не вызывает Jira / Qase сам |

## Связь тест-кейсов с задачами Jira
Кейсы в Qase после создания не редактируются, поэтому ссылка на задачу должна быть в кейсе в момент создания:
1. **Design 2a ‖ 2b параллельно** — кейсы трассируются к `REQ-n`, задачи — к `REQ-n` (`Traceability` в `02`).
2. **Create Jira** → ключи в `Publication` `02`.
3. **Create Qase строго после п. 2** — test-designer вычисляет ссылку `REQ → T-n → ключ` и кладёт её в кейс при создании. Нет ключа → `LINK_POLICY` (`hold` по умолчанию).

## Протокол передачи данных между агентами
Оркестратор вызывает агента через Agent tool с брифом, агент возвращает **только** блок `HANDOFF` (артефакт — в файле, не в ответе):

Бриф (вход):
```
STAGE: review | design | create
SOURCE: <url | page-id | path>        MODE: offline | online
ARTIFACT_DIR: artifacts/<source-id>/
JIRA_PROJECT: <KEY>  QASE_PROJECT: <CODE>  EPIC: <KEY|->  COVERAGE: low|normal|high
APPROVED: <список T-n / TC-n, только для STAGE=create>
LINK_POLICY: hold | create-without-link   (только test-designer, STAGE=create)
FIX_NOTES: <замечания оркестратора при повторе гейта, иначе ->
```
Ответ (выход):
```
HANDOFF
agent: <name>  stage: <stage>  status: DONE | BLOCKED | FAILED
artifact: <path>
gate: PASS | PASS WITH NOTES | FAIL
counts: <ключевые счётчики>
questions: <вопросы к пользователю или ->
errors: <ошибки инструментов или ->
```

## Context Management
- **Selection** — каждый агент грузит только свой скилл и входной артефакт; этапы 2a/2b читают `01_requirements_review.md`, а не сырой источник.
- **Filtering** — в контекст оркестратора попадает только `HANDOFF`, не сырые ответы инструментов.
- **Compression** — большой документ сворачивается в реестр `REQ-n` со ссылками на раздел источника.
