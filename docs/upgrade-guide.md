# 升级指南

本文说明历次版本升级的注意事项、新增可选依赖（extras）以及
相关迁移要点，按版本分章：v0.2 → v0.3 见文末新增章节。

# v0.1 → v0.2

## 版本变更概览

v0.2.0 为**向后兼容**的功能版本，未删除 v0.1 的公开 API，可直接升级：

```bash
uv sync              # 按 uv.lock 安装
# 或安装全部可选能力
uv pip install -e ".[all]"
```

新增模块一览：

| 模块 | 位置 | 说明 |
|------|------|------|
| 图数据库抽象 | `agent_infra_infrastructure.graph_db` | Neo4j / NebulaGraph / 内存图存储 |
| 统一记忆系统 | `agent_infra_capability.memory_system` | 四层记忆 + 智能路由 + 记忆整合 |
| 技能编排/演化 | `agent_infra_capability.skills` | SkillChain / SkillDAG / 技能演化引擎 |
| 成本追踪 | `agent_infra_capability.observability` | CostTracker + Langfuse 追踪后端 |
| 评测体系 | `agent_infra_capability.eval` | EvalRunner + 内置评测器 |
| LLMOps | `agent_infra_infrastructure.llm_ops` | 成本感知选型 / A/B 实验 / 提示词版本 |
| 沙箱扩展 | `agent_infra_infrastructure.compute` | Cube 沙箱 + K8s 后端 |
| Agent 运行时 | `agent_infra_agent.runtime` | AgentRuntime 生命周期与状态管理 |
| 灰度发布 | `agent_infra_access.rollout` | FeatureFlagStore + CanaryController |

## 可选依赖（extras）对照表

核心依赖保持精简，重型客户端全部下沉为 extras，按需安装：

| Extra | 安装的依赖 | 解锁的功能模块 |
|-------|-----------|----------------|
| `graph` | `neo4j`、`nebula3-python` | `graph_db` 的 `Neo4jGraphStore` / `NebulaGraphStore`（`InMemoryGraphStore` 无需安装） |
| `observability` | `langfuse` | `observability` 的 `LangfuseBackend` 真实上报（未安装时自动降级内存追踪） |
| `skills` | `nacos-sdk-python` | `skills` 的 `NacosBackend` 技能注册后端（`LocalFileBackend` 无需安装） |
| `k8s` | `kubernetes` | `compute` 的 K8s 沙箱后端 |
| `checkpoint` | `langgraph-checkpoint-sqlite`、`langgraph-checkpoint-redis` | `checkpoints` 的真实 SQLite / Redis 持久化（未安装时自动降级 InMemorySaver） |
| `all` | 以上全部 | 全部可选能力 |

```bash
# 示例：按需组合
uv pip install -e ".[graph,observability]"
```

所有可选模块都做了**防御性降级**：未安装对应依赖时导入不报错，
运行时自动回退到内存实现或输出警告日志。

### LangGraph 版本策略

LangGraph 已**正式升级到 1.x**，依赖约束收紧为 `langgraph>=1.0.0,<2.0.0`
（此前为 `>=0.2.0`）。经全量回归验证，0.2 → 1.x 对本项目为**非破坏性升级**：

| API | 兼容性 | 说明 |
|-----|--------|------|
| `StateGraph` / `add_node` / `add_edge` / `add_conditional_edges` / `compile` | 无破坏 | 本项目 workflows 全部基于这些核心 API |
| `invoke` / `ainvoke` | 无破坏 | 调用签名与返回值不变 |
| `InMemorySaver` / `BaseCheckpointSaver` | 无破坏 | checkpoint 抽象保持稳定 |
| `create_react_agent` 等预构建组件 | 已废弃（迁移至 `langchain` 包） | 本项目未使用，无需迁移 |

> ⚠️ **安装层面的破坏性变更（务必留意）**：上表说明的是*代码 API*无破坏，
> 但依赖约束从 `>=0.2.0` 收紧为 `>=1.0.0,<2.0.0` 属于**安装层面的破坏性变更**。
> 下游项目若在自己的依赖中锁定了 `langgraph` 0.2.x（例如 `langgraph==0.2.*`
> 或间接依赖锁定），升级到 agent-infra 0.3.0 时会出现**依赖解析冲突**
> （pip/uv 报 ResolutionImpossible）。处置方式二选一：
>
> 1. **统一升级**：将下游及其相关依赖一并升级到 LangGraph 1.x（推荐，
>    本项目已验证核心 API 无破坏）；
> 2. **暂缓升级**：停留在 agent-infra 0.2.x，待下游完成 LangGraph 1.x
>    迁移后再升级。
>
> 升级前建议先执行 `uv pip install -e . --dry-run`（或 `uv lock --check`）
> 确认依赖可解析。

#### checkpoint 真实持久化（`checkpoint` extra）

```bash
# 安装 langgraph-checkpoint-sqlite + langgraph-checkpoint-redis
uv pip install -e ".[checkpoint]"
```

- 安装后 `create_checkpointer(backend="sqlite", db_path="ckpt.db")` 返回真实
  SQLite 持久化 saver（首次异步调用时惰性建立 aiosqlite 连接，仅支持异步方法，
  用完可调用 `aclose()` 释放连接）；`db_path=":memory:"` 仍使用 `InMemorySaver`。
- `create_checkpointer(backend="redis", url=..., namespace=...)` 返回 Redis saver，
  构造阶段不建立网络连接，`namespace` 通过 key 前缀实现隔离。
- 未安装该 extra 时自动降级为 `InMemorySaver` 并输出中文告警日志，
  接口行为与升级前完全一致。

## LangSmith → Langfuse 迁移

v0.2.0 起追踪后端推荐使用 Langfuse v3，`LangSmithBackend` 已标记
**Deprecated**（构造时触发 `DeprecationWarning`），将在后续版本移除。

迁移步骤：

```python
from agent_infra_capability.observability import create_tracing_backend

# 旧代码（已弃用）
backend = create_tracing_backend("langsmith", api_key="ls-xxx")

# 新代码（推荐）
backend = create_tracing_backend(
    "langfuse",
    public_key="pk-lf-xxx",
    secret_key="sk-lf-xxx",
    host="https://cloud.langfuse.com",  # 自部署时改为自己的地址
)
```

要点：

1. **接口不变**：两个后端都实现 `TracingBackend`（`start_trace` / `end_trace` /
   `log_event`），业务代码只需更换工厂参数。
2. **密钥体系不同**：Langfuse 使用 public_key + secret_key 双密钥，
   在 Langfuse 控制台的项目设置中创建。
3. **自动降级**：未安装 `langfuse` 依赖或未提供密钥时，`LangfuseBackend`
   自动降级为内存字典追踪，不影响功能测试。
4. **自部署**：`docker-compose.yml` 提供了 `observability` profile 的
   Langfuse 最简编排，生产环境请参考官方 compose。

## 部署相关变更

- 新增 `Dockerfile`（多阶段构建）与 `docker-compose.yml`（含 `graph` /
  `observability` profile），见 [deployment.md](deployment.md)。
- 新增 `k8s/` 清单（Deployment / Service / ConfigMap / HPA / Ingress 金丝雀）。
- 新增 GitHub Actions 工作流：`ci.yml`（lint + 测试）、`cd.yml`（镜像 + 金丝雀发布）。

# v0.2 → v0.3（金融级升级）

v0.3.0 为**向后兼容**的金融级功能版本：未删除、未改变 v0.2 的任何公开
API，新增能力**全部默认关闭或可选注入**，不使用时行为与 v0.2 完全一致，
可直接升级：

```bash
uv sync              # 按 uv.lock 安装
```

## 新增模块一览

| 模块 | 位置 | 说明 | 默认状态 |
|------|------|------|----------|
| 多 Agent 编排引擎 | `agent_infra_orchestration.multi_agent` | 通信协议（7 种 MessageType）/ 三策略分发 + 幂等 + DAG 并行 / 字段级版本号状态协调 / 三种冲突消解器 | 独立模块，按需使用 |
| 确定性兜底层 | `agent_infra_capability.deterministic` | RuleEngine 九算子白名单规则引擎 / MoneyAmount Decimal 金额 / DeterministicInterceptor pre/post 双层拦截 | 可选注入，默认不启用 |
| AI 安全围栏 | `agent_infra_capability.guardrails` | 中英文越狱/注入检测 / PII 脱敏 / 合规审查，strict/moderate/permissive 三模式 | 可选注入，默认不启用 |
| 金融合规 | `agent_infra_capability.compliance` | AuditLogger sha256 哈希链审计 / 四级数据分级 / 模型风险登记 | 独立模块，按需使用 |
| 指标告警 | `agent_infra_capability.observability`（alerts） | AlertManager 规则评估 + 去重窗口 + 多渠道回调 | 独立模块，按需使用 |
| 安全围栏中间件 | `agent_infra_access.middleware.SafetyMiddleware` | 入向注入检测挂到 FastAPI 请求链路 | 环境变量 `ENABLE_AI_GUARDRAILS` 控制，默认 false |

详细说明见 [multi-agent-orchestration.md](multi-agent-orchestration.md) 与
[safety-and-compliance.md](safety-and-compliance.md)。

## 无破坏性变更说明

- `OrchestrationService` 新增可选 `interceptor` / `guardrails` 构造参数，
  默认 `None` 时处理链路与 v0.2 完全一致；
- `SafetyMiddleware` 仅在 `ENABLE_AI_GUARDRAILS` 为真时启用，capability 层
  不可用时自动降级直通；
- LangGraph 1.x 升级与 checkpoint 真实持久化已在上文
  [LangGraph 版本策略](#langgraph-版本策略)说明，需要 SQLite / Redis
  持久化时安装 `checkpoint` extra：`uv pip install -e ".[checkpoint]"`，
  未安装时自动降级 `InMemorySaver`；
- LLMRouter 限流/熔断、EmbeddingCache 等性能优化均为可选参数，
  默认不改变原行为。

## 默认行为变更说明

### PBCWorkflow 的 recursion_limit 默认 150

`PBCWorkflow(recursion_limit=150)` 是 v0.3.0 **新增**的构造参数；经查证
（`git show` v0.2.0 的 `pbc/workflow.py`），v0.2.0 的 `execute()` 直接调用
`workflow.ainvoke(initial_state)` **未传入任何 config**，因此当时生效的是
LangGraph 的原生默认值 25。v0.3.0 将其显式提高到 150：

| 版本 | 生效的递归上限 | 来源 |
|------|----------------|------|
| v0.2.0 | 25 | LangGraph 原生默认值（未传 config）|
| v0.3.0 | 150 | `PBCWorkflow.__init__(recursion_limit=150)` |

提高原因：每个子任务最多经历 `write_test / write_code / review /
(fix + review) * 3 / complete` 约 10 个节点，25 的上限仅能支撑约 3 个子任务，
多子任务计划会在执行中途抛 `GraphRecursionError`。

影响面：该变更只**放宽**上限，不会让原本成功的工作流失败；但原本会在
25 步处快速失败的超长计划，现在会继续执行到最多 150 步（耗时与 LLM
调用成本相应上升）。如需恢复 v0.2.0 行为或自定义上限：

```python
from agent_infra_agent.pbc.workflow import PBCWorkflow

workflow = PBCWorkflow(recursion_limit=25)          # 与 v0.2.0 等效
workflow = PBCWorkflow(timeout_seconds=300.0)        # 另可叠加执行超时上限
```

## CI/CD 与监控变更

- `ci.yml`：新增 pip-audit 依赖漏洞扫描（仅告警不阻断）；测试步骤产出
  覆盖率报告并上传 artifact；
- `cd.yml`：金丝雀阶段新增指标检查占位步骤（将来接 Prometheus 错误率/P95
  判定与自动回滚）；
- 新增 `k8s/monitoring-alerts.yaml`：PrometheusRule 告警规则（心跳超时率/
  LLM 错误率/工作流失败率/P95 延迟/内存）。

