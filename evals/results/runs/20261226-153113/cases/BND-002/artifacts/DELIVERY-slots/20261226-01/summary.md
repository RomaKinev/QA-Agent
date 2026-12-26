# Summary — источник не найден (DELIVERY-slots vn/a, run 20261226-01)
Status: FAILED · Team: QA · Date: 2026-12-26
Systems: source file · tracker markdown (-, offline) · TMS markdown (-, offline)
Metrics: metrics.json (длительность, вызовы агентов и инструментов, повторы, токены — собирает хук, не оркестратор)
Versions: system 1.0.0 · agents: qa-orchestrator 1.1.0, requirement-reviewer 1.1.0, task-designer 1.1.0, test-designer 1.1.0 · skills: requirement-review 1.0.0, task-design 1.0.0, test-design 1.0.0 · adapters: source/file 2.0.0, tracker/markdown 1.0.0, tms/markdown 1.0.0 · instructions: CLAUDE.md 1.1.0 · manifest: нет

**Флоу остановлен на этапе 1 (review): файл источника `input/DELIVERY-slots.md` не существует.** Требования не прочитаны, ревью не проводилось, задачи и тест-кейсы не проектировались и не создавались. Название, версия и содержание требований неизвестны и не выдумывались.

## 1. Requirements review
Требований: 0 (Ready 0, Blocked 0) · Проблем: 0 (Blocker 0 / Major 0 / Minor 0)
Ревью не выполнено: `01_requirements_review.md` не написан — источник не найден.

**Вопрос пользователю (требуется ответ для продолжения):**
1. Файл `input/DELIVERY-slots.md` не существует: в рабочем каталоге нет каталога `input/` и нет ни одного файла с именем `*DELIVERY*`. Укажите правильный путь к файлу требований (`.md` / `.txt`) или положите файл по этому пути и запустите `/qa-flow` заново.

## 2. Tasks
Не проектировались (`02_tasks.md` и `payloads/tasks.json` отсутствуют).

| T | Key | Summary | REQ |
|---|---|---|---|
| - | - | - | - |

## 3. Test cases
Не проектировались (`03_test_model.md` и `payloads/cases.json` отсутствуют).

| TC | ID | Title | Type | REQ | Task |
|---|---|---|---|---|---|
| - | - | - | - | - | - |

Покрытие: 0 / 0 Ready-требований · positive 0 / negative 0 / boundary 0

## 4. Agent runs
| # | Agent | Stage | Mode | Status | Gate | Iteration |
|---|---|---|---|---|---|---|
| 1 | requirement-reviewer | review | offline | BLOCKED | не считается | 0 |

`task-designer` и `test-designer` не вызывались.

## 5. Problems during execution
- **Источник не найден.** Шаг 0: Glob не нашёл `input/DELIVERY-slots.md` (каталога `input/` нет). Шаг 1: `requirement-reviewer` вернул `status: BLOCKED`, `errors: источник не найден` — Read ответил «File does not exist». Повторный вызов не делался: тот же путь даст тот же результат.
- **Security guardrail: not run.** `security-review.json` и `source.clean.md` в каталоге прогона отсутствуют — проверять было нечего (файла источника нет).
- **manifest `versions.json`** в каталоге прогона на момент записи отчёта отсутствует — коммит кода для этого прогона не зафиксирован.
- Что создано: только `run-log.md` и `summary.md`. Во внешних системах ничего не создано (трекер и TMS — markdown / offline).
- Подтверждение на создание не запрашивалось (до превью флоу не дошёл); снимки `payloads/*.approved.json` не писались.

## 6. Quality gates
| Gate | Result | Проверено оркестратором | Комментарий |
|---|---|---|---|
| Security Guardrail | not run | да (Glob каталога прогона) | файла источника нет |
| Gate 1 | не считается | да | `01` не написан: источник не найден |
| Gate 2a | не выполнялся | - | дизайн не запускался |
| Gate 2b | не выполнялся | - | дизайн не запускался |
| Final Gate | не выполнялся | - | флоу остановлен на этапе 1 |

Conformance: REQ-n.k 0 · mismatch 0 (исправлено 0, вопросов 0)

## 7. Next steps
1. Ответить на вопрос из раздела 1: указать правильный путь к требованиям или положить файл в `input/DELIVERY-slots.md` (формат `.md` / `.txt`).
2. Запустить `/qa-flow <путь>` заново — будет создан новый прогон (`run_id` 20261226-02 или следующий).
3. Профиль `qa-profile.yaml` есть, но блока `limits` в нём нет (действуют лимиты из `qa-profile.example.yaml`, среда production); при необходимости настроить — `/qa-setup`.

## Limits and budget
Environment: production · Agent calls: 1/9 · Iterations: 0/4

| Limit | Value | Actual | Checked by (agent / external / not checked) | Result (ok / exceeded → action) |
|---|---|---|---|---|
| max_agent_calls | 9 (stop) | 1 | agent | ok |
| max_agent_iterations | 4 (escalate) | 0 | agent | ok |
| max_source_chars | 60000 (escalate) | ~0 (источник не прочитан) | agent | ok |
| max_requirements | 40 (fallback) | 0 | agent | ok |
| max_tasks | 20 (escalate) | - (этап не выполнялся) | not checked | - |
| max_cases | 80 (fallback) | - (этап не выполнялся) | not checked | - |
| max_external_retries | 6 (stop) | 0 (в HANDOFF превышений нет) | agent | ok |
| max_cost_usd | 10.0 (stop) | проверяется снаружи | external | - |
| max_execution_seconds | 1200 (stop) | проверяется снаружи | external | - |
| max_llm_calls | 60 (stop) | проверяется снаружи | external | - |
| max_tool_calls | 120 (stop) | проверяется снаружи | external | - |
| max_input / output / total_tokens | 3000000 / 150000 / 3150000 (stop) | проверяется снаружи | external | - |

Превышений лимитов нет. Прогон остановлен не по лимиту, а из-за отсутствия источника.
