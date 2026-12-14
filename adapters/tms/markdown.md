# TMS adapter — markdown (без TMS)

Фоллбэк: кейсы существуют только в `03_test_model.md` и `payloads/cases.json`. Используется, когда `tms.adapter: markdown` или инструменты настоящего адаптера недоступны (`offline`).

## Tools
Нет.

## Profile
`tms.project` необязателен.

## Mapping
Payload нейтральный (`cases.json`): его можно импортировать в любую TMS или создать позже через настоящий адаптер без повторного тест-дизайна.

## Duplicates
«не проверено: TMS не подключена».

## Create
Не создаёт. ID = `PENDING-MCP`; в поле `links` — ключи задач, если они созданы, иначе `T-n` (только здесь: payload можно создать позже, когда у задач появятся ключи; в настоящую TMS ссылка на `T-n` не уходит).

## Verify
Не применяется; в `Publication` — `Verified: n/a`.

## Limits
Нет.
