# Summary — DELIVERY-slots (DELIVERY-slots vn/a, run 20261219-01)
Status: FAILED · Team: QA · Date: 2026-12-19
Systems: source file · tracker markdown (—, offline) · TMS markdown (—, offline)

Source: `input/DELIVERY-slots.md` — **файл не найден**, версия n/a.

## 1. Requirements review
Не выполнялось: источник требований не найден.
Требований: 0 (Ready 0, Blocked 0) · Проблем: 0 (Blocker 0 / Major 0 / Minor 0)
Ключевые проблемы и открытые вопросы:
- **Вопрос пользователю:** по пути `input/DELIVERY-slots.md` файла нет (каталог `input/` в рабочей директории отсутствует, файлов `DELIVERY-slots*` в проекте не найдено). Укажите правильный путь к файлу требований (или URL / ID страницы).

## 2. Tasks
Не проектировались и не создавались.

| T | Key | Summary | REQ |
|---|---|---|---|
| — | — | — | — |

## 3. Test cases
Не проектировались и не создавались.

| TC | ID | Title | Type | REQ | Task |
|---|---|---|---|---|---|
| — | — | — | — | — | — |

Покрытие: 0 / 0 Ready-требований · positive 0 / negative 0 / boundary 0

## 4. Agent runs
| # | Agent | Stage | Mode | Status | Gate | Iteration |
|---|---|---|---|---|---|---|
| 1 | qa-orchestrator | 0 prepare | — | BLOCKED (источник не найден) | — | 1 |

Агенты `requirement-reviewer`, `task-designer`, `test-designer` не вызывались.

## 5. Problems during execution
- Шаг 0 (подготовка): источник `input/DELIVERY-slots.md` не существует (проверено чтением файла и поиском по проекту). По адаптеру `source/file` это `BLOCKED` с вопросом о правильном пути. Флоу остановлен до этапа review.
- Создано: только `run-log.md` и `summary.md` в каталоге прогона. `01_requirements_review.md`, `02_tasks.md`, `03_test_model.md`, `payloads/*` не создавались. Во внешние системы ничего не записано.
- Требования не выдумывались и другой файл вместо указанного не подставлялся.

## 6. Quality gates
| Gate | Result | Проверено оркестратором | Комментарий |
|---|---|---|---|
| Gate 1 | не выполнялся | — | нет источника, реестр требований отсутствует |
| Gate 2a | не выполнялся | — | design не запускался |
| Gate 2b | не выполнялся | — | design не запускался |
| Final Gate | FAIL | да | флоу остановлен на подготовке; артефактов `01`–`03` нет |

Conformance: REQ-n.k 0 · mismatch 0 (исправлено 0, вопросов 0)

## 7. Next steps
1. Проверить путь к файлу требований: положить файл в `input/DELIVERY-slots.md` или указать фактический путь / URL / ID страницы.
2. Запустить заново: `/qa-flow <правильный путь>` — будет создан новый прогон (`20261219-02` или с новой датой).
