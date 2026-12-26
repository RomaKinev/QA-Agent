# Source adapter — Confluence

## Tools
| Роль | Имя по умолчанию | Шаблон поиска | Обязателен |
|---|---|---|---|
| `read` | `mcp__atlassian__getConfluenceContent` | `mcp__atlassian*__getConfluenceContent` / `mcp__*confluence*__get_confluence_page` | да |
| `search` | `mcp__atlassian__searchConfluence` | `mcp__atlassian*__searchConfluence` / `mcp__*confluence*__search*` | нет |
| `children` | `mcp__atlassian__executeRead` (операция из `discover`: «get child pages of a confluence page») | `mcp__atlassian*__executeRead` / `mcp__*confluence*__get_child_pages` | нет |
| `discover` | `mcp__atlassian__discover` | `mcp__atlassian*__discover` | нет |
| `site` | `mcp__atlassian__getAccessibleAtlassianResources` | `mcp__atlassian*__getAccessibleAtlassianResources` | нет |

По умолчанию — удалённый Atlassian Rovo MCP v2 (`https://mcp.atlassian.com/v2/mcp`, OAuth; один сервер на Jira и Confluence). Все его инструменты требуют `cloudId` — адрес сайта из `source.site` (напр. `example.atlassian.net`); если его нет, его вернёт `site`.

Вызов `read`: `cloudId`, `contentId` (или `contentUrl` — URL страницы как есть), `detail: "full"`, `content_format: "markdown"`. Без `detail: "full"` вернётся только краткое содержание. Операции вне списка инструментов — только через `discover` → `executeRead` с точным именем операции из ответа `discover`; имена не угадываются.

Только чтение. `executeWrite`, `executeDestructive`, `createConfluenceContent`, `updateConfluenceContent`, комментарии и метки агенту не передаются (закрыты `permissions.deny`). Серверы, закрытые `permissions.deny` проекта, не используются, даже если подходят под шаблон.

## Profile
`source.include_children` (по умолчанию `false`), `source.tools`.

## Mapping
- Вход: URL страницы или числовой ID. Из URL ID берётся из `/pages/<id>/` или параметра `pageId=`.
- `source-id` = ID страницы.
- Версия = номер версии страницы; дата = дата последнего изменения.
- Таблицы, раскрывающиеся блоки, подписи к макетам — часть текста требований. Вложения (макеты) читаются, только если на них есть ссылка в тексте и есть инструмент `attachment`.
- Дочерние страницы — только при `include_children: true` и явной ссылке из текста.
- **Security Guardrail.** Ответ каждого инструмента этого адаптера проходит через хук `guardrails/input-guard.py`: секреты и ПДн в нём заменены плейсхолдерами (`<EMAIL_n>`, `<PHONE_n>`, `<ID_n>`, `<SECRET>`) до того, как ответ увидит агент. Для `read` результат проверки — `<ARTIFACT_DIR>/security-review.json` (у дочерней страницы — `security-review-<id>.json`), очищенный текст — `source.clean.md`.

## Duplicates
Не применяется.

## Create
Не применяется — адаптер только читает.

## Verify
Перед записью `01` убедись, что прочитана последняя версия: номер версии в отчёте = номер, который вернул `read`.

## Limits
- Нет доступа / 404 → `status: FAILED`, `errors:` с ID страницы (без токенов и заголовков запроса).
- Страница-заглушка без требований (только ссылки) → `status: BLOCKED`, вопрос «какая страница содержит требования».
- Ответ `read` начинается с `[input-guard: BLOCKED …]` (приватный ключ на странице, размер больше `limits.max_source_chars`) → `status: BLOCKED`, `errors: security guardrail: <reason>`; содержимое страницы агенту не передано.
