# Supabase development integration

The migration in `migrations/` is the source of truth for tenants, memberships, projects,
snapshots, agent runs, deployments and token usage. It enables RLS on every tenant-owned
table and uses `auth.uid()` only through security-definer membership helpers.

For local development, start Supabase with the official Supabase CLI and run:

```powershell
supabase start
supabase db reset
```

For production self-hosting, use the versioned Docker bundle published in the official
Supabase repository instead of copying unpinned service images into the Atoms compose file.
Set `AUTH_MODE=supabase`, `SUPABASE_URL`, `SUPABASE_JWT_ISSUER`, and
`SUPABASE_JWT_AUDIENCE` on the API. Use asymmetric signing keys so the API can validate
access tokens through `/auth/v1/.well-known/jwks.json`.

Tenant authorization belongs in `app_metadata`, not user-editable `user_metadata`. The API
accepts `X-Atoms-Tenant` only when that tenant is present in the verified token's
`app_metadata.tenant_ids` array.
