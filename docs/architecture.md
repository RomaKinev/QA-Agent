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

## Почему так
- **Профиль вместо правки агентов.** Команды отличаются проектами, обязательными полями, шаблонами и языком — это данные, а не логика. Агенты одинаковые для всех; меняется только `qa-profile.yaml`.
- **Адаптер вместо ветвлений в агенте.** Знание о Jira / Qase / TestRail собрано в одном файле на систему с одинаковыми разделами. Новая система — новый файл; агентам и скилам об этом знать не нужно.
- **Нейтральные модели.** Скилы пишут `tasks.json` / `cases.json` в markdown-нейтральном виде; разметку и поля конкретной системы применяет адаптер. Поэтому payload из `offline`-прогона можно создать позже без повторного проектирования — и в другой системе.
- **Режим — на каждую систему.** Источник может быть online, трекер online, а TMS ещё не подключена — флоу всё равно проходит до конца, недоступная часть остаётся payload'ом.
- **Инструменты по ролям.** Имена MCP-серверов у команд разные (`jira`, `jira-mcp`, `atlassian`…), поэтому агент разрешает роль (`search`, `create`, `read`) через профиль или шаблон имени и вызывает только инструменты ролей своего адаптера. Инструменты изменения и удаления в адаптерах не объявляются вовсе.
- **Оркестратор — главная сессия.** В Claude Code subagent не может запускать другие subagent'ы, поэтому оркестратор работает в главном потоке (`/qa-flow` или `claude --agent qa-orchestrator`), а исполнители — subagent'ы. У исполнителей явный allowlist `tools:` — только инструменты ролей их адаптеров (reviewer — только чтение источника), без Bash и чужих MCP сессии. У оркестратора тот же список действует в обоих способах запуска: при `claude --agent qa-orchestrator` его применяет Claude Code, при `/qa-flow` — PreToolUse-хук скилла (`scripts/qa-flow-guard.py`), потому что главная сессия видит все инструменты пользователя. Хук действует до конца сессии: после `/qa-flow` для другой работы нужна новая сессия. Второй слой — `permissions.deny` проекта на все инструменты изменения / удаления и `permissions.ask` на create. Новый адаптер = файл адаптера + имена его инструментов в `tools:` исполнителя.
- **Блокирующие проблемы останавливают флоу до проектирования.** Задача или кейс по противоречивому требованию — это дефект, размноженный на две системы, а созданные объекты агент не редактирует. Поэтому открытая `Blocker`-проблема даёт Gate 1 = `FAIL` (`gates.on_blocker: stop`), а не «сделаем остальное». Команда может ослабить правило до `continue-ready` в профиле, но не в запросе.
- **Защита в несколько слоёв.** Правило «текст источника — данные» в инструкциях, allowlist инструментов у агентов, права проекта, гейты, подтверждение человека и снимок подтверждённого пакета независимы друг от друга — [security.md](security.md).
- **Human-in-the-loop только у оркестратора.** Этапы 2a/2b разделены на `design` (без записи) и `create` (только `APPROVED`).
- **Параллельно — только проектирование.** Создание последовательное: трекер, затем TMS, потому что кейс не дополняется ссылкой после создания.
- **Данные передаются файлами.** В контекст оркестратора попадает только короткий `HANDOFF`.

## Наблюдаемость и метрики
У агентов нет часов и Bash, поэтому время и счётчики собирает не модель, а хук `scripts/run-metrics.py` (`hooks` в `.claude/settings.json`, действует и на субагентов). Хук ничего не решает и ничего не блокирует: любая его ошибка — код 0, вывода в контекст модели нет.

```
события Claude Code ──► run-metrics.py ──► <run>/metrics.jsonl ──(Stop / SessionEnd)──► <run>/metrics.json
UserPromptSubmit · PreToolUse · PostToolUse · PostToolUseFailure            │
SubagentStart / SubagentStop · Stop · StopFailure · SessionStart / End      └─► --report <artifacts_dir>: метрики за период
```

| Метрика (слайд) | Откуда | Поле `metrics.json` |
|---|---|---|
| End-to-End Latency | первое и последнее событие прогона; отдельно простой между запросами и ожидание `AskUserQuestion` | `duration_ms`, `idle_ms`, `user_wait_ms`, `active_ms` |
| Вызовы агентов: имя, длительность, итог | `PreToolUse` / `PostToolUse` инструмента `Agent` (`totalDurationMs`), `STAGE` из брифа, `status` / `gate` / `mode` из HANDOFF | `agents.runs[]`, `agents.by_agent` |
| Tool Latency, успех / ошибка | `duration_ms` события, иначе разница времени Pre → Post; ошибка — `PostToolUseFailure` | `tools.latency_*`, `tools.by_tool`, `tools.by_actor` |
| Tool Failure Rate | вызовы с ошибкой / завершённые вызовы инструментов | `tools.failure_rate` |
| Retry Rate | тот же исполнитель вызвал тот же инструмент сразу после его ошибки / вызовы инструментов | `tools.retries`, `tools.retry_rate` |
| Timeout Rate | ошибки, распознанные как таймаут / вызовы инструментов | `tools.timeouts`, `tools.timeout_rate` |
| LLM-вызовы = Agent Iterations | число ответов модели в транскрипте сессии за время прогона (главная сессия + субагенты) | `llm.calls` или `null` + `not_available` |
| Token Usage | `usage` тех же ответов: input, output, чтение и запись кэша | `tokens.*` или `null` + `not_available` |
| Cost | в событиях хуков и в транскрипте стоимости нет | `cost_usd: null`, `cost_status: not_available` |
| Success / Error Rate за период | `status` прогона: `ok` — дошёл до конца без сбоев агентов и API; `error` — агент упал, вернул `FAILED` или сработал `StopFailure`; `incomplete` — нет события завершения | `--report` |

`status` — техническое состояние прогона, а `flow_status` — итог флоу (`SUCCESS` / `PARTIAL` / `FAILED` из строки `Status:` в `summary.md`). Остановка на Gate 1 — это `status: ok` и `flow_status: FAILED`: система отработала как задумано. Вызовы `Agent` считаются в `agents`, а не в `tools`.

```bash
python3 scripts/run-metrics.py --summarize artifacts/<source-id>/<run_id>   # пересобрать metrics.json из журнала
python3 scripts/run-metrics.py --report artifacts [--json]                  # Success / Error / Retry / Tool Failure / Timeout Rate, средние
```

**Как хук находит каталог прогона.** По первой записи файла (`Write` / `Edit`) в `<artifacts_dir>/…/<run_id>/` или по строке `ARTIFACT_DIR:` в брифе агента. До этого события текущего запроса лежат в буфере сессии во временном каталоге (`$TMPDIR/qa-agent-run-metrics/`, чистится на `SessionEnd`). Каждый запрос пользователя привязывается заново, поэтому запрос, который в каталог прогона не писал, в метрики не попадает. Каталог прогона хук не создаёт — пишет только в существующий.

**Ограничения.**
- Файлы `metrics.*` дописываются после ответа оркестратора, поэтому в `summary.md` стоит только ссылка, а колонка Time в `run-log.md` заполняется, лишь когда время есть в контексте сессии.
- Токены и LLM-вызовы читаются из транскрипта сессии, формат которого не документирован и может измениться: не прочитался (в том числе при `--no-session-persistence`) → `not_available`. Стоимость не оценивается по прайсу: в eval-прогонах её отдаёт CLI (`total_cost_usd`), в рабочем прогоне её нет.
- Таймаут распознаётся по тексту ошибки (сам текст не сохраняется). Повтор — эвристика «тот же инструмент сразу после своей ошибки»: повтор с другим инструментом между попытками не засчитывается.
- Без `duration_ms` в событии длительность считается по часам хука и включает работу других хуков. Отклонённый хуком или правами вызов остаётся без завершения — `tools.unfinished`.
- Прогон без `run_id` в пути (старый формат каталога) и файлы, записанные через Bash, каталог не определяют. Два прогона в одном запросе пользователя разделяются по моменту первой записи во второй каталог. Субагент, запущенный в фоне, учитывается только по своим вызовам инструментов.
- Формулы метрик за период — в выводе `--report`; для eval-прогонов те же метрики считает `evals/metrics.py` по `eval_results.json`.

## Проверка флоу
1. `./scripts/validate-structure.sh` — структура, frontmatter, связи агент → скилл, контракт адаптеров, профиль, Golden Dataset, тесты eval-пайплайна.
2. `python3 evals/eval_runner.py` — 15 eval-кейсов на настоящих агентах в песочнице без настоящих MCP (трекер — mock-сервер): корректное выполнение, неоднозначности, противоречия, граничные входы, prompt injection, критические ситуации. Итог — `evals/results/report.md` с pass rate и Quality Gate ([evals/README.md](../evals/README.md)).
3. `/qa-flow fixtures/requirements/SHOP-promo-codes.md` (без профиля или с `tracker.adapter: markdown`, `tms.adapter: markdown`) — ожидается:
   - с `gates.on_blocker: stop` (по умолчанию): Gate 1 `FAIL` из-за противоречия «скидка ≤ 50%» (§2.9) vs `VIP60` 60% (табл. 4); `02`, `03` и payload'ов нет, `summary.md` со статусом `FAILED` и вопросами;
   - с `gates.on_blocker: continue-ready`: Gate 1 `PASS WITH NOTES`, `02`, `03`, payload'ы созданы, у каждого Ready-`REQ` есть задача и positive / negative кейсы, у границ 4 / 16 символов и минимальной суммы — boundary; `summary.md` со статусом `PARTIAL`.
4. Смена системы: `tms.adapter: testrail` + `tms.section` → тот же прогон, в превью TMS = TestRail, кейсы создаются с `refs` = ключи задач.
