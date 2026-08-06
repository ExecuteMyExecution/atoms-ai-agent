# Atoms AI Platform — AI Development Workspace

一个可运行、可在线体验的 AI 驱动开发平台。当前版本提供 ChatGPT 风格首页与对话历史、Team Leader 按需选择专家的六角色 LangGraph 协作、增量代码补丁（人工确认后才写入）、自动快照/回滚、Monaco Web IDE、xterm.js 状态终端和安全 iframe 预览；新建项目是空工作区，每个对话拥有独立 project，每个浏览器拥有独立租户，后台运行的对话在切换后继续流式输出。平台层已具备租户上下文、Supabase JWT/RLS 基础、Token 配额计量、MinIO 制品适配器，以及把项目、快照、对话、用量、运行、构建与修复任务全部落到 PostgreSQL 的持久化实现、结构化日志与依赖降级可观测。

公开生产测试地址为 [https://yctggdi.cn](https://yctggdi.cn)，**入口不做认证**，任何人都能直接使用。项目的真实能力边界见 [实现说明与路线图](docs/IMPLEMENTATION_STATUS.md)，已知缺陷见本文档末尾的[已知问题](#已知问题)，数据流与安全边界见 [ARCHITECTURE.md](./ARCHITECTURE.md)，部署与回滚流程见 [生产部署文档](docs/PRODUCTION_DEPLOYMENT.md)。

## 目录结构

```text
.
├── .github/workflows
│   └── production.yml               # 测试、构建、SSH 发布和公网验证
├── apps
│   ├── api
│   │   ├── src/atoms_api
│   │   │   ├── api/routes          # Projects / Conversations / Agent SSE / Usage / Deployments / Builds / Repairs / health
│   │   │   ├── core               # 配置校验、错误模型、结构化日志与请求上下文
│   │   │   ├── domain             # Patch、Project、Snapshot、Conversation 契约
│   │   │   ├── services           # LangGraph 团队、DAG 路由、对话、事件总线、计量、部署、Runner、VFS
│   │   │   │                      # db.py 与 *_postgres.py 为 PostgreSQL 适配器，degradation.py 为降级闩锁
│   │   │   └── main.py            # 组合根：按 PERSISTENCE_MODE 选择内存或 PostgreSQL 实现
│   │   ├── tests
│   │   ├── Dockerfile
│   │   └── pyproject.toml
│   ├── runner                       # 独立隔离执行控制面
│   └── web
│       ├── src
│       │   ├── components          # ChatHome / History / MonacoEditor（懒加载）/ FileTree / Agent / Preview / Terminal
│       │   ├── lib                 # API、SSE、对话导入导出、preview compiler、修复轮询、面板 LRU
│       │   ├── state               # 项目状态与增量保存
│       │   └── App.tsx
│       ├── Dockerfile
│       └── package.json
├── packages/contracts              # 跨端 SSE 与 Runner JSON Schema
├── supabase/migrations             # 租户、RLS、用量和部署数据库迁移
├── infra
│   ├── caddy                       # HTTPS 与反向代理（无入口认证）
│   └── scripts                     # 初始化、不可变发布、健康检查与回滚
├── scripts/build-site.mjs          # 纯前端演示站点打包
├── docs                            # 实现状态和生产部署说明
├── ARCHITECTURE.md
├── docker-compose.prod.yml
├── docker-compose.yml
└── README.md
```

## 核心接口

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| `GET` | `/api/v1/health` | 健康检查；返回 `status: "ok"｜"degraded"` 与各依赖的 `degraded_since`、`last_error` |
| `POST` | `/api/v1/projects` | 创建带默认文件的项目 |
| `GET` | `/api/v1/projects` | 查询当前租户项目列表 |
| `GET` | `/api/v1/projects/{id}` | 读取项目、版本和文件 |
| `GET` | `/api/v1/projects/{id}/files/{path}` | 读取单个文件及内容哈希 |
| `POST` | `/api/v1/projects/{id}/patches` | 原子应用增量补丁并创建快照 |
| `GET` | `/api/v1/projects/{id}/snapshots` | 查询版本快照 |
| `POST` | `/api/v1/projects/{id}/snapshots/{snapshot}/rollback` | 以新版本回滚 |
| `GET` | `/api/v1/conversations` | 查询当前租户对话列表 |
| `POST` | `/api/v1/conversations` | 新建对话，可绑定独立工作区 `project_id` |
| `GET` | `/api/v1/conversations/{id}` | 读取单个对话及消息 |
| `PUT` | `/api/v1/conversations/{id}` | 覆盖对话标题与消息 |
| `DELETE` | `/api/v1/conversations/{id}` | 删除对话 |
| `POST` | `/api/v1/agent/chat` | 单 Agent 模式，通过 SSE 流式返回文本和补丁提案 |
| `GET` | `/api/v1/agent/roles` | 查询团队角色定义 |
| `POST` | `/api/v1/agent/team` | 由 Team Leader 路由专家并流式返回任务/交接/补丁事件 |
| `GET` | `/api/v1/agent/runs/{run_id}` | 查询共享运行上下文和任务状态 |
| `GET` | `/api/v1/usage` | 查询当前租户月度 Token 用量和剩余额度 |
| `GET` | `/api/v1/usage/records` | 查询当前租户用量明细 |
| `POST` | `/api/v1/deployments` | 发布指定项目版本的不可变静态产物 |
| `GET` | `/api/v1/deployments` | 查询当前租户部署记录 |
| `GET` | `/api/v1/sites/{slug}` | 访问带严格 CSP 的已发布静态站点 |
| `POST` | `/api/v1/builds` | 在隔离 Runner 中验证指定项目版本 |
| `GET` | `/api/v1/builds` | 查询当前租户构建记录 |
| `POST` | `/api/v1/build-repairs` | 同步执行「构建失败 → 增量补丁 → 快照 → 重试」循环 |
| `GET` | `/api/v1/build-repairs` | 查询当前租户自动修复记录 |
| `POST` | `/api/v1/build-repair-jobs` | 提交可取消的后台验证与自动修复任务 |
| `GET` | `/api/v1/build-repair-jobs` | 查询后台任务列表 |
| `GET` | `/api/v1/build-repair-jobs/{id}` | 轮询后台任务状态和最终修复结果 |
| `DELETE` | `/api/v1/build-repair-jobs/{id}` | 取消任务并向隔离 Runner 传播停止信号 |

启动 API 后可在 `http://localhost:8000/docs` 查看完整 OpenAPI 定义。

## 一键启动

1. 复制环境变量：`cp .env.example .env`（Windows PowerShell 用 `Copy-Item .env.example .env`）。
2. 启动：`docker compose up --build`。
3. 打开 `http://localhost:5173`。

如果构建 web 镜像时 `registry.npmjs.org` 超时，用镜像源覆盖：`NPM_REGISTRY=https://registry.npmmirror.com docker compose build web`。宿主机的 `~/.npmrc` 不在构建上下文里，容器看不到，所以必须显式传这个变量。

默认 `LLM_PROVIDER=demo`，无需密钥即可验证完整团队执行、SSE 和补丁应用流程。要接入 OpenAI，在 `.env` 中设置：

```dotenv
LLM_PROVIDER=openai
OPENAI_API_KEY=your-key
OPENAI_MODEL=gpt-5.6
```

要接入 DeepSeek 的 OpenAI 兼容 Chat Completions 接口，设置：

```dotenv
LLM_PROVIDER=deepseek
DEEPSEEK_API_KEY=your-key
DEEPSEEK_MODEL=deepseek-v4-pro
DEEPSEEK_BASE_URL=https://api.deepseek.com
```

模型字符串是配置项，可按账户实际可用模型调整。密钥只进入 API 容器，不会下发给浏览器。模型调用有显式超时：首个 token 180 秒、token 间隔 45 秒无输出即中止并返回 `504 upstream_timeout`，取代 SDK 默认的 600 秒。首 token 预算给得宽是因为 reasoning 类模型会先思考完再吐第一个字，实现阶段的 prompt 又最长；开始吐字之后 45 秒没有新内容才是真的卡死。`LLM_REQUEST_TIMEOUT`（默认 300 秒，httpx 层）必须大于首 token 超时，否则 SDK 会先掐断连接，我们这层就无法报出是哪个阶段停住了。

单个专家超时不会让整轮失败：该阶段被标记为 `failed`，其他专家已完成的产出保留，`team.answer` 会附一句说明哪一步没完成，`team.done` 带 `failed_tasks`，运行记录状态为 `failed`（不会伪装成正常交付）。实现阶段失败时不会产生补丁，项目文件保持不变。

Compose 默认 `PERSISTENCE_MODE=postgres`，项目、快照、对话、用量、运行与构建记录都落到 compose 内的 PostgreSQL；schema 在启动时幂等创建。设 `PERSISTENCE_MODE=memory` 可退回纯内存模式（重启丢数据），仅适合快速试跑。首次切到 postgres 时，若旧的 `CONVERSATION_STORE_PATH` JSON 文件存在且对话表为空，历史对话会被自动导入。

## 环境与安全约束

`APP_ENV` 不为 `development` 时，以下任一开发默认值都会让 API **拒绝启动**，而不是静默以不安全状态对外服务：

- `AUTH_MODE` 不是 `supabase`（否则任何请求都会被当作同一个开发租户接受）
- 配了 `RUNNER_URL` 但 `RUNNER_SHARED_TOKEN` 仍是仓库里公开的开发值
- `ARTIFACT_STORE_MODE=minio` 但 `S3_SECRET_KEY` 仍是公开的开发值
- `CORS_ORIGINS` 含通配符
- `PERSISTENCE_MODE` 不是 `postgres`

公开演示环境确实需要开放租户，因此保留了显式逃生阀 `ALLOW_UNSAFE_DEFAULTS=true`：启动时把每条命中项打成 warning 日志后继续运行。设计意图是不安全状态只能被显式选择，不能靠"忘记配置"进入。

## 不使用 Docker 的开发方式

API（Python 3.11+，CI 使用 3.12）：

```bash
python -m venv .venv
.venv/bin/pip install -e "apps/api[dev]"
.venv/bin/uvicorn atoms_api.main:app --reload --port 8000
```

Windows 将 `.venv/bin/` 改为 `.venv/Scripts/`。Web（Node 22、pnpm 11）：

```bash
pnpm install --frozen-lockfile
pnpm --dir apps/web dev
```

Vite 会把 `/api` 代理到 `http://localhost:8000`。仓库使用 pnpm 11 的显式依赖策略：锁文件由仓库维护，`pnpm run` 不会隐式触发安装，因此测试和构建命令在依赖就绪后不访问网络。

## 测试与构建

```bash
python -m pytest apps/api/tests apps/runner/tests
python -m ruff check apps/api apps/runner
pnpm --dir apps/web lint
pnpm --dir apps/web test
pnpm --dir apps/web build
```

后端测试覆盖 DAG 校验与路由、LangGraph 团队执行、单个专家超时后其余阶段仍交付、Engineer 未产出补丁时平台如实否认、同一补丁对一个文件多处修改、客户端声明租户的格式校验、Redis 降级、租户隔离、Token 配额、对话持久化与删除、静态部署、Runner 策略、事务补丁、版本冲突、快照恢复、后台修复任务取消、SSE 契约、模型流超时、错误信息不外泄、请求 id 透传、生产环境拒绝不安全默认值，以及真实 PostgreSQL 上的跨重启存活（项目/快照/发布 slug/配额/对话/运行上下文/构建日志）与中断任务如实关闭；前端测试覆盖 CSP 预览组装与入口文件推导、构建型工作区的拒绝原因、预览脚本错误上报、最小增量替换计算、访客租户请求头、对话导入与上下文预算裁剪、对话删除的 204 与错误分支、终端控制字节清洗、修复任务轮询终止条件和面板 LRU 淘汰规则。

PostgreSQL 集成测试在数据库不可达时会自动 skip，可用 `TEST_DATABASE_URL` 指向其他实例。

`pnpm build:site` 会在 `pnpm build:web` 之后调用 `scripts/build-site.mjs`，产出纯前端演示站点；该产物没有 FastAPI 后端，`/api/*` 统一返回 503。

## 对话与工作区行为

- 每个浏览器拥有独立租户：首次访问时前端生成随机 id 存入 `localStorage['atoms.tenant']`，并通过 `X-Atoms-Tenant` 随每个请求发出（`lib/tenant.ts`）。项目、对话与 Token 配额因此互相隔离。这是**软隔离**：租户 id 由客户端声明而非认证，清除站点数据即失去该工作区，换设备也看不到；后端只校验格式（`^[a-z0-9][a-z0-9-]{5,63}$`，不合法返回 403）。配额是按租户计的，所以全站总花费没有上限，仍需在供应商侧设消费上限。
- 每个对话拥有独立 project；对话记录保存 `project_id` 绑定关系。绑定的 project 不存在时（例如 API 重启前的旧记录）会自动重建并回写绑定，而不是报错。
- 后台运行：切换到其他对话不会中断正在进行的团队运行，已打开的对话面板保持挂载；侧边栏对正在处理的对话显示转圈指示。挂载面板上限 5 个，淘汰时跳过正在运行和当前打开的对话。
- 工作区面板状态（Code / Page）按对话记忆，切走再切回会恢复。
- 侧边栏可折叠；折叠状态存在 localStorage 中。
- Agent 过程卡片显示每个 agent 的思考耗时与本次运行的总耗时（总耗时取墙钟跨度，因为 DAG 中的专家可能并行）。
- Agent 回复用 `react-markdown` + `remark-gfm` 渲染（GFM 表格、嵌套列表、任意层级标题都支持），代码块带语言标签与复制按钮。此前是手写的迷你解析器，只认白名单形状，`## 已完成` 紧跟正文时会把原始 markdown 直接显示出来。
- 中文输入法下的回车只用于确认候选词，不会误触发送。
- Monaco 编辑器按需加载：首屏不下载编辑器，点开 Code 面板时才拉取对应 chunk。
- 新建项目的工作区是空的。以前会预置 `index.html` / `src/main.js` / `src/styles.css`，这三份内容会整段进入 Engineer 的 prompt，把第一轮请求锚定成「改这三个文件」，而不是按需求选择结构。
- 预览、发布与 Verify 的入口文件按工作区实际内容推导：入口文档取 `index.html`，否则取第一个 `.html`；样式与脚本取该 HTML 里 `<link href>` / `<script src>` 引用到的本地文件，没有引用时回落到工作区里所有 `.css` 与 `.js`。被内联的标签会从产物里移除，避免请求没有上传的资源。Agent 用什么文件名都能正常预览。
- 预览的运行边界是显式的：单个沙箱 iframe、无构建步骤，只能跑原生 HTML / CSS / JS。Engineer 的系统提示写明了这条限制（不要 JSX/TS、package.json、npm 依赖、ES module 互相 import、CDN）。
- 工作区确实需要构建时（存在 `.tsx/.jsx/.ts` 源文件、`package.json`，或脚本里有 `import`/`export`），预览显示具体原因而不是空白页；此时「发布」会被拦住，因为产物同样会是空白页。
- 预览沙箱是不透明源（`sandbox="allow-scripts"`，不给 `allow-same-origin`），访问 `localStorage` / `sessionStorage` / `cookie` 会直接抛异常并中断整段脚本。Engineer 的提示里写明了这一点，要求持久化必须 try/catch 且功能在没有持久化时仍可用；预览也会注入错误上报脚本，脚本报错时在面板顶部显示具体信息，而不是留下一个"看着正常但点了没反应"的页面。
- 空工作区下，预览显示提示而不是空白页，编辑器区域给出下一步指引，Verify 因为没有可检查的脚本而提示跳过。
- 补丁需在对话里确认后才写入工作区；丢弃或被新一轮对话打断都会在记录中说明，不会静默消失。
- 对话区与工作区之间的分栏可拖拽（也支持左右方向键），宽度限制在 28%–72% 并存入 localStorage。
- 文件树支持新建、重命名（一次原子补丁：新建 + 删除，因此仍可回滚）、两步确认删除，以及 `role="tree"` 语义与方向键 / Home / End 导航。
- 侧栏「版本历史」按需拉取快照，可逐条回滚；回滚同样生成新版本。
- 文件操作、发布、回滚等结果统一走 toast：错误保留直到手动关闭，成功与提示 6 秒后自动消失。
- 正文与次要文字最低使用 slate-400：在 `#080a0e` 背景上 slate-500 只有 4.16:1、slate-600 只有 2.61:1，均不满足 WCAG AA，slate-400 为 7.7:1。浅色的预览工具条不受此规则约束。

## 数据与状态边界

| 数据 | 当前实现 |
| --- | --- |
| 项目、文件、快照 | `PERSISTENCE_MODE=postgres` 时落 PostgreSQL（`atoms_projects` / `atoms_project_files` / `atoms_project_snapshots`），补丁用行锁 + 事务；每个对话拥有独立 project。`memory` 模式仍为进程内 VFS |
| 对话历史 | `postgres` 模式落 `atoms_conversations`（含 `project_id` 工作区绑定）；`memory` 模式回落到 JSON 文件 `CONVERSATION_STORE_PATH` |
| 运行上下文与任务状态 | `postgres` 模式落 `atoms_agent_runs`（tasks/messages 为 jsonb，任务状态转换取行锁）；重启时仍为 `running` 的 run 会被判定为中断并置为 `failed` |
| Agent 生命周期事件 | 租户隔离的 Redis Pub/Sub，不可用时降级为进程内总线，30 秒后自动重探恢复 |
| Token 用量 | `postgres` 模式落 `atoms_token_usage`，月度额度跨重启有效；`memory` 模式保留精确月度聚合 + 最近 500 条明细 |
| 部署制品字节 | MinIO（`ARTIFACT_STORE_MODE=minio`），写失败时降级到内存并在 `/health` 与 `artifact_durable` 中暴露 |
| 部署 slug 索引 | `postgres` 模式落 `atoms_deployments`，重启后已发布站点仍可访问 |
| 构建记录 | `postgres` 模式落 `atoms_builds`，重启后仍可查阅失败构建的 stdout/stderr；`memory` 模式保留最近 500 条 |
| 后台修复任务 | `postgres` 模式写穿到 `atoms_repair_jobs`；asyncio 任务本身无法持久化，重启时 `queued`/`running`/`cancelling` 的任务会被置为 `failed` 并注明原因，前端不会无限轮询 |

数据库 schema 由 API 自有的 `SCHEMA_SQL`（`services/db.py`）在启动时幂等创建，与 `supabase/migrations` 那份托管 schema 相互独立——后者依赖 `auth.users` 与 uuid 主键，无法直接跑在纯 PostgreSQL 上。

中断恢复是“如实关闭”而非“继续执行”：一次 LangGraph 团队运行或修复任务的执行体活在旧进程里，无法跨重启续跑，因此启动时把它们标记为失败并给出可重新提交的提示，而不是让状态永远停在 `running`。真正的续跑需要带租约的队列，属于后续工作。

降级不再是静默的：`ResilientArtifactStore` 与 `ResilientEventPublisher` 共用 `DegradationLatch`，首次失败打 warning 日志、冷却 30 秒后重探 primary、恢复时打 info 日志，`GET /api/v1/health` 返回 `status: "ok"|"degraded"` 与每个依赖的 `degraded_since` / `last_error`；产物只写到内存 fallback 时，`POST /deployments` 返回 `artifact_durable: false` 而不再一律声称发布成功。

## 隔离构建 Runner（实验性）

默认不配置 `RUNNER_URL`，因此服务端代码执行保持关闭。启用本地 Docker Runner 前，先预拉取并审核允许使用的镜像，然后设置：

```bash
RUNNER_URL=http://runner:8080 docker compose --profile sandbox up --build
```

API 只向 Runner 发送当前租户项目的固定版本快照和 argv 数组。Runner 拒绝路径穿越、重复/超限文件及非白名单程序（默认 `node,npm,npx,pnpm`）；任务容器使用非 root 用户、无网络、只读根文件系统、临时工作区、全部 capability 删除、`no-new-privileges`、CPU/内存/PID 限制、超时回收和输出截断。它不会通过 shell 拼接用户命令。

Web IDE 的 **Verify** 会提交后台任务并执行 `node --check src/main.js`，界面轮询状态且可用 **Cancel** 人工停止。验证失败时，任务会把经过截断并标记为不可信数据的 stdout/stderr 交给 Engineer Agent；合法增量补丁通过 VFS 事务应用并生成快照，再对新版本重试。Web 默认提交两次尝试，API 上限为三次；重复失败、版本漂移、无合法补丁或补丁冲突都会立即停止循环。取消信号会从 API 任务传播到 Runner 任务，最终强制回收仍在运行的沙箱容器。

开发配置通过 Docker socket 创建同级沙箱容器，因此 Runner 控制面属于高信任服务，不应暴露端口。生产环境应改用受限的远程 Builder 或 Kubernetes Job 控制器、专用节点、最小权限 ServiceAccount、镜像摘要白名单以及 seccomp/AppArmor 策略，不能直接复制开发态 Docker socket 方案。

## 多 Agent 执行模型

Team Leader 先路由，只激活本次请求真正需要的专家，再由 `routed_team_dag` 生成最小合法依赖图：

```text
Team Leader Route
  ├─ Product Manager Spec ─┬─ Architect Design ─┐
  │                        └─ UI/UX Design ─────┴─ Engineer Patch
  │                                                  └─ QA Validation
  └─────────────────────────────────────────── Team Leader Answer
```

未被选中的角色不会进入图；被选中角色的依赖会自动折叠到最近的上游任务。纯咨询类请求可能只执行路由本身，不产生补丁。每个任务具有显式依赖、状态和结果，团队运行事件会发布到租户隔离的 Redis 项目频道与运行频道，同时通过 SSE 显示在 Agent Studio 中。Redis 不可用时自动降级到内存事件总线；将 `EVENT_BUS_MODE=memory` 可显式启用纯本地模式。

## SSE 事件契约

契约定义在 `packages/contracts/`：

- 单 Agent（`/agent/chat`）：`stream.started`、`message.delta`、`patch.proposed`、`stream.done`、`stream.error`。
- 团队（`/agent/team`）：`team.started`、`task.created`、`agent.started`、`agent.message.delta`、`agent.message`、`agent.communication`、`task.status`、`patch.proposed`、`team.answer`、`team.done`、`team.error`。
- 自动修复（Redis 内部频道）：`build.repair.started`、`build.repair.attempt`、`build.repair.patch_applied`、`build.repair.cancelled`、`build.repair.done`。

`agent.message.delta` 只走浏览器 SSE，不进入事件总线，避免高频增量占用跨服务通道。

## 已实现的约束

- 增量编辑：已有文件只能用唯一旧片段替换，不允许 Agent 直接全量覆盖；编辑器保存也会计算最小唯一片段。一个补丁可以对同一文件做多处修改，按数组顺序应用（每个 `old_text` 只需在轮到它时唯一）。
- 错误恢复：补丁按事务应用，任一操作冲突则全部失败；每次成功变更都生成快照。
- 版本管理：`base_version` 实现乐观锁；回滚本身也生成新版本，不破坏历史。
- 租户隔离：所有项目、运行、部署和用量查询都带 `tenant_id`；跨租户标识返回 `404`，不泄露资源是否存在。
- 安全预览：iframe 不授予同源、表单、弹窗或顶层导航权限，注入的 CSP 禁止网络连接。
- 隔离构建：真实执行默认关闭；显式启用时，仅由独立 Runner 在受限容器中执行白名单 argv。
- 配置校验：非 development 环境下开发默认值直接拒绝启动，只能通过 `ALLOW_UNSAFE_DEFAULTS=true` 显式接受。
- 上游超时：模型流有首 token 与 token 间隔双重超时，避免请求挂死；错误只回策划过的文案，原始异常仅进日志。单个专家超时只失败该阶段，其余产出保留。
- 可观测：JSON 结构化日志携带 `request_id` 与 `tenant_id`，响应回写 `X-Request-ID`；依赖降级在日志与 `/health` 中可见并会自动重探恢复。
- 中断恢复：重启时把仍处于运行中的团队运行与修复任务如实置为失败，不让状态永远停在 `running`。

当前 Runner 是本地开发基础，不代表生产沙箱已经通过安全审计。seccomp/AppArmor、镜像签名、独立节点、出站代理、完整审计和对抗性逃逸测试仍是上线前置条件。

## 已知问题

以下问题当前确实存在，记录在此以免被当成"应该能用"：

- **编辑器语法着色未生效。** `MonacoEditor.tsx` 已同步注册 html/css/js/ts/markdown/python/shell/sql/xml/yaml 的 Monarch 语法，浏览器实测确认 model 的语言正确（例如 `.md` 得到 `markdown`）、语言 id 已注册、主题样式表存在，但所有 token 的 class 仍为 `mtk1`（默认前景色），只有内置的括号配对着色生效。已排除：缓存、model 语言错误、语法未注册、懒加载时序。尚未定位到根因，未修复。
- **补丁应用失败缺少定位信息。** `replace` 的 `old_text` 匹配不到时只报「found 0」（`vfs.py:69`），既不说是第几个操作，也不给出找不到的片段；卡片上的「重试」是原样重发，必然再次失败。空白差异（缩进、行尾、CRLF）一律视为不匹配。
- **`LLM_PROVIDER=demo` 在生产环境静默生效。** `main.py:127` 对未知取值回落到 DemoProvider，而 `config.py` 的 `unsafe_defaults()` 不检查它，`/health` 也不暴露当前 provider。线上曾因此一直返回预置的假文件而无任何提示。
- **前端没有组件级测试。** 现有 28 个前端测试全是纯函数级别（`lib/*`），UI 行为改动只能靠人工验证；引入 jsdom + testing-library 是 `App.tsx` 拆分 hooks 的前置条件。
- **开放站点没有限流。** 入口无认证，任何人都能消耗模型额度，并通过 `/api/v1/deployments` 在生产域名下托管静态产物。租户额度是按访客计的，因此全站总花费没有上限，需要在模型供应商侧另设消费上限。

## 剩余工作

- 真正的任务续跑：当前重启只做"如实关闭"，续跑需要带租约的队列与幂等步骤重放。
- 构建型项目（Vite/React 等）的预览与发布：现在会如实说明「无法运行」，要真正支持需要 Runner 产物回传、多文件制品托管，以及离线依赖或受控出网的取舍。分期方案见 `docs/IMPLEMENTATION_STATUS.md` 的 P1。
- 在 OpenAI 与 DeepSeek 适配器之上补齐统一 LLM 网关：Claude、Gemini、限流、模型路由和精确 Token 对账。
- 补齐前端登录与租户选择，把 `AUTH_MODE=supabase` 打通成端到端身份闭环，并接上 Supabase 侧的 RLS 校验与备份恢复演练。
- 生产 Runner：seccomp/AppArmor、镜像摘要签名、独立构建节点、出站代理与逃逸对抗测试。
- 可观测性下一层：Trace、指标与告警，以及 Agent 成功率与模型评测集。
- `App.tsx` 拆分为按领域划分的 hooks（需先引入组件级测试作为回归保护）。

完整优先级排序见 [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md)。
