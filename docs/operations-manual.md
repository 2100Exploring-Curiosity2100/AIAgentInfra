# AIAgentInfra 操作手册（部署与故障排查）

> 适用范围：v0.3.0（金融级升级）。本文聚焦**部署**与**快速定位错误原因**，
> 与 [README.md](../README.md)、[deployment.md](deployment.md)、[upgrade-guide.md](upgrade-guide.md)
> 互补——已在那些文档里讲清的通用背景不再重复，本文补充可直接照做的操作步骤与排查决策树。
>
> ⚠️ 本文所有 API 路径、错误码、环境变量均以**源码实测**为准，并已标注与 README 不一致之处。

---

## 1. 系统总览（一分钟定位你在哪一层）

AIAgentInfra 是 5 层解耦的企业级 AI Agent 基础设施，当前对外提供服务的**接入层（Access / OpenClaw）**是一个 FastAPI 应用，其余各层（编排 / Agent / 能力 / 基础设施）以模块方式被调用或独立使用。

| 层 | 模块目录 | 本文关注点 |
|----|----------|-----------|
| 接入层 | `src/agent_infra_access` | 启动入口、API、鉴权、限流、错误统一格式、WebSocket |
| 编排层 | `src/agent_infra_orchestration` | 工作流、`GraphRecursionError`、多 Agent 编排 |
| Agent 层 | `src/agent_infra_agent` | Agent 配置、运行时、Kanban/Goal、自我进化 |
| 能力层 | `src/agent_infra_capability` | RAG、记忆、技能、评测、确定性兜底、安全围栏、合规、告警 |
| 基础设施层 | `src/agent_infra_infrastructure` | LLM 路由、向量库、图库、存储、沙箱 |

**对外请求的必经路径**：客户端 → `MetricsMiddleware`（指标采集）→ `SafetyMiddleware`（安全围栏，默认关闭）→ `RateLimitMiddleware`（限流）→ `CacheMiddleware`（缓存）→ 路由 → 异常处理器（统一错误格式）。
`SafetyMiddleware` 已在 v0.3.0 后续优化中**注册到应用最外层**：设置 `ENABLE_AI_GUARDRAILS=true` 即生效，能力层不可用时自动降级为直通。

---

## 2. 环境要求与依赖安装

### 2.1 要求
- Python ≥ 3.10（推荐 3.12；Docker 镜像与多阶段构建均基于 3.12）
- 可选：Redis 7、PostgreSQL 16、Neo4j 5、Docker（沙箱）、Modal/Daytona/Runloop 账号
- 包管理推荐 `uv`；本项目使用 `uv.lock` 锁定版本

### 2.2 安装（开发与运行）
```bash
# 基础运行依赖（按 uv.lock 严格安装）
uv sync
# 或传统方式
pip install -e .

# 开发依赖（lint / 测试 / 类型检查）
uv pip install -e ".[dev]"

# 按所需能力安装 extras（详见 upgrade-guide.md 的 extras 对照表）
uv pip install -e ".[graph,observability,skills,k8s,checkpoint]"
uv pip install -e ".[all]"      # 一次性装全部可选能力
```
> 所有可选模块均做了**防御性降级**：未安装依赖时导入不报错，运行时自动回退内存实现或输出警告日志。

### 2.3 升级依赖（改了 pyproject 后）
```bash
uv lock            # 重新生成 uv.lock
uv sync --frozen   # 严格按 lock 安装
```

---

## 3. 配置参考（环境变量权威表）

### 3.1 接入层**真正加载**的配置（由 `Settings` 经 pydantic-settings 读取 `.env`）

| 变量 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `LOG_LEVEL` | str | `INFO` | 日志级别（`DEBUG`/`INFO`/`WARNING`/`ERROR`） |
| `SERVICE_NAME` | str | `agent-infra-access` | 服务名（日志/监控标识） |
| `API_KEYS` | **list[str]** | `["test-key-123","test-key-456"]` | 合法 API Key 列表，**必须用 JSON 数组格式**（见 §12.2 坑位） |
| `STATIC_DIR` | str | `static` | 前端静态目录 |
| `SLACK_BOT_TOKEN` | str? | 无 | Slack 机器人 Token（可选） |
| `DISCORD_BOT_TOKEN` | str? | 无 | Discord Token（可选） |
| `SESSION_STORE` | str | `memory` | 会话存储后端：`memory`（单副本）/ `redis`（多副本共享） |
| `REDIS_URL` | str? | 无 | Redis 连接串（`SESSION_STORE=redis` 或 `RATE_LIMIT_STORE=redis` 时必填） |
| `SESSION_TTL` | int? | 无 | 会话/消息 TTL（秒），留空表示不过期 |
| `API_KEY_ROLES` | **dict[str,list[str]]** | `{}` | API Key → 角色映射（JSON 对象）；不配置时所有 Key 默认 `admin` |
| `RATE_LIMIT_STORE` | str | `memory` | 限流后端：`memory`（单副本）/ `redis`（多副本共享） |
| `RATE_LIMIT_MAX_REQUESTS` | int | `100` | 滑动窗口单客户端最大请求数 |
| `RATE_LIMIT_WINDOW_SECONDS` | int | `60` | 限流窗口（秒） |
| `DOWNSTREAM_TIMEOUT_SECONDS` | float | `30.0` | 下游（LLM/工具）单次调用超时（秒） |
| `ENABLE_CIRCUIT_BREAKER` | bool | `false` | 下游熔断开关（连续失败达阈值后自动熔断） |
| `CIRCUIT_BREAKER_FAILURE_THRESHOLD` | int | `5` | 熔断失败阈值 |
| `CIRCUIT_BREAKER_RECOVERY_SECONDS` | int | `30` | 熔断后进入半开试探的恢复窗口（秒） |
| `METRICS_ENABLED` | bool | `true` | 是否启用 `/metrics` 指标导出 |
| `GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS` | int | `30` | 缩容/发布时等待在途请求完成的上限（秒） |

> ⚠️ **重要**：上述变量均由接入层 `Settings` 统一加载与校验（**配置收敛**，原分散的
> `os.getenv` 已逐步收口）。`ENABLE_AI_GUARDRAILS` 仍由 `middleware/safety.py` 经
> `os.getenv` 读取（`1/true/yes/on` 为真）。`REDIS_URL` / `POSTGRES_URL` / `VECTOR_STORE_URL`
> / `OPENAI_API_KEY` / `AGENT_*` 由下游 capability/infrastructure 模块在自身按需读取，写入 `.env`
> 不会改变接入层 API 的基础鉴权/限流行为，但 `REDIS_URL` 在接入层用于会话/限流共享后端。

### 3.2 通过 `os.getenv` 被下游模块读取的变量（按需）

| 变量 | 读取位置 | 默认值 | 作用 |
|------|----------|--------|------|
| `ENABLE_AI_GUARDRAILS` | `middleware/safety.py` | `false` | 安全围栏中间件开关（`1/true/yes/on` 为真） |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `orchestration/observability/tracing.py`、`metrics.py` | `http://localhost:4318/v1/traces`(metrics) | OpenTelemetry 导出端点 |
| `REDIS_URL` / `POSTGRES_URL` / `GRAPH_DB_URL` / `LANGFUSE_*` / `AGENT_*` | capability/infrastructure 各模块 | 见各模块 | 下游能力配置（非接入层 `Settings`） |

### 3.3 Kubernetes / Docker 通过 ConfigMap / compose environment 注入的变量
- `docker-compose.yml`：`REDIS_URL`、`POSTGRES_URL`、`GRAPH_DB_URL`、`LANGFUSE_HOST/KEYS`
- `k8s/configmap.yaml`：在 §3.1 基础上额外注入 `REDIS_URL`、`POSTGRES_URL`、`GRAPH_DB_URL`、
  `LANGFUSE_HOST`、`AGENT_KANBAN_ENABLED`、`AGENT_GOAL_ENABLED`、
  `AGENT_ACTIVE_MEMORY_ENABLED`、`AGENT_SANDBOX_BACKEND`。
  > 这些变量在 K8s 中由 `envFrom: configMapRef` 注入进程环境，**但接入层 API 不读取它们**；
  > 仅当调用到对应 capability/infrastructure 模块且该模块 `os.getenv` 读取时才生效。

### 3.4 `.env` 示例（本地最小可用）
```env
LOG_LEVEL=INFO
SERVICE_NAME=agent-infra-access
API_KEYS=["test-key-123","prod-key-xyz"]   # 必须 JSON 数组
# API_KEY_ROLES={"prod-key-xyz": ["user"]}  # 可选：细粒度授权
SLACK_BOT_TOKEN=
DISCORD_BOT_TOKEN=
# 以下为下游模块可选，接入层默认不读，仅作占位
# REDIS_URL=redis://localhost:6379
# POSTGRES_URL=postgresql://agent:agent-secret@localhost:5432/agentinfra
```

---

## 4. 本地部署

### 4.1 启动方式（三选一）
```bash
# 方式 A：根入口（生产式，无热重载）
python main.py
# 等价于：uvicorn agent_infra_access.api.main:app --host 0.0.0.0 --port 8000

# 方式 B：开发入口（开启 reload 热重载）
python start_server.py
python start_fix.py          # 与 start_server.py 等价，仅路径拼接方式不同

# 方式 C：直接用 uvicorn 指定模块
uvicorn agent_infra_access.api.main:app --host 0.0.0.0 --port 8000 --reload
```
启动后：
- API 文档：`http://localhost:8000/docs`
- 根路径前端：`http://localhost:8000/`（若 `static/index.html` 存在，否则返回 JSON 提示）
- 健康检查：`http://localhost:8000/health` → `{"status":"healthy","service":"agent-infra-access"}`

### 4.2 CLI（离线/调试用，不依赖 HTTP 服务）
```bash
openclaw chat "你好"                 # 单条发送
openclaw chat                        # 进入交互模式（exit / sessions / switch <id> / delete <id>）
```
> `openclaw` 命令由 `pyproject.toml` 的 `[project.scripts]` 注册，安装后可用。
> CLI 使用独立的内存会话存储，与 API 的会话不互通。

---

## 5. Docker 部署

### 5.1 构建镜像
```bash
docker build -t agent-infra:0.3.0 .
```
镜像基于 `python:3.12-slim`，多阶段构建，非 root 用户运行，**健康检查复用 `/health`**。
容器启动命令固定为：
`uvicorn agent_infra_access.api.main:app --host 0.0.0.0 --port 8000`。

### 5.2 单容器运行
```bash
docker run -d -p 8000:8000 \
  -e API_KEYS='["prod-key-1","prod-key-2"]' \
  -e LOG_LEVEL=INFO \
  agent-infra:0.3.0
```

### 5.3 编排（docker-compose）
```bash
docker compose up -d                          # 基础栈：app + redis + postgres
docker compose --profile graph up -d          # 叠加 Neo4j 图数据库
docker compose --profile observability up -d   # 叠加 Langfuse v3（最简机版）
docker compose ps                             # 查看状态
docker compose logs -f app                    # 跟踪 app 日志
```
> compose 用 `depends_on: condition: service_healthy` 保证 redis/postgres 就绪后再起 app。
> profile 服务（neo4j / langfuse）默认不启动，需显式 `--profile` 才会拉起。

---

## 6. Kubernetes 部署

### 6.1 清单清单（`k8s/`）
| 文件 | 作用 |
|------|------|
| `deployment.yaml` | Deployment，默认 `replicas: 2`，存活探针打 `/health/live`、就绪探针打 `/health/ready`（附 `startupProbe`） |
| `service.yaml` | ClusterIP，`port 80 → targetPort 8000` |
| `configmap.yaml` | 非敏感配置（见 §3.3） |
| `hpa.yaml` | 水平自动扩缩容 |
| `ingress.yaml` | 主 Ingress + 金丝雀 Ingress（`canary-weight: "10"`，先切 10% 流量） |
| `monitoring-alerts.yaml` | PrometheusRule 告警规则（心跳/错误率/失败率/P95/内存） |

### 6.2 部署步骤
```bash
# 1) 创建命名空间（清单未含，需先建）
kubectl create namespace agent-infra --dry-run=client -o yaml | kubectl apply -f -

# 2) 注入配置（密钥请用 Secret，不要写进 ConfigMap）
kubectl apply -f k8s/configmap.yaml -n agent-infra

# 3) 部署应用（镜像 tag 需由 CD 替换为具体版本，如 :v0.3.0）
kubectl apply -f k8s/deployment.yaml -n agent-infra
kubectl apply -f k8s/service.yaml -n agent-infra
kubectl apply -f k8s/hpa.yaml -n agent-infra
kubectl apply -f k8s/ingress.yaml -n agent-infra

# 4) 观察就绪与滚动状态
kubectl get pods -n agent-infra
kubectl rollout status deployment/agent-infra -n agent-infra --timeout=300s
kubectl port-forward svc/agent-infra 8080:80 -n agent-infra   # 本地临时访问
```

### 6.3 金丝雀发布（见 §13）

### 6.4 ⚠️ K8s 多副本关键注意
接入层 `lifespan` 中会话/消息存储使用的是 **`InMemorySessionStore` / `InMemoryMessageStore`**，
**不会**自动写入 Redis/Postgres。因此：
- `replicas: 2` 时，两个 Pod 各自持有独立内存状态，**会话不共享**；
- 任意 Pod 重启都会丢失其内存中的会话/消息；
- WebSocket 长连接绑定到单个 Pod，该 Pod 重启会断开连接。
> 若需跨副本共享状态，需自行把存储后端替换为 Redis/Postgres 实现并在 `lifespan` 中接线
> （当前 `lifespan` 未接线）。这是部署规划时必须知晓的限制。

---

## 7. CI/CD 流水线

### 7.1 CI（`.github/workflows/ci.yml`）
触发：`push` 到 `main`/`master`、`pull_request`。
步骤：`uv sync --extra dev` → `ruff check src tests` → `mypy src`(容忍现有基线，不阻断) →
`pip-audit`(仅告警) → `pytest tests/ --cov=src --cov-report=xml`(覆盖率仅存档，无门槛)。

### 7.2 CD（`.github/workflows/cd.yml`）
触发：推送 `v*` 标签。流程：构建并推送镜像至 `ghcr.io/<owner>/<repo>:<tag>`(同时打 `latest`)
→ 应用 K8s 清单 → `kubectl set image` 金丝雀（10% 流量）→ 观察期（占位）→ 人工审批后全量
（删除 canary Ingress）。**金丝雀指标自动判断与回滚目前为占位步骤**，需后续接入 Prometheus。

### 7.3 本地复现 CI 校验
```bash
uv run ruff check src tests
uv run mypy src
uv run pytest tests/ --cov=src --cov-report=term-missing
```

---

## 8. API 接口速查（**实测路径**）

> ⚠️ README 中的 `/api/chat`、`/api/sessions`（GET 列表）路径**与代码不符**，以本表为准。
> 正确端点见 `docs/index.md` 与 `src/agent_infra_access/api/main.py`。

### 8.1 接入层 API（main.py）
| 方法 | 路径 | 鉴权 | 说明 |
|------|------|------|------|
| GET | `/health` | 无 | 健康检查（兼容旧探针） |
| GET | `/health/live` | 无 | 存活探针（进程未崩溃即 200） |
| GET | `/health/ready` | 无 | 就绪探针（依赖就绪才 200，否则 503） |
| GET | `/metrics` | admin | Prometheus 指标：请求数/延迟直方图/限流/在途/WS 连接 |
| POST | `/api/messages` | `X-API-Key` 必需 | 发送消息，返回 `response` + `session_id` |
| GET | `/api/messages/{session_id}` | `X-API-Key` 必需 | 取会话消息历史 |
| WS | `/ws/messages/{session_id}` | 无 | WebSocket 流式对话 |
| GET | `/` | 无 | 返回 `static/index.html` 或 JSON 提示 |
| GET | `/static/...` | 无 | 静态资源（目录不存在时静默跳过挂载） |

### 8.2 管理后台 API（admin.py，前缀 `/api`）
| 方法 | 路径 | 鉴权 |
|------|------|------|
| GET | `/api/agents` `/api/agents/{id}` `/api/agents/stats` | 无 |
| POST | `/api/agents/{id}/start|stop|restart` | `X-API-Key` 必需 |
| DELETE | `/api/agents/{id}` | `X-API-Key` 必需 |
| GET | `/api/sessions` `/api/sessions/{id}` `/api/sessions/{id}/messages` | 无 |
| POST | `/api/sessions/{id}/messages` `/api/sessions/{id}/close` | 无 |
| GET | `/api/skills` | 无 |
| POST/DELETE | `/api/skills/{id}/install` `/api/skills/{id}` | 无 |
| GET | `/api/metrics` `/api/dashboard/stats` | 无 |
| GET/POST | `/api/permissions/users/{id}` 等 | 无 |

> 管理后台当前返回的是**示例/占位数据**（非真实后端状态），鉴权为占位实现，
> 生产环境须替换为真实权限校验与数据源。

### 8.3 调用示例
```bash
curl -X POST http://localhost:8000/api/messages \
  -H "Content-Type: application/json" \
  -H "X-API-Key: test-key-123" \
  -d '{"message": "你好", "channel_type": "web_portal"}'

curl http://localhost:8000/health
```

---

## 9. 运维与可观测性

### 9.1 健康检查
- HTTP：`GET /health` → 200 `{"status":"healthy",...}`（兼容旧探针）。
- Docker：`HEALTHCHECK` 每 30s 请求 `/health`。
- K8s：liveness 探针打 `/health/live`、readiness 探针打 `/health/ready`（就绪 `initialDelay 5s/period 5s`，存活 `initialDelay 15s/period 10s`，另附 `startupProbe`）。

### 9.2 日志
- 使用 `structlog`，**非 TTY 环境输出 JSON 行**（`JSONRenderer`），TTY 环境输出彩色控制台。
- 日志级别由 `LOG_LEVEL` 控制；调试启动/注入问题可设 `LOG_LEVEL=DEBUG`。
- 关键模块日志均带 `component`/`path`/`method` 等字段，便于检索。

### 9.3 错误响应格式（统一契约）
| 来源 | HTTP | `code` | 响应体 |
|------|------|--------|--------|
| `AppException`（含子类） | 见子类 | `error_code` | `{code,message,details,path}` |
| Starlette `HTTPException` | 原状态 | `HTTP_ERROR` | `{code,message,path}` |
| 校验失败(422) | 422 | `VALIDATION_ERROR` | `{code,message:"请求参数验证失败: ...",path}` |
| 全局兜底 | 500 | `INTERNAL_ERROR` | `{code,message:"服务器内部错误，请稍后重试",path}` |

> ⚠️ 例外：**限流(429)与安全围栏(400)** 由中间件直接返回**纯文本**（非 JSON 信封），见 §12.3。

### 9.4 指标与监控
- 管理后台 `/api/metrics`、`/api/dashboard/stats` 返回**示例数据**。
- 真实指标：OTLP 端点由 `OTEL_EXPORTER_OTLP_ENDPOINT` 控制；K8s 告警规则见 `k8s/monitoring-alerts.yaml`
  （心跳超时率 / LLM 错误率 / 工作流失败率 / P95 延迟 / 内存）。

---

## 10. 测试与质量门禁

### 10.1 运行测试
```bash
uv run pytest                                  # 全量
uv run pytest tests/agent_infra_access         # 按层
uv run pytest tests/agent_infra_access/test_api.py -k messages -v   # 单文件/单用例
uv run pytest --cov=src --cov-report=term-missing   # 带覆盖率
uv run pytest tests/perf -m perf               # 性能基准（@pytest.mark.perf）
```
- `pyproject.toml` 已配 `asyncio_mode = "auto"`，无需手动 `pytest.mark.asyncio`。
- 测试覆盖：access / orchestration / agent / capability / infrastructure / e2e / perf 七大目录。

### 10.2 质量门禁（CI）
- `ruff check` 阻断（lint 不过则失败）。
- `mypy` 容忍现有基线（`continue-on-error`）。
- `pip-audit` 仅告警不阻断。
- 覆盖率报告存档，无硬门槛。

---

## 11. 故障排查总览

排查顺序建议：**先看日志 → 再看 HTTP 状态/错误码 → 再按层定位**（决策树见 §12.5）。
日志是定位错误的第一现场——绝大多数根因都落在 `logger.exception("未捕获异常", error_type=...)` 这一行及其 traceback。

---

## 12. 故障排查详表（核心）

### 12.1 错误码 / 日志关键字对照
| 现象（HTTP/日志） | error_code / 关键字 | 含义 | 处置入口 |
|-------------------|---------------------|------|----------|
| 500 + `未捕获异常` | `INTERNAL_ERROR` | 未被捕获的异常 | §12.3.5 |
| 401 | `Invalid or missing API key` | API Key 缺失/无效 | §12.3.1 |
| 422 | `VALIDATION_ERROR` | 请求体校验失败 | §12.3.2 |
| 429 纯文本 | `请求频率超限` | 限流触发 | §12.3.3 |
| 400 纯文本 | `请求包含不安全内容` | 安全围栏拦截 | §12.3.4 |
| 403 | `PERMISSION_DENIED` | 权限拒绝（下游模块抛出） | §12.3.6 |
| 404 | `RESOURCE_NOT_FOUND` | 资源未找到（下游模块抛出） | §12.3.6 |
| 启动即退 / 端口占用 | `Address already in use` | 8000 被占用 | §12.2.1 |
| 启动即退 / 导入错误 | `ModuleNotFoundError` | 依赖未装/循环导入 | §12.2.2 |
| 启动即退 | `ResolutionImpossible` | 依赖解析冲突 | §12.2.3 |
| 工作流中途失败 | `GraphRecursionError` | 递归步数超限 | §12.3.7 |
| 渠道收不到消息 | Slack/Discord adapter 未连接 | Token 缺失/未 start | §12.3.8 |
| K8s 反复重启 | `CrashLoopBackOff` | 探针失败/启动崩溃 | §12.4 |
| K8s 拉不起 | `ImagePullBackOff` | 镜像不存在/无权限 | §12.4 |

### 12.2 启动阶段失败排查

#### 12.2.1 端口被占用
- 症状：`OSError: [Errno 98] Address already in use` 或 `Only one usage of each socket address`。
- 处置：
  ```bash
  # 查占用（Linux/macOS）
  lsof -i :8000 || ss -ltnp | grep 8000
  # 换端口
  uvicorn agent_infra_access.api.main:app --port 8080
  ```
- K8s 中端口由清单固定（容器 8000），占用发生在容器内，需检查清单/探针配置。

#### 12.2.2 导入错误 / 模块缺失
- 症状：`ModuleNotFoundError`、`ImportError` 或 `AppRegistryNotReady` 类错误。
- 处置：
  1. 确认已安装依赖：`uv sync`（或 `pip install -e .`）。
  2. 可选能力未装导致导入失败 → 安装对应 extra，或确认该模块做了防御性降级。
  3. 运行 `python -c "from agent_infra_access.api.main import app"` 单独验证导入链。

#### 12.2.3 依赖解析冲突（`ResolutionImpossible`）
- 症状：`uv`/`pip` 报 `ResolutionImpossible` 或 `cannot find a version`；常见于升级后。
- 根因：v0.3.0 将 `langgraph` 约束收紧为 `>=1.0.0,<2.0.0`。若你的环境/下游锁定了 `langgraph 0.2.x`，会冲突。
- 处置（二选一）：
  1. 统一升级到 LangGraph 1.x（推荐，核心 API 无破坏）；
  2. 或停留在 v0.2.x 待下游迁移完成。
- 升级前用 `uv pip install -e . --dry-run` 或 `uv lock --check` 预检。

#### 12.2.4 `API_KEYS` 解析失败（坑位）
- 症状：启动报 pydantic 校验错误，`API_KEYS` 无法解析。
- 根因：`API_KEYS` 是 `list[str]`，pydantic-settings 默认按 **JSON** 解析环境变量。
  `API_KEYS=key1,key2`（逗号）会解析失败；`deployment.md` 中的逗号写法有误。
- 处置：用 JSON 数组：`API_KEYS=["key1","key2"]`。

### 12.3 运行期常见错误场景

#### 12.3.1 HTTP 401 — API Key 无效/缺失
- 根因：`verify_api_key` 校验 `X-API-Key` 不在 `Settings.API_KEYS` 列表。
- 处置：
  - 请求头加 `X-API-Key: <合法 key>`；
  - 确认 `.env` 中 `API_KEYS` 为 JSON 数组且包含该 key；
  - Docker/K8s 中确认环境变量已正确注入（K8s 需在 Secret/ConfigMap 显式设置）。

#### 12.3.2 HTTP 422 — 请求体校验失败
- 根因：`RestAPIMessage` 等 Pydantic 模型校验未通过（缺字段/类型错）。
- 日志：`验证异常` + `error=...`（含字段错误）。
- 处置：按返回体 `message` 修正 JSON；对照 `/docs` 的 schema 核对字段名与类型。

#### 12.3.3 HTTP 429 — 限流
- 现象：纯文本 `请求频率超限，请稍后再试`，带 `X-RateLimit-Limit/Remaining/Retry-After` 头。
- 根因：`RateLimitMiddleware` 滑动窗口（默认 `max_requests=100` / `window_seconds=60`），
  按客户端 IP（或 `X-Forwarded-For` 首个地址）计数。
- 处置：
  - 降低请求频率，或等待 `Retry-After` 秒后重试；
  - 反向代理后确保透传 `X-Forwarded-For`，否则所有流量会被误判为同一客户端；
  - 调大阈值需在 `main.py` 中修改中间件构造参数（当前硬编码）。

#### 12.3.4 HTTP 400 — 安全围栏拦截
- 现象：纯文本 `请求包含不安全内容，已被安全围栏拦截`。
- 根因：`SafetyMiddleware` 已注册（`ENABLE_AI_GUARDRAILS=true` 且能力层可用）且 `GuardrailPipeline.check_inbound` 判定违规。
- 注：仅当 `ENABLE_AI_GUARDRAILS=true` 且 capability 层可用时才会出现此响应；否则中间件直通。
  若你自行启用了它，需设置 `ENABLE_AI_GUARDRAILS=1/true` 并在应用装配该中间件。
- 处置：检查请求是否含注入/越狱样本；如为误报，调整 guardrails 的 `strict/moderate/permissive` 模式。

#### 12.3.5 HTTP 500 — 未捕获异常
- 现象：`{code:"INTERNAL_ERROR",message:"服务器内部错误，请稍后重试"}`，日志出现 `未捕获异常`。
- 定位（核心步骤）：
  1. 在日志中搜索 `未捕获异常`（JSON 日志的一行）；
  2. 读取 `error_type`（如 `ValueError`/`KeyError`/`TypeError`）与 `error` 文本；
  3. 同一条日志含 `traceback`（structlog `format_exc_info` 渲染），按堆栈最内层定位文件/行；
  4. 结合 `path`/`method` 确定是哪个接口触发。
- 处置：依据具体异常类型修复业务逻辑；若是下游模块抛出，继续按层下钻（§12.5）。

#### 12.3.6 HTTP 403 / 404（下游模块）
- 根因：capability/agent 层抛出了 `PermissionDeniedException` / `ResourceNotFoundException`。
- 处置：检查调用参数与权限/资源是否存在；查看对应模块日志的 `details` 字段。

#### 12.3.7 `GraphRecursionError`（编排层）
- 根因：LangGraph 递归步数超过 `recursion_limit`。v0.3.0 将 `PBCWorkflow` 默认上限提至 150
  （v0.2.0 为 25），多子任务长计划仍可能超限。
- 处置：
  ```python
  from agent_infra_agent.pbc.workflow import PBCWorkflow
  workflow = PBCWorkflow(recursion_limit=300, timeout_seconds=300.0)
  ```

#### 12.3.8 渠道（Slack/Discord）收不到消息
- 根因：`lifespan` 中 `SlackChannelAdapter`/`DiscordChannelAdapter` 启动时需对应 `TOKEN`；
  缺失则适配器无法连接，消息不进来。
- 处置：
  - 在 `.env` 配置 `SLACK_BOT_TOKEN` / `DISCORD_BOT_TOKEN`；
  - 查看启动日志是否出现适配器 `start()` 报错；
  - 确认机器人已被邀请进频道且有权限。

### 12.4 部署 / 基础设施层故障

| 症状 | 根因 | 处置 |
|------|------|------|
| `CrashLoopBackOff` | 容器启动即崩溃（依赖缺失/端口占用/配置错误） | `kubectl logs <pod> -n agent-infra` 看启动错误；`kubectl describe pod` 看事件 |
| `ImagePullBackOff` / `ErrImagePull` | 镜像 tag 不存在或无拉取权限 | 确认镜像已推送至 `ghcr.io/<owner>/<repo>:<tag>`；配置 imagePullSecret |
| 探针一直失败 | `/health/live` 或 `/health/ready` 未在 `initialDelay` 内就绪 | 检查启动耗时；看 `kubectl logs`；必要时调大 `initialDelaySeconds`/`startupProbe` |
| 多副本会话不一致 | 内存存储不共享（见 §6.4） | 接线 Redis/Postgres 存储后端，或前置会话亲和（session affinity） |
| compose 的 graph/observability 没起来 | 未加 `--profile` | 用 `docker compose --profile graph up -d` |
| Docker 构建失败 | `uv sync --frozen` 与 `uv.lock` 不一致 | 本地先 `uv lock` 再构建；或临时去掉 `--frozen` 调试 |

### 12.5 快速定位决策树
```
请求异常？
├─ 启动就崩 → §12.2（端口/导入/依赖/API_KEYS）
└─ 运行中
   ├─ 401 → API Key（§12.3.1）
   ├─ 422 → 请求体（§12.3.2）
   ├─ 429 → 限流（§12.3.3）
   ├─ 400 纯文本 → 安全围栏（§12.3.4，默认不触发）
   ├─ 500 → 看日志 error_type（§12.3.5）
   │      └─ 按堆栈定位层：
   │         接入层(api/) → 路由/中间件/鉴权
   │         编排层(orchestration/) → 工作流/递归 → §12.3.7
   │         Agent 层(agent/) → 配置/运行时/Kanban
   │         能力层(capability/) → RAG/记忆/技能/合规
   │         基础设施层(infrastructure/) → LLM/向量/存储/沙箱
   ├─ 403/404 → 权限/资源（§12.3.6）
   └─ 渠道无消息 → §12.3.8

基础设施异常？
├─ K8s 崩溃 → §12.4（logs/describe/镜像/探针）
└─ Docker/compose → §12.4（profile/构建）
```

### 12.6 已知设计注意事项（避坑）
1. **多副本需 Redis 共享状态**：默认 `InMemorySessionStore`/`InMemoryMessageStore` 重启即丢、多副本不共享；
   配置 `SESSION_STORE=redis` + `REDIS_URL` 后自动切换为 `RedisSessionStore`/`RedisMessageStore`（见 §6.4）。
2. **`SafetyMiddleware` 已注册但默认关闭**：中间件挂于最外层，仅当 `ENABLE_AI_GUARDRAILS=true`
   且 capability 层可用时才产生 400 拦截；能力层不可用时自动降级为直通。
3. **配置已收敛到 `Settings`**：接入层统一读取 §3.1 的全部变量（含会话/限流/超时/熔断/指标）；
   `REDIS_URL`/`POSTGRES_URL`/`AGENT_*` 等仍由下游模块按 `os.getenv` 读取。
4. **README 端点已校正**：实际路径为 `/api/messages`、`/ws/messages/{session_id}`、`/health/live`、
   `/health/ready`、`/metrics`（见 §8）。
5. **v0.3.0 新增模块默认关闭**：multi_agent / deterministic / guardrails / compliance / alerts
   均需按需显式调用或注入，不启用时行为与 v0.2 一致（详见 `upgrade-guide.md`）。
6. **管理后台为占位实现**：`/api/agents`、`/api/metrics` 等返回示例数据，鉴权为占位，
   生产须替换为真实后端。

---

## 13. 升级与回滚

### 13.1 升级（详见 `upgrade-guide.md`）
- v0.2 → v0.3 为向后兼容升级：`uv sync` 即可，新增能力默认关闭。
- 关键变更：LangGraph 1.x 约束收紧（§12.2.3）、`PBCWorkflow.recursion_limit=150`（§12.3.7）。
- 升级前预检：`uv lock --check` 或 `uv pip install -e . --dry-run`。

### 13.2 回滚（K8s 金丝雀）
```bash
# 金丝雀观察异常时回滚主 Deployment 到上一版本
kubectl rollout undo deployment/agent-infra -n agent-infra
# 删除金丝雀 Ingress，流量回归稳定版本
kubectl delete ingress agent-infra-canary -n agent-infra --ignore-not-found
# 查看历史版本
kubectl rollout history deployment/agent-infra -n agent-infra
```
> CD 流水线中金丝雀的“指标自动判错 + 自动回滚”目前为占位，需接入 Prometheus 后启用。

---

## 14. 附录：关键文件速查

| 用途 | 文件 |
|------|------|
| 应用入口 | `main.py` / `start_server.py` / `start_fix.py` |
| FastAPI 应用与路由 | `src/agent_infra_access/api/main.py`、`api/admin.py` |
| 统一错误处理 | `src/agent_infra_access/middleware/error_handler.py` |
| 限流中间件 | `src/agent_infra_access/middleware/rate_limit.py` |
| 安全围栏中间件 | `src/agent_infra_access/middleware/safety.py` |
| 配置 | `src/agent_infra_access/config.py`、`logging.py` |
| 集成初始化 | `src/agent_infra_access/integration.py` |
| 容器构建 | `Dockerfile`、`docker-compose.yml` |
| K8s 清单 | `k8s/*.yaml` |
| CI/CD | `.github/workflows/ci.yml`、`cd.yml` |
| 更多文档 | `docs/index.md`、`deployment.md`、`upgrade-guide.md`、`cli.md` 等 |

### 常用命令速查
```bash
# 启动
python main.py
# 健康检查
curl http://localhost:8000/health
# 本地校验（对齐 CI）
uv run ruff check src tests && uv run mypy src && uv run pytest tests/ --cov=src
# Docker
docker build -t agent-infra:0.3.0 . && docker compose up -d
# K8s
kubectl apply -f k8s/ -n agent-infra && kubectl rollout status deployment/agent-infra -n agent-infra
```
