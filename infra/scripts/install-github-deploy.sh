#!/usr/bin/env bash
set -Eeuo pipefail

export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

[[ "${EUID}" -eq 0 ]] || {
  printf 'Run this installer as root.\n' >&2
  exit 1
}

[[ $# -eq 1 && -f "$1" ]] || {
  printf 'Usage: %s <github-actions-public-key-file>\n' "$0" >&2
  exit 1
}

readonly DEPLOY_USER="deploy"
readonly DEPLOY_HOME="/home/${DEPLOY_USER}"
readonly PUBLIC_KEY_FILE="$1"
readonly DEPLOY_COMMAND="/usr/local/sbin/atoms-deploy"
readonly SUDOERS_FILE="/etc/sudoers.d/atoms-ai-agent-deploy"

if ! id "$DEPLOY_USER" >/dev/null 2>&1; then
  useradd --create-home --shell /bin/bash "$DEPLOY_USER"
fi

install -d -m 0700 -o "$DEPLOY_USER" -g "$DEPLOY_USER" "${DEPLOY_HOME}/.ssh"
install -d -m 0700 -o "$DEPLOY_USER" -g "$DEPLOY_USER" "${DEPLOY_HOME}/incoming"

public_key="$(tr -d '\r\n' < "$PUBLIC_KEY_FILE")"
[[ "$public_key" == ssh-ed25519\ * ]] || {
  printf 'Only an Ed25519 public key is accepted.\n' >&2
  exit 1
}

printf 'no-agent-forwarding,no-port-forwarding,no-X11-forwarding,no-pty %s\n' "$public_key" \
  > "${DEPLOY_HOME}/.ssh/authorized_keys"
chown "$DEPLOY_USER:$DEPLOY_USER" "${DEPLOY_HOME}/.ssh/authorized_keys"
chmod 0600 "${DEPLOY_HOME}/.ssh/authorized_keys"

install -m 0755 "$(dirname "$0")/deploy-production.sh" "$DEPLOY_COMMAND"
printf '%s ALL=(root) NOPASSWD: %s\n' "$DEPLOY_USER" "$DEPLOY_COMMAND" > "$SUDOERS_FILE"
chmod 0440 "$SUDOERS_FILE"
visudo -cf "$SUDOERS_FILE"

printf 'GitHub Actions deploy account installed.\n'
