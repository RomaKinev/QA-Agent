# TMS adapter — Qase

## Tools
| Роль | Имя по умолчанию | Шаблон поиска | Обязателен |
|---|---|---|---|
| `search` | `mcp__qase__get_cases` | `mcp__*qase*__*cases*` (list / search) | да |
| `read` | `mcp__qase__get_case` | `mcp__*qase*__get_case` | да |
| `create_container` | `mcp__qase__create_suite` | `mcp__*qase*__create_suite` | да |
| `create` | `mcp__qase__create_case` | `mcp__*qase*__create_case` | да |
| `suites` | `mcp__qase__get_suites` | `mcp__*qase*__*suites*` | нет |

Инструменты изменения и удаления (`update_*`, `delete_*`) агенту не передаются.

## Profile
Обязательно: `tms.project` (код проекта). `tms.suite`: `auto` — создать сьют `<Feature> — <source-id>`; число — существующий suite_id. `priority_map`, `custom_fields`.

## Mapping
| cases.json | Qase |
|---|---|
| `title` | `title` |
| `description` + `technique` | `description` |
| `preconditions` | `preconditions` |
| `steps[].action / expected` | `steps[].action / expected_result` |
| `type` positive / negative / boundary | `type: functional` + тег `positive` / `negative` / `boundary` |
| `priority` | `priority` через `priority_map` |
| `req` | теги `REQ-n` |
| `links` (ключи задач) | поле `description` (раздел Links) и, если в проекте есть custom field / external issues — в него |
| `<source-id>` | тег |

## Duplicates
`search` в проекте по `title` (поиск подстроки) и по тегу `<source-id>`. Сьют с тем же именем уже есть → не создавать второй: использовать его ID, отметить в `## Duplicates`.

## Create
1. Сьют (`create_container`), если `suite: auto` и подходящего нет.
2. Кейсы по одному в порядке `TC-n` с `suite_id`.

## Verify
`read` по ID: `title`, число шагов и их тексты, `priority`, теги `REQ-n`, ссылки на задачи.

## Limits
Кейсы по проектному правилу после создания не редактируются — ссылка на задачу должна быть в кейсе сразу (см. `LINK_POLICY`).
