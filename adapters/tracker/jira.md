# Tracker adapter — Jira (Cloud / Data Center)

## Tools
| Роль | Имя по умолчанию | Шаблон поиска | Обязателен |
|---|---|---|---|
| `search` | `mcp__jira__search_issues` | `mcp__*jira*__search_issues` / `*__search` (JQL) | да |
| `read` | `mcp__jira__get_issue` | `mcp__*jira*__get_issue` | да |
| `create` | `mcp__jira__create_issue` | `mcp__*jira*__create_issue` | да |
| `issue_types` | `mcp__jira__get_project_issue_types` | `mcp__*jira*__get_project_issue_types` | нет (для `/qa-setup`) |
| `fields` | `mcp__jira__get_issue_type_fields` | `mcp__*jira*__get_issue_type_fields` | нет (для `/qa-setup`) |

Инструменты изменения (`update_*`, `transition_*`, `*comment*`, `delete_*`, `link_issues`, `*worklog*`) агенту не передаются.

## Profile
Обязательно: `tracker.project`. Остальное — `issue_type` (по умолчанию `Story`), `epic`, `labels`, `components`, `custom_fields`.

## Mapping
| tasks.json | Jira |
|---|---|
| `project` | `project.key` |
| `type` | `issuetype.name` |
| `summary` | `summary` |
| `description_md` + `acceptance_criteria` | `description` — конвертировать из markdown: Cloud (API v3) принимает markdown/ADF через MCP; Data Center — wiki-разметка (`h3.` заголовок, `*` список, `#` нумерация, `*жирный*`). Формат определяет MCP-инструмент: если он принимает markdown — передать как есть |
| `labels` | `labels` (пробелы недопустимы → `-`) |
| `components` | `components[].name` |
| `epic` | `parent.key` (team-managed / Cloud) или поле Epic Link из `custom_fields` (company-managed DC) |
| `custom_fields` | как есть |
| `req`, `source` | раздел `Requirements` в description |

## Duplicates
JQL для каждой задачи:
1. `project = <KEY> AND labels = "<source-id>"` — задачи прошлых прогонов по тому же источнику;
2. `project = <KEY> AND summary ~ "<2–4 ключевых слова>" AND statusCategory != Done`.
Совпадение по смыслу summary → `duplicate of <KEY>`; частичное → в `questions`.

## Create
По одной задаче, в порядке `T-n`. Ответ `create` → ключ (`SHOP-123`).

## Verify
`read` по ключу: `summary`, `issuetype`, `labels` (есть `<source-id>`), `parent`/epic, в description есть все AC и список `REQ-n`.

## Limits
- Обязательное поле проекта не заполнено (ошибка 400 `field is required`) → не угадывать значение: `status: BLOCKED`, `questions:` «нужно значение поля X», подсказать `/qa-setup`.
- Тип задачи не существует → `BLOCKED` с перечнем доступных типов.
