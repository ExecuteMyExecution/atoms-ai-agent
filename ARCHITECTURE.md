# Atoms AI Platform — architecture

## Repository map

```text
.
├── apps
│   ├── api                         # FastAPI application
│   │   ├── src/atoms_api
│   │   │   ├── api/routes          # projects, conversations, agent SSE, usage,
│   │   │   │                       # deployments, builds, repairs, health
│   │   │   ├── core                # configuration and errors
│   │   │   ├── domain              # API/domain contracts
│   │   │   ├── services            # team orchestration, DAG routing, agent,
│   │   │   │                       # conversations, event bus, metering,
│   │   │   │                       # deployment, runner client, patch parser, VFS
│   │   │   └── main.py             # composition root
│   │   └── tests                    # unit and API tests
│   ├── runner                       # isolated Docker execution control plane
│   └── web                          # React Web IDE
│       └── src
│           ├── components           # chat home, history, IDE panes, terminal
│           ├── lib                  # API/SSE/preview/conversation/repair utilities
│           └── state                # project state
├── packages/contracts              # cross-runtime SSE and runner contracts
├── supabase/migrations             # tenant schema and RLS policies
├── infra
│   ├── caddy                       # HTTPS termination and reverse proxy
│   └── scripts                     # provisioning, immutable release, rollback
├── scripts/build-site.mjs          # browser-only demo bundle
├── .github/workflows/production.yml
├── docker-compose.yml              # local platform dependencies
├── docker-compose.prod.yml         # single-host production stack
└── README.md
```

## Multi-agent data flow

```mermaid
flowchart LR
    U["Developer prompt"] --> W["React Web IDE"]
    W -->|"POST + SSE"| A["FastAPI Team API"]
    A --> L["Team Leader route"]
    L -->|"selected roles only"| D["routed_team_dag"]
    D --> PM["Product Manager"]
    D --> AR["Architect"]
    D --> UI["UI/UX Designer"]
    D --> E["Engineer"]
    D --> QA["QA Engineer"]
    L & PM & AR & UI & E & QA -->|"events + handoffs"| B["Redis Pub/Sub"]
    L & PM & AR & UI & E & QA --> C["Shared run context"]
    A --> P["Metered LLM provider"]
    P --> A
    A -->|"team SSE events"| W
    W -->|"approved incremental patch"| V["Transactional VFS"]
    V --> S["Immutable snapshot"]
    V --> W
    W -->|"HTML/CSS/JS srcDoc"| I["sandboxed iframe"]
```

Agents never write files directly. LangGraph executes a validated DAG and every role reads the same immutable project-version snapshot. The Engineer proposes typed operations; the client explicitly applies them against `base_version`. A replace operation carries the exact old fragment, so stale or ambiguous edits fail atomically. Every successful patch creates an immutable VFS snapshot.

## Orchestration and communication

- The Team Leader routes first. It returns a summary plus the subset of specialist roles the request actually needs; unknown or duplicate roles are dropped by validation. A purely advisory request can complete with routing alone and no patch.
- `routed_team_dag` builds the smallest valid graph for the selected roles and collapses each dependency onto its nearest upstream task, so skipping the Product Manager does not orphan the Architect or UI/UX Designer.
- `TaskDAG` validates unique ids, dependency existence, self-reference and cycle freedom before execution, and yields a deterministic topological order.
- LangGraph maps the validated plan to nodes. Architecture and UI/UX design run in parallel; implementation waits for both, then QA validation gates the leader's final answer.
- `SharedContextStore` is the run blackboard for task status and role messages. It is process-local and intentionally exposes an adapter-friendly interface for durable persistence.
- Every lifecycle event except `agent.message.delta` is published to tenant-scoped `atoms:tenants:{tenant_id}:projects:{project_id}:agents` and `atoms:tenants:{tenant_id}:runs:{run_id}` channels; high-frequency token deltas stay on the browser SSE stream only. If Redis is unavailable, `ResilientEventPublisher` falls back to memory without interrupting the workflow.
- `ConversationStore` persists chat history to a JSON file behind an async lock with atomic temp-file replacement, keeping the API boundary unchanged for a later PostgreSQL move.

## Platform boundary

- `DevelopmentAuthenticator` keeps local setup credential-free. `SupabaseJWTAuthenticator` verifies asymmetric access tokens through JWKS and accepts tenant selection only from signed `app_metadata` memberships.
- Every project and run lookup carries `tenant_id`; cross-tenant identifiers deliberately return `404` to avoid existence disclosure.
- `MeteredLLMProvider` applies a monthly quota before and during streaming, then records provider, model, operation, project and estimated input/output tokens. Provider-reported usage can later reconcile the estimate.
- Static deployments compile the same browser-only HTML/CSS/JavaScript artifact as preview, enforce version guards, attach a restrictive CSP and store immutable artifacts in MinIO behind `ResilientArtifactStore`, which falls back to memory when the object store is unavailable. See the caveats under Persistence state — the fallback is silent and permanent once triggered.
- Supabase migrations define tenants, memberships, projects, files, snapshots, agent runs, deployments and token usage with RLS enabled on every tenant-owned table.
- SSE remains the browser transport. Redis is internal service-to-service communication and never exposes credentials to the browser.
- A build repair run is bounded to at most three attempts (`max_attempts` is validated `1..3`; the Web IDE submits two): immutable VFS version → isolated build → untrusted diagnostic envelope → Engineer patch → transactional snapshot → retry. Version drift, invalid patches and conflicts stop the loop instead of guessing. The browser submits an API background job; cancellation propagates through the API polling client to the Runner job and force-removes the active sandbox container.

## Persistence state

| Data | Adapter in use | Durable |
| --- | --- | --- |
| Projects, files, snapshots | `InMemoryVFS` | No |
| Conversations | `ConversationStore` JSON file on a named volume | Yes |
| Run context and task status | `SharedContextStore` | No |
| Agent lifecycle events | Redis Pub/Sub with memory fallback | Transport only |
| Token usage | `UsageMeter` | No |
| Deployment artifact bytes | MinIO with memory fallback | Yes |
| Deployment slug index | `StaticDeploymentService._deployments` in-process dict | No |

PostgreSQL and the Supabase migration are provisioned, so repositories can be swapped without changing the public HTTP contract. Until that swap lands, an API restart loses project and usage state.

Two deployment caveats follow from the split above. The artifact bytes outlive a restart but the slug index does not, so every previously published `/api/v1/sites/{slug}` returns `404` after the API process is replaced even though the object is still in MinIO. And `ResilientArtifactStore` writes to the memory fallback first, then to MinIO; the first MinIO failure latches `degraded` permanently with no log, retry or recovery path, after which writes stay in memory only while `/deployments` still reports `status: "published"`.

## Security boundary

Preview executes only browser HTML/CSS/JavaScript in an iframe with `sandbox="allow-scripts"`. It receives no same-origin permission, form permission, top navigation or popup permission.

Experimental server-side builds cross a separate authenticated Runner boundary and are disabled unless `RUNNER_URL` is configured. The API sends a versioned VFS snapshot plus argv; the Runner rejects traversal and non-allowlisted programs, then creates a non-root Docker container with no network, a read-only root, temporary workspace, dropped capabilities, `no-new-privileges`, resource limits and a hard timeout. The development Runner owns Docker control-plane access and must never be exposed publicly. Production replaces the socket adapter with dedicated builder nodes or restricted Kubernetes Jobs and adds seccomp/AppArmor, signed image digests and audit policy.

## Delivery

`.github/workflows/production.yml` runs API and Web tests, builds the Web bundle, validates the production Compose file, then hands a `git archive` of committed files to a restricted `deploy` account over SSH. Release activation is serialized, immutable and rolled back on health-check failure. See [`docs/PRODUCTION_DEPLOYMENT.md`](docs/PRODUCTION_DEPLOYMENT.md).

## Evolution path

- Orchestration: LangGraph execution, leader-routed DAGs, Redis Pub/Sub events and shared VFS/context adapters are in place.
- Platform: tenant-scoped auth/RLS, metering, MinIO artifacts and immutable static deployments are in place. Durable Supabase repositories and isolated build workers are the next adapters.
- Sandbox: the authenticated Runner contract, build API, Docker sandbox policy, disabled-by-default local profile and a bounded, cancellable repair loop exist. Durable queues, restart recovery and production sandbox hardening remain next.
- LLM gateway: OpenAI Responses and DeepSeek Chat Completions adapters already share the same internal streaming contract; Claude, Gemini and centralized routing/retry policy remain future work.
