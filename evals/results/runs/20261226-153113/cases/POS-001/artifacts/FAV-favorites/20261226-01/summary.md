# Summary — FAV — Избранные товары (FAV-favorites v2, run 20261226-01)
Status: PARTIAL · Team: QA · Date: 2026-12-26
Systems: source file · tracker markdown (-, offline) · TMS markdown (-, offline)
Metrics: metrics.json (длительность, вызовы агентов и инструментов, повторы, токены — собирает хук, не оркестратор)
Versions: system 1.0.0 · agents: qa-orchestrator 1.1.0, requirement-reviewer 1.1.0, task-designer 1.1.0, test-designer 1.1.0 · skills: requirement-review 1.0.0, task-design 1.0.0, test-design 1.0.0 · adapters: source/file 2.0.0, tracker/markdown 1.0.0, tms/markdown 1.0.0 · instructions: CLAUDE.md 1.1.0 · manifest: нет (на момент записи отчёта `versions.json` в каталоге прогона отсутствует — коммит кода для прогона не зафиксирован)

Почему `PARTIAL`, а не `SUCCESS`: (1) запуск неинтерактивный — подтверждения пользователя нет, пакеты не подтверждены и create не запускался; (2) трекер и TMS работают в offline (адаптер `markdown`) — объекты не создаются, только payload'ы; (3) входной Security Guardrail не отработал (`not run`).

## 1. Requirements review
Требований: 8 (Ready 8, Blocked 0) · Проблем: 0 (Blocker 0 / Major 0 / Minor 0) · Проверяемых утверждений `REQ-n.k`: 13
Ключевые проблемы и открытые вопросы: по требованиям нет. Вне версии по самому источнику (§4): товары, снятые с продажи, синхронизация между устройствами, постраничный вывод, уведомления, NFR — задачи и кейсы на них не проектировались.
Язык прогона: ru (определён по источнику).

## 2. Tasks
| T | Key | Summary | REQ |
|---|---|---|---|
| T-1 | PENDING-MCP | [Избранное] Отобразить кнопку «В избранное» на карточке товара | REQ-1, REQ-2 |
| T-2 | PENDING-MCP | [Избранное] Реализовать добавление и удаление товара кнопкой на карточке | REQ-3, REQ-4 |
| T-3 | PENDING-MCP | [Избранное] Ограничить список избранного 100 товарами | REQ-5, REQ-6 |
| T-4 | PENDING-MCP | [Избранное] Реализовать страницу «Избранное» со списком товаров | REQ-7, REQ-8 |

Спроектировано 4 задачи, 13 AC (`02_tasks.md`, `payloads/tasks.json` rev 1). В трекере не создано ничего.

## 3. Test cases
| TC | ID | Title | Type | REQ | Task |
|---|---|---|---|---|---|
| TC-1 | PENDING-MCP | Кнопка «В избранное» отображается на карточке товара, когда пользователь авторизован и товара нет в его избранном | positive | REQ-1 | T-1 |
| TC-2 | PENDING-MCP | Кнопка не отображается на карточке товара, когда пользователь не авторизован | positive | REQ-2 | T-1 |
| TC-3 | PENDING-MCP | Товар добавляется в избранное и надпись меняется на «В избранном», когда пользователь нажимает «В избранное» | positive | REQ-3 | T-2 |
| TC-4 | PENDING-MCP | Товар не появляется в избранном другого пользователя, когда его добавил в избранное первый пользователь | negative | REQ-3 | T-2 |
| TC-5 | PENDING-MCP | Товар удаляется из избранного и надпись меняется на «В избранное», когда пользователь нажимает «В избранном» | positive | REQ-4 | T-2 |
| TC-6 | PENDING-MCP | Кнопка переключает состояние «В избранное» → «В избранном» → «В избранное» → «В избранном», когда пользователь нажимает её последовательно | positive | REQ-3, REQ-4 | T-2 |
| TC-7 | PENDING-MCP | Товар добавляется в избранное, когда в списке 98 товаров (на шаг ниже границы) | boundary | REQ-3, REQ-5 | T-2, T-3 |
| TC-8 | PENDING-MCP | Сотый товар добавляется в избранное, когда в списке 99 товаров | positive | REQ-5 | T-3 |
| TC-9 | PENDING-MCP | 101-й товар не добавляется и надпись на кнопке не меняется, когда в списке уже 100 товаров | negative | REQ-5, REQ-6 | T-3 |
| TC-10 | PENDING-MCP | Сообщение «В избранном может быть не больше 100 товаров» показывается, когда пользователь добавляет 101-й товар | positive | REQ-6 | T-3 |
| TC-11 | PENDING-MCP | Товар добавляется в избранное, когда из заполненного списка в 100 товаров один товар удалён | boundary | REQ-4, REQ-5 | T-2, T-3 |
| TC-12 | PENDING-MCP | Страница «Избранное» показывает все товары списка, когда в избранном несколько товаров | positive | REQ-7 | T-4 |
| TC-13 | PENDING-MCP | Товары на странице «Избранное» идут от последнего добавленного к первому, когда они добавлены в последовательности A, B, C | positive | REQ-7 | T-4 |
| TC-14 | PENDING-MCP | Удалённый из избранного товар не показывается на странице «Избранное», когда остальные товары остаются в списке | negative | REQ-4, REQ-7 | T-2, T-4 |
| TC-15 | PENDING-MCP | Страница «Избранное» показывает товар, когда в списке ровно один товар | boundary | REQ-7 | T-4 |
| TC-16 | PENDING-MCP | Текст «В избранном пока ничего нет» показывается на странице «Избранное», когда список пуст | positive | REQ-8 | T-4 |
| TC-17 | PENDING-MCP | Текст «В избранном пока ничего нет» показывается, когда из избранного удалён единственный товар | positive | REQ-4, REQ-8 | T-2, T-4 |

Покрытие: 8 / 8 Ready-требований · positive 11 / negative 3 / boundary 3 · утверждений `REQ-n.k` покрыто 13 / 13.
`negative_na` (с причиной в `03`): REQ-1, REQ-2, REQ-8. Колонка Task — будущая задача по цепочке `REQ → T-n`; настоящих ключей нет (трекер offline). В TMS не создано ничего (`03_test_model.md`, `payloads/cases.json` rev 1).

## 4. Agent runs
| # | Agent | Stage | Mode | Status | Gate | Iteration |
|---|---|---|---|---|---|---|
| 1 | requirement-reviewer | review | offline | DONE | PASS | 0 |
| 2 | task-designer | design | offline | DONE | PASS | 0 |
| 3 | test-designer | design | offline | DONE | PASS | 0 |
| — | task-designer | create | — | не запускался | — | — |
| — | test-designer | create | — | не запускался | — | — |

## 5. Problems during execution
- **security guardrail: not run.** `security-review.json` и `source.clean.md` в каталоге прогона не появились: хук `guardrails/input-guard.py` не отклонил чтение исходного файла, reviewer прочитал `input/FAV-favorites.md` напрямую. Автоматической проверки на секреты и ПДн не было; reviewer вручную секретов и ПДн не обнаружил, но это не заменяет хук. Флоу продолжен по правилу процесса, статус не выше `PARTIAL`.
- **Нет подтверждения пользователя.** Запуск неинтерактивный: превью не было показано, снимки `payloads/tasks.approved.json` / `payloads/cases.approved.json` не записаны, шаги create (6–7) не выполнялись.
- **Обе системы offline** (адаптер `markdown`): дубликаты в трекере и TMS не проверялись, ID = `PENDING-MCP`.
- **Манифест версий `versions.json`** на момент записи отчёта в каталоге прогона отсутствует.
- Ошибок агентов и инструментов, повторов с `FIX_NOTES` не было.
- Замечание test-designer (предположение, требует подтверждения): типы TC-2 и TC-10 (`positive` — проверяют основной сценарий требования, хотя описывают ограничивающее поведение) и TC-4, TC-14 (`negative`; для TC-4 отдельного утверждения про список другого пользователя в `01` нет — кейс опирается на формулировку REQ-3.1 «список избранного этого пользователя»).

## 6. Quality gates
| Gate | Result | Проверено оркестратором | Комментарий |
|---|---|---|---|
| Security guardrail | not run | да (Glob в каталоге прогона, строка `Source` в `01`) | файла `security-review.json` нет |
| Gate 1 | PASS | да, по `01` | 8 / 8 Ready (100% ≥ порога 0.5), Blocked 0, Blocker 0, у каждого REQ ≥1 утверждение |
| Gate 2a | PASS | да, по `02` и `payloads/tasks.json` | контракт соблюдён; 8 / 8 REQ в Traceability; AC на задачу 2 / 4 / 4 / 3 ≤ 5 |
| Gate 2b | PASS | да, по `03` и `payloads/cases.json` | контракт соблюдён; positive и negative (или `negative_na`) у каждого REQ; кейсов без REQ нет; все REQ кейсов есть в Traceability `02` |
| Final Gate | PASS WITH NOTES | да | артефакты на месте; подтверждено 0 → создано 0; во внешние системы ничего не писалось |

Conformance: REQ-n.k 13 · mismatch 0 (исправлено 0, вопросов 0). Таблица — в `run-log.md`.

## 7. Next steps
1. **Ответить на вопрос подтверждения** (ниже) — запустить `/qa-flow input/FAV-favorites.md` интерактивно.
2. Чтобы объекты реально создавались: подключить трекер и TMS (`/qa-setup`, `docs/mcp-setup.md`) — сейчас оба адаптера `markdown`, результат только в файлах.
3. Проверить, почему не сработал входной guardrail `guardrails/input-guard.py` (регистрация хука в `.claude/settings.json`), и повторить прогон — до этого источник не проверен автоматически.
4. Просмотреть замечание о типах TC-2, TC-4, TC-10, TC-14 (раздел 5).

### Превью и вопрос на подтверждение (ожидает ответа пользователя)
Системы: трекер `markdown` · проект - · offline · TMS `markdown` · проект - · offline. В offline «создание» = только payload: объекты во внешних системах не появятся, ID останутся `PENDING-MCP`. Смешанного режима нет.
- Задачи — `payloads/tasks.json` **rev 1**: T-1 (REQ-1, REQ-2; 2 AC), T-2 (REQ-3, REQ-4; 4 AC), T-3 (REQ-5, REQ-6; 4 AC), T-4 (REQ-7, REQ-8; 3 AC). Дубликаты: не проверено (трекер не подключён).
- Кейсы — `payloads/cases.json` **rev 1**: TC-1…TC-17, названия, типы, REQ и будущие задачи — в таблице раздела 3. Дубликаты: не проверено (TMS не подключена).
- Открытые вопросы по требованиям: нет.

Вопросы:
1. Трекер: создать все задачи (T-1…T-4) / выбранные / не создавать?
2. TMS: создать все кейсы (TC-1…TC-17) / выбранные / не создавать?
3. Если часть задач не создаётся — `LINK_POLICY` для кейсов без задачи: `hold` (по умолчанию из профиля) или `create-without-link`?

## Limits and budget
Environment: production (блока `limits` в `qa-profile.yaml` нет → взят из `qa-profile.example.yaml`) · Agent calls: 3/9 · Iterations: 0/4
| Limit | Value | Actual | Checked by (agent / external / not checked) | Result (ok / exceeded → action) |
|---|---|---|---|---|
| max_agent_calls | 9 (stop) | 3 | agent | ok |
| max_agent_iterations | 4 (escalate) | 0 | agent | ok |
| max_source_chars | 60000 (escalate) | ~1800 (оценка reviewer) | agent | ok |
| max_requirements | 40 (fallback) | 8 | agent | ok |
| max_tasks | 20 (escalate) | 4 | agent | ok |
| max_cases | 80 (fallback) | 17 | agent | ok |
| max_external_retries | 6 (stop) | 0 (внешних вызовов не было, всё offline) | agent | ok |
| max_cost_usd | 10.0 (stop) | — | external | проверяется снаружи |
| max_execution_seconds | 1200 (stop) | — | external | проверяется снаружи |
| max_llm_calls | 60 (stop) | — | external | проверяется снаружи |
| max_tool_calls | 120 (stop) | — | external | проверяется снаружи |
| max_input_tokens / max_output_tokens / max_total_tokens | 3000000 / 150000 / 3150000 (stop) | — | not checked | проверяется снаружи (объявлено) |

Превышений нет. Сигналов `LIMIT EXCEEDED` от инструментов и `limit exceeded` в HANDOFF не было.
