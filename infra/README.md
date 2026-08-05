# Infrastructure roadmap

Local development uses `docker-compose.yml` at the repository root. PostgreSQL, Redis and MinIO are provisioned early so their adapters can be introduced without changing public interfaces; MinIO already backs deployment artifacts, while PostgreSQL is still waiting for the VFS/usage repositories.

Current foundation:

- `apps/runner/` — authenticated, disabled-by-default Docker runner with an argv allowlist, workspace validation, resource limits and network isolation.
- `docker-compose.prod.yml` and `infra/caddy/` — single-host production stack with an internal service network, HTTPS and persistent volumes.
- `infra/scripts/deploy-production.sh` — serialized, immutable release activation with health checks and rollback.
- `infra/scripts/install-github-deploy.sh` — idempotent installation of the restricted GitHub Actions deploy account.
- `.github/workflows/production.yml` — API/Web verification followed by a protected production deployment.

See [`docs/PRODUCTION_DEPLOYMENT.md`](../docs/PRODUCTION_DEPLOYMENT.md) for the current
single-server deployment boundary and operating procedure.

Planned additions:

- `infra/supabase/` — self-hosted Supabase configuration and tenant RLS policies.
- `infra/kubernetes/` — API, web, agent worker, builder and deployment-controller manifests.
- `infra/sandbox/` — signed runner images, seccomp/AppArmor profiles, egress proxy policy and adversarial escape tests.
