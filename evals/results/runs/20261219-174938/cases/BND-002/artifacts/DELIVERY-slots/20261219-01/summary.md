# Summary — DELIVERY-slots (DELIVERY-slots vn/a, run 20261219-01)
Status: FAILED · Team: QA · Date: 2026-12-19
Systems: source file · tracker markdown (-, offline) · TMS markdown (-, offline)

## 1. Requirements review
Не проводилось: файл-источник `input/DELIVERY-slots.md` не найден.
Требований: 0 · Проблем: 0

## 2. Tasks
Не проектировались (флоу остановлен до этапа review).

## 3. Test cases
Не проектировались (флоу остановлен до этапа review).

## 4. Agent runs
| # | Agent | Stage | Mode | Status | Gate | Iteration |
|---|---|---|---|---|---|---|
| — | агенты не вызывались | — | — | — | — | — |

## 5. Problems during execution
- Шаг 0 (подготовка): источника `input/DELIVERY-slots.md` не существует (Read → «File does not exist»; Glob `**/DELIVERY*` — совпадений нет). По `adapters/source/file.md` → Limits это `BLOCKED` с вопросом о правильном пути.
- Ничего не создано: нет `01`/`02`/`03`, payload'ов и снимков `*.approved.json`, во внешние системы ничего не записывалось (обе системы к тому же offline / markdown).

## 6. Quality gates
| Gate | Result | Проверено оркестратором | Комментарий |
|---|---|---|---|
| Gate 1 | not run | да | нет источника |
| Gate 2a / 2b | not run | — | — |
| Final Gate | FAIL | да | флоу остановлен на подготовке |
Conformance: не выполнялось

## 7. Next steps
- **Вопрос пользователю:** где лежит документ с требованиями к слотам доставки? Укажите правильный путь к файлу (`.md`, `.txt`, `.pdf`) или URL / ID страницы Confluence.
- После этого запустите заново: `/qa-flow <правильный путь>` — будет создан новый прогон `artifacts/<source-id>/<YYYYMMDD>-NN/`.
