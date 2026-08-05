# Atoms AI Platform — AI Development Workspace

一个可运行、可在线体验的 AI 驱动开发平台。当前版本提供 ChatGPT 风格首页与对话历史、Team Leader 按需选择专家的六角色 LangGraph 协作、增量代码补丁、自动快照/回滚、Monaco Web IDE、xterm.js 状态终端和安全 iframe 预览；平台层已具备租户上下文、Supabase JWT/RLS 基础、Token 配额计量、MinIO 制品适配器以及 PostgreSQL/Redis/MinIO 单机生产基础。

公开生产测试地址为 [https://yctggdi.cn](https://yctggdi.cn)。项目的真实能力边界见 [实现说明与路线图](docs/IMPLEMENTATION_STATUS.md)，数据流与安全边界见 [ARCHITECTURE.md](./ARCHITECTURE.md)，部署与回滚流程见 [生产部署文档](docs/PRODUCTION_DEPLOYMENT.md)。

## 目录结构

```text
.
├── .github/workflows
│   └── production.yml               # 测试、构建、SSH 发布和公网验证
├── apps
│   ├── api
│   │   ├── src/atoms_api
│   │   │   ├── api/routes          # Projects / Conversations / Agent SSE / Usage / Deployments / Builds / Repairs / health
│   │   │   ├── core               # 配置和错误模型
│   │   │   ├── domain             # Patch、Project、Snapshot、Conversation 契约
│   │   │   ├── services           # LangGraph 团队、DAG 路由、对话、事件总线、计量、部署、Runner、VFS
│   │   │   └── main.py            # 组合根
│   │   ├── tests
│   │   ├── Dockerfile
│   │   └── pyproject.toml
│   ├── runner                       # 独立隔离执行控制面
│   └── web
│       ├── src
│       │   ├── components          # ChatHome / History / Monaco / FileTree / Agent / Preview / Terminal
│       │   ├── lib                 # API、SSE、对话导入导出、preview compiler、修复轮询
│       │   ├── state               # 项目状态与增量保存
│       │   └── App.tsx
│       ├── Dockerfile
│       └── package.json
├── packages/contracts              # 跨端 SSE 与 Runner JSON Schema
├── supabase/migrations             # 租户、RLS、用量和部署数据库迁移
├── infra
│   ├── caddy                       # HTTPS、Basic Auth 和反向代理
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
| `GET` | `/api/v1/health` | 健康检查 |
| `POST` | `/api/v1/projects` | 创建带默认文件的项目 |
| `GET` | `/api/v1/projects` | 查询当前租户项目列表 |
| `GET` | `/api/v1/projects/{id}` | 读取项目、版本和文件 |
| `GET` | `/api/v1/projects/{id}/files/{path}` | 读取单个文件及内容哈希 |
| `POST` | `/api/v1/projects/{id}/patches` | 原子应用增量补丁并创建快照 |
| `GET` | `/api/v1/projects/{id}/snapshots` | 查询版本快照 |
| `POST` | `/api/v1/projects/{id}/snapshots/{snapshot}/rollback` | 以新版本回滚 |
| `GET` | `/api/v1/conversations` | 查询当前租户对话列表 |
| `POST` | `/api/v1/conversations` | 新建对话 |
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

模型字符串是配置项，可按账户实际可用模型调整。密钥只进入 API 容器，不会下发给浏览器。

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

后端测试覆盖 DAG 校验与路由、LangGraph 团队执行、Redis 降级、租户隔离、Token 配额、对话持久化与删除、静态部署、Runner 策略、事务补丁、版本冲突、快照恢复、后台修复任务取消和 SSE 契约；前端测试覆盖 CSP 预览组装、最小增量替换计算、对话导入与上下文预算裁剪、对话删除的 204 与错误分支、终端控制字节清洗和修复任务轮询终止条件。

`pnpm build:site` 会在 `pnpm build:web` 之后调用 `scripts/build-site.mjs`，产出纯前端演示站点；该产物没有 FastAPI 后端，`/api/*` 统一返回 503。

## 数据与状态边界

| 数据 | 当前实现 |
| --- | --- |
| 项目、文件、快照 | 进程内 VFS（`InMemoryVFS`），重启丢失 |
| 对话历史 | JSON 文件 `CONVERSATION_STORE_PATH`，Compose 中挂载具名卷持久化 |
| 运行上下文与任务状态 | 进程内 `SharedContextStore` |
| Agent 生命周期事件 | 租户隔离的 Redis Pub/Sub，不可用时降级为进程内总线 |
| Token 用量 | 进程内计量器，按月额度限流 |
| 部署制品字节 | MinIO（`ARTIFACT_STORE_MODE=minio`），首次写入失败后永久降级为只写内存 |
| 部署 slug 索引 | 进程内 dict（`StaticDeploymentService._deployments`），重启丢失 |

PostgreSQL 与 Supabase 迁移已就位，但 VFS、快照、运行和用量 repository 尚未切换到持久化实现。这也是路线图中的 P0 项。

部署这一行的拆分对应两个真实边界：产物字节能跨重启存活，但 slug 索引不能，所以 API 进程一旦替换，之前发布的 `/api/v1/sites/{slug}` 全部 404，即使 MinIO 中对象仍在。另外 `ResilientArtifactStore` 先写内存 fallback 再写 MinIO，MinIO 第一次写失败就把 `degraded` 永久置真，之后不打日志、不重试、也不恢复，而 `/deployments` 仍然返回 `status: "published"`。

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

- 增量编辑：已有文件只能用唯一旧片段替换，不允许 Agent 直接全量覆盖；编辑器保存也会计算最小唯一片段。
- 错误恢复：补丁按事务应用，任一操作冲突则全部失败；每次成功变更都生成快照。
- 版本管理：`base_version` 实现乐观锁；回滚本身也生成新版本，不破坏历史。
- 租户隔离：所有项目、运行、部署和用量查询都带 `tenant_id`；跨租户标识返回 `404`，不泄露资源是否存在。
- 安全预览：iframe 不授予同源、表单、弹窗或顶层导航权限，注入的 CSP 禁止网络连接。
- 隔离构建：真实执行默认关闭；显式启用时，仅由独立 Runner 在受限容器中执行白名单 argv。

当前 Runner 是本地开发基础，不代表生产沙箱已经通过安全审计。seccomp/AppArmor、镜像签名、独立节点、出站代理、完整审计和对抗性逃逸测试仍是上线前置条件。

## 剩余工作

- 将开发态内存 VFS、快照和运行上下文替换为 Supabase PostgreSQL repository；数据库迁移与 RLS 已就绪。
- 把部署 slug 索引落库，并让 `ResilientArtifactStore` 的降级可观测、可重试、可恢复。
- 将进程内后台修复任务持久化到队列与数据库，并增加重启恢复、seccomp/AppArmor、镜像签名和独立构建节点。
- 在 OpenAI 与 DeepSeek 适配器之上补齐统一 LLM 网关：Claude、Gemini、重试限流、模型路由和精确 Token 对账。
- 补齐前端登录与租户选择，把 `AUTH_MODE=supabase` 打通成端到端身份闭环。

完整优先级排序见 [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md)。
