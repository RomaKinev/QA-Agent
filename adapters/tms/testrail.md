# TMS adapter — TestRail

## Tools
| Роль | Имя по умолчанию | Шаблон поиска | Обязателен |
|---|---|---|---|
| `search` | `mcp__testrail__get_cases_filtered` | `mcp__*testrail*__get_cases_filtered` / `*__get_cases` | да |
| `read` | `mcp__testrail__get_case` | `mcp__*testrail*__get_case` | да |
| `create` | `mcp__testrail__add_case` | `mcp__*testrail*__add_case` | да |
| `sections` | `mcp__testrail__get_sections` | `mcp__*testrail*__get_sections` | да (проверка `section`) |
| `projects` | `mcp__testrail__get_projects` | `mcp__*testrail*__get_projects` | нет (для `/qa-setup`) |
| `suites` | `mcp__testrail__get_suites` | `mcp__*testrail*__get_suites` | нет (для `/qa-setup`) |
| `fields` | `mcp__testrail__get_case_fields` | `mcp__*testrail*__get_case_fields` | нет (для `/qa-setup`) |

Инструменты изменения, удаления, прогонов и результатов (`update_*`, `delete_*`, `mark_as_deleted_*`, `add_run`, `add_result*`, `close_run`, `*plan*`) агенту не передаются.

## Profile
Обязательно: `tms.project` (project_id), `tms.section` (section_id). `tms.suite` — suite_id, если проект в режиме multi-suite. `priority_map` — имена приоритетов TestRail (`/qa-setup` подставит реальные). `custom_fields` — обязательные кастомные поля кейса.

## Mapping
| cases.json | TestRail |
|---|---|
| `title` | `title` |
| `preconditions` | `custom_preconds` |
| `steps[].action / expected` | `custom_steps_separated[].content / expected` (шаблон «Test Case (Steps)», `template_id` из профиля / `get_case_fields`) |
| `description` + `technique` + `req` | `custom_preconds` (последний абзац) или поле, указанное в `custom_fields` |
| `type` positive / negative / boundary | `type_id` (Functional / Negative / Boundary, если такие типы есть в инстансе; иначе Functional, а тип пишется в описание) |
| `priority` | `priority_id` через `priority_map` |
| `links` (ключи задач) | `refs` — нативное поле TestRail, ключи через запятую |
| `<source-id>`, `REQ-n`, `run: <run_id>` | `refs` не засоряем; в описании / тегах (если есть поле Tags); `run: <run_id>` — маркер для Recover |

## Duplicates
`search` по `section_id` (и `suite_id`): совпадение `title` → дубликат; кейсы, у которых в описании есть `<source-id>` → кейсы прошлого прогона.

## Create
Секцию адаптер **не создаёт** (в наборе инструментов нет создания секций): кейсы кладутся в `tms.section`. Нет секции → `BLOCKED`. Кейсы — по одному в порядке `TC-n`.
Маркер кейса: точный `title` в `tms.section` + `run: <run_id>` в описании.

**Recover** (неясный ответ `create`, см. `adapters/README.md` → «Ошибки и повторы»): `search` по `section_id` (и `suite_id`), фильтр по точному `title`, затем `read` найденных и проверка `run: <run_id>`.

## Verify
`read` по ID: `title`, `custom_steps_separated` (число и текст шагов), `priority_id`, `refs` содержит ключи задач.

## Limits
- `section` не задан или не найден через `sections` → `status: BLOCKED`, вопрос «в какую секцию класть кейсы».
- Обязательное кастомное поле не заполнено → `BLOCKED`, не угадывать значение.
