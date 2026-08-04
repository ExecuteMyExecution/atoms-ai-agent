# Atoms AI Platform — architecture

## Repository map

```text
.
├── apps
│   ├── api                         # FastAPI application
│   │   ├── src/atoms_api
│   │   │   ├── api/routes          # HTTP and SSE interface
│   │   │   ├── core                # configuration and errors
│   │   │   ├── domain              # API/domain contracts
│   │   │   ├── services            # Agent, patch parser and VFS
│   │   │   └── main.py             # composition root
│   │   └── tests                    # unit and API tests
│   ├── runner                       # isolated Docker execution control plane
│   └── web                          # React Web IDE
│       └── src
│           ├── components           # IDE panes
│           ├── lib                  # API/SSE/preview utilities
│           └── state                # project state
├── packages/contracts              # cross-runtime event contract
├── supabase/migrations             # tenant schema and RLS policies
├── infra                           # future Kubernetes assets
├── docker-compose.yml              # local platform dependencies
└── README.md
```

## Stage 2 multi-agent data flow

```mermaid
flowchart LR
    U["Developer prompt"] --> W["React Web IDE"]
    W -->|"POST + SSE"| A["FastAPI Team API"]
    A --> L["Team Leader"]
    L --> PM["Product Manager"]
    PM --> AR["Architect"]
    PM --> UI["UI/UX Designer"]
    AR --> E["Engineer"]
    UI --> E
    E --> QA["QA Engineer"]
    QA --> R["Leader Review"]
    L & PM & AR & UI & E & QA & R -->|"events + handoffs"| B["Redis Pub/Sub"]
    L & PM & AR & UI & E & QA & R --> C["Shared run context"]
    A --> P["Unified LLM provider"]
    P --> A
    A -->|"team SSE events"| W
    W -->|"approved incremental patch"| V["Transactional VFS"]
    V --> S["Immutable snapshot"]
    V --> W
    W -->|"HTML/CSS/JS srcDoc"| I["sandboxed iframe"]
```

Agents never write files directly. LangGraph executes a validated DAG and every role reads the same immutable project-version snapshot. The Engineer proposes typed operations; the client explicitly applies them against `base_version`. A replace operation carries the exact old fragment, so stale or ambiguous edits fail atomically. Every successful patch creates an immutable VFS snapshot.

## Orchestration and communication

- `TaskDAG` validates unique ids, dependency existence and cycle freedom before execution.
- LangGraph maps the validated plan to seven nodes. Architecture and UI/UX design run in parallel after product specification; implementation waits for both, then QA validation gates final leader review.
- `SharedContextStore` is the run blackboard for task status and role messages. It is process-local in stage 2 and intentionally exposes an adapter-friendly interface for stage 3 persistence.
- Every lifecycle event is published to tenant-scoped `atoms:tenants:{tenant_id}:projects:{project_id}:agents` and `atoms:tenants:{tenant_id}:runs:{run_id}` channels. If Redis is unavailable, `ResilientEventPublisher` falls back to memory without interrupting the workflow.

## Stage 3 platform boundary

- `DevelopmentAuthenticator` keeps local setup credential-free. `SupabaseJWTAuthenticator` verifies asymmetric access tokens through JWKS and accepts tenant selection only from signed `app_metadata` memberships.
- Every project and run lookup carries `tenant_id`; cross-tenant identifiers deliberately return `404` to avoid existence disclosure.
- `MeteredLLMProvider` applies a monthly quota before and during streaming, then records provider, model, operation, project and estimated input/output tokens. Provider-reported usage can later reconcile the estimate.
- Static deployments compile the same browser-only HTML/CSS/JavaScript artifact as preview, enforce version guards, attach a restrictive CSP and store immutable artifacts in MinIO with a memory fallback for local development.
- Supabase migrations define tenants, memberships, projects, files, snapshots, agent runs, deployments and token usage with RLS enabled on every tenant-owned table.
- SSE remains the browser transport. Redis is internal service-to-service communication and never exposes credentials to the browser.
- A build repair run is bounded to three attempts: immutable VFS version → isolated build → untrusted diagnostic envelope → Engineer patch → transactional snapshot → retry. Version drift, invalid patches and conflicts stop the loop instead of guessing. The browser submits an API background job; cancellation propagates through the API polling client to the Runner job and force-removes the active sandbox container.

## Security boundary

Stage 1 preview executes only browser HTML/CSS/JavaScript in an iframe with `sandbox="allow-scripts"`. It receives no same-origin permission, form permission, top navigation or popup permission.

Experimental server-side builds cross a separate authenticated Runner boundary and are disabled unless `RUNNER_URL` is configured. The API sends a versioned VFS snapshot plus argv; the Runner rejects traversal and non-allowlisted programs, then creates a non-root Docker container with no network, a read-only root, temporary workspace, dropped capabilities, `no-new-privileges`, resource limits and a hard timeout. The development Runner owns Docker control-plane access and must never be exposed publicly. Production replaces the socket adapter with dedicated builder nodes or restricted Kubernetes Jobs and adds seccomp/AppArmor, signed image digests and audit policy.

## Evolution path

- Stage 2 now includes LangGraph orchestration, Redis Pub/Sub events, validated task DAGs and shared VFS/context adapters.
- Stage 3 foundation now includes tenant-scoped auth/RLS, metering, MinIO artifacts and immutable static deployments. Durable Supabase repositories and isolated build workers remain the next adapters.
- Stage 3.1 adds the authenticated Runner contract, build API, Docker sandbox policy, disabled-by-default local profile and a bounded, cancellable Agent repair loop. Durable queues, restart recovery and production sandbox hardening remain next.
- OpenAI Responses and DeepSeek Chat Completions adapters already share the same internal streaming contract; Claude, Gemini and centralized routing/retry policy remain future gateway work.
