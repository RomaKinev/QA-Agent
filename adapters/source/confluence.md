# Source adapter — Confluence

## Tools
| Роль | Имя по умолчанию | Шаблон поиска | Обязателен |
|---|---|---|---|
| `read` | `mcp__confluence__get_confluence_page` | `mcp__*confluence*__get_confluence_page` / `*__get_page` | да |
| `children` | `mcp__confluence__get_child_pages` | `mcp__*confluence*__get_child_pages` | нет |
| `search` | `mcp__confluence__search_confluence_pages` | `mcp__*confluence*__search*` | нет |
| `attachment` | `mcp__confluence__view_confluence_attachment` | `mcp__*confluence*__*attachment*` | нет |

Только чтение. Инструменты записи (`create_*`, `update_*`, `*comment*`, `*label*`, `move_*`, `rollback_*`) агенту не передаются.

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
