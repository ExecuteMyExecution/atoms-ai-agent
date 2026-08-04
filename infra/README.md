# Infrastructure roadmap

Stage 1 uses `docker-compose.yml` at the repository root. PostgreSQL, Redis and MinIO are provisioned early so their adapters can be introduced without changing public interfaces.

Current foundation:

- `apps/runner/` — authenticated, disabled-by-default Docker runner with an argv allowlist, workspace validation, resource limits and network isolation.

Planned additions:

- `infra/supabase/` — self-hosted Supabase configuration and tenant RLS policies.
- `infra/kubernetes/` — API, web, agent worker, builder and deployment-controller manifests.
- `infra/sandbox/` — signed runner images, seccomp/AppArmor profiles, egress proxy policy and adversarial escape tests.
