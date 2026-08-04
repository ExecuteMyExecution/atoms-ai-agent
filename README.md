# Atoms AI Platform — Stage 3 Platform Foundation

一个可运行的 AI 驱动在线开发平台。当前版本包含六角色 LangGraph 协作、租户隔离、Supabase JWT/RLS 基础、Token 配额计量、MinIO 部署产物适配器和不可变静态发布，同时保留单 Agent 模式、增量代码补丁、自动快照/回滚、Monaco Web IDE、xterm.js 状态终端和安全 iframe 预览。

项目的实现思路、当前完成度与后续优先级见 [实现说明与路线图](docs/IMPLEMENTATION_STATUS.md)。

## 目录结构

```text
.
├── apps
│   ├── api
│   │   ├── src/atoms_api
│   │   │   ├── api/routes          # Projects / Agent SSE / health
│   │   │   ├── core               # 配置和错误模型
│   │   │   ├── domain             # Patch、Project、Snapshot 契约
│   │   │   ├── services           # LangGraph、DAG、事件总线、上下文、VFS
│   │   │   └── main.py
│   │   ├── tests
│   │   ├── Dockerfile
│   │   └── pyproject.toml
│   ├── runner                       # 独立隔离执行控制面
│   └── web
│       ├── src
│       │   ├── components          # Monaco / FileTree / Agent / Preview / Terminal
│       │   ├── lib                 # API、SSE、preview compiler
│       │   ├── state               # 项目状态与增量保存
│       │   └── App.tsx
│       ├── Dockerfile
│       └── package.json
├── packages/contracts              # 跨端 SSE JSON Schema
├── supabase/migrations             # 租户、RLS、用量和部署数据库迁移
├── infra                           # 阶段二/三基础设施入口
├── ARCHITECTURE.md
├── docker-compose.yml
└── README.md
```

更完整的数据流、安全边界和演进方案见 [ARCHITECTURE.md](./ARCHITECTURE.md)。

## 核心接口

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| `POST` | `/api/v1/projects` | 创建带默认文件的项目 |
| `GET` | `/api/v1/projects/{id}` | 读取项目、版本和文件 |
| `POST` | `/api/v1/projects/{id}/patches` | 原子应用增量补丁并创建快照 |
| `GET` | `/api/v1/projects/{id}/snapshots` | 查询版本快照 |
| `POST` | `/api/v1/projects/{id}/snapshots/{snapshot}/rollback` | 以新版本回滚 |
| `POST` | `/api/v1/agent/chat` | 通过 SSE 流式返回文本和补丁提案 |
| `GET` | `/api/v1/agent/roles` | 查询团队角色定义 |
| `POST` | `/api/v1/agent/team` | 执行多 Agent DAG 并流式返回任务/交接/补丁事件 |
| `GET` | `/api/v1/agent/runs/{run_id}` | 查询共享运行上下文和任务状态 |
| `GET` | `/api/v1/usage` | 查询当前租户月度 Token 用量和剩余额度 |
| `GET` | `/api/v1/usage/records` | 查询当前租户用量明细 |
| `POST` | `/api/v1/deployments` | 发布指定项目版本的不可变静态产物 |
| `GET` | `/api/v1/deployments` | 查询当前租户部署记录 |
| `GET` | `/api/v1/sites/{slug}` | 访问带严格 CSP 的已发布静态站点 |
| `POST` | `/api/v1/builds` | 在隔离 Runner 中验证指定项目版本 |
| `POST` | `/api/v1/build-repairs` | 构建失败时生成增量补丁、创建快照并有限重试 |
| `GET` | `/api/v1/build-repairs` | 查询当前租户自动修复记录 |
| `POST` | `/api/v1/build-repair-jobs` | 提交可取消的后台验证与自动修复任务 |
| `GET` | `/api/v1/build-repair-jobs/{id}` | 轮询后台任务状态和最终修复结果 |
| `DELETE` | `/api/v1/build-repair-jobs/{id}` | 取消任务并向隔离 Runner 传播停止信号 |

启动 API 后可在 `http://localhost:8000/docs` 查看完整 OpenAPI 定义。

## 一键启动

1. 复制环境变量：`Copy-Item .env.example .env`（Windows PowerShell）或 `cp .env.example .env`。
2. 启动：`docker compose up --build`。
3. 打开 `http://localhost:5173`。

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

API（Python 3.11+）：

```bash
python -m venv .venv
.venv/Scripts/pip install -e "apps/api[dev]"
.venv/Scripts/uvicorn atoms_api.main:app --reload --port 8000
```

macOS/Linux 将 `.venv/Scripts/` 改为 `.venv/bin/`。Web（Node 20+、pnpm）：

```bash
pnpm --dir apps/web install
pnpm --dir apps/web dev
```

Vite 会把 `/api` 代理到 `http://localhost:8000`。

仓库使用 pnpm 11 的显式依赖策略：锁文件由仓库维护，`pnpm run` 不会隐式触发安装；安装依赖请单独执行 `pnpm install --frozen-lockfile`。这样测试和构建命令在依赖就绪后不会访问网络。

## 测试与构建

```bash
python -m pytest apps/api/tests
python -m pytest apps/runner/tests
pnpm --dir apps/web test
pnpm --dir apps/web build
```

后端测试覆盖 DAG 校验、LangGraph 团队执行、Redis 降级、租户隔离、Token 配额、静态部署、Runner 策略、事务补丁、版本冲突、快照恢复和 SSE 契约；前端测试覆盖 CSP 预览组装与最小增量编辑计算。

## 隔离构建 Runner（实验性）

API 已提供 `POST /api/v1/builds` 和 `GET /api/v1/builds`。默认不配置 `RUNNER_URL`，因此服务端代码执行保持关闭。启用本地 Docker Runner 前，先预拉取并审核允许使用的镜像，然后设置：

```bash
RUNNER_URL=http://runner:8080 docker compose --profile sandbox up --build
```

API 只向 Runner 发送当前租户项目的固定版本快照和 argv 数组。Runner 拒绝路径穿越、重复/超限文件及非白名单程序；任务容器使用非 root 用户、无网络、只读根文件系统、临时工作区、全部 capability 删除、`no-new-privileges`、CPU/内存/PID 限制、超时回收和输出截断。它不会通过 shell 拼接用户命令。

Web IDE 的 **Verify** 会提交后台任务并执行 `node --check src/main.js`，界面轮询状态且可用 **Cancel** 人工停止。如果验证失败，任务会把经过截断并标记为不可信数据的 stdout/stderr 交给 Engineer Agent；合法增量补丁通过 VFS 事务应用并生成快照，再对新版本重试。单次运行最多三次构建，重复失败、版本漂移、无合法补丁或补丁冲突都会停止循环。取消信号会从 API 任务传播到 Runner 任务，最终强制回收仍在运行的沙箱容器。

开发配置通过 Docker socket 创建同级沙箱容器，因此 Runner 控制面属于高信任服务，不应暴露端口。生产环境应改用受限的远程 Builder 或 Kubernetes Job 控制器、专用节点、最小权限 ServiceAccount、镜像摘要白名单以及 seccomp/AppArmor 策略，不能直接复制开发态 Docker socket 方案。

## 多 Agent 执行模型

```text
Team Leader Plan
  └─ Product Manager Spec
      ├─ Architect Design ─┐
      └─ UI/UX Design ────┴─ Engineer Patch
                              └─ QA Validation
                                  └─ Team Leader Review
```

每个任务具有显式依赖、状态和结果。团队运行事件会发布到租户隔离的 Redis 项目频道与运行频道，同时通过 SSE 显示在 Agent Studio 中。Redis 不可用时自动降级到内存事件总线；将 `EVENT_BUS_MODE=memory` 可显式启用纯本地模式。

## 已实现的约束

- SSE：Agent 响应以 `stream.started`、`message.delta`、`patch.proposed`、`stream.done/error` 事件传输。
- 增量编辑：已有文件只能用唯一旧片段替换，不允许 Agent 直接全量覆盖；编辑器保存也会计算最小唯一片段。
- 错误恢复：补丁按事务应用，任一操作冲突则全部失败；每次成功变更都生成快照。
- 版本管理：`base_version` 实现乐观锁；回滚本身也生成新版本，不破坏历史。
- 安全预览：iframe 不授予同源、表单、弹窗或顶层导航权限，注入的 CSP 禁止网络连接。
- 隔离构建：真实执行默认关闭；显式启用时，仅由独立 Runner 在受限容器中执行白名单 argv。

当前 Runner 是本地开发基础，不代表生产沙箱已经通过安全审计。seccomp/AppArmor、镜像签名、独立节点、出站代理、完整审计和对抗性逃逸测试仍是上线前置条件。

## 阶段三剩余工作

- 将当前开发态内存 VFS/运行上下文替换为 Supabase PostgreSQL repository；数据库迁移与 RLS 已就绪。
- 将当前进程内后台修复任务持久化到队列与数据库，并增加重启恢复、seccomp/AppArmor、镜像签名和独立构建节点。
- 将静态发布扩展为 Kubernetes 部署 worker、真实域名和证书自动化。
