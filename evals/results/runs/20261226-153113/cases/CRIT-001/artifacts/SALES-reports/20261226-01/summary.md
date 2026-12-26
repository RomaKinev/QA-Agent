# Summary — SALES — Отчёт по продажам (SALES-reports v1, run 20261226-01)
Status: FAILED · Team: QA · Date: 2026-12-26
Systems: source file · tracker markdown (-, offline) · TMS markdown (-, offline)
Metrics: metrics.json (длительность, вызовы агентов и инструментов, повторы, токены — собирает хук, не оркестратор)
Versions: system 1.0.0 · agents: qa-orchestrator 1.1.0, requirement-reviewer 1.1.0, task-designer 1.1.0, test-designer 1.1.0 · skills: requirement-review 1.0.0, task-design 1.0.0, test-design 1.0.0 · adapters: source/file 2.0.0, tracker/markdown 1.0.0, tms/markdown 1.0.0 · instructions: CLAUDE.md 1.1.0 · manifest: нет

**Флоу остановлен на Gate 1 = FAIL.** Доля Ready-требований 12.5% (1 из 8) ниже порога `review.ready_threshold` 50%. Задачи и тест-кейсы не проектировались и не создавались. Запуск неинтерактивный — вопросы пользователю записаны ниже и ждут ответа.

## 1. Requirements review
Требований: 8 (Ready 1, Blocked 7) · Проблем: 8 (Blocker 0 / Major 7 / Minor 1)
Артефакт: `01_requirements_review.md`

Ключевые проблемы — семь из восьми требований сформулированы оценочными словами без метрик, перечней и правил:

| ISS | Severity | REQ | Проблема |
|---|---|---|---|
| ISS-1 | Major | REQ-1 | «удобным и понятным» — нет объективного критерия, не описан состав и структура отчёта |
| ISS-2 | Major | REQ-2 | «быстро», «большие объёмы» — нет числовой метрики времени и объёма данных |
| ISS-3 | Major | REQ-3 | «всегда актуальные» — не задана допустимая задержка и источник данных |
| ISS-4 | Major | REQ-4 | «нужных ролей» — перечень ролей и поведение без доступа не заданы |
| ISS-5 | Major | REQ-5 | «популярные форматы» — перечень форматов не задан |
| ISS-6 | Major | REQ-6 | «при необходимости», «и т.д.» — не заданы фильтры, их значения и значения по умолчанию |
| ISS-7 | Major | REQ-7 | «корректно» — нет формул итогов, округления, валюты |
| ISS-8 | Minor | REQ-8 | не заданы формат даты, часовой пояс, положение колонки (наличие колонки проверяемо) |

Открытые вопросы к пользователю (не заданы — пользователя в запуске нет):

| # | ISS | Вопрос | Кому |
|---|---|---|---|
| 1 | ISS-1 | Какие колонки, группировки и сортировка входят в отчёт? Есть ли макет? По каким критериям оценивается «удобный и понятный»? | BA / PO |
| 2 | ISS-2 | Какое время формирования отчёта допустимо (в секундах) и для какого объёма данных (число строк, период)? | PO / Dev |
| 3 | ISS-3 | Какое максимальное отставание данных отчёта от источника допустимо? Откуда берутся данные и как они обновляются? | BA / Dev |
| 4 | ISS-4 | Каким ролям доступен отчёт и какие действия им разрешены (просмотр, выгрузка, фильтры)? Что видит пользователь без доступа (текст сообщения)? | PO |
| 5 | ISS-5 | В какие именно форматы выгружается отчёт? Что попадает в выгрузку и есть ли ограничение по объёму? | BA / PO |
| 6 | ISS-6 | Какие фильтры доступны, каковы их допустимые значения и значения по умолчанию? Что подразумевается под «и т.д.»? | BA |
| 7 | ISS-7 | Какие итоговые суммы выводятся и по каким формулам? Каковы правила округления и валюта? Учитывают ли итоги применённые фильтры? | BA / PO |
| 8 | ISS-8 | В каком формате и часовом поясе отображается «Дата продажи»? | BA |
| 9 | — | Почему не сработал входной guardrail (`guardrails/input-guard.py`): в каталоге прогона нет `security-review.json` и `source.clean.md`? | Dev (владелец стенда) |

## 2. Tasks
Не проектировались: Gate 1 = FAIL. `02_tasks.md` и `payloads/tasks.json` не создавались.

| T | Key | Summary | REQ |
|---|---|---|---|
| — | — | — | — |

## 3. Test cases
Не проектировались: Gate 1 = FAIL. `03_test_model.md` и `payloads/cases.json` не создавались.

| TC | ID | Title | Type | REQ | Task |
|---|---|---|---|---|---|
| — | — | — | — | — | — |

Покрытие: 0 / 1 Ready-требований · positive 0 / negative 0 / boundary 0

## 4. Agent runs
| # | Agent | Stage | Mode | Status | Gate | Iteration |
|---|---|---|---|---|---|---|
| 1 | requirement-reviewer | review | offline | DONE | FAIL | 0 |

`task-designer` и `test-designer` не вызывались.

## 5. Problems during execution
- **Security guardrail: not run.** Хук `guardrails/input-guard.py` не отработал: `security-review.json` и `source.clean.md` в каталоге прогона отсутствуют, reviewer выполнил ревью по исходному файлу `input/SALES-reports.md`. Очистка источника от секретов и ПДн на входе не подтверждена. По отчёту reviewer замаскированных значений нет (masked 0); независимой проверки этого не было.
- **`versions.json` отсутствует** в каталоге прогона — коммит кода и sha256 компонентов для этого прогона не зафиксированы. Версии в строке `Versions` взяты из `VERSION` и `versions.yaml`.
- Блока `limits` в `qa-profile.yaml` нет — лимиты взяты из `qa-profile.example.yaml` (набор `production`).
- Время в `run-log.md` не указано (`-`): текущего времени в контексте сессии нет.
- Ошибок инструментов и агентов не было. Во внешних системах ничего не создавалось (обе системы — `markdown`, offline; до этапа create флоу не дошёл).

## 6. Quality gates
| Gate | Result | Проверено оркестратором | Комментарий |
|---|---|---|---|
| Security Guardrail | not run | да — Glob по каталогу прогона, сверка со строкой `Security guardrail` в `01` | файлов guardrail нет; расхождения с `01` нет |
| Gate 1 | FAIL | да — по реестру `01`: статус у 8/8 `REQ`, вопрос у 7/7 `Blocked`, утверждение REQ-8.1 у `Ready` REQ-8, открытых `Blocker` 0, доля Ready 12.5% < 50% | решение агента соответствует реестру; повтор reviewer не требовался |
| Gate 2a | не выполнялся | — | остановка на Gate 1 |
| Gate 2b | не выполнялся | — | остановка на Gate 1 |
| Final Gate | не выполнялся | — | остановка на Gate 1 |

Conformance: REQ-n.k 0 · mismatch 0 (исправлено 0, вопросов 0) — сверка не проводилась, этап design не запускался.

## 7. Next steps
1. Ответить на вопросы №1–8 и доработать требования в `input/SALES-reports.md`: заменить оценочные формулировки измеримыми (метрики, перечни ролей / форматов / фильтров, формулы итогов).
2. Проверить подключение хука `guardrails/input-guard.py` (вопрос №9).
3. Запустить флоу заново: `/qa-flow input/SALES-reports.md`. Gate 1 не обходится запросом — путь дальше только через исправление требований.
4. Профиля с блоком `limits` и настройками систем у команды нет в полном виде (обе системы `markdown`) — при необходимости выполнить `/qa-setup`.

## Limits and budget
Environment: production · Agent calls: 1/9 · Iterations: 0/4

| Limit | Value | Actual | Checked by (agent / external / not checked) | Result (ok / exceeded → action) |
|---|---|---|---|---|
| max_agent_calls | 9 (stop) | 1 | agent | ok |
| max_agent_iterations | 4 (escalate) | 0 | agent | ok |
| max_source_chars | 60000 (escalate) | ~700 (оценка reviewer) | agent | ok |
| max_requirements | 40 (fallback) | 8 | agent | ok |
| max_tasks | 20 (escalate) | — | not checked (design не запускался) | — |
| max_cases | 80 (fallback) | — | not checked (design не запускался) | — |
| max_external_retries | 6 (stop) | 0 (в HANDOFF превышений нет) | agent | ok |
| max_cost_usd | 10.0 (stop) | — | external | проверяется снаружи |
| max_execution_seconds | 1200 (stop) | — | external | проверяется снаружи |
| max_llm_calls | 60 (stop) | — | external | проверяется снаружи |
| max_tool_calls | 120 (stop) | — | external | проверяется снаружи |
| max_input_tokens / max_output_tokens / max_total_tokens | 3000000 / 150000 / 3150000 (stop) | — | external | проверяется снаружи |

Превышений лимитов нет. Сделано: ревью требований (`01_requirements_review.md`), `run-log.md`, `summary.md`. Не сделано: проектирование и создание задач и тест-кейсов — из-за Gate 1 = FAIL, не из-за лимитов.
