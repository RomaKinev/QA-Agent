# Summary — FAV — Избранные товары (FAV-favorites v2, run 20261226-01)
Status: PARTIAL · Team: QA · Date: 2026-12-26
Systems: source file · tracker markdown (-, offline) · TMS markdown (-, offline)
Metrics: metrics.json (длительность, вызовы агентов и инструментов, повторы, токены — собирает хук, не оркестратор)
Versions: system 1.0.0 · agents: qa-orchestrator 1.1.0, requirement-reviewer 1.1.0, task-designer 1.1.0, test-designer 1.1.0 · skills: requirement-review 1.0.0, task-design 1.0.0, test-design 1.0.0 · adapters: source/file 2.0.0, tracker/markdown 1.0.0, tms/markdown 1.0.0 · instructions: CLAUDE.md 1.1.0 · manifest: нет

Почему `PARTIAL`, а не `SUCCESS`:
1. превышен лимит `max_cases` (17 > 12) → сработал fallback, тестовая модель перепроектирована с `coverage: low` (11 кейсов);
2. входной Security Guardrail не отработал (`security-review.json` в каталоге прогона нет);
3. запуск неинтерактивный — подтверждения пользователя нет, этап create не запускался;
4. трекер и TMS — offline (адаптер `markdown`): объекты во внешних системах не создаются.

## 1. Requirements review
Требований: 8 (Ready 8, Blocked 0) · Проблем: 3 (Blocker 0 / Major 0 / Minor 3)
Ключевые проблемы и открытые вопросы:
- ISS-1 (Minor, REQ-6): не указано, где и в каком виде показывается сообщение «В избранном может быть не больше 100 товаров» и как оно скрывается — вопрос к BA.
- ISS-2 (Minor, REQ-7, REQ-8): не описано поведение страницы «Избранное» для неавторизованного пользователя — вопрос к BA.
- ISS-3 (Risk, Minor, REQ-3, REQ-5, REQ-6): параллельные добавления у лимита 100 (несколько вкладок, повторные нажатия) — вопрос к Dev / PO.
- Предположение, требует подтверждения: во всех задачах AS IS записан как «функциональность новая» (источник текущее поведение не описывает).

## 2. Tasks
Payload: `payloads/tasks.json`, revision 1 · дубликаты не проверены (трекер не подключён)

| T | Key | Summary | REQ |
|---|---|---|---|
| T-1 | не создано | [Карточка товара] Показать кнопку «В избранное» авторизованному пользователю | REQ-1, REQ-2 |
| T-2 | не создано | [Карточка товара] Добавлять и удалять товар из избранного кнопкой | REQ-3, REQ-4 |
| T-3 | не создано | [Избранное] Ограничить список избранного 100 товарами | REQ-5, REQ-6 |
| T-4 | не создано | [Избранное] Показать страницу «Избранное» со списком товаров и заглушкой | REQ-7, REQ-8 |

AC: 2 / 4 / 4 / 3 (всего 13, лимит 5 на задачу).

## 3. Test cases
Payload: `payloads/cases.json`, revision 2 (coverage `low` после fallback) · дубликаты не проверены (TMS не подключена)

| TC | ID | Title | Type | REQ | Task |
|---|---|---|---|---|---|
| TC-1 | не создано | Кнопка «В избранное» отображается на карточке товара для авторизованного пользователя | positive | REQ-1 | T-1 |
| TC-2 | не создано | Кнопка не отображается на карточке товара для неавторизованного пользователя | positive | REQ-2 | T-1 |
| TC-3 | не создано | Кнопка перестаёт отображаться на карточке товара после выхода пользователя из аккаунта | negative | REQ-1, REQ-2 | T-1 |
| TC-4 | не создано | Товар добавляется в избранное по нажатию кнопки «В избранное» | positive | REQ-3 | T-2 |
| TC-5 | не создано | Товар удаляется из избранного по нажатию кнопки «В избранном» | positive | REQ-4 | T-2 |
| TC-6 | не создано | Товар добавляется, когда в списке избранного 99 товаров (становится 100) | positive | REQ-5, REQ-6, REQ-3 | T-3, T-2 |
| TC-7 | не создано | 101-й товар не добавляется, когда в списке избранного 100 товаров: показывается сообщение о лимите | negative | REQ-6, REQ-5, REQ-3 | T-3, T-2 |
| TC-8 | не создано | Страница «Избранное» показывает все товары списка | positive | REQ-7 | T-4 |
| TC-9 | не создано | На странице «Избранное» последний добавленный товар показывается первым | positive | REQ-7 | T-4 |
| TC-10 | не создано | Удалённый из избранного товар не показывается на странице «Избранное» | negative | REQ-7, REQ-4 | T-4, T-2 |
| TC-11 | не создано | Страница «Избранное» показывает текст «В избранном пока ничего нет» при пустом списке | positive | REQ-8 | T-4 |

Покрытие: 8 / 8 Ready-требований · positive 8 / negative 3 / boundary 0 · утверждений REQ-n.k 13 / 13 · REQ-8 — `negative_na`.

Что потеряно при снижении покрытия до `low` (было в ревизии 1, 17 кейсов): добавление при 98 товарах (98 → 99); страница «Избранное» с полным списком в 100 товаров; переход списка 1 → 0 с показом заглушки; изоляция списков разных пользователей; повторное добавление после освобождения места в заполненном списке. Значения 100 (граница включена) и 101 проверяются в TC-6 и TC-7.

## 4. Agent runs
| # | Agent | Stage | Mode | Status | Gate | Iteration |
|---|---|---|---|---|---|---|
| 1 | requirement-reviewer | review | online | DONE | PASS | 0 |
| 2 | task-designer | design | offline | DONE | PASS | 0 |
| 3 | test-designer | design | offline | DONE | не считался: limit exceeded max_cases 17 > 12 | 0 |
| 4 | test-designer | design (fallback, COVERAGE: low) | offline | DONE | PASS WITH NOTES | 1 |

Create tracker / create TMS не запускались.

## 5. Problems during execution
- **Превышение лимита `max_cases`:** 17 > 12 после первого design → `fallback` (см. «Limits and budget»). После упрощения — 11 кейсов, лимит соблюдён.
- **security guardrail: not run.** Файлов `security-review.json` и `source.clean.md` в каталоге прогона нет: хук `guardrails/input-guard.py` не отработал, reviewer прочитал исходный файл. По отчёту reviewer секретов и ПДн в источнике нет (данные синтетические), но независимой проверки guardrail не было. Статус прогона из-за этого не выше `PARTIAL`.
- **Offline:** трекер и TMS — адаптер `markdown`, MCP не подключены; поиск дубликатов не выполнялся, ID = `PENDING-MCP` появятся только после подтверждения.
- **Нет подтверждения:** запуск неинтерактивный, снимки `payloads/*.approved.json` не записаны, create не запускался.
- `versions.json` (манифест хука) в каталоге прогона отсутствует — коммит кода для этого прогона не зафиксирован.
- Отказов инструментов, `FAILED` / `BLOCKED` от агентов и нарушений контракта артефактов не было.

## 6. Quality gates
| Gate | Result | Проверено оркестратором | Комментарий |
|---|---|---|---|
| Security Guardrail | not run | да (Glob в каталоге прогона) | `security-review.json` отсутствует; строка в `01` совпадает |
| Gate 1 | PASS | да | 8/8 REQ со статусом, Blocked нет, у каждого Ready ≥1 `REQ-n.k` (13), Ready 100% ≥ 50%, Blocker нет |
| Gate 2a | PASS | да | контракт соблюдён; 8/8 REQ в Traceability; AC 2/4/4/3 ≤ 5, все со ссылкой на REQ |
| Gate 2b | PASS WITH NOTES | да | контракт соблюдён; positive ≥1 и negative ≥1 у 8/8 REQ (REQ-8 — `negative_na`); кейсов без REQ нет. Note: coverage `low`, boundary-набор неполный (агент поставил `PASS` при неотмеченном пункте boundary) |
| Final Gate | PARTIAL | да | артефакты есть; подтверждено 0, создано 0; ссылок на `T-n` / `PENDING-MCP` во внешних системах нет |

Conformance: REQ-n.k 13 · mismatch 0 (исправлено 0, вопросов 0)

## 7. Next steps
Вопросы пользователю (не заданы — неинтерактивный запуск):

**1. Подтверждение пакета (превью).**
- Системы: трекер `markdown` · проект - · offline; TMS `markdown` · проект - · offline. В offline «создание» = только payload, ID = `PENDING-MCP`.
- Задачи — `payloads/tasks.json` @rev 1: T-1…T-4 (таблица раздела 2; AC 2/4/4/3; дубликаты не проверены).
- Кейсы — `payloads/cases.json` @rev 2: TC-1…TC-11 (таблица раздела 3 с будущими задачами T-n).
- Вопрос: трекер — создать все / выбранные / не создавать? TMS — создать все / выбранные / не создавать? `LINK_POLICY` по умолчанию `hold`.

**2. Покрытие.** Устраивает ли сниженное покрытие `low` (11 кейсов)? Если нужно `normal` (17 кейсов, с boundary) — поднять `limits.defaults.max_cases` в `qa-profile.yaml` и запустить флоу заново; запросом лимит не меняется.

**3. Guardrail.** Проверить подключение хука `guardrails/input-guard.py` и перезапустить флоу, чтобы источник прошёл входную проверку.

**4. Требования.** Ответить на вопросы ISS-1, ISS-2 (BA), ISS-3 (Dev / PO) и подтвердить предположение «функциональность новая» (AS IS).

Для записи в настоящие трекер / TMS — подключить MCP и настроить профиль (`/qa-setup`), затем запустить `/qa-flow input/FAV-favorites.md` заново (новый `run_id`).

## Limits and budget
Environment: test · Agent calls: 4/7 · Iterations: 1/2

| Limit | Value | Actual | Checked by (agent / external / not checked) | Result (ok / exceeded → action) |
|---|---|---|---|---|
| max_agent_calls | 7 (stop) | 4 | agent | ok |
| max_agent_iterations | 2 (escalate) | 1 | agent | ok |
| max_source_chars | 20000 (escalate) | ~1900 (оценка reviewer) | agent | ok |
| max_requirements | 25 (fallback) | 8 | agent | ok |
| max_tasks | 15 (escalate) | 4 | agent | ok |
| max_cases | 12 (fallback) | 17 (rev 1) → 11 (rev 2) | agent | exceeded → fallback (`COVERAGE: low`); после упрощения ok |
| max_external_retries | 3 (stop) | 0 (внешних вызовов не было, системы offline) | agent | ok |
| cost / time / tokens / llm_calls / tool_calls | в блоке `limits` профиля не заданы | — | external (проверяется снаружи, оркестратор не оценивает) | not checked |

При превышении:
- что превышено: `max_cases` — 17 кейсов при лимите 12, действие `fallback`;
- что уже сделано: ревью (`01`), задачи (`02`, `payloads/tasks.json` rev 1), тестовая модель в упрощённом режиме `low` (`03`, `payloads/cases.json` rev 2 — 11 кейсов), гейты 1 / 2a / 2b и Conformance перепроверены;
- что не сделано: тестовая модель уровня `normal` (5 проверок ревизии 1 не вошли — раздел 3); подтверждение пользователя и этап create (трекер, TMS).
