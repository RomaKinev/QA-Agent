#!/usr/bin/env bash
# Запуск Qase MCP только для этого проекта: токен берётся из .env проекта (в .gitignore),
# не из глобального окружения. В .env: QASE_API_TOKEN=<токен личного аккаунта Qase>
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -f .env ]; then set -a; . ./.env; set +a; fi
if [ -z "${QASE_API_TOKEN:-}" ]; then
  echo "QASE_API_TOKEN не задан: добавьте его в .env проекта (см. .env.example)" >&2
  exit 1
fi
exec npx -y @qase/mcp-server@4
