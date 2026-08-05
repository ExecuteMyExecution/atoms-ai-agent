#!/usr/bin/env bash
set -Eeuo pipefail

umask 027
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

readonly DEPLOY_ROOT="/opt/atoms-ai-agent"
readonly RELEASES_DIR="${DEPLOY_ROOT}/releases"
readonly SHARED_ENV="${DEPLOY_ROOT}/shared/.env"
readonly CURRENT_LINK="${DEPLOY_ROOT}/current"
readonly EXPECTED_CALLER="deploy"

fail() {
  printf 'deployment error: %s\n' "$*" >&2
  exit 1
}

[[ $# -eq 2 ]] || fail "usage: atoms-deploy <archive> <git-sha>"

archive="$1"
git_sha="$2"

[[ "${SUDO_USER:-}" == "$EXPECTED_CALLER" ]] || fail "must be invoked by the deploy account through sudo"
[[ "$git_sha" =~ ^[0-9a-f]{40}$ ]] || fail "invalid git sha"

expected_archive="/home/${EXPECTED_CALLER}/incoming/atoms-${git_sha}.tar.gz"
[[ "$archive" == "$expected_archive" ]] || fail "unexpected archive path"
[[ -f "$archive" && ! -L "$archive" ]] || fail "release archive not found"
[[ "$(stat -c '%U' "$archive")" == "$EXPECTED_CALLER" ]] || fail "release archive has an invalid owner"
[[ "$(stat -c '%s' "$archive")" -le 104857600 ]] || fail "release archive exceeds 100 MiB"
[[ -f "$SHARED_ENV" ]] || fail "shared production environment is missing"

exec 9>"/var/lock/atoms-ai-agent-deploy.lock"
flock -n 9 || fail "another production deployment is running"

release_id="$(date -u +%Y%m%d%H%M%S)-${git_sha:0:12}"
staging_dir="${RELEASES_DIR}/.staging-${release_id}"
release_dir="${RELEASES_DIR}/${release_id}"
previous_release=""

if [[ -L "$CURRENT_LINK" ]]; then
  previous_release="$(readlink -f "$CURRENT_LINK")"
fi

rollback() {
  exit_code=$?
  trap - ERR
  printf 'Deployment failed; restoring previous release.\n' >&2
  if [[ -n "$previous_release" && -d "$previous_release" ]]; then
    ln -sfn "$previous_release" "${CURRENT_LINK}.rollback"
    mv -Tf "${CURRENT_LINK}.rollback" "$CURRENT_LINK"
    docker compose \
      --env-file "$SHARED_ENV" \
      -f "${previous_release}/docker-compose.prod.yml" \
      up -d --build --remove-orphans || true
  fi
  rm -rf -- "$staging_dir"
  exit "$exit_code"
}
trap rollback ERR

install -d -m 0750 "$RELEASES_DIR"
install -d -m 0750 "$staging_dir"
tar -xzf "$archive" --directory "$staging_dir" --no-same-owner --no-same-permissions

[[ -f "${staging_dir}/docker-compose.prod.yml" ]] || fail "production Compose file is missing"
[[ -f "${staging_dir}/infra/caddy/Caddyfile" ]] || fail "Caddy configuration is missing"
[[ -f "${staging_dir}/apps/api/Dockerfile" ]] || fail "API Dockerfile is missing"
[[ -f "${staging_dir}/apps/web/Dockerfile" ]] || fail "web Dockerfile is missing"

printf '%s\n' "$git_sha" > "${staging_dir}/.deployment-sha"
mv "$staging_dir" "$release_dir"

compose=(
  docker compose
  --env-file "$SHARED_ENV"
  -f "${release_dir}/docker-compose.prod.yml"
)

"${compose[@]}" config --quiet
"${compose[@]}" build --pull api web

ln -sfn "$release_dir" "${CURRENT_LINK}.next"
mv -Tf "${CURRENT_LINK}.next" "$CURRENT_LINK"
"${compose[@]}" up -d --remove-orphans

healthy=false
for _ in $(seq 1 30); do
  if "${compose[@]}" exec -T api python -c \
      'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8000/api/v1/health", timeout=3).read()' \
      >/dev/null 2>&1 \
    && "${compose[@]}" exec -T web wget -qO- http://127.0.0.1/ >/dev/null 2>&1; then
    healthy=true
    break
  fi
  sleep 2
done

if [[ "$healthy" != true ]]; then
  # Service state is safe to print; container logs are not, because this repository is
  # public and a traceback can carry the database DSN. Read them on the server instead.
  printf 'Health check failed. Service state:\n' >&2
  "${compose[@]}" ps >&2 || true
  cat >&2 <<'HINT'
Inspect the cause on the server:
  docker compose --env-file /opt/atoms-ai-agent/shared/.env \
    -f /opt/atoms-ai-agent/current/docker-compose.prod.yml logs --tail 50 api

With APP_ENV=production the API refuses to start on development defaults. A public demo
that keeps an open tenant must declare it in /opt/atoms-ai-agent/shared/.env:
  ALLOW_UNSAFE_DEFAULTS=true
  PERSISTENCE_MODE=postgres
HINT
  fail "application health check failed"
fi

rm -f -- "$archive"
trap - ERR

"${compose[@]}" ps
printf 'Deployment succeeded: %s\n' "$release_id"
