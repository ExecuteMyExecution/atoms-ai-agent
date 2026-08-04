#!/usr/bin/env bash
set -euo pipefail

env_path="${1:?environment file path is required}"
password_path="${2:?password output path is required}"
domain="${3:?public domain is required}"

if grep -q '^CADDY_DOMAIN=' "$env_path"; then
  echo "Public HTTPS is already configured" >&2
  exit 1
fi
if [[ -e "$password_path" ]]; then
  echo "Refusing to overwrite existing access password" >&2
  exit 1
fi

umask 077
access_password="$(openssl rand -base64 18 | tr -d '\n')"
access_hash="$(docker run --rm caddy:2-alpine caddy hash-password --plaintext "$access_password")"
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

{
  printf 'CADDY_DOMAIN=%s\n' "$domain"
  printf 'CADDY_BASIC_USER=atoms\n'
  printf "CADDY_BASIC_HASH='%s'\n" "$access_hash"
} >> "$next_env"

printf '%s\n' "$access_password" > "$password_path"
chmod 600 "$next_env" "$password_path"
cp -p "$env_path" "$backup_env"
mv "$next_env" "$env_path"
unset access_password access_hash
