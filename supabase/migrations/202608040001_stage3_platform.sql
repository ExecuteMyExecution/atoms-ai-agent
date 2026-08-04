create extension if not exists pgcrypto;

create schema if not exists private;

create table if not exists public.tenants (
  id uuid primary key default gen_random_uuid(),
  name text not null check (char_length(name) between 1 and 80),
  slug text not null unique check (slug ~ '^[a-z0-9][a-z0-9-]{1,62}$'),
  created_by uuid not null references auth.users(id) on delete restrict,
  created_at timestamptz not null default now()
);

create table if not exists public.tenant_members (
  tenant_id uuid not null references public.tenants(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  role text not null default 'member' check (role in ('owner', 'admin', 'member', 'viewer')),
  created_at timestamptz not null default now(),
  primary key (tenant_id, user_id)
);

create table if not exists public.projects (
  id uuid primary key default gen_random_uuid(),
  tenant_id uuid not null references public.tenants(id) on delete cascade,
  name text not null check (char_length(name) between 1 and 80),
  version integer not null default 1 check (version > 0),
  created_by uuid not null references auth.users(id) on delete restrict,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.project_files (
  project_id uuid not null references public.projects(id) on delete cascade,
  path text not null check (path !~ '(^/|(^|/)\.\.(/|$))'),
  content text not null,
  sha256 text not null check (sha256 ~ '^[0-9a-f]{64}$'),
  updated_at timestamptz not null default now(),
  primary key (project_id, path)
);

create table if not exists public.project_snapshots (
  id uuid primary key default gen_random_uuid(),
  tenant_id uuid not null references public.tenants(id) on delete cascade,
  project_id uuid not null references public.projects(id) on delete cascade,
  version integer not null check (version > 0),
  message text not null,
  files jsonb not null,
  created_by uuid not null references auth.users(id) on delete restrict,
  created_at timestamptz not null default now(),
  unique (project_id, version)
);

create table if not exists public.agent_runs (
  id uuid primary key,
  tenant_id uuid not null references public.tenants(id) on delete cascade,
  project_id uuid not null references public.projects(id) on delete cascade,
  user_request text not null,
  status text not null check (status in ('running', 'completed', 'failed')),
  context jsonb not null default '{}'::jsonb,
  created_by uuid not null references auth.users(id) on delete restrict,
  created_at timestamptz not null default now(),
  completed_at timestamptz
);

create table if not exists public.deployments (
  id uuid primary key,
  tenant_id uuid not null references public.tenants(id) on delete cascade,
  project_id uuid not null references public.projects(id) on delete cascade,
  project_version integer not null,
  status text not null check (status in ('published', 'failed')),
  domain text not null unique,
  artifact_key text not null unique,
  created_by uuid not null references auth.users(id) on delete restrict,
  created_at timestamptz not null default now()
);

create table if not exists public.token_usage (
  id uuid primary key,
  tenant_id uuid not null references public.tenants(id) on delete cascade,
  project_id uuid references public.projects(id) on delete set null,
  provider text not null,
  model text not null,
  operation text not null,
  input_tokens integer not null check (input_tokens >= 0),
  output_tokens integer not null check (output_tokens >= 0),
  estimated boolean not null default false,
  created_at timestamptz not null default now()
);

create index if not exists projects_tenant_id_idx on public.projects(tenant_id);
create index if not exists snapshots_project_id_idx on public.project_snapshots(project_id);
create index if not exists agent_runs_tenant_created_idx on public.agent_runs(tenant_id, created_at desc);
create index if not exists deployments_tenant_created_idx on public.deployments(tenant_id, created_at desc);
create index if not exists token_usage_tenant_created_idx on public.token_usage(tenant_id, created_at desc);

create or replace function private.is_tenant_member(target_tenant uuid)
returns boolean language sql stable security definer set search_path = '' as $$
  select exists (
    select 1 from public.tenant_members
    where tenant_id = target_tenant and user_id = (select auth.uid())
  );
$$;

create or replace function private.can_access_project(target_project uuid)
returns boolean language sql stable security definer set search_path = '' as $$
  select exists (
    select 1 from public.projects p
    join public.tenant_members m on m.tenant_id = p.tenant_id
    where p.id = target_project and m.user_id = (select auth.uid())
  );
$$;

revoke all on function private.is_tenant_member(uuid) from public;
revoke all on function private.can_access_project(uuid) from public;
grant execute on function private.is_tenant_member(uuid) to authenticated;
grant execute on function private.can_access_project(uuid) to authenticated;

alter table public.tenants enable row level security;
alter table public.tenant_members enable row level security;
alter table public.projects enable row level security;
alter table public.project_files enable row level security;
alter table public.project_snapshots enable row level security;
alter table public.agent_runs enable row level security;
alter table public.deployments enable row level security;
alter table public.token_usage enable row level security;

create policy tenants_member_select on public.tenants for select to authenticated
using ((select private.is_tenant_member(id)));

create policy tenant_members_member_select on public.tenant_members for select to authenticated
using ((select private.is_tenant_member(tenant_id)));

create policy projects_member_all on public.projects for all to authenticated
using ((select private.is_tenant_member(tenant_id)))
with check ((select private.is_tenant_member(tenant_id)));

create policy project_files_member_all on public.project_files for all to authenticated
using ((select private.can_access_project(project_id)))
with check ((select private.can_access_project(project_id)));

create policy snapshots_member_select on public.project_snapshots for select to authenticated
using ((select private.is_tenant_member(tenant_id)));

create policy agent_runs_member_select on public.agent_runs for select to authenticated
using ((select private.is_tenant_member(tenant_id)));

create policy deployments_member_select on public.deployments for select to authenticated
using ((select private.is_tenant_member(tenant_id)));

create policy token_usage_member_select on public.token_usage for select to authenticated
using ((select private.is_tenant_member(tenant_id)));

do $$
begin
  if exists (select 1 from pg_namespace where nspname = 'storage') then
    insert into storage.buckets (id, name, public)
    values ('deployment-artifacts', 'deployment-artifacts', false)
    on conflict (id) do nothing;
  end if;
end $$;
