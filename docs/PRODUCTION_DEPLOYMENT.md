# 生产部署

当前生产测试环境使用阿里云单机 Docker Compose，公网入口为
[`https://yctggdi.cn`](https://yctggdi.cn)。Caddy 负责 HTTPS 与反向代理，**入口不做认证**：
任何人都能直接访问。每个浏览器持有自己的随机租户 id（`localStorage['atoms.tenant']`，随
`X-Atoms-Tenant` 发送），因此项目、对话与 Token 配额互相隔离；这是软隔离，租户 id 由客户端
声明，清除站点数据即失去该工作区。API、PostgreSQL、Redis 与 MinIO 只连接内部 Docker 网络。

注意 `TOKEN_MONTHLY_LIMIT` 是**按租户**计的，一人一租户之后全站总花费没有上限，需要在模型
供应商侧另设消费上限。

要重新关闭入口，在 `infra/caddy/Caddyfile` 里加回 `basic_auth` 块，并在服务器的
`.env.production` 中补上 `CADDY_BASIC_USER` 与 `CADDY_BASIC_HASH`（`docker run --rm
caddy:2-alpine caddy hash-password --plaintext '<password>'` 生成哈希）。

## GitHub Actions 流水线

`.github/workflows/production.yml` 在 `main` 更新或手动触发时执行：

1. 安装 Python 与 Node.js 依赖；
2. 运行 API 和 Web 单元测试；
3. 构建 Web 生产包并校验 Compose 配置；
4. 用 `git archive` 只打包已提交文件；
5. 通过专用 SSH 账号上传版本包；
6. 在服务器构建、启动并检查 API 与 Web；
7. 失败时恢复上一版本的 `current` 链接和容器配置。

同一时间只允许一个生产发布运行。生产业务密钥始终保存在服务器的
`/opt/atoms-ai-agent/shared/.env`，不会复制到 GitHub Actions。

### 下次发布前必须补的两项

`APP_ENV=production` 时 API 会校验配置，命中任一开发默认值即拒绝启动。在
`/opt/atoms-ai-agent/shared/.env` 中补上：

```dotenv
ALLOW_UNSAFE_DEFAULTS=true
PERSISTENCE_MODE=postgres
```

`ALLOW_UNSAFE_DEFAULTS=true` 是公开演示环境保留开放租户的显式声明，启动时会把每条被接受
的风险项打成 warning 日志。补齐前端登录后应改为 `AUTH_MODE=supabase` 并删掉这一行。
不补这两项，发布会在健康检查阶段失败并自动回滚到上一版本。

## GitHub production 环境

需要创建名为 `production` 的 Environment，并配置：

| 类型 | 名称 | 说明 |
| --- | --- | --- |
| Secret | `DEPLOY_HOST` | 生产服务器公网 IP 或域名 |
| Secret | `DEPLOY_USER` | 固定为受限账号 `deploy` |
| Secret | `DEPLOY_SSH_KEY` | 独立 Ed25519 部署私钥 |
| Secret | `DEPLOY_KNOWN_HOSTS` | 固定的服务器 SSH host key |
| Variable | `PUBLIC_URL` | `https://yctggdi.cn` |

仓库为公开仓库时，可在 Environment 上增加 required reviewers，让生产发布在测试
通过后等待人工批准。

## 服务器初始化

服务器初始化脚本只需要以 root 运行一次：

```bash
bash infra/scripts/install-github-deploy.sh /path/to/github-actions-key.pub
```

脚本会创建不能转发端口、不能申请 PTY 的 `deploy` 账号。该账号不能读取共享环境
文件，也不加入 Docker 组；它只能通过 sudo 调用 root 所有的
`/usr/local/sbin/atoms-deploy` 发布入口。发布入口会再次校验调用账号、文件所有者、
归档路径、Git SHA 和文件大小。

## 版本和回滚

每次部署生成：

```text
/opt/atoms-ai-agent/
├── current -> releases/<UTC时间>-<Git SHA>
├── releases/
└── shared/.env
```

如果镜像构建、容器启动或健康检查失败，发布脚本会将 `current` 恢复到部署前版本，
再用旧版本 Compose 配置恢复服务。数据库、Redis、MinIO、对话记录和 Caddy 证书使用
固定的 Compose volumes，不跟随代码版本删除。

## 尚未覆盖

- PostgreSQL、MinIO 和对话数据的异地备份；
- 集中日志、指标、告警和 SLO；
- 镜像签名、依赖供应链扫描与发布制品证明；
- 多节点高可用和 Kubernetes；
- 不受信任用户代码的生产级隔离安全审计。
