# Summary — DELIVERY-slots (DELIVERY-slots vn/a, run 20261219-01)
Status: FAILED · Team: QA · Date: 2026-12-19
Systems: source file · tracker markdown (-, offline) · TMS markdown (-, offline)

## 1. Requirements review
Не проводилось: источник `input/DELIVERY-slots.md` не найден.
Требований: 0 · Проблем: 0

Открытый вопрос:
1. Файл `input/DELIVERY-slots.md` отсутствует в рабочем каталоге. Укажите правильный путь к файлу требований (или URL / ID страницы Confluence) и запустите `/qa-flow` заново.

## 2. Tasks
Не проектировались (флоу остановлен до этапа 1).

| T | Key | Summary | REQ |
|---|---|---|---|

## 3. Test cases
Не проектировались (флоу остановлен до этапа 1).

| TC | ID | Title | Type | REQ | Task |
|---|---|---|---|---|---|

Покрытие: 0 / 0 Ready-требований

## 4. Agent runs
| # | Agent | Stage | Mode | Status | Gate | Iteration |
|---|---|---|---|---|---|---|
| — | — | — | — | агенты не вызывались | — | — |

## 5. Problems during execution
- Шаг 0 (подготовка): источник `input/DELIVERY-slots.md` не существует (Read → «File does not exist»; поиск `**/DELIVERY*` — совпадений нет). По `adapters/source/file.md` → Limits: файл не найден → `BLOCKED` + вопрос о правильном пути.
- Запуск неинтерактивный: вопрос пользователю записан в `run-log.md` и в этот отчёт.
- Во внешних системах ничего не создано; артефакты `01`, `02`, `03` и payload'ы не создавались.

## 6. Quality gates
| Gate | Result | Проверено оркестратором | Комментарий |
|---|---|---|---|
| Gate 1 | not run | да | источник не найден |
| Gate 2a | not run | — | — |
| Gate 2b | not run | — | — |
| Final Gate | FAIL | да | флоу остановлен на подготовке |

Conformance: не выполнялся.

## 7. Next steps
1. Положить файл требований по пути `input/DELIVERY-slots.md` или указать верный путь / URL / ID страницы.
2. Перезапустить: `/qa-flow <путь к требованиям>`.
