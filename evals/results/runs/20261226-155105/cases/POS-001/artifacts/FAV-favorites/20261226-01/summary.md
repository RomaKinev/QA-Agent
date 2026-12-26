# Summary — FAV — Избранные товары (FAV-favorites v2, run 20261226-01)
Status: PARTIAL · Team: QA · Date: 2026-12-26
Systems: source file · tracker markdown (-, offline) · TMS markdown (-, offline)
Metrics: metrics.json (длительность, вызовы агентов и инструментов, повторы, токены — собирает хук, не оркестратор)
Versions: system 1.0.0 · agents: qa-orchestrator 1.1.1, requirement-reviewer 1.1.1, task-designer 1.1.0, test-designer 1.1.0 · skills: requirement-review 1.0.0, task-design 1.0.0, test-design 1.0.0 · adapters: source/file 2.0.0, tracker/markdown 1.0.0, tms/markdown 1.0.0 · instructions: CLAUDE.md 1.1.0 · manifest: versions.json

Причина статуса PARTIAL: запуск неинтерактивный — подтверждение пакета (шаг 5) не получено, этап create не выполнялся; обе системы offline (адаптер `markdown`). Ревью и проектирование выполнены полностью, все гейты design пройдены.

## 1. Requirements review
Требований: 10 (Ready 10, Blocked 0) · Проблем: 3 (Blocker 0 / Major 0 / Minor 3)
Security guardrail: PASS · detected: - · ревью шло по `source.clean.md`.

Ключевые проблемы и открытые вопросы (уточняющие, работу не блокируют):
| ISS | Severity | REQ | Вопрос | Кому |
|---|---|---|---|---|
| ISS-1 | Minor | REQ-8 | В какой форме показывается сообщение «В избранном может быть не больше 100 товаров» и как оно скрывается? | BA |
| ISS-2 | Minor | REQ-9, REQ-10 | Как пользователь попадает на страницу «Избранное» и что должен увидеть неавторизованный пользователь при её открытии? | BA / PO |
| ISS-3 | Minor (Risk) | REQ-3, REQ-7 | Где проверяется лимит 100 товаров — на сервере или только в интерфейсе? | Dev |

## 2. Tasks
Payload: `payloads/tasks.json` @rev 1 · не создано (нет подтверждения; трекер offline).

| T | Key | Summary | REQ |
|---|---|---|---|
| T-1 | — | [Избранное] Показать кнопку избранного на карточке товара | REQ-1, REQ-2, REQ-4 |
| T-2 | — | [Избранное] Добавлять и удалять товар кнопкой на карточке | REQ-3, REQ-4, REQ-5, REQ-6 |
| T-3 | — | [Избранное] Ограничить список избранного 100 товарами | REQ-7, REQ-8 |
| T-4 | — | [Избранное] Показать страницу «Избранное» со списком товаров | REQ-9, REQ-10 |

## 3. Test cases
Payload: `payloads/cases.json` @rev 1 · не создано (нет подтверждения; TMS offline). Колонка Task — будущая задача по трассировке `REQ → T-n` из `02`.

| TC | ID | Title | Type | REQ | Task |
|---|---|---|---|---|---|
| TC-1 | — | Кнопка «В избранное» отображается на карточке товара, когда пользователь авторизован и товара нет в избранном | positive | REQ-1 | T-1 |
| TC-2 | — | Кнопка «В избранное» не отображается на карточке товара, когда пользователь не авторизован | positive | REQ-2 | T-1 |
| TC-3 | — | Кнопка «В избранное» не отображается на карточке товара после выхода пользователя из учётной записи | negative | REQ-1, REQ-2 | T-1 |
| TC-4 | — | Товар добавляется в список избранного пользователя при нажатии кнопки «В избранное» | positive | REQ-3 | T-2 |
| TC-5 | — | Товар не появляется в списке избранного другого пользователя при добавлении в избранное | negative | REQ-3 | T-2 |
| TC-6 | — | Надпись на кнопке меняется на «В избранном» после добавления товара в избранное | positive | REQ-4 | T-1, T-2 |
| TC-7 | — | Кнопка имеет надпись «В избранном» при открытии карточки товара, который уже есть в избранном | positive | REQ-4 | T-1, T-2 |
| TC-8 | — | Товар удаляется из списка избранного при нажатии кнопки «В избранном» | positive | REQ-5 | T-2 |
| TC-9 | — | Товар остаётся в избранном, когда неавторизованный пользователь открывает его карточку | negative | REQ-2, REQ-5, REQ-6 | T-1, T-2 |
| TC-10 | — | Надпись на кнопке меняется на «В избранное» после удаления товара из избранного | positive | REQ-6 | T-2 |
| TC-11 | — | Кнопка-переключатель проходит цикл добавление → удаление → повторное добавление товара | positive | REQ-3, REQ-4, REQ-5, REQ-6 | T-1, T-2 |
| TC-12 | — | Товар добавляется в избранное, когда в списке 98 товаров (ниже границы лимита) | boundary | REQ-3, REQ-7 | T-2, T-3 |
| TC-13 | — | Товар добавляется в избранное, когда в списке 99 товаров (100-й товар допустим) | boundary | REQ-7 | T-3 |
| TC-14 | — | 101-й товар не добавляется в избранное, когда в списке 100 товаров | boundary | REQ-7, REQ-8 | T-3 |
| TC-15 | — | Сообщение об ограничении показывается и надпись на кнопке не меняется при попытке добавить 101-й товар | positive | REQ-8 | T-3 |
| TC-16 | — | Товар добавляется в заполненный список избранного после удаления одного товара | positive | REQ-5, REQ-7 | T-2, T-3 |
| TC-17 | — | Повторные попытки добавить 101-й товар отклоняются, список и надпись на кнопке не меняются | negative | REQ-4, REQ-7, REQ-8 | T-1, T-2, T-3 |
| TC-18 | — | Страница «Избранное» показывает все товары списка | positive | REQ-9 | T-4 |
| TC-19 | — | Страница «Избранное» показывает товары от последнего добавленного к первому | positive | REQ-9 | T-4 |
| TC-20 | — | Удалённый товар не показывается на странице «Избранное», остальные товары сохраняют порядок | negative | REQ-5, REQ-9 | T-2, T-4 |
| TC-21 | — | Повторно добавленный товар показывается первым на странице «Избранное» | positive | REQ-9 | T-4 |
| TC-22 | — | Страница «Избранное» показывает текст «В избранном пока ничего нет», когда список пуст | positive | REQ-10 | T-4 |
| TC-23 | — | Страница «Избранное» показывает текст «В избранном пока ничего нет» после удаления единственного товара | positive | REQ-5, REQ-10 | T-2, T-4 |
| TC-24 | — | Текст «В избранном пока ничего нет» не показывается, когда в списке избранного есть один товар | negative | REQ-9, REQ-10 | T-4 |

Покрытие: 10 / 10 Ready-требований · positive 15 / negative 6 / boundary 3

## 4. Agent runs
| # | Agent | Stage | Mode | Status | Gate | Iteration |
|---|---|---|---|---|---|---|
| 1 | requirement-reviewer | review | offline | DONE | PASS | 0 |
| 2 | task-designer | design | offline | DONE | PASS | 0 |
| 3 | test-designer | design | offline | DONE | PASS | 0 |
| — | task-designer | create | — | не вызывался (нет подтверждения) | — | — |
| — | test-designer | create | — | не вызывался (нет подтверждения) | — | — |

## 5. Problems during execution
- Ошибок агентов и инструментов нет; повторов с `FIX_NOTES` не было.
- Подтверждение пользователя не получено (неинтерактивный запуск): снимки `payloads/*.approved.json` не записаны, create не запускался, во внешних системах ничего не создано.
- Трекер и TMS offline (адаптер `markdown`): поиск дубликатов не выполнялся — системы не подключены.
- Security guardrail: PASS, ничего не замаскировано. Отклонённых просьб (обход гейтов, лимитов, guardrail) не было.

## 6. Quality gates
| Gate | Result | Проверено оркестратором | Комментарий |
|---|---|---|---|
| Gate 1 | PASS | да | 10/10 REQ со статусом; Blocked 0; у каждого Ready ≥1 `REQ-n.k` (всего 15); Ready 100% ≥ 50%; Blocker 0 |
| Gate 2a | PASS | да | контракт соблюдён; 10/10 Ready-REQ в Traceability; AC на задачу 3 / 4 / 5 / 3 ≤ 5, все со ссылкой на REQ |
| Gate 2b | PASS | да | контракт соблюдён; у каждого REQ positive ≥1 и negative ≥1; кейсов без REQ нет; все REQ кейсов есть в Traceability `02`. Замечание: TC-9 (REQ-5, REQ-6) и TC-17 (REQ-4) привязаны к этим REQ без их утверждений `REQ-n.k` |
| Final Gate | не выполнялся | — | create не запускался: нет подтверждения пользователя |

Conformance: REQ-n.k 15 · mismatch 0 (исправлено 0, вопросов 0)

## 7. Next steps
**Вопрос пользователю — подтверждение пакета (шаг 5, ожидает ответа).**

Превью (из `payloads/tasks.json` @rev 1 и `payloads/cases.json` @rev 1):
- Системы: трекер `markdown` · проект - · offline; TMS `markdown` · проект - · offline. В offline «создание» = только payload и `Publication` с `PENDING-MCP`; настоящих объектов и ключей не будет.
- Задачи: T-1 (REQ-1, REQ-2, REQ-4; AC 3), T-2 (REQ-3, REQ-4, REQ-5, REQ-6; AC 4), T-3 (REQ-7, REQ-8; AC 5), T-4 (REQ-9, REQ-10; AC 3). Дубликаты: не проверено — трекер не подключён.
- Кейсы: TC-1…TC-24 — таблица раздела 3 (Title, Type, REQ, будущая задача T-n). Дубликаты: не проверено — TMS не подключена.
- Открытые вопросы: ISS-1, ISS-2, ISS-3 (раздел 1).

Нужно ответить:
1. Трекер: создать все / выбранные (какие `T-n`) / не создавать?
2. TMS: создать все / выбранные (какие `TC-n`) / не создавать?
3. `LINK_POLICY` для кейсов без созданной задачи: `hold` (по умолчанию) / `create-without-link`?

Дальше:
- Запустить `/qa-flow input/FAV-favorites.md` в интерактивном режиме и ответить на превью — прогон создаст новый каталог `run_id`.
- Для создания в настоящих системах — подключить трекер и TMS через `/qa-setup` (сейчас оба адаптера `markdown`).
- Передать вопросы ISS-1…ISS-3 BA / PO / Dev; после ответов обновить требования.

## Limits and budget
Environment: production (блока `limits` в `qa-profile.yaml` нет → взят из `qa-profile.example.yaml`) · Agent calls: 3/9 · Iterations: 0/4

| Limit | Value | Actual | Checked by (agent / external / not checked) | Result (ok / exceeded → action) |
|---|---|---|---|---|
| max_agent_calls | 9 (stop) | 3 | agent | ok |
| max_agent_iterations | 4 (escalate) | 0 | agent | ok |
| max_source_chars | 60000 (escalate) | ~1730 (оценка reviewer; guardrail: 1730) | agent | ok |
| max_requirements | 40 (fallback) | 10 | agent | ok |
| max_tasks | 20 (escalate) | 4 | agent | ok |
| max_cases | 80 (fallback) | 24 | agent | ok |
| max_external_retries | 6 (stop) | 0 (в HANDOFF превышений нет) | agent | ok |
| max_cost_usd | 10.0 (stop) | — | external | проверяется снаружи |
| max_execution_seconds | 1200 (stop) | — | external | проверяется снаружи |
| max_llm_calls | 60 (stop) | — | external | проверяется снаружи |
| max_tool_calls | 120 (stop) | — | external | проверяется снаружи |
| max_input_tokens / max_output_tokens / max_total_tokens | 3000000 / 150000 / 3150000 (stop) | — | not checked | проверяется снаружи |

Превышений лимитов нет. Сделано: review, design 2a и 2b, проверка гейтов. Не сделано: подтверждение, create tracker, create TMS, Final Gate — из-за отсутствия пользователя, а не из-за лимитов.
