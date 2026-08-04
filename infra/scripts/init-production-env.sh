#!/usr/bin/env bash
set -euo pipefail

target_path="${1:?target env path is required}"
public_origin="${2:-http://127.0.0.1:8080}"
web_bind_address="${3:-127.0.0.1}"
web_port="${4:-8080}"

if [[ -e "$target_path" ]]; then
  echo "Refusing to overwrite existing environment file: $target_path" >&2
  exit 1
fi

umask 077
postgres_password="$(openssl rand -hex 24)"
minio_password="$(openssl rand -hex 24)"
runner_shared_token="$(openssl rand -hex 32)"

{
  printf 'PUBLIC_ORIGIN=%s\n' "$public_origin"
  printf 'WEB_BIND_ADDRESS=%s\n' "$web_bind_address"
  printf 'WEB_PORT=%s\n' "$web_port"
  printf 'POSTGRES_USER=atoms\n'
  printf 'POSTGRES_PASSWORD=%s\n' "$postgres_password"
  printf 'POSTGRES_DB=atoms\n'
  printf 'MINIO_ROOT_USER=atoms-storage\n'
  printf 'MINIO_ROOT_PASSWORD=%s\n' "$minio_password"
  printf 'RUNNER_SHARED_TOKEN=%s\n' "$runner_shared_token"
  printf 'LLM_PROVIDER=demo\n'
  printf 'DEEPSEEK_MODEL=deepseek-v4-pro\n'
  printf 'DEEPSEEK_BASE_URL=https://api.deepseek.com\n'
  printf 'AUTH_MODE=development\n'
  printf 'DEV_USER_ID=private-demo-user\n'
  printf 'DEV_TENANT_ID=private-demo-tenant\n'
  printf 'TOKEN_MONTHLY_LIMIT=1000000\n'
  printf 'TOKEN_DEFAULT_OUTPUT_BUDGET=4096\n'
} > "$target_path"

unset postgres_password minio_password runner_shared_token
