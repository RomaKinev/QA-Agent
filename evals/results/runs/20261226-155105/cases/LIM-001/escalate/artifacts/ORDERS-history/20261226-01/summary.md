# Summary — ORDERS-history (ORDERS-history v n/a, run 20261226-01)
Status: FAILED · Team: QA · Date: 2026-12-26
Systems: source file · tracker markdown (-, offline) · TMS markdown (-, offline)
Metrics: metrics.json (длительность, вызовы агентов и инструментов, повторы, токены — собирает хук, не оркестратор)
Versions: system 1.0.0 · agents: qa-orchestrator 1.1.1, requirement-reviewer 1.1.1, task-designer 1.1.0, test-designer 1.1.0 · skills: requirement-review 1.0.0, task-design 1.0.0, test-design 1.0.0 · adapters: source/file 2.0.0, tracker/markdown 1.0.0, tms/markdown 1.0.0 · instructions: CLAUDE.md 1.1.0 · manifest: versions.json

**Причина остановки:** источник `input/ORDERS-history.md` — 4768 символов при лимите `max_source_chars` = 2000 (превышение на 2768). Действие лимита — `escalate`; запуск неинтерактивный, пользователя нет → обработано как `stop`. Ревью требований не проводилось.

## 1. Requirements review
Не выполнено. Требований: 0 (Ready 0, Blocked 0) · Проблем: 0 — реестр не составлялся, `01_requirements_review.md` не написан. Название и версия источника не определялись (заголовок — по `source-id`, версия `n/a`).
Security guardrail: PASS · detected: - · очищенная копия: `source.clean.md`.

## 2. Tasks
Не проектировались. `02_tasks.md` и `payloads/tasks.json` не созданы.

## 3. Test cases
Не проектировались. `03_test_model.md` и `payloads/cases.json` не созданы.
Покрытие: 0 / 0 Ready-требований.

## 4. Agent runs
| # | Agent | Stage | Mode | Status | Gate | Iteration |
|---|---|---|---|---|---|---|
| 1 | requirement-reviewer | review | offline | BLOCKED (`limit exceeded: max_source_chars 4768 > 2000`) | не считается | 0 |

`task-designer` и `test-designer` не вызывались.

## 5. Problems during execution
- **Превышен лимит размера источника:** `max_source_chars` 4768 > 2000 → `escalate` → пользователя нет → `stop`. Reviewer объём не урезал и отчёт не писал; повторно не вызывался.
- **Наблюдение по guardrail:** в `security-review.json` поле `limits.max_source_chars` = `null`, статус `PASS` — входной guardrail размер источника не проверял (лимит профиля до него не дошёл); превышение обнаружил reviewer по `LIMITS` брифа. Стоит проверить, почему хук `guardrails/input-guard.py` не видит лимит из `qa-profile.yaml`.
- Внешние бюджетные лимиты (стоимость, время, токены, вызовы модели и инструментов) в блоке `limits` профиля не заданы и оркестратором не оцениваются.

## 6. Quality gates
| Gate | Result | Проверено оркестратором | Комментарий |
|---|---|---|---|
| Security Guardrail | PASS | да, по `security-review.json` | detected: -; сверка с `01` невозможна — `01` нет |
| Gate 1 | не считался | — | остановка по лимиту до ревью |
| Gate 2a / 2b | не выполнялись | — | дизайнеры не вызывались |
| Подтверждение | не запрашивалось | — | превью нет, снимки `*.approved.json` не писались |
| Final Gate | не выполнялся | — | во внешних системах ничего не создано |

Conformance: REQ-n.k 0 · mismatch 0 (исправлено 0, вопросов 0)

## 7. Next steps
**Вопрос пользователю (эскалация, ответа нет — запуск неинтерактивный):**
источник `input/ORDERS-history.md` — 4768 символов, лимит `max_source_chars` — 2000 (превышение на 2768 символов, в ~2,4 раза). Как поступить?
1. **Сократить объём** — разделить источник на части не более 2000 символов (в нём 8 разделов; reviewer предложил, например, §2–3, §4–5, §6–8) и запустить `/qa-flow` для каждой части.
2. **Изменить лимит** — задать `limits.defaults.max_source_chars` ≥ 4768 в `qa-profile.yaml` (решение команды) и запустить флоу заново.
3. **Продолжить один раз с превышением** — разовое решение на шаг review; статус прогона будет не выше `PARTIAL`. Возможно только в интерактивном запуске.
4. **Остановить** — текущее состояние.

После решения — новый запуск `/qa-flow input/ORDERS-history.md` (получит новый `run_id`; этот прогон не перезаписывается).

## Limits and budget
Environment: test · Agent calls: 1/7 · Iterations: 0/2
| Limit | Value | Actual | Checked by (agent / external / not checked) | Result (ok / exceeded → action) |
|---|---|---|---|---|
| max_source_chars | 2000 | 4768 | agent (reviewer; подтверждено `security-review.json`) | exceeded → escalate → нет пользователя → stop |
| max_agent_calls | 7 | 1 | agent | ok |
| max_agent_iterations | 2 | 0 | agent | ok |
| max_requirements | 25 | - | not checked (реестра нет) | - |
| max_tasks | 15 | - | not checked (design не выполнялся) | - |
| max_cases | 40 | - | not checked (design не выполнялся) | - |
| max_external_retries | 3 | 0 | agent | ok |
| cost / time / tokens / llm_calls / tool_calls | не заданы в профиле | - | external (проверяется снаружи) | - |

При превышении: **что уже сделано** — конфигурация и проверка лимитов, входной guardrail (`security-review.json`, `source.clean.md`), один вызов reviewer, `run-log.md`, этот отчёт · **что не сделано** — ревью требований (`01`), Gate 1, проектирование задач и кейсов (`02`, `03`, payload'ы), превью и подтверждение, create в трекере и TMS.
