# TMS adapter — Qase

## Tools
Сервер — `@qase/mcp-server` v4 (инструменты `qase_*`, объект задаётся параметром `entity`, проект — `code`).

| Роль | Имя по умолчанию | Шаблон поиска | Обязателен |
|---|---|---|---|
| `search` | `mcp__qase__qase_list` | `mcp__*qase*__qase_list` / `mcp__*qase*__*cases*` | да |
| `read` | `mcp__qase__qase_get` | `mcp__*qase*__qase_get` / `mcp__*qase*__get_case` | да |
| `create_container` | `mcp__qase__qase_suite_create` | `mcp__*qase*__qase_suite_create` / `mcp__*qase*__create_suite` | да |
| `create` | `mcp__qase__qase_case_create` | `mcp__*qase*__qase_case_create` / `mcp__*qase*__create_case` | да |
| `suites` | `mcp__qase__qase_project_context` | `mcp__*qase*__qase_project_context` / `mcp__*qase*__*suites*` | нет |

Вызовы v4: поиск кейсов — `qase_list` с `entity: "case"`, `code`, `filters: {"search": "<текст>"}`; чтение — `qase_get` с `entity: "case"`, `code`, `id`; дерево сьютов — `qase_project_context` (`code`). `qql_search` — только если план Qase поддерживает QQL.

Инструменты изменения и удаления (`*_update`, `*_upsert`, `*_delete`, `qase_case_bulk_create`, `qase_api`) агенту не передаются.

## Profile
Обязательно: `tms.project` (код проекта). `tms.suite`: `auto` — создать сьют `<Feature> — <source-id>`; число — существующий suite_id. `priority_map`, `custom_fields`.

## Mapping
| cases.json | Qase |
|---|---|
| `title` | `title` |
| `description` + `technique` | `description` |
| `preconditions` | `preconditions` |
| `steps[].action / expected` | `steps[].action / expected_result` (`steps_type: classic`) |
| `type` positive / negative / boundary | `type: "functional"` + `tags`: `positive` / `negative` / `boundary` |
| `priority` | `priority` через `priority_map` |
| `req` | `tags`: `REQ-n` |
| `links` (ключи задач) | поле `description` (раздел Links) и, если в проекте есть custom field / external issues — в него |
| `<source-id>`, `qa-<run_id>` | `tags` (`qa-<run_id>` — маркер для Recover) |

## Duplicates
`search` в проекте по `title` (поиск подстроки) и по тегу `<source-id>`. Сьют с тем же именем уже есть → не создавать второй: использовать его ID, отметить в `## Duplicates`.

## Create
1. Сьют (`create_container`), если `suite: auto` и подходящего нет.
2. Кейсы по одному в порядке `TC-n` с `suite_id`.
Маркер кейса: тег `qa-<run_id>` + точный `title` в `suite_id`; маркер сьюта — точное имя.

**Recover** (неясный ответ `create`, см. `adapters/README.md` → «Ошибки и повторы»): кейс — `search` (`qase_list`, `entity: "case"`, `filters: {"search": "<title>", "suite_id": <id>}`), из ответа — кейсы с точным `title` и тегом `qa-<run_id>`; сьют — `suites` (`qase_project_context`) и точное имя.

## Verify
`read` по ID: `title`, число шагов и их тексты, `priority`, теги `REQ-n`, ссылки на задачи.

## Limits
Кейсы по проектному правилу после создания не редактируются — ссылка на задачу должна быть в кейсе сразу (см. `LINK_POLICY`).
