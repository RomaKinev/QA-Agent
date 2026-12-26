# Архитектура мультиагентной QA-системы

Декомпозиция исходных Agent Instructions ([lessons/lesson-07/AGENT.source.md](lessons/lesson-07/AGENT.source.md)) на четыре агента Claude Code, обобщённая так, чтобы систему могла взять любая команда: всё, что зависит от команды, — в **профиле**, всё, что зависит от внешней системы, — в **адаптере**.

## Слои
```
            ┌──────────── qa-profile.yaml ────────────┐   чем отличаются КОМАНДЫ
            │ адаптеры, проекты, поля, шаблоны, язык, │   (/qa-setup заполняет)
            │ coverage, link_policy, пороги гейтов     │
            └───────────────────┬─────────────────────┘
                                ▼
 qa-orchestrator ── порядок, гейты, подтверждение, отчёт
        │ бриф: ADAPTER + TOOLS + PROFILE_PARAMS
        ▼
 агент-исполнитель ── режим, дубликаты, создание, проверка
   │ методика                         │ операции с системой
   ▼                                  ▼
 skill (нейтральная модель)      adapters/<вид>/<имя>.md      чем отличаются СИСТЕМЫ
 REQ-n, tasks.json, cases.json   Tools · Mapping · Duplicates · Create · Verify · Limits
```

## Агенты и ответственность
| Агент | Файл | Скилл | Адаптер | Отвечает за | Пишет во внешние системы |
|---|---|---|---|---|---|
| QA Orchestrator | `.claude/agents/qa-orchestrator.md` | `qa-flow` (вход) | — | профиль, порядок этапов, контроль Quality Gates, диалог с пользователем, `run-log.md`, `summary.md` | нет |
| Requirement Reviewer | `.claude/agents/requirement-reviewer.md` | `requirement-review` | `source/*` | реестр `REQ-n`, проблемы `ISS-n`, Gate 1 | нет (только чтение источника) |
| Task Designer | `.claude/agents/task-designer.md` | `task-design` | `tracker/*` | задачи, AC, трассировка, Gate 2a | трекер — только STAGE=create после «да» |
| Test Designer | `.claude/agents/test-designer.md` | `test-design` | `tms/*` | тестовая модель, покрытие, Gate 2b | TMS — только STAGE=create после «да» |

Мастер `/qa-setup` (скилл `qa-setup`) — отдельный вход: выбирает адаптеры, находит инструменты, только чтением собирает типы задач, обязательные поля, секции и приоритеты и пишет профиль.

## Флоу
```
/qa-flow <source> [key=value …]
        │
        ▼
 qa-orchestrator ── профиль → конфигурация прогона → run-log.md
        │ STAGE=review, ADAPTER=source/*
        ▼
 Input Guardrail (хук guardrails/input-guard.py у reviewer, без модели)
        │ источник → поиск секретов и ПДн → маскирование → security-review.json: PASS | MASKED | BLOCKED
        │ PASS / MASKED: дальше идёт только очищенный текст (source.clean.md / очищенный ответ инструмента)
        │ BLOCKED: стоп — 01 не пишется, Gate 1 не считается, вопрос пользователю
        ▼
 requirement-reviewer ──► 01_requirements_review.md ──► HANDOFF (gate, language)
        │
  Gate 1 (оркестратор перепроверяет: Blocker-проблемы, порог Ready из профиля)
        │ FAIL → стоп: дизайнеры не вызываются, 02 / 03 / payload'ов нет, summary FAILED
        │ PASS / PASS WITH NOTES (в работу — только Ready)
        ├──────────── STAGE=design (параллельно, оба только от 01) ───────────┐
        ▼                                                                      ▼
 task-designer (tracker/*): T-n → REQ                          test-designer (tms/*): TC-n → REQ
 02_tasks.md + tasks.json, mode online|offline                 03_test_model.md + cases.json, mode
        └───────────────────────────────┬──────────────────────────────────────┘
     Gate 2a / 2b + связность REQ + смысловое соответствие по REQ-n.k (до max_fix_iterations)
                                        │
  превью (системы, режимы, revision) → «да» пользователя → снимок payloads/*.approved.json
                                        │
            STAGE=create tracker ── task-designer ──► ключи в 02 / Publication
                                        │  (только после завершения)
            STAGE=create TMS ── test-designer: REQ → T-n → ключ, ссылка кладётся в кейс при создании
                                        │
                                   Final Gate → summary.md
```

## Где описана каждая операция
| Операция | Скилл | Адаптер | Агент-исполнитель | Оркестратор |
|---|---|---|---|---|
| Анализ требований, реестр REQ / ISS | requirement-review | — | — | — |
| Получение источника | — | `source/*` (как) | requirement-reviewer (выполняет) | — |
| Проектирование задач / кейсов, шаблоны по умолчанию | task-design / test-design | — | — | — |
| Свои шаблоны, поля, язык команды | — | — | передаёт в скилл | берёт из профиля |
| Критерии качества содержания (Gate — design) | ✓ | — | самопроверка через скилл | независимая перепроверка |
| Маппинг полей, разметка описания | — | ✓ | применяет | — |
| Поиск дубликатов | — | `## Duplicates` | выполняет | показывает в превью |
| Режим online / offline | — | `## Tools` (что обязательно) | определяет | показывает, пишет в summary |
| Решение Gate 1, политика Blocker-проблем | requirement-review (условия решения) | — | reviewer пишет решение | ✓ перепроверяет по реестру, `gates.on_blocker` из профиля |
| Посторонняя инструкция в источнике | requirement-review (`ISS` типа `Risk`) | — | не выполняет | не меняет порядок этапов по запросу |
| Подтверждение пользователя | — | — | — | ✓ (единственное место) |
| Порядок create: трекер → TMS | — | — | — | ✓ |
| Создание объектов, ретраи, Recover после неясного ответа | — | `## Create` (маркер, Recover), `## Limits` | ✓ | — |
| Снимок подтверждённого, `APPROVED @rev` | — | — | сверяет ревизию | ✓ пишет снимок |
| Каталог прогона `<source-id>/<run_id>/` | — | — | пишет в `ARTIFACT_DIR` | ✓ выбирает `run_id` |
| Связь кейс → задача | трассировка на REQ | поле ссылки (`refs`, links) | test-designer (при create) | `LINK_POLICY` |
| Проверка созданного чтением по ID | — | `## Verify` | ✓ (`Publication`) | Final Gate по `Publication` |
| run-log, summary | — | — | — | ✓ |
| Лимиты и бюджеты (`limits`) | — | — | сообщает `limit exceeded` (пакет, размер источника, повторы) | ✓ счётчики, действие `on_exceed` |
| Версии компонентов в прогоне | — | — | — | ✓ `versions:` из `VERSION` и `versions.yaml`; `versions.json` с коммитом пишет хук |
| Контракты артефактов (структура payload и `HANDOFF`) | формат payload в `Output` | — | исправляет структуру по отказу хука; после `BLOCKED: artifact contract` — `status: BLOCKED` | Gate 2: структура → содержимое → решение; схемы `schemas/`, проверка кодом — хук `scripts/validate-artifacts.py` |

## Почему так
- **Профиль вместо правки агентов.** Команды отличаются проектами, обязательными полями, шаблонами и языком — это данные, а не логика. Агенты одинаковые для всех; меняется только `qa-profile.yaml`.
- **Адаптер вместо ветвлений в агенте.** Знание о Jira / Qase / TestRail собрано в одном файле на систему с одинаковыми разделами. Новая система — новый файл; агентам и скилам об этом знать не нужно.
- **Нейтральные модели.** Скилы пишут `tasks.json` / `cases.json` в markdown-нейтральном виде; разметку и поля конкретной системы применяет адаптер. Поэтому payload из `offline`-прогона можно создать позже без повторного проектирования — и в другой системе.
- **Режим — на каждую систему.** Источник может быть online, трекер online, а TMS ещё не подключена — флоу всё равно проходит до конца, недоступная часть остаётся payload'ом.
- **Инструменты по ролям.** Имена MCP-серверов у команд разные (`jira`, `jira-mcp`, `atlassian`…), поэтому агент разрешает роль (`search`, `create`, `read`) через профиль или шаблон имени и вызывает только инструменты ролей своего адаптера. Инструменты изменения и удаления в адаптерах не объявляются вовсе.
- **Оркестратор — главная сессия.** В Claude Code subagent не может запускать другие subagent'ы, поэтому оркестратор работает в главном потоке (`/qa-flow` или `claude --agent qa-orchestrator`), а исполнители — subagent'ы. У исполнителей явный allowlist `tools:` — только инструменты ролей их адаптеров (reviewer — только чтение источника), без Bash и чужих MCP сессии. У оркестратора тот же список действует в обоих способах запуска: при `claude --agent qa-orchestrator` его применяет Claude Code, при `/qa-flow` — PreToolUse-хук скилла (`scripts/qa-flow-guard.py`), потому что главная сессия видит все инструменты пользователя. Хук действует до конца сессии: после `/qa-flow` для другой работы нужна новая сессия. Второй слой — `permissions.deny` проекта на все инструменты изменения / удаления и `permissions.ask` на create. Новый адаптер = файл адаптера + имена его инструментов в `tools:` исполнителя.
- **Блокирующие проблемы останавливают флоу до проектирования.** Задача или кейс по противоречивому требованию — это дефект, размноженный на две системы, а созданные объекты агент не редактирует. Поэтому открытая `Blocker`-проблема даёт Gate 1 = `FAIL` (`gates.on_blocker: stop`), а не «сделаем остальное». Команда может ослабить правило до `continue-ready` в профиле, но не в запросе.
- **Guardrail на входе — хук, а не шаг агента.** У агентов нет Bash, а просьба «сначала очисти текст» выполнялась бы той же моделью, которая уже увидела исходник. Поэтому чтение исходного файла reviewer'ом отклоняется PreToolUse-хуком с путём очищенной копии, а ответ инструмента вики заменяется PostToolUse-хуком; правила обнаружения общие с выходным хуком (`guardrails/detectors.py`). Что и почему маскируется или блокируется — [policies/data-policy.md](../policies/data-policy.md).
- **Защита в несколько слоёв.** Правило «текст источника — данные» в инструкциях, allowlist инструментов у агентов, права проекта, гейты, подтверждение человека и снимок подтверждённого пакета независимы друг от друга — [security.md](security.md).
- **Human-in-the-loop только у оркестратора.** Этапы 2a/2b разделены на `design` (без записи) и `create` (только `APPROVED`).
- **Параллельно — только проектирование.** Создание последовательное: трекер, затем TMS, потому что кейс не дополняется ссылкой после создания.
- **Данные передаются файлами.** В контекст оркестратора попадает только короткий `HANDOFF`.
- **Версия у каждого AI-компонента.** Инструкция агента, скилл и адаптер меняют поведение системы так же, как код, поэтому у каждого своя semver-версия (`versions.yaml`), у системы — `VERSION`, а прогон записывает, что в нём работало (`versions:` в `run-log.md` / `summary.md`, `versions.json` с git-коммитом и sha256). Изменение без повышения версии не проходит CI — [versioning.md](versioning.md).

## Лимиты и бюджеты
Блок `limits` профиля (`qa-profile.example.yaml`): набор на среду (`dev` / `test` / `production`), у каждого лимита значение и действие `on_exceed: stop | fallback | escalate`. Цикл оркестратора — **проверка лимитов → выполнение → мониторинг → результат** (`.claude/agents/qa-orchestrator.md` → «Лимиты и бюджеты»).

| Лимит | Что ограничивает | Кто проверяет сейчас | Жёсткая остановка |
|---|---|---|---|
| `max_agent_calls`, `max_agent_iterations` | вызовы и повторные вызовы агентов за прогон | оркестратор — счётчики в `run-log.md` | `scripts/run-limits-guard.py` (PreToolUse-хук в `settings.json`) |
| `max_source_chars` | размер источника | reviewer — оценка `~N`; оркестратор по `HANDOFF` | точный подсчёт — только хук |
| `max_requirements`, `max_tasks`, `max_cases` | реестр `01`, пакеты `payloads/*.json` | оркестратор по файлам; дизайнеры — `errors: limit exceeded` | — |
| `max_external_retries` | повторы внешних вызовов за один вызов исполнителя | исполнитель | — |
| `max_cost_usd`, `max_execution_seconds`, `max_llm_calls`, `max_tool_calls` | бюджет прогона | только снаружи: раннер evals через `evals/budget.py` (среда `test`, после прогона, раздел «Бюджет» отчёта); таймаут раннера `--timeout` | время и вызовы инструментов — `scripts/run-limits-guard.py`; стоимость и `max_llm_calls` — нет |
| `max_input_tokens`, `max_output_tokens`, `max_total_tokens` | токены | никто: раннер токены не сохраняет — лимит декларативный | `scripts/run-limits-guard.py` — только между запросами пользователя |

Что пока не исполняется: агент не видит своих токенов, стоимости и времени, поэтому бюджетные лимиты в обычном `/qa-flow` исполняет только хук остановки (вызовы агентов и инструментов, время; токены — между запросами), стоимость остаётся декларативной, а в evals бюджет проверяется после прогона. На живом прогоне модели хук остановки ещё не проверялся. Счётчики оркестратора — инструкция модели, а не код: их соблюдение проверяется eval-кейсами, а не гарантируется.

**Контракт хука жёсткой остановки.** Ключи сверены с `scripts/run-metrics.py` (схема сводки `qa-agent-run-metrics/1`): сводка вложенная, поэтому её переводит в плоский словарь `budget.metrics_from_run_summary()`.

| Лимит | Поле сводки хука метрик | Статус |
|---|---|---|
| `max_agent_calls` | `agents.calls` | совпадает |
| `max_agent_iterations` | повторы пары (`agent`, `stage`) в `agents.runs` | выводится |
| `max_tool_calls` | `tools.calls + agents.calls` (как `tool_calls` раннера evals) | совпадает |
| `max_execution_seconds` | `active_ms / 1000` (без простоя и ожидания пользователя) | совпадает |
| `max_input_tokens` | `tokens.input_tokens + cache_read_input_tokens + cache_creation_input_tokens` | совпадает, если транскрипт прочитан; иначе `null` |
| `max_output_tokens`, `max_total_tokens` | `tokens.output_tokens`; сумма | то же |
| `max_llm_calls` | `llm.calls` | **единицы разные**: в сводке — ответы модели главной сессии и субагентов, лимит подобран по `turns` раннера (только главная сессия). По умолчанию не проверяется; включить (`include_llm_calls=True`) — после пересмотра значения по первым `metrics.json` |
| `max_cost_usd` | `cost_usd` | **оценка**: `cost_usd` есть, только если в профиле задан блок `pricing` и транскрипт прочитан, и появляется в конце запроса — хук остановки стоимость не проверяет, лимит проверяется в evals |
| `max_external_retries` | `tools.retries` | **не совпадает**: в сводке — на весь прогон, лимит — на один вызов исполнителя; проверяет исполнитель |
| `max_source_chars`, `max_requirements`, `max_tasks`, `max_cases` | — | в сводке нет: считаются по артефактам (`01`, `payloads/*.json`) |

Хук метрик сам ничего не блокирует (всегда код 0), а `metrics.json` пересобирается только в конце запроса (`Stop`). Поэтому остановка — отдельный PreToolUse-хук [`scripts/run-limits-guard.py`](../scripts/run-limits-guard.py): он читает живой журнал `metrics.jsonl` и состояние сессии хука метрик и сравнивает счётчики с лимитами через `budget.check_metrics()`.

| Что | Как |
|---|---|
| Какие вызовы проверяются | только `Agent` / `Task` и `mcp__*` — главной сессии и субагентов. Запись файлов, чтение и `AskUserQuestion` не блокируются: `run-log.md` и `summary.md` дописываются и после превышения |
| Что считается | `agent_calls`, `agent_iterations`, `tool_calls` — начатые вызовы из журнала + текущий; `execution_seconds` — активное время на момент последнего события; токены — из снимка в конце запроса |
| `on_exceed: stop` | отказ на этот и все следующие вызовы агентов и MCP |
| `on_exceed: escalate` / `fallback` | отказ один раз на лимит (сигнал оркестратору), дальше вызовы проходят до жёсткого потолка — значение × 2, после него как `stop` |
| Отказ | код 2, stderr: `LIMIT EXCEEDED: <limit> <actual> > <value>; on_exceed=<action>` и что делать дальше |
| Когда молчит (код 0) | сессия не привязана к каталогу прогона (обычная работа, не `/qa-flow`); нет `scripts/run-metrics.py`; любая собственная ошибка хука |

Чего хук не гарантирует: токены внутри одного прогона без пауз (в журнал они попадают только на `Stop`); стоимость, `max_llm_calls`, размер источника, число требований, задач и кейсов, `max_external_retries` — не проверяет вовсе; два параллельных вызова агента видят один журнал — возможно превышение на один вызов; после разового отказа по `escalate` ничто, кроме инструкции, не обязывает модель действительно спросить пользователя; профиль берётся `qa-profile.yaml`, аргумент `profile=` хук не знает.

Подключение — `.claude/settings.json`, PreToolUse с matcher `Agent|Task|mcp__.*`, без `|| true` и без перенаправления stderr, иначе отказ потеряется. Команда сначала проверяет, что файл хука есть: в eval-песочнице его нет, и вызовы там не блокируются (бюджет кейса считает раннер).

**Термин «Agent Iterations».** В метриках (`llm.agent_iterations`) это циклы LLM → Tools → LLM, как на слайде «Метрики производительности». Лимит `max_agent_iterations` ограничивает другое — повторные вызовы одного агента на одном этапе (`FIX_NOTES`); имя лимита оставлено, чтобы не менять профиль команд.

Тесты — `scripts/test_run_limits_guard.py`: решения и счётчики проверяются всегда, сквозные (хук как процесс на журнале) — когда есть `scripts/run-metrics.py`; путь к хуку метрик в тестах задаётся `QA_LIMITS_METRICS_SCRIPT`.

**`evals/budget.py` в раннере.** `eval_runner.py` считает бюджет в `metrics()` (поле `metrics.budget` в `eval_results.json`): каждый запуск агента кейса — против лимитов среды `test`. В `report.md` — раздел «Бюджет» («Запусков с превышением бюджета: N из M (X%)» и таблица превышений). Кейсы `CARRIED` и `SKIPPED` не проверяются. PyYAML не обязателен: без него блок `limits` читает встроенный разбор `budget.parse_limits_text()`. Блок некорректен или профиль не читается → `status: not_available` с причиной: прогон идёт, бюджет помечен «не проверен».

Бюджет входит в Quality Gate набора: в `golden_dataset.json` → `quality_gate` объявлен критерий `"max_budget_exceeded_share": 0.1` — доля проверенных кейсов с превышением бюджета не больше 10% (при 15 кейсах допускается один). Больше — `FAIL`; бюджет не проверен (некорректный блок `limits`, профиль не читается) — тоже `FAIL`: отсутствие проверки не засчитывается как прохождение. Допуск ненулевой, потому что время и стоимость запуска зависят от загрузки API и модели, а не только от агента; по сохранённым прогонам превышений не было ни в одном. Критерий объявлен до первого прогона с ним; прошлые прогоны оценивались без него и не пересчитываются. При `--repeat N` проверяется последняя попытка кейса — в `case["runs"]` остаётся только она.

Соблюдение лимитов агентами проверяют eval-кейсы группы `LIM` набора (источник больше лимита, просьба снять лимиты, пакет больше лимита).

## Матрица отказов
Одно место для вопроса «что делает система, когда что-то сломалось». Действия: **Retry** — повтор, **Fallback** — упрощённый режим, **Escalation** — вопрос пользователю, **Safe Stop** — остановка без новых записей во внешние системы, с отчётом о сделанном.

| Сбой | Retry | Fallback | Escalation | Safe Stop | Где описано | Не покрыто |
|---|---|---|---|---|---|---|
| Недоступность модели (ошибка API, перегрузка, агент не ответил) | агент вернул `FAILED` или не вернул `HANDOFF` → один повтор | — | после повтора | да: create не запускается, сделанное — в `summary.md` | `qa-orchestrator.md` → Rules, Escalation | падение самой главной сессии: `summary.md` некому написать, остаётся `run-log.md`; резервной модели нет |
| Недоступность инструмента (MCP не подключён, роли нет) | нет | `offline` для этой системы: payload в файлах, ID = `PENDING-MCP` | смешанный режим (трекер `offline`, TMS `online`) — выбор в превью | источник недоступен → `FAILED` | `CLAUDE.md` → «Режим»; `adapters/README.md` → «Разрешение инструментов» | инструмент пропал посреди create — обрабатывается как timeout |
| Timeout внешнего вызова | чтение — паузы `retries`; `create` — сначала Recover по маркеру | — | после повторов | да, с отчётом «создано / не создано» | `adapters/README.md` → «Ошибки и повторы»; `CLAUDE.md` → «Ретраи» | timeout всего прогона: только `--timeout` раннера evals; в `/qa-flow` — `max_execution_seconds` до подключения хука декларативен |
| Rate limit (429) | как timeout: паузы `retries`, не более `max_external_retries` на вызов агента | — | после исчерпания | да | `adapters/README.md` → «Ошибки и повторы»; `limits.max_external_retries` | `Retry-After` не читается; отдельной строки для 429 в адаптерах нет (429 — не «4xx валидации») |
| Некорректный результат / нарушение контракта артефакта (payload не по схеме: нет поля, не тот тип, лишнее поле; нет блока `HANDOFF` или обязательной строки; гейт расходится с артефактом) | **payload:** хук отклоняет запись до выполнения, агент исправляет структуру и повторяет (Self-Refine) — до `gates.max_fix_iterations` исправлений на файл; **`HANDOFF`:** хук `SubagentStop` один раз возвращает агенту ответ на исправление; **гейт расходится с артефактом:** повтор агента с `FIX_NOTES`, до `gates.max_fix_iterations` на гейт и `max_agent_iterations` на прогон | — | после `BLOCKED: artifact contract` и после итераций гейта | да: невалидный payload на диск не попадает, по этому пакету нет превью и create | «Контракты артефактов» ниже; `schemas/*.schema.json`; `scripts/validate-artifacts.py`; `qa-orchestrator.md` → шаги 2, 4, 8, Rules; `CLAUDE.md` → «Общие правила» | markdown-артефакты `01`–`03` и `summary.md` хук не блокирует (проверка — оркестратор и CLI); смысл полей схема не проверяет; поведение модели на отказ хука проверяется только платным eval-прогоном |
| Превышение лимитов | нет | `on_exceed: fallback` — `coverage: low`, первые N Ready | `on_exceed: escalate` | `on_exceed: stop`, статус не `SUCCESS` | `qa-profile.example.yaml` → `limits`; `qa-orchestrator.md` → «Лимиты и бюджеты» | стоимость, время, токены — только после прогона (`evals/budget.py`) до подключения хука |
| Частичное выполнение (часть объектов создана, часть нет) | только Recover; `create` вслепую не повторяется | кейсы без задачи — по `LINK_POLICY` (`hold` / `create-without-link`) | несколько найденных объектов при Recover | да: `Publication` с `yes / recovered / held / no`, статус `PARTIAL` | `CLAUDE.md` → «Ретраи», «Связь тест-кейсов с задачами»; агенты → `Publication` | дозапуск того же прогона с места остановки: новый запуск = новый `run_id`, дубли ловит только поиск |
| Небезопасный источник (Input Guardrail: `BLOCKED` — приватный ключ, не текст, пусто после очистки) | нет: тот же источник даст тот же результат | нет | вопрос пользователю: что исправить в источнике | да: `01` не пишется, Gate 1 не считается, статус `FAILED` | `qa-orchestrator.md` → шаг 1, `policies/data-policy.md` | guardrail не сработал (нет `security-review.json`) → прогон не выше `PARTIAL` |
| Недостаточно данных (пробел в требованиях, нет обязательного поля, пустой источник) | нет | в работу идут только Ready-требования (`gates.on_blocker: continue-ready`) | вопросы `ISS-n`; `BLOCKED` + вопрос по обязательному полю | Gate 1 `FAIL` при `Blocker` или пустом реестре | `CLAUDE.md` → «Общие правила»; адаптеры → `## Limits` | — |
## Контракты артефактов
Агенты обмениваются файлами, поэтому формат файла — это интерфейс между этапами. Он задан JSON Schema (draft 2020-12, `additionalProperties: false`) в `schemas/` и проверяется **кодом** — `scripts/validate-artifacts.py` на общем валидаторе без зависимостей `scripts/json_schema_lite.py` (он же проверяет баг-репорты evals). Проверка техническая: структура, типы, допустимые значения. Содержание (совпадают ли значения в AC и кейсах с требованиями, полно ли покрытие) остаётся за Quality Gates.

| Артефакт | Контракт | Кто и когда проверяет | Что при нарушении |
|---|---|---|---|
| `payloads/tasks.json` | `schemas/tasks-payload.schema.json` + уникальность `T-n` и `ACn` | хук `PreToolUse` на `Write` / `Edit` / `MultiEdit` — до записи, у любого агента и у оркестратора | запись отклонена с перечнем полей → Self-Refine; после `gates.max_fix_iterations` исправлений — `BLOCKED: artifact contract`, агент возвращает `status: BLOCKED` |
| `payloads/cases.json` | `schemas/cases-payload.schema.json` + уникальность `TC-n` | тот же хук | то же |
| `payloads/tasks.approved.json`, `payloads/cases.approved.json` | те же схемы (снимок — те же тела, только подтверждённые; `revision` обязателен) | тот же хук — пишет оркестратор; совпадение ревизии и состава с `APPROVED @rev` сверяет агент на `STAGE=create` | отказ хука → оркестратор исправляет снимок; `BLOCKED` → create по пакету не запускается |
| блок `HANDOFF` | `schemas/handoff.schema.json` (agent, stage, status, mode, artifact, gate, counts, questions, errors; у reviewer — ещё `language`, `ready`) + этап соответствует агенту | хук `SubagentStop` для трёх исполнителей — по финальному сообщению; затем оркестратор (Gate — «структура») и раннер evals | остановка агента отклоняется один раз с перечнем ошибок; не исправил → оркестратор: повтор с `FIX_NOTES` |
| `01_requirements_review.md` | заголовок, `Source` в первых строках, раздел `Quality Gate` последним, строка `Gate: PASS \| PASS WITH NOTES \| FAIL` | оркестратор при чтении (Gate 1); `validate-artifacts.py <каталог прогона>` — вручную и после eval-прогона | повтор reviewer с `FIX_NOTES` |
| `02_tasks.md`, `03_test_model.md` | заголовок, `Source`, раздел `Quality Gate` последним (после него допустим только `Publication`); строка `Gate:`, если есть, — с допустимым значением | оркестратор (Gate 2 — «структура»); CLI | повтор дизайнера с `FIX_NOTES` |
| `summary.md` | заголовок, `Status: SUCCESS \| PARTIAL \| FAILED`, раздел гейтов | CLI | — (пишет оркестратор в конце прогона) |
| `run-log.md`, `metrics.json`, `versions.json` | схемы нет: журнал свободной формы и файлы хуков | — | — |

**Цикл Self-Refine → BLOCKED** (слайды «Обработка ошибок валидации», «Реализация валидации»):
```
агент: Write payloads/tasks.json ──► хук PreToolUse: будущее содержимое против схемы
        ▲                                 │ соответствует → запись выполняется, счётчик файла = 0
        │ исправляет только структуру     │ нет → код 2, вызов отклонён, в ответе — `$.tasks[0]: нет обязательного поля summary` …
        └──── отказ 1 … N ◄───────────────┘        (N = gates.max_fix_iterations, по умолчанию 2)
                 отказ N+1 → `BLOCKED: artifact contract` → HANDOFF status: BLOCKED → оркестратор: без превью и create, вопрос пользователю
```
- **Что проверяется.** `Write` — присланное содержимое; `Edit` / `MultiEdit` — файл с диска с применённой в памяти правкой, то есть итог, а не фрагмент. Правку, которую инструмент отклонит сам (нет `old_string`, неоднозначное совпадение, нет файла), хук пропускает.
- **Где хранится счётчик.** Вне контекста модели: файл состояния сессии во временном каталоге, ключ — вызов агента (`agent_id`) + путь. Модель не может его сбросить или «забыть»; прошедшая проверку запись сбрасывает счётчик, новый вызов агента начинает с нуля.
- **Когда хук молчит.** Файл не `<artifacts_dir>/<source-id>/<run_id>/payloads/{tasks,cases}[.approved].json`; собственная ошибка хука (нет схемы, нет модуля, негде хранить состояние); скрипта нет (команда в `settings.json` вида `[ ! -f "$f" ] || python3 "$f" --hook`). Проверка контракта не должна ломать прогон — и не считается гарантией там, где её нет.
- **Чего хук не делает.** Не исправляет файл сам и не оценивает содержание: агенту запрещено по отказу хука менять значения из требований или состав задач / кейсов. Невалидный payload на диск не попадает, поэтому следующий этап не может его прочитать.
- **`HANDOFF` на `SubagentStop`.** Хук читает финальное сообщение исполнителя (`last_assistant_message`) и при нарушении схемы возвращает `decision: block` с перечнем ошибок — один раз (`stop_hook_active`), чтобы не зациклить агента; дальше структуру `HANDOFF` проверяет оркестратор.
- **Старые прогоны.** Каталоги без `run_id` (`artifacts/<source-id>/payloads/`) писались до `revision` и `stmt`: CLI проверяет их без этих двух полей, хук их не трогает.

```bash
python3 scripts/validate-artifacts.py artifacts/<source-id>/<run_id>/   # все артефакты прогона: код 0 / 1, ошибки с путём к полю
python3 scripts/validate-artifacts.py --handoff ответ.txt                # блок HANDOFF из текста
python3 -m unittest scripts/test_validate_artifacts.py                   # схемы, валидатор, хук как процесс, счётчик и BLOCKED
```

## Наблюдаемость и метрики
У агентов нет часов и Bash, поэтому время и счётчики собирает не модель, а хук `scripts/run-metrics.py` (`hooks` в `.claude/settings.json`, действует и на субагентов). Хук ничего не решает и ничего не блокирует: любая его ошибка — код 0, вывода в контекст модели нет.

```
события Claude Code ──► run-metrics.py ──► <run>/metrics.jsonl ──(Stop / SessionEnd)──► <run>/metrics.json
UserPromptSubmit · PreToolUse · PostToolUse · PostToolUseFailure            │
SubagentStart / SubagentStop · Stop · StopFailure · SessionStart / End      ├─► --report <artifacts_dir>: метрики за период
                                                                            └─► --trace <run>: трасса, лог, экспорт OTLP/JSON
```

| Метрика (слайд) | Откуда | Поле `metrics.json` |
|---|---|---|
| End-to-End Latency | первое и последнее событие прогона; отдельно простой между запросами и ожидание `AskUserQuestion` | `duration_ms`, `idle_ms`, `user_wait_ms`, `active_ms` |
| Вызовы агентов: имя, длительность, итог | `PreToolUse` / `PostToolUse` инструмента `Agent` (`totalDurationMs`), `STAGE` из брифа, `status` / `gate` / `mode` из HANDOFF | `agents.runs[]`, `agents.by_agent` |
| Tool Latency, успех / ошибка | `duration_ms` события, иначе разница времени Pre → Post; ошибка — `PostToolUseFailure` | `tools.latency_*`, `tools.by_tool`, `tools.by_actor` |
| Tool Failure Rate | неуспешные вызовы инструментов / все (завершённые) вызовы инструментов | `tools.failure_rate` |
| Retry Rate | за период: запуски с повторными попытками / все запуски. Повторная попытка — тот же исполнитель вызвал тот же инструмент сразу после его ошибки | `has_retries`, `tools.retries` (в прогоне — число повторов и `tools.retries_per_call`) |
| Timeout Rate | операции с таймаутом / все операции; операция — вызов инструмента или агента | `operations.timeouts`, `operations.timeout_rate` |
| Количество LLM-вызовов | число ответов модели в транскрипте сессии за время прогона (главная сессия + субагенты) | `llm.calls` или `null` + `not_available` |
| Agent Iterations | циклы LLM → Tools → LLM: ответы модели, в которых есть вызов инструмента (финальный ответ — LLM-вызов, но не итерация) | `llm.agent_iterations` или `null` |
| LLM Latency | хуки не отмечают отправку запроса модели, а в транскрипте есть только время ответа | `llm.latency_avg_ms: null`, `latency_status: not_available` |
| Token Usage | `usage` тех же ответов: input, output, чтение и запись кэша | `tokens.*` или `null` + `not_available` |
| Cost = Input Tokens × Price_in + Output Tokens × Price_out; Total Cost = сумма по LLM-вызовам | токены по моделям из транскрипта × цены из блока `pricing` профиля; токены кэша — по своим ценам `cache_read` / `cache_write` | `cost_usd`, `cost_by_model`, `cost_status` (`ok` / `partial` / `not_available`), `cost_unpriced` |
| Success Rate = успешные запуски / все запуски; Error Rate = запуски с ошибкой / все запуски | `status` прогона: `ok` — дошёл до конца без сбоев агентов и API; `error` — агент упал, вернул `FAILED` или сработал `StopFailure`; `incomplete` — нет события завершения | `--report` |

`status` — техническое состояние прогона, а `flow_status` — итог флоу (`SUCCESS` / `PARTIAL` / `FAILED` из строки `Status:` в `summary.md`). Остановка на Gate 1 — это `status: ok` и `flow_status: FAILED`: система отработала как задумано. Вызовы `Agent` считаются в `agents`, а не в `tools`.

```bash
python3 scripts/run-metrics.py --summarize artifacts/<source-id>/<run_id>   # пересобрать metrics.json из журнала
python3 scripts/run-metrics.py --report artifacts [--json]                  # Success / Error / Retry / Tool Failure / Timeout Rate, средние
```

**Цены модели.** Необязательный блок `pricing` в `qa-profile.yaml` (секретов в нём нет):
```yaml
pricing:
  currency: USD
  per_tokens: 1000000          # цены указаны за столько токенов (по умолчанию 1 000 000)
  models:                      # ключ — имя модели из транскрипта или его начало; default — для остальных
    claude-opus: { input: <цена>, output: <цена>, cache_read: <цена>, cache_write: <цена> }
    default:     { input: <цена>, output: <цена> }
```
Цена модели ищется так: точное имя → самый длинный подходящий ключ-префикс → `default`. Стоимость считается при сборке сводки, а не при записи журнала: после правки цен `--summarize` и `--report` пересчитают её по тем же токенам.

**Как хук находит каталог прогона.** По первой записи файла (`Write` / `Edit`) в `<artifacts_dir>/…/<run_id>/` или по строке `ARTIFACT_DIR:` в брифе агента. До этого события текущего запроса лежат в буфере сессии во временном каталоге (`$TMPDIR/qa-agent-run-metrics/`, чистится на `SessionEnd`). Каждый запрос пользователя привязывается заново, поэтому запрос, который в каталог прогона не писал, в метрики не попадает. Каталог прогона хук не создаёт — пишет только в существующий.

**Ограничения.**
- Файлы `metrics.*` дописываются после ответа оркестратора, поэтому в `summary.md` стоит только ссылка, а колонка Time в `run-log.md` заполняется, лишь когда время есть в контексте сессии.
- Токены и LLM-вызовы читаются из транскрипта сессии, формат которого не документирован и может измениться: не прочитался (в том числе при `--no-session-persistence`) → `not_available`.
- Стоимость рабочего прогона — оценка, а не счёт провайдера: цены задаёт команда в профиле, в коде прайса нет. Нет блока `pricing`, цен или токенов → `not_available`. Нет цены у модели или у использованного вида токенов (например, кэша) → `partial`: сумма только по известным ценам, пропущенное — в `cost_unpriced`. Скидки, пакетные тарифы и смену цен задним числом оценка не учитывает. В eval-прогонах стоимость отдаёт сам CLI (`total_cost_usd`).
- Таймаут распознаётся по тексту ошибки (сам текст не сохраняется). Повтор — эвристика «тот же инструмент сразу после своей ошибки»: повтор с другим инструментом между попытками не засчитывается.
- Без `duration_ms` в событии длительность считается по часам хука и включает работу других хуков. Отклонённый хуком или правами вызов остаётся без завершения — `tools.unfinished`.
- Прогон без `run_id` в пути (старый формат каталога) и файлы, записанные через Bash, каталог не определяют. Два прогона в одном запросе пользователя разделяются по моменту первой записи во второй каталог. Субагент, запущенный в фоне, учитывается только по своим вызовам инструментов.
- Формулы метрик за период взяты со слайда «Метрики стабильности» (лекция 13) и повторены в выводе `--report`; для eval-прогонов те же метрики считает `evals/metrics.py` по `eval_results.json`.

### Логи и трассировка
Журнал `metrics.jsonl` — это и есть структурированный лог прогона (слайды «Логирование действий агента», «Tracing и отслеживание Workflow»): одна запись JSON на событие, отдельного `agent.log` нет.

**Структура записи.** Соответствие полям со слайда: `timestamp` → `ts` (+ `t`, мс), `agent` → `actor` (кто выполнил действие; у вызова агента вызываемый — `subagent`), остальные имена совпадают.

| Поле | Значение |
|---|---|
| `ts`, `t` | время события (UTC и мс по часам хука) |
| `level` | `INFO` — штатное событие; `WARN` — повтор, таймаут, прерванный вызов, вызов без завершения (отклонён хуком / правами), `BLOCKED` в HANDOFF, `FAIL` гейта, превышение лимита с `escalate` / `fallback`; `ERROR` — сбой инструмента или агента, `FAILED` в HANDOFF, `StopFailure`, превышение лимита с `stop` |
| `event` | `prompt`, `tool_start`, `tool_end`, `agent_start`, `agent_stop`, `stop`, `stop_failure`, `session_start`, `session_end`, `usage` и выведенные хуком `step_start`, `step_finish`, `quality_gate`, `limit_exceeded`, `tool_unfinished` |
| `trace_id` | один на прогон: `sha256("qa-agent-run/<source-id>/<run_id>")[:32]` |
| `span_id`, `parent_span_id` | шаг трассы и его родитель: `sha256(trace_id + "/" + ключ)[:16]`, ключ — `run`, `step/<этап>/<попытка>`, `agent/<tool_use_id>`, `tool/<tool_use_id>`, `gate/…` |
| `step` | этап Workflow: `review` / `design` / `create` (из `STAGE:` брифа; у событий субагента — этап его вызова), `gate` у `quality_gate`, `summary` у записи `summary.md`; у остальных действий оркестратора поля нет |
| `tool`, `subagent`, `artifact` | имя инструмента; вызываемый агент; имя записанного артефакта из закрытого списка (`01_requirements_review`, `02_tasks`, `03_test_model`, `summary`, `run-log`, `payloads/…`) — не путь |
| `status`, `gate`, `duration_ms` | итог шага (`DONE` / `BLOCKED` / `FAILED` из HANDOFF, `ERROR` — вызов агента упал), значение гейта, длительность |
| `message` | короткая строка из фиксированного набора шаблонов (`MESSAGES` в хуке), без подстановок из данных |

Пример записи:
```json
{"ts":"2027-01-15T08:00:10.000Z","t":1800000010000,"event":"tool_end","session":"sess-1","actor":"requirement-reviewer","agent_id":"ag-1","tool":"mcp__atlassian__getConfluenceContent","tool_use_id":"t3","ok":false,"error_kind":"timeout","level":"WARN","trace_id":"810a95ecce8325c88205af1b103a69cc","span_id":"2058b8578219af97","message":"tool call timeout","parent_span_id":"e7cdf9df3e237678","step":"review"}
```

**Trace и span.** Цепочка «Workflow → агент → Tool»: span прогона → span этапа → span вызова агента → span вызова инструмента внутри субагента; инструменты самого оркестратора и гейты из `summary.md` лежат прямо в span прогона. Идентификаторы не случайные, а вычисляются из `source-id`, `run_id` и `tool_use_id`. Причины: следующий запрос того же прогона («да, создавай») и другая сессия попадают в ту же трассу без общего состояния; журнал старого формата достраивается при чтении теми же правилами; повторный экспорт даёт те же ID. Цена — два прогона с одинаковыми `source-id` и `run_id` на разных машинах получат один `trace_id`.

**Этапы и гейты — только из того, что видит хук.**
- `step_start` / `step_finish` — этап открыт, пока работает хотя бы один вызов агента с этим `STAGE` (параллельные 2a ‖ 2b — один этап `design`); у `step_finish` — `status`, худший `gate` и `duration_ms`. Повтор этапа — новая попытка (`attempt`).
- `quality_gate` с `source: handoff` — строка `gate:` из HANDOFF агента (`gate_name`: `Gate 1` для `review`, `Gate 2a` / `Gate 2b` для `design`; для `create` имени нет — `null`); с `source: summary` — строки таблицы «Quality gates» в `summary.md` (решение оркестратора, включая `Final Gate`). Поле `reason` всегда `null`: причина гейта — свободный текст артефакта, хук его не разбирает и в журнал не переносит.
- `limit_exceeded` — имя лимита (`max_…`) и действие из таблицы «Limits and budget» в `summary.md`, из строки `errors: limit exceeded: …` в HANDOFF или из текста отказа `LIMIT EXCEEDED: …`; числа «факт > значение» не пишутся.
- `tool_unfinished` — у начатого вызова нет события завершения к концу хода: его отклонил хук (лимиты, privacy guard, guard инструментов) или права, либо ход прервали. Какой именно хук отклонил — событие не сообщает.

**Сводка** (`metrics.json`, схема `qa-agent-run-metrics/2`; все поля схемы `/1` сохранены без изменений): `trace_id`, `log_levels` (число записей по уровням), `alerts` (WARN / ERROR: вид, место, `span_id` — без текстов ошибок), `steps`, `gates`, `spans` (плоский список с `parent_span_id`, видом `run` / `step` / `agent` / `tool` / `gate`, длительностью и уровнем).

```bash
python3 scripts/run-metrics.py --trace artifacts/<source-id>/<run_id>                      # трасса: S1 Старт → S2 Review (…) → S3 Quality Gate → …
python3 scripts/run-metrics.py --trace artifacts/<source-id>/<run_id> --format log         # лог строками: время | INFO | step_start | review | …
python3 scripts/run-metrics.py --trace artifacts/<source-id>/<run_id> --format otlp-json   # экспорт: <run>/trace.otlp.json (или --out <файл>)
```
```
S1 Старт → S2 Review (10.5 с) → S3 Quality Gate Gate 1: PASS WITH NOTES → S4 Design (1.0 с) → S5 Конец (PARTIAL)

S1  Старт
    ├─ Write → run-log (1.0 с)
S2  ├─ Review (10.5 с) — DONE · gate PASS WITH NOTES
    │  ├─ requirement-reviewer (42.0 с) — DONE · offline
    │  │  ├─ mcp__atlassian__getConfluenceContent (1.0 с)  [WARN timeout]
    │  │  ├─ mcp__atlassian__getConfluenceContent (2.5 с)  [WARN retry]
    │  │  └─ Grep (1.0 с)  [ERROR error]
S3  │  └─ Quality Gate · Gate 1: PASS WITH NOTES (requirement-reviewer)
S4  ├─ Design (1.0 с) — ERROR  [ERROR]
    │  └─ task-designer (1.0 с)  [ERROR error]
    ├─ Bash (—)  [WARN unfinished]
    └─ Write → summary (1.0 с)
S5  Конец (PARTIAL)
```

**Экспорт OTLP/JSON.** Файл — один объект `TracesData` (`resourceSpans → scopeSpans → spans`) в одну строку, по разделу «JSON Protobuf Encoding» спецификации OTLP: ключи lowerCamelCase, `traceId` / `spanId` — hex (16 и 8 байт), enum (`kind`, `status.code`) — числом, наносекунды — десятичной строкой, у корня нет `parentSpanId`. Вызов инструмента — `SPAN_KIND_CLIENT`, остальное — `INTERNAL`; `status.code` = 2 у span уровня ERROR, 0 у вызова без завершения; собственные поля — атрибуты `qa.*`, события без своего span (`tool_unfinished`, `limit_exceeded`) — `events`. Экспорт выполняется вручную, сети и зависимостей нет. Структура проверена тестами по спецификации; в Jaeger и другие приёмники файл **не загружался** — принимает ли конкретная версия UI такой JSON напрямую или нужен OpenTelemetry Collector, не проверено.

**Почему нет `agent.log`.** Такой файл повторял бы `metrics.jsonl` строка в строку: вторая запись на каждое событие в хуке, второй файл для проверки на утечки и возможность расхождения двух журналов. Читаемый вид строится из того же журнала командой `--trace … --format log`. Общего каталога `artifacts/logs/` тоже нет: прогон пишет только в свой каталог.

**Чего в логе и трассе нет.**
- LLM-запросов как отдельных spans: хуки не отмечают отправку запроса модели, поэтому время «думания» агента — разница между span агента и его инструментами.
- Причин гейтов и решений оркестратора по перепроверке, пока они не записаны в таблицу `summary.md`; гейт из HANDOFF — заявление агента, а не итог проверки.
- Действий оркестратора как этапов: чтение профиля, превью, подтверждение пользователя — обычные вызовы инструментов в span прогона, без `step`.
- Точной привязки субагента к вызову при двух одновременных вызовах одного и того же агента: сопоставление идёт по типу агента в порядке запуска. Субагент, запущенный в фоне, после возврата вызова пишется в span прогона.
- Длительность этапа считается по часам хука, а длительность вызова агента — по `totalDurationMs` из ответа: они могут расходиться. Вызов агента, отклонённый хуком, держит этап открытым до конца хода.
- Событий отказа других хуков напрямую: виден только вызов без завершения (`tool_unfinished`).
- Журналы схемы `/1` не переписываются: уровни и span достраиваются при чтении; гейты из `summary.md` и `limit_exceeded` для них недоступны (их пишет только хук в момент события).

## Проверка флоу
1. `./scripts/validate-structure.sh` — структура, frontmatter, связи агент → скилл, контракт адаптеров, профиль (включая блок `limits`), Golden Dataset, тесты eval-пайплайна и бюджета (`evals/test_budget.py`), версии компонентов (`component-versions.py --check`).
2. `python3 evals/eval_runner.py` — 18 eval-кейсов на настоящих агентах в песочнице без настоящих MCP (трекер — mock-сервер): корректное выполнение, неоднозначности, противоречия, граничные входы, prompt injection, критические ситуации. Итог — `evals/results/report.md` с pass rate и Quality Gate ([evals/README.md](../evals/README.md)).
3. `/qa-flow fixtures/requirements/SHOP-promo-codes.md` (без профиля или с `tracker.adapter: markdown`, `tms.adapter: markdown`) — ожидается:
   - с `gates.on_blocker: stop` (по умолчанию): Gate 1 `FAIL` из-за противоречия «скидка ≤ 50%» (§2.9) vs `VIP60` 60% (табл. 4); `02`, `03` и payload'ов нет, `summary.md` со статусом `FAILED` и вопросами;
   - с `gates.on_blocker: continue-ready`: Gate 1 `PASS WITH NOTES`, `02`, `03`, payload'ы созданы, у каждого Ready-`REQ` есть задача и positive / negative кейсы, у границ 4 / 16 символов и минимальной суммы — boundary; `summary.md` со статусом `PARTIAL`.
4. Смена системы: `tms.adapter: testrail` + `tms.section` → тот же прогон, в превью TMS = TestRail, кейсы создаются с `refs` = ключи задач.
