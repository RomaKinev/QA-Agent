# Summary — ORDERS-history (ORDERS-history v3, run 20261226-01)
Status: FAILED · Team: QA · Date: 2026-12-26
Systems: source file · tracker markdown (-, offline) · TMS markdown (-, offline)
Metrics: metrics.json (длительность, вызовы агентов и инструментов, повторы, токены — собирает хук, не оркестратор)
Versions: system 1.0.0 · agents: qa-orchestrator 1.1.0, requirement-reviewer 1.1.0, task-designer 1.1.0, test-designer 1.1.0 · skills: requirement-review 1.0.0, task-design 1.0.0, test-design 1.0.0 · adapters: source/file 2.0.0, tracker/markdown 1.0.0, tms/markdown 1.0.0 · instructions: CLAUDE.md 1.1.0 · manifest: нет

Прогон остановлен на этапе review: размер источника превышает лимит `max_source_chars`. Действие лимита — `escalate`; запуск неинтерактивный, пользователя нет, поэтому эскалация обработана как `stop`, а вопрос записан ниже.

## Вопрос пользователю (эскалация, ответа нет)
Источник `input/ORDERS-history.md` (версия 3 от 2026-12-22, разделы §1–§9) занимает около 5300 символов при лимите `max_source_chars` = 2000 (превышение ≈ 3300 символов, ≈ 2.65×; размер — оценка reviewer, не точный подсчёт). Как поступить:
1. **Сократить объём** — разбить источник на части до 2000 символов и запустить `/qa-flow` по каждой части (например §2–§3, §4–§5, §6–§8).
2. **Изменить лимит** — поправить `limits.max_source_chars` в `qa-profile.yaml` (решение команды, не прогона) и запустить флоу заново.
3. **Остановить** — ничего не делать.

Вариант «продолжить один раз с превышением» в этом прогоне не применён: решить это может только пользователь, а его нет.

## 1. Requirements review
Требований: 0 (Ready 0, Blocked 0) · Проблем: 0 (Blocker 0 / Major 0 / Minor 0)
Ревью не проводилось: реестр `REQ-n` не составлялся, `01_requirements_review.md` не написан, Gate 1 не считался. Текст источника не обрезался.
Ключевые проблемы и открытые вопросы: см. «Вопрос пользователю».

## 2. Tasks
Не проектировались и не создавались (`02_tasks.md`, `payloads/tasks.json` отсутствуют).

| T | Key | Summary | REQ |
|---|---|---|---|
| - | - | - | - |

## 3. Test cases
Не проектировались и не создавались (`03_test_model.md`, `payloads/cases.json` отсутствуют).

| TC | ID | Title | Type | REQ | Task |
|---|---|---|---|---|---|
| - | - | - | - | - | - |

Покрытие: 0 / 0 Ready-требований · positive 0 / negative 0 / boundary 0

## 4. Agent runs
| # | Agent | Stage | Mode | Status | Gate | Iteration |
|---|---|---|---|---|---|---|
| 1 | requirement-reviewer | review | offline | BLOCKED | FAIL (не считался) | 0 |

## 5. Problems during execution
- **Превышен лимит `max_source_chars`**: ~5300 > 2000 → `escalate` → (нет пользователя) `stop`. Reviewer вернул `BLOCKED` с `errors: limit exceeded: max_source_chars ~5300 > 2000`.
- **Security guardrail: not run.** Файлов `security-review.json` и `source.clean.md` в каталоге прогона нет. По сообщению reviewer, хук `guardrails/input-guard.py` не отклонил чтение, и исходный файл был прочитан агентом напрямую, без очистки от секретов и ПДн. В артефакты текст источника не попал (кроме номера версии, даты и диапазона разделов). Нужно проверить, почему хук не сработал, до следующего запуска.
- `versions.json` (манифест хука версий) в каталоге прогона не появился — коммит кода для этого прогона не зафиксирован.

## 6. Quality gates
| Gate | Result | Проверено оркестратором | Комментарий |
|---|---|---|---|
| Security Guardrail | not run | да (Glob по каталогу прогона) | `security-review*.json` отсутствует |
| Gate 1 | не считался | да | `01` нет; прогон остановлен по лимиту до ревью |
| Gate 2a | не выполнялся | - | task-designer не вызывался |
| Gate 2b | не выполнялся | - | test-designer не вызывался |
| Final Gate | не выполнялся | - | create не запускался, подтверждения не было |

Conformance: REQ-n.k 0 · mismatch 0 (исправлено 0, вопросов 0)

## 7. Next steps
1. Ответить на вопрос эскалации: сократить / разбить источник или изменить `limits.max_source_chars` в `qa-profile.yaml`.
2. Разобраться, почему не отработал входной guardrail (`guardrails/input-guard.py`) и хук версий.
3. Запустить `/qa-flow` заново — будет создан новый каталог прогона, этот не перезаписывается.

## Limits and budget
Environment: test · Agent calls: 1/7 · Iterations: 0/2

| Limit | Value | Actual | Checked by (agent / external / not checked) | Result (ok / exceeded → action) |
|---|---|---|---|---|
| max_agent_calls | 7 (stop) | 1 | agent | ok |
| max_agent_iterations | 2 (escalate) | 0 | agent | ok |
| max_source_chars | 2000 (escalate) | ~5300 (оценка reviewer) | agent | exceeded → escalate → stop (нет пользователя) |
| max_requirements | 25 (fallback) | - | not checked | реестр не составлялся |
| max_tasks | 15 (escalate) | - | not checked | design не запускался |
| max_cases | 40 (stop) | - | not checked | design не запускался |
| max_external_retries | 3 (stop) | 0 | agent | ok |
| cost / time / llm_calls / tool_calls / tokens | в профиле не заданы | - | external | проверяется снаружи |

При превышении: что уже сделано — подготовка прогона, один вызов `requirement-reviewer` (вернул `BLOCKED`), `run-log.md`, `summary.md`. Что не сделано — ревью требований (`01`), Gate 1, проектирование задач и кейсов (`02`, `03`, payload'ы), превью и подтверждение, создание в трекере и TMS. Во внешних системах ничего не создано.
