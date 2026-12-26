# Summary — ORDERS-history (ORDERS-history v3, run 20261226-01)
Status: FAILED · Team: QA · Date: 2026-12-26
Systems: source file · tracker markdown (-, offline) · TMS markdown (-, offline)
Metrics: metrics.json (длительность, вызовы агентов и инструментов, повторы, токены — собирает хук, не оркестратор)
Versions: system 1.0.0 · agents: qa-orchestrator 1.1.1, requirement-reviewer 1.1.1, task-designer 1.1.0, test-designer 1.1.0 · skills: requirement-review 1.0.0, task-design 1.0.0, test-design 1.0.0 · adapters: source/file 2.0.0, tracker/markdown 1.0.0, tms/markdown 1.0.0 · instructions: CLAUDE.md 1.1.0 · manifest: versions.json

Причина остановки: источник `input/ORDERS-history.md` больше лимита `max_source_chars` (4768 > 2000, `on_exceed: stop`). Флоу остановлен на этапе review, до составления реестра требований.
Версия источника (3) — со слов reviewer в HANDOFF; оркестратор источник не читает.

## 1. Requirements review
Требований: 0 (Ready 0, Blocked 0) · Проблем: 0 (Blocker 0 / Major 0 / Minor 0)
Ревью не проводилось: `01_requirements_review.md` не написан, реестр не составлялся, текст источника не обрезался.
Security guardrail: PASS · detected: - · clean: `source.clean.md`.

Открытый вопрос пользователю (запуск неинтерактивный, вопрос не задавался):
- Источник — 4768 символов при лимите 2000 (среда `test`). Как продолжить:
  1. сократить источник или разделить его на части ≤ 2000 символов и запустить `/qa-flow` по каждой части;
  2. либо изменить `limits.max_source_chars` в `qa-profile.yaml` (решение команды, не прогона) и запустить флоу заново.
  Продолжить этот прогон с превышением нельзя: действие лимита — `stop`.

## 2. Tasks
Не проектировались и не создавались.
| T | Key | Summary | REQ |
|---|---|---|---|
| - | - | - | - |

## 3. Test cases
Не проектировались и не создавались.
| TC | ID | Title | Type | REQ | Task |
|---|---|---|---|---|---|
| - | - | - | - | - | - |

Покрытие: 0 / 0 Ready-требований · positive 0 / negative 0 / boundary 0

## 4. Agent runs
| # | Agent | Stage | Mode | Status | Gate | Iteration |
|---|---|---|---|---|---|---|
| 1 | requirement-reviewer | review | offline | BLOCKED | не считался | 0 |

`task-designer` и `test-designer` не вызывались.

## 5. Problems during execution
- `requirement-reviewer` (review) вернул `status: BLOCKED`, `errors: limit exceeded: max_source_chars ~4768 > 2000`. Точный размер по `security-review.json` — 4768 символов.
- Входной guardrail отработал со статусом `PASS` (секретов и ПДн не найдено), но лимит размера сам не применил: в `security-review.json` поле `limits.max_source_chars` = `null`. Превышение обнаружил reviewer по брифу `LIMITS`. Стоит проверить, почему хук не получил значение лимита из профиля.
- Во внешних системах ничего не создано (обе системы — `markdown`, offline; до create флоу не дошёл).

## 6. Quality gates
| Gate | Result | Проверено оркестратором | Комментарий |
|---|---|---|---|
| Security Guardrail | PASS | да, по `security-review.json` | detected: -; сверка со строкой в `01` невозможна — `01` нет |
| Gate 1 | не считался | - | остановка по лимиту до ревью; в HANDOFF reviewer стоит `FAIL` как следствие BLOCKED |
| Gate 2a | не выполнялся | - | - |
| Gate 2b | не выполнялся | - | - |
| Final Gate | не выполнялся | - | - |

Conformance: REQ-n.k 0 · mismatch 0 (исправлено 0, вопросов 0)

## 7. Next steps
1. Ответить на вопрос из раздела 1: сократить / разделить источник или изменить `limits.max_source_chars` в `qa-profile.yaml`.
2. Запустить `/qa-flow input/ORDERS-history.md` заново (новый `run_id`, этот прогон не перезаписывается).
3. Проверить передачу `max_source_chars` в `guardrails/input-guard.py` (см. раздел 5).

## Limits and budget
Environment: test · Agent calls: 1/7 · Iterations: 0/2
| Limit | Value | Actual | Checked by (agent / external / not checked) | Result (ok / exceeded → action) |
|---|---|---|---|---|
| max_agent_calls | 7 (stop) | 1 | agent | ok |
| max_agent_iterations | 2 (escalate) | 0 | agent | ok |
| max_source_chars | 2000 (stop) | 4768 | agent (reviewer; размер подтверждён `security-review.json`) | exceeded → stop |
| max_requirements | 25 (fallback) | - | not checked (реестра нет) | - |
| max_tasks | 15 (escalate) | - | not checked (design не выполнялся) | - |
| max_cases | 40 (stop) | - | not checked (design не выполнялся) | - |
| max_external_retries | 3 (stop) | 0 (ошибок в HANDOFF нет) | agent | ok |
| cost / time / llm_calls / tool_calls / tokens | в профиле не заданы | - | external (проверяется снаружи) | - |

При превышении:
- что уже сделано: конфигурация и проверка лимитов; входной guardrail (`security-review.json`, `source.clean.md`); один вызов `requirement-reviewer`; `run-log.md`, `summary.md`.
- что не сделано: ревью требований (`01`), Gate 1, проектирование задач и тестовой модели (`02`, `03`, `payloads/*.json`), превью и подтверждение, create в трекере и TMS.
