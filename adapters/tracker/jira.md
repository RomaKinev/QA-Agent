# Tracker adapter — Jira (Cloud / Data Center)

## Tools
| Роль | Имя по умолчанию | Шаблон поиска | Обязателен |
|---|---|---|---|
| `search` | `mcp__atlassian__searchJiraIssuesUsingJql` | `mcp__atlassian*__searchJiraIssuesUsingJql` / `mcp__*jira*__search_issues` (JQL) | да |
| `read` | `mcp__atlassian__getJiraIssue` | `mcp__atlassian*__getJiraIssue` / `mcp__*jira*__get_issue` | да |
| `create` | `mcp__atlassian__createJiraIssue` | `mcp__atlassian*__createJiraIssue` / `mcp__*jira*__create_issue` | да |
| `issue_types` | `mcp__atlassian__executeRead` (операция `listJiraProjectIssueTypesMetadata`, найти через `discover`) | `mcp__atlassian*__executeRead` / `mcp__*jira*__get_project_issue_types` | нет (для `/qa-setup`) |
| `fields` | `mcp__atlassian__executeRead` (операция `getJiraIssueTypeMetaWithFields`, найти через `discover`) | `mcp__atlassian*__executeRead` / `mcp__*jira*__get_issue_type_fields` | нет (для `/qa-setup`) |
| `discover` | `mcp__atlassian__discover` | `mcp__atlassian*__discover` | нет |
| `site` | `mcp__atlassian__getAccessibleAtlassianResources` | `mcp__atlassian*__getAccessibleAtlassianResources` | нет |

По умолчанию — удалённый Atlassian Rovo MCP v2 (`https://mcp.atlassian.com/v2/mcp`, OAuth). Все его инструменты требуют `cloudId` — адрес сайта из `tracker.site` (напр. `example.atlassian.net`); если его нет, его вернёт `site`.

Вызовы v2:
- `search`: `cloudId`, `jql`, `fields: ["summary","status","labels"]`, `maxResults`; страницы — `nextPageToken`, пока не `isLast`.
- `read`: `cloudId`, `issueIdOrKey`, `view: "evidence"` (с `parent` и ссылками).
- `create`: `cloudId`, `projectKey`, `issueType`, `summary`, `description` (markdown, `contentFormat: "markdown"`), `labels`, `parent` (ключ эпика), `priority`; кастомные поля — `fields: [{"id": "customfield_…", "value": …}]`. Отказ возвращает `repairHint` с полем и `allowedValues` — значения не угадывать, а уйти в `BLOCKED`.
- `issue_types` / `fields`: `executeRead` с `name` операции из таблицы и её `inputs` (схему входов дает `discover`). Типы задач называются на языке сайта (`История`, `Задача`) — брать имя из ответа, не переводить.

Инструменты изменения (`executeWrite`, `executeDestructive`, `addOrEditJiraIssueComment`, `edit*`, `transition*`, `*IssueLink*`, `*Worklog*`) агенту не передаются (закрыты `permissions.deny`). Серверы, закрытые `permissions.deny` проекта, не используются, даже если подходят под шаблон.

## Profile
Обязательно: `tracker.project`. Остальное — `issue_type` (по умолчанию `Story`), `epic`, `labels`, `components`, `custom_fields`.

## Mapping
| tasks.json | Jira |
|---|---|
| `project` | `project.key` (Atlassian v2: `projectKey`) |
| `type` | `issuetype.name` (Atlassian v2: `issueType`) |
| `summary` | `summary` |
| `description_md` + `acceptance_criteria` | `description` — конвертировать из markdown: Cloud (API v3) принимает markdown/ADF через MCP; Data Center — wiki-разметка (`h3.` заголовок, `*` список, `#` нумерация, `*жирный*`). Формат определяет MCP-инструмент: если он принимает markdown — передать как есть |
| `labels` | `labels` (пробелы недопустимы → `-`) + метка прогона `qa-<run_id>` (маркер для Recover) |
| `components` | `components[].name` |
| `epic` | `parent.key` (team-managed / Cloud; Atlassian v2: `parent`) или поле Epic Link из `custom_fields` (company-managed DC) |
| `custom_fields` | как есть (Atlassian v2: `fields: [{id, value}]`) |
| `req`, `source` | раздел `Requirements` в description |

## Duplicates
JQL для каждой задачи:
1. `project = <KEY> AND labels = "<source-id>"` — задачи прошлых прогонов по тому же источнику;
2. `project = <KEY> AND summary ~ "<2–4 ключевых слова>" AND statusCategory != Done`.
Совпадение по смыслу summary → `duplicate of <KEY>`; частичное → в `questions`.

## Create
По одной задаче, в порядке `T-n`. Ответ `create` → ключ (`SHOP-123`).
Маркер задачи: метка `qa-<run_id>` + точный `summary`.

**Recover** (неясный ответ `create`, см. `adapters/README.md` → «Ошибки и повторы»): `search` с JQL `project = <KEY> AND labels = "qa-<run_id>" AND summary ~ "\"<summary>\""`, затем точное сравнение `summary` в ответе. JQL-индекс Jira обновляется с задержкой — поэтому второй поиск после паузы обязателен до повтора `create`.

## Verify
`read` по ключу: `summary`, `issuetype`, `labels` (есть `<source-id>`), `parent`/epic, в description есть все AC и список `REQ-n`.

## Limits
- Обязательное поле проекта не заполнено (ошибка 400 `field is required`) → не угадывать значение: `status: BLOCKED`, `questions:` «нужно значение поля X», подсказать `/qa-setup`.
- Тип задачи не существует → `BLOCKED` с перечнем доступных типов.
