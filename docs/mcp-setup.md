# Подключение внешних систем (MCP)

Без MCP флоу работает в режиме `offline`: требования — из файла, задачи и кейсы — payload'ами в `artifacts/`. Чтобы перейти в `online`, подключите MCP-серверы своих систем и запустите `/qa-setup`.

## 1. Подключить MCP-серверы
MCP подключаются **только к этому проекту** — файлом `.mcp.json` в корне (область `project`). Глобальные серверы (`~/.claude.json`) не меняются. По умолчанию:

| Сервер | Что даёт | Подключение | Авторизация |
|---|---|---|---|
| `atlassian` | Confluence (`source/confluence`) и Jira (`tracker/jira`) | удалённый Atlassian Rovo MCP `https://mcp.atlassian.com/v2/mcp` (HTTP) | OAuth в браузере, токенов в файлах нет |
| `qase` | Qase (`tms/qase`) | `scripts/mcp-qase.sh` → `npx -y @qase/mcp-server@4` | `QASE_API_TOKEN` из `.env` проекта |

Шаги:
1. `cp .mcp.json.example .mcp.json` (`.mcp.json` в `.gitignore`).
2. `cp .env.example .env` и вписать `QASE_API_TOKEN` (Qase → Settings → API tokens). `.env` в `.gitignore`, агентам закрыт `permissions.deny`.
3. Запустить `claude` в папке проекта → разрешить серверы проекта → `/mcp` → `atlassian` → **Authenticate** и войти нужной учётной записью Atlassian. Если браузер уже вошёл в другой (рабочий) аккаунт — окно инкогнито или другой профиль браузера.
4. `/mcp` — у `atlassian` и `qase` статус `connected`.

Другой MCP-сервер тоже подойдёт, если у него есть операции из раздела `## Tools` адаптера: `/qa-setup` найдёт инструменты по шаблону имени и запишет точные имена в профиль.

**Изоляция от других серверов на компьютере.** Если в Claude Code подключены глобальные серверы с похожими именами (например, рабочие `jira-mcp`, `confluence-mcp`, `testrail-mcp`), закройте их для проекта в `permissions.deny` `.claude/settings.json` (`"mcp__jira-mcp"` и т. п.) — иначе шаблоны адаптеров могут их найти. Глобальная конфигурация при этом не меняется.

## 2. Запустить `/qa-setup`
Мастер найдёт инструменты, прочитает типы задач, обязательные поля, сьюты и приоритеты (только чтение), спросит недостающее и запишет `qa-profile.yaml` (в т. ч. `site` — адрес Atlassian-сайта). Инструменты записи уже стоят в `permissions.ask`, а изменения и удаления — в `permissions.deny` `.claude/settings.json`: второй уровень защиты помимо подтверждения у оркестратора.

## 3. Проверить
1. `./scripts/validate-structure.sh` — профиль ссылается на существующие адаптеры и шаблоны.
2. `/qa-flow <page-id | url>` — в превью перед созданием у каждой системы должен быть режим `online`; после создания сверить объекты с payload'ами (раздел `Publication` в `02` / `03`).

## Своя система
Трекер или TMS, которых нет в `adapters/` (YouTrack, Linear, Azure DevOps, Zephyr, Xray, Allure TestOps…), — скопируйте ближайший адаптер и заполните разделы контракта по [`adapters/README.md`](../adapters/README.md). Пока адаптера нет, выбирайте `markdown`: payload нейтральный и пригоден для импорта.
