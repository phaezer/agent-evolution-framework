#!/usr/bin/env bash
# Start the database and set up AEF_HOME. Safe to run again.
set -euo pipefail
cd "$(dirname "$0")/.."
home="${AEF_HOME:-$HOME/.aef}"
mkdir -p "$home" && chmod 700 "$home"
if [ ! -f "$home/admin.env" ]; then
  if docker volume inspect aef_data >/dev/null 2>&1; then
    echo "The aef_data volume exists, but $home/admin.env, which holds its password, does not." >&2
    echo "Restore that file, or set AEF_HOME to the folder that has it." >&2
    exit 1
  fi
  (umask 077; printf 'POSTGRES_PASSWORD=%s\nAEF_PORT=%s\n' "$(openssl rand -hex 24)" "${AEF_PORT:-5439}" > "$home/admin.env")
fi
docker compose --env-file "$home/admin.env" up -d --wait
uv run aef init
