# Infrastructure roadmap

Stage 1 uses `docker-compose.yml` at the repository root. PostgreSQL, Redis and MinIO are provisioned early so their adapters can be introduced without changing public interfaces.

Planned additions:

- `infra/supabase/` — self-hosted Supabase configuration and tenant RLS policies.
- `infra/kubernetes/` — API, web, agent worker, builder and deployment-controller manifests.
- `infra/sandbox/` — hardened runner image, seccomp/AppArmor profiles and egress policy.

