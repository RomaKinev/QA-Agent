# Source adapter — Confluence

## Tools
| Роль | Имя по умолчанию | Шаблон поиска | Обязателен |
|---|---|---|---|
| `read` | `mcp__atlassian__getConfluencePage` | `mcp__atlassian*__getConfluencePage` / `mcp__*confluence*__get_confluence_page` | да |
| `children` | `mcp__atlassian__getConfluencePageDescendants` | `mcp__atlassian*__getConfluencePageDescendants` / `mcp__*confluence*__get_child_pages` | нет |
| `search` | `mcp__atlassian__searchConfluenceUsingCql` | `mcp__atlassian*__searchConfluence*` / `mcp__*confluence*__search*` | нет |
| `site` | `mcp__atlassian__getAccessibleAtlassianResources` | `mcp__atlassian*__getAccessibleAtlassianResources` | только для Atlassian Rovo MCP |

По умолчанию — удалённый Atlassian Rovo MCP (`https://mcp.atlassian.com/v2/mcp`, OAuth; один сервер на Jira и Confluence). Его инструменты требуют `cloudId`: передавай `source.site` из профиля (адрес сайта) или UUID, который вернул `site`. Серверы, закрытые `permissions.deny` проекта, не используются, даже если подходят под шаблон.

Только чтение. Инструменты записи (`create*`, `update*`, `*Comment*`, `*label*`, `move*`, `rollback*`) агенту не передаются.

## Profile
`source.include_children` (по умолчанию `false`), `source.tools`.

## Mapping
- Вход: URL страницы или числовой ID. Из URL ID берётся из `/pages/<id>/` или параметра `pageId=`.
- `source-id` = ID страницы.
- Версия = номер версии страницы; дата = дата последнего изменения.
- Таблицы, раскрывающиеся блоки, подписи к макетам — часть текста требований. Вложения (макеты) читаются, только если на них есть ссылка в тексте и есть инструмент `attachment`.
- Дочерние страницы — только при `include_children: true` и явной ссылке из текста.

## Duplicates
Не применяется.

## Create
Не применяется — адаптер только читает.

## Verify
Перед записью `01` убедись, что прочитана последняя версия: номер версии в отчёте = номер, который вернул `read`.

## Limits
- Нет доступа / 404 → `status: FAILED`, `errors:` с ID страницы (без токенов и заголовков запроса).
- Страница-заглушка без требований (только ссылки) → `status: BLOCKED`, вопрос «какая страница содержит требования».
