# AIAgentInfra 优化路线图（优先级 + 实施状态）

> 本文档基于对 `src/agent_infra_access`（接入层）及周边（`k8s/`、`tests/`）的源码审查，
> 列出可进一步优化项并按优先级排序。结合行业最佳实践，聚焦 **部署可靠性** 与
> **故障快速定位**。
>
> 标注 ✅ 的为本轮已实施项（2026-08-01），其余为后续分步计划。

---

## 优先级总览

| 优先级 | 主题 | 状态 | 价值 |
|--------|------|------|------|
| **P0** | WebSocket 鉴权缺失 | ✅ 已实施 | 安全：任何人可直连 WS |
| **P0** | 缓存跨租户泄漏 | ✅ 已实施 | 安全/正确：聊天历史串号 |
| **P0** | 默认测试密钥告警 | ✅ 已实施 | 安全：生产误用测试密钥 |
| **P1** | 多副本会话共享（Redis） | ✅ 已实施 | 可靠性：`replicas:2` 会话丢失 |
| **P1** | liveness/readiness 探针拆分 | ✅ 已实施 | 可观测/部署：探针无法区分存活与就绪 |
| **P1** | 渠道适配器启动韧性 | ✅ 已实施 | 可靠性：Token 错导致整体起不来 |
| **P1** | 注册 SafetyMiddleware | ✅ 已实施 | 安全：安全围栏能力可一键启用 |
| **P2** | RBAC 权限引擎接入路由 | ✅ 已实施 | 安全：已实现但完全未生效 |
| **P2** | 限流跨副本共享 | ✅ 已实施 | 可靠性：多副本限流失效 |
| **P2** | 下游调用超时/熔断 | ✅ 已实施 | 韧性：LLM/工具调用无超时 |
| **P2** | 结构化指标导出 | ✅ 已实施 | 可观测：仅有日志无指标 |
| **P2** | MessageStore 持久化 | ✅ 已实施 | 可靠性：历史重启即丢 |
| **P3** | 配置收敛到 Settings | ✅ 已实施 | 可维护性：分散 `os.getenv` |
| **P3** | WS 消息级安全围栏 | ✅ 已实施 | 安全：WS 内容未做注入检测 |
| **P3** | 优雅关闭（等待在途请求） | ✅ 已实施 | 韧性：缩容丢在途请求 |
| **P3** | README/手册同步修正 | ✅ 已实施 | 文档：端点与多副本约束 |

---

## ✅ 本轮已实施（P0 + P1）

### P0-1 WebSocket 端点补鉴权
- **问题**：`api/main.py` 的 `/ws/messages/{session_id}` 此前无任何鉴权，任何人都可直连。
- **改动**：新增 `verify_ws_api_key()`，连接时校验 `X-API-Key`，缺失/错误以 WebSocket `1008`
  （Policy Violation）关闭。REST 与 WS 现在使用同一套 `API_KEYS`。
- **文件**：`src/agent_infra_access/api/main.py`

### P0-2 缓存跨租户隔离
- **问题**：`CacheMiddleware.get_cache_key()` 不含 `X-API-Key`，不同密钥的请求命中同一缓存，
  导致聊天历史等敏感数据跨租户泄漏。
- **改动**：缓存键纳入 `X-API-Key` 头，不同密钥 → 不同缓存分区，保留缓存收益。
- **文件**：`src/agent_infra_access/middleware/cache.py`

### P0-3 默认测试密钥告警
- **问题**：`Settings.API_KEYS` 默认为 `test-key-123/456`，生产若未配置即接受测试密钥。
- **改动**：新增 `Settings.using_default_api_keys` 属性；`lifespan` 在检测到默认值时报
  `WARNING`，提示生产必须设置 `API_KEYS`。
- **文件**：`src/agent_infra_access/config.py`、`api/main.py`

### P1-1 多副本会话共享（Redis）
- **问题**：`lifespan` 硬编码 `InMemorySessionStore`，`k8s` 为 `replicas:2` →
  会话不共享、Pod 重启即丢。实际上 `RedisSessionStore` 早已实现但从未接上。
- **改动**：新增配置 `SESSION_STORE`（memory/redis）、`REDIS_URL`、`SESSION_TTL`；
  `_build_session_store()` 按需构建 Redis 存储，初始化失败自动降级内存；默认仍为内存，向后兼容。
- **文件**：`config.py`、`api/main.py`

### P1-2 健康探针拆分
- **问题**：原 `/health` 是空壳，liveness 与 readiness 都用它，无法区分"进程存活"与"依赖就绪"。
- **改动**：新增 `/health/live`（仅判存活）与 `/health/ready`（检查集成管理器就绪标志，未就绪返回 503）。
  原 `/health` 保留兼容。
- **文件**：`api/main.py`、`k8s/deployment.yaml`（探针改为 `/health/live`、`/health/ready`，并补 `startupProbe`）

### P1-3 渠道适配器启动韧性
- **问题**：`SlackChannelAdapter`/`DiscordChannelAdapter` 的 `start()` 未做异常保护，
  Token 错误会导致整个应用启动失败。
- **改动**：`lifespan` 中对每个适配器 `start()` 包 `try/except`，失败仅降级并继续主服务。
- **文件**：`api/main.py`

### P1-4 注册 SafetyMiddleware
- **问题**：`SafetyMiddleware`（AI 安全围栏）已实现且默认关闭、能力层不可用时自动降级，但从未注册。
- **改动**：以最外层（最先执行）注册 `SafetyMiddleware`；设置 `ENABLE_AI_GUARDRAILS=true` 即生效。
  当前 `api_infra_capability` 不可用时自动降级为直通，不影响启动。
- **文件**：`api/main.py`

> 验证：`.venv/Scripts/python.exe -m pytest tests/agent_infra_access` → **116 passed**，
> 新增/更新用例覆盖 WS 鉴权、健康探针、缓存隔离。

---

## ✅ 本轮已实施（P2 + P3，2026-08-01）

### P2-1 RBAC 权限引擎接入 API 路由
- **改动**：新增 `api/deps.py`，提供 `verify_api_key` / `get_current_user` / `require_permission` /
  `require_admin` / `register_api_key_users`；`main.py` 的 `/api/messages`（写）、
  `/api/messages/{id}`（读）绑定 RBAC；`admin.py` 全体管理接口加 `require_admin`。
- **机制**：API Key 经 `API_KEY_ROLES` 映射为 `admin`/`user`/`viewer` 角色（未配置默认 admin，向后兼容）；
  角色权限由 `integration_manager` 的 RBAC 引擎解析，`ENABLE_AI_GUARDRAILS` 之类的细粒度策略可后续叠加。
- **收益**：把已有的 RBAC/风险引擎真正落地为可执行的鉴权，而非死代码。
- **文件**：`src/agent_infra_access/api/deps.py`、`api/main.py`、`api/admin.py`

### P2-2 限流跨副本共享
- **改动**：`middleware/rate_limit.py` 新增 `RedisRateLimiter`（基于 Redis 有序集合的滑动窗口，近似原子）；
  `RateLimitMiddleware` 按 `RATE_LIMIT_STORE` 在首次请求时懒加载后端（Redis/内存）。
- **收益**：`replicas:2` 下限流一致，防突发打垮后端；Redis 异常自动降级放行。
- **文件**：`src/agent_infra_access/middleware/rate_limit.py`、`config.py`

### P2-3 下游调用超时与熔断
- **改动**：新增 `routing/circuit_breaker.py`（`CircuitBreaker` 三态熔断 + `ResilientDownstream` 超时/熔断包装）；
  `lifespan` 按 `DOWNSTREAM_TIMEOUT_SECONDS` / `ENABLE_CIRCUIT_BREAKER` 包装 `MockDownstreamService`。
- **收益**：单点慢/故障依赖不拖垮整体，接入真实 LLM/工具前即具备韧性。
- **文件**：`src/agent_infra_access/routing/circuit_breaker.py`、`api/main.py`

### P2-4 结构化指标导出
- **改动**：新增 `middleware/metrics.py`（`MetricsRegistry` + `MetricsMiddleware` + Prometheus 文本渲染）；
  `main.py` 注册最外层指标中间件并暴露 `/metrics`（请求数、延迟直方图、限流、在途、WS 连接数）。
- **收益**：从"看日志定位"升级为"看面板预警"，可对接 HPA 与告警。
- **文件**：`src/agent_infra_access/middleware/metrics.py`、`api/main.py`

### P2-5 MessageStore 持久化
- **改动**：`session/store.py` 新增 `RedisMessageStore`；`lifespan` 在 `SESSION_STORE=redis` 时同时使用
  `RedisSessionStore` 与 `RedisMessageStore`，失败自动降级内存。
- **收益**：历史消息与会话一致地跨重启/副本保留。
- **文件**：`src/agent_infra_access/session/store.py`、`session/__init__.py`、`api/main.py`

### P3-1 配置收敛到 Settings
- **改动**：`config.py` 收敛新增开关：`API_KEY_ROLES`、`RATE_LIMIT_*`、`DOWNSTREAM_TIMEOUT_SECONDS`、
  `ENABLE_CIRCUIT_BREAKER`、`CIRCUIT_BREAKER_*`、`METRICS_ENABLED`、`GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS`，
  全部经 pydantic 校验；`operations-manual.md` §3.1 同步为权威表。
- **文件**：`src/agent_infra_access/config.py`、`docs/operations-manual.md`

### P3-2 WS 消息级安全围栏
- **改动**：`middleware/safety.py` 暴露 `check_inbound_safe`（懒加载管线、不可用降级放行）；
  `main.py` WS handler 在处理消息前对 `content` 做注入检测，违规则返回 `stream_error` 并跳过处理。
- **文件**：`src/agent_infra_access/middleware/safety.py`、`api/main.py`

### P3-3 优雅关闭
- **改动**：`metrics.in_flight` 计数 HTTP 与 WS 在途处理；`lifespan` 退出前等待在途归零（上限
  `GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS`），超时再强制终止，避免 HPA 缩容/发布丢在途请求。
- **文件**：`src/agent_infra_access/middleware/metrics.py`、`api/main.py`

### P3-4 文档同步
- **改动**：`README.md` 校正 API 端点（`/api/messages`、`/ws/messages/{id}`、`/metrics`、探针）、
  新增 RBAC/Redis/限流/超时/熔断/指标配置说明；`operations-manual.md` 同步 §1/§3/§6/§8/§12.6。
- **文件**：`README.md`、`docs/operations-manual.md`

---

## 验证
- `tests/agent_infra_access`：**124 passed**（含新增 RBAC 分级、/metrics、熔断/超时用例）
- 全量 `tests`：**728 passed**
- 全部改动向后兼容：默认配置下行为不变（内存存储、进程内限流、SafetyMiddleware 默认关闭、`API_KEY_ROLES` 空时 Key 默认 admin）。

## 新增/变更文件清单
- 新增：`src/agent_infra_access/api/deps.py`、`src/agent_infra_access/routing/circuit_breaker.py`、
  `src/agent_infra_access/middleware/metrics.py`、`tests/agent_infra_access/test_resilience.py`
- 变更：`api/main.py`、`api/admin.py`、`config.py`、`middleware/rate_limit.py`、
  `middleware/safety.py`、`session/store.py`、`session/__init__.py`、`tests/agent_infra_access/test_api.py`
