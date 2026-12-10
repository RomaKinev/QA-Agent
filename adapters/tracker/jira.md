# Tracker adapter — Jira (Cloud / Data Center)

## Tools
| Роль | Имя по умолчанию | Шаблон поиска | Обязателен |
|---|---|---|---|
| `search` | `mcp__atlassian__searchJiraIssuesUsingJql` | `mcp__atlassian*__searchJiraIssuesUsingJql` / `mcp__*jira*__search_issues` (JQL) | да |
| `read` | `mcp__atlassian__getJiraIssue` | `mcp__atlassian*__getJiraIssue` / `mcp__*jira*__get_issue` | да |
| `create` | `mcp__atlassian__createJiraIssue` | `mcp__atlassian*__createJiraIssue` / `mcp__*jira*__create_issue` | да |
| `issue_types` | `mcp__atlassian__getJiraProjectIssueTypesMetadata` | `mcp__atlassian*__getJiraProjectIssueTypesMetadata` / `mcp__*jira*__get_project_issue_types` | нет (для `/qa-setup`) |
| `fields` | `mcp__atlassian__getJiraIssueTypeMetaWithFields` | `mcp__atlassian*__getJiraIssueTypeMetaWithFields` / `mcp__*jira*__get_issue_type_fields` | нет (для `/qa-setup`) |
| `site` | `mcp__atlassian__getAccessibleAtlassianResources` | `mcp__atlassian*__getAccessibleAtlassianResources` | только для Atlassian Rovo MCP |

По умолчанию — удалённый Atlassian Rovo MCP (`https://mcp.atlassian.com/v2/mcp`, OAuth). Его инструменты требуют `cloudId`: передавай `tracker.site` из профиля (адрес сайта) или UUID, который вернул `site`. В `createJiraIssue` — `projectKey`, `issueTypeName`, `summary`, `description` (markdown), эпик — `parent` / `additional_fields`. Серверы, закрытые `permissions.deny` проекта, не используются, даже если подходят под шаблон.

Инструменты изменения (`edit*`, `update*`, `transition*`, `*Comment*`, `delete*`, `*IssueLink*`, `*Worklog*`) агенту не передаются.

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
