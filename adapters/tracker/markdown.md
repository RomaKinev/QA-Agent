# Tracker adapter — markdown (без трекера)

Фоллбэк: задачи существуют только в `02_tasks.md` и `payloads/tasks.json`. Используется, когда `tracker.adapter: markdown` или инструменты настоящего адаптера недоступны (`offline`).

## Tools
Нет.

## Profile
`tracker.project` необязателен (по умолчанию `<source-id>`).

## Mapping
Payload остаётся нейтральным (`tasks.json`), его можно импортировать в любой трекер вручную или создать позже через настоящий адаптер без повторного проектирования.

## Duplicates
«не проверено: трекер не подключён».

## Create
Не создаёт. Key = `PENDING-MCP` для каждой подтверждённой `T-n`.

## Verify
Не применяется; в `Publication` — `Verified: n/a`.

## Limits
Ключей нет: `PENDING-MCP` для кейсов означает «задача не создана» — test-designer применяет `LINK_POLICY` (`hold` по умолчанию), и в настоящую TMS не попадает кейс со ссылкой на локальный `T-n`. Ссылки на `T-n` допустимы только в payload'ах offline-TMS (`tms/markdown`).
