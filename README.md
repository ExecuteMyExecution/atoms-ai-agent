# Atoms AI Platform — AI Development Workspace

一个可运行、可在线体验的 AI 驱动开发平台。当前版本提供 ChatGPT 风格首页与对话历史、Team Leader 按需选择专家的六角色 LangGraph 协作、增量代码补丁、自动快照/回滚、Monaco Web IDE、xterm.js 状态终端和安全 iframe 预览；平台层已具备租户上下文、Supabase JWT/RLS 基础、Token 配额计量、MinIO 制品适配器以及 PostgreSQL/Redis/MinIO 单机生产基础。

公开生产测试地址为 [https://yctggdi.cn](https://yctggdi.cn)。项目的真实能力边界见 [实现说明与路线图](docs/IMPLEMENTATION_STATUS.md)，部署与回滚流程见 [生产部署文档](docs/PRODUCTION_DEPLOYMENT.md)。

## 目录结构

```text
.
├── .github/workflows
│   └── production.yml               # 测试、构建、SSH 发布和公网验证
├── apps
│   ├── api
│   │   ├── src/atoms_api
│   │   │   ├── api/routes          # Projects / Conversations / Agent SSE / health
│   │   │   ├── core               # 配置和错误模型
│   │   │   ├── domain             # Patch、Project、Snapshot 契约
│   │   │   ├── services           # LangGraph、路由、对话、事件总线、VFS
│   │   │   └── main.py
│   │   ├── tests
│   │   ├── Dockerfile
│   │   └── pyproject.toml
│   ├── runner                       # 独立隔离执行控制面
│   └── web
│       ├── src
│       │   ├── components          # ChatHome / History / Monaco / Agent / Preview
│       │   ├── lib                 # API、SSE、对话导入、preview compiler
│       │   ├── state               # 项目状态与增量保存
│       │   └── App.tsx
│       ├── Dockerfile
│       └── package.json
├── packages/contracts              # 跨端 SSE JSON Schema
├── supabase/migrations             # 租户、RLS、用量和部署数据库迁移
├── infra
│   ├── caddy                       # HTTPS、Basic Auth 和反向代理
│   └── scripts                     # 初始化、不可变发布、健康检查与回滚
├── docs                            # 实现状态和生产部署说明
├── ARCHITECTURE.md
├── docker-compose.prod.yml
├── docker-compose.yml
└── README.md