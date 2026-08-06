#!/usr/bin/env bash
set -euo pipefail

env_path="${1:?environment file path is required}"
domain="${2:?public domain is required}"

if grep -q '^CADDY_DOMAIN=' "$env_path"; then
  echo "Public HTTPS is already configured" >&2
  exit 1
fi

umask 077
next_env="${env_path}.next"
backup_env="${env_path}.before-public-https"

if [[ -e "$next_env" || -e "$backup_env" ]]; then
  echo "Refusing to overwrite an existing environment staging file" >&2
  exit 1
fi

while IFS= read -r line || [[ -n "$line" ]]; do
  case "$line" in
    PUBLIC_ORIGIN=*) printf 'PUBLIC_ORIGIN=https://%s\n' "$domain" ;;
    *) printf '%s\n' "$line" ;;
  esac
done < "$env_path" > "$next_env"

# The site is served without a gate: it runs as the shared development tenant, so every
# visitor is the same default user. Nothing here generates an access password anymore.
printf 'CADDY_DOMAIN=%s\n' "$domain" >> "$next_env"

chmod 600 "$next_env"
cp -p "$env_path" "$backup_env"
mv "$next_env" "$env_path"
