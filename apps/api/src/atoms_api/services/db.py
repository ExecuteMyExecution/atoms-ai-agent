import asyncio
import logging
from typing import Any

logger = logging.getLogger("atoms.db")

# Kept in code rather than a .sql file so the wheel needs no package data, and written
# with `if not exists` so applying it on every boot is safe. These tables are owned by
# the API and deliberately independent of the Supabase migration, which references
# auth.users and uuid keys that a plain PostgreSQL deployment does not have.
SCHEMA_SQL = """
create table if not exists atoms_projects (
  id text primary key,
  tenant_id text not null,
  name text not null,
  version integer not null default 1 check (version > 0),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists atoms_project_files (
  project_id text not null references atoms_projects(id) on delete cascade,
  path text not null,
  content text not null,
  primary key (project_id, path)
);

create table if not exists atoms_project_snapshots (
  id text primary key,
  project_id text not null references atoms_projects(id) on delete cascade,
  tenant_id text not null,
  version integer not null check (version > 0),
  message text not null,
  files jsonb not null,
  created_at timestamptz not null default now(),
  unique (project_id, version)
);

create table if not exists atoms_deployments (
  slug text primary key,
  id text not null unique,
  tenant_id text not null,
  project_id text not null,
  project_version integer not null,
  status text not null,
  artifact_durable boolean not null default true,
  domain text not null,
  url text not null,
  artifact_key text not null,
  created_at timestamptz not null
);

create table if not exists atoms_token_usage (
  id text primary key,
  tenant_id text not null,
  project_id text,
  provider text not null,
  model text not null,
  operation text not null,
  input_tokens integer not null check (input_tokens >= 0),
  output_tokens integer not null check (output_tokens >= 0),
  total_tokens integer not null check (total_tokens >= 0),
  estimated boolean not null default true,
  created_at timestamptz not null
);

create table if not exists atoms_conversations (
  id text primary key,
  tenant_id text not null,
  title text not null,
  project_id text,
  messages jsonb not null default '[]'::jsonb,
  created_at timestamptz not null,
  updated_at timestamptz not null
);

create table if not exists atoms_agent_runs (
  id text primary key,
  tenant_id text not null,
  project_id text not null,
  user_request text not null,
  status text not null,
  tasks jsonb not null default '[]'::jsonb,
  messages jsonb not null default '[]'::jsonb,
  created_at timestamptz not null,
  completed_at timestamptz
);

create table if not exists atoms_builds (
  id text primary key,
  tenant_id text not null,
  project_id text not null,
  project_version integer not null,
  status text not null,
  command jsonb not null,
  exit_code integer,
  stdout text not null,
  stderr text not null,
  duration_ms integer not null,
  created_at timestamptz not null
);

create table if not exists atoms_repair_jobs (
  id text primary key,
  tenant_id text not null,
  project_id text not null,
  expected_version integer not null,
  command jsonb not null,
  timeout_seconds integer not null,
  max_attempts integer not null,
  status text not null,
  run jsonb,
  error text,
  created_at timestamptz not null,
  updated_at timestamptz not null
);

create index if not exists atoms_projects_tenant_idx on atoms_projects(tenant_id);
create index if not exists atoms_agent_runs_tenant_created_idx
  on atoms_agent_runs(tenant_id, created_at desc);
create index if not exists atoms_builds_tenant_created_idx
  on atoms_builds(tenant_id, created_at desc);
create index if not exists atoms_repair_jobs_tenant_created_idx
  on atoms_repair_jobs(tenant_id, created_at desc);
create index if not exists atoms_token_usage_tenant_created_idx
  on atoms_token_usage(tenant_id, created_at desc);
create index if not exists atoms_conversations_tenant_updated_idx
  on atoms_conversations(tenant_id, updated_at desc);
create index if not exists atoms_snapshots_project_idx
  on atoms_project_snapshots(project_id, version desc);
create index if not exists atoms_deployments_tenant_idx
  on atoms_deployments(tenant_id, created_at desc);
"""


def asyncpg_dsn(database_url: str) -> str:
    """asyncpg takes a plain libpq URL, not SQLAlchemy's driver-qualified form."""
    return database_url.replace("postgresql+asyncpg://", "postgresql://", 1)


class Database:
    """Lazily opened asyncpg pool, so building the app stays synchronous."""

    def __init__(self, database_url: str, *, min_size: int = 1, max_size: int = 10) -> None:
        self._dsn = asyncpg_dsn(database_url)
        self._min_size = min_size
        self._max_size = max_size
        self._pool: Any = None
        self._lock = asyncio.Lock()

    async def pool(self) -> Any:
        if self._pool is None:
            async with self._lock:
                if self._pool is None:
                    import asyncpg

                    self._pool = await asyncpg.create_pool(
                        self._dsn, min_size=self._min_size, max_size=self._max_size
                    )
        return self._pool

    async def migrate(self) -> None:
        pool = await self.pool()
        async with pool.acquire() as connection:
            await connection.execute(SCHEMA_SQL)
        logger.info("database schema is up to date")

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.close()
            self._pool = None
