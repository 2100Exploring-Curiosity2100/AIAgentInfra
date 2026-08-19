# AIAgentInfra

<p align="center">
  <strong>企业级 AI Agent 基础设施平台</strong>
</p>

<p align="center">
  5 层解耦架构 · 持续跟踪三大开源框架前沿 · 开箱即用的企业级 Agent 解决方案
</p>

<p align="center">
  <a href="https://github.com/NousResearch/hermes-agent">HermesAgent v0.20.3</a> ·
  <a href="https://github.com/openclaw/openclaw">OpenClaw v2026.8.1-beta.2</a> ·
  <a href="https://github.com/langchain-ai/deepagents">DeepAgents v0.7.0</a> ·
  <a href="https://github.com/langchain-ai/langgraph">LangGraph v1.2.0</a>
</p>

---

## 项目简介

AIAgentInfra 是一个企业级 AI Agent 基础设施平台，通过 5 层解耦架构实现了从多渠道接入、任务编排、智能代理、能力扩展到基础设施的完整技术栈。平台持续跟踪并融合 **HermesAgent**、**OpenClaw**、**DeepAgents**、**LangGraph** 四大开源前沿框架的最新特性，提供开箱即用的 Kanban 多代理协作、目标锁定、主动记忆、可插拔沙箱、渠道白名单等企业级能力。

**上游版本基线**（截止 2026-08-18）：HermesAgent v0.20.3 · OpenClaw v2026.8.1-beta.2 · DeepAgents v0.7.0 · LangGraph v1.2.0

**当前版本**：v0.3.0 — 金融级升级：新增多 Agent 编排引擎（multi_agent）、确定性兜底层（deterministic）、AI 安全围栏（guardrails）、金融合规（compliance）与指标告警（alerts），LangGraph 正式升级 1.x（升级说明见 [docs/upgrade-guide.md](docs/upgrade-guide.md)）

## 架构设计

```
┌──────────────────────────────────────────────────────────────────┐
│                      Access Layer（接入层）                        │
│  多渠道适配 · 智能路由 · 会话管理 · 渠道白名单 · 对话摘要 · 插件系统    │
│  ★ rollout 灰度发布（FeatureFlag / CanaryController）             │
│  ☆ SafetyMiddleware 安全围栏中间件（默认关闭，v0.3.0）            │
├──────────────────────────────────────────────────────────────────┤
│                  Orchestration Layer（编排层）                      │
│  任务规划 · LangGraph 工作流 · 检查点 · 可观测性                      │
│  ☆ multi_agent 多 Agent 编排（协议/分发/状态协调/冲突消解）       │
├──────────────────────────────────────────────────────────────────┤
│                      Agent Layer（代理层）                         │
│  HermesAgent · Kanban 多代理协作 · /goal 目标锁定 · PBC 工作流      │
│  自我进化引擎 · 子代理调度 · Provider 插件化                         │
│  ★ runtime 运行时（AgentRuntime 生命周期/状态管理）                │
├──────────────────────────────────────────────────────────────────┤
│                   Capability Layer（能力层）                        │
│  主动记忆(Active Memory) · 三层记忆 · RAG 管线 · MCP 工具 · 技能市场   │
│  ★ memory_system 统一记忆（四层记忆 + 智能路由 + 记忆整合）        │
│  ★ skills 编排/演化（SkillChain / SkillDAG / 技能演化引擎）        │
│  ★ eval 评测体系（EvalRunner + 5 种内置评测器）                   │
│  ★ observability（Langfuse 追踪 + CostTracker 成本控制）          │
│  ☆ deterministic 确定性兜底（RuleEngine / MoneyAmount，v0.3.0）  │
│  ☆ guardrails 安全围栏（注入检测 / PII 脱敏 / 合规审查）          │
│  ☆ compliance 合规（审计哈希链 / 数据分级 / 模型风险）            │
│  ☆ alerts 指标告警（AlertManager 规则评估/去重/多渠道）          │
├──────────────────────────────────────────────────────────────────┤
│                Infrastructure Layer（基础设施层）                    │
│  LLM 路由(插件化) · 可插拔沙箱(Modal/Daytona/Runloop/Docker)          │
│  多向量数据库 · 存储引擎 · 计算配额                                    │
│  ★ graph_db 图数据库（Neo4j / NebulaGraph / 内存）                │
│  ★ llm_ops（成本感知选型 / A/B 实验 / 提示词版本）                 │
│  ★ compute 沙箱扩展（Cube 沙箱 + K8s 后端）                       │
└──────────────────────────────────────────────────────────────────┘
```

## 核心特性

### 接入与安全
- **多渠道接入**：支持 Slack、Discord、钉钉、飞书、企业微信、Web Portal、REST API、CLI 等渠道
- **渠道白名单**（OpenClaw）：按渠道/聊天室/用户粒度控制消息来源，拒绝未授权的交互
- **智能路由**：基于规则的路由引擎，支持消息分发和下游服务编排
- **对话摘要**（DeepAgents v0.7.0）：上下文溢出前自动压缩对话历史，保留关键信息；支持覆盖默认 SummarizationMiddleware 实例

### 代理与协作
- **HermesAgent**：融合自我进化能力的智能代理，闭环学习 + 技能提炼 + 会话搜索
- **Kanban 多代理协作**（HermesAgent v0.20.3）：心跳检测、僵尸回收、幻觉恢复、每任务重试预算
- **/goal 目标锁定**（HermesAgent v0.20.3）：Ralph Loop 跨轮次锁定目标，防止代理偏离；上游 v0.18.0 起支持完成契约与 pre_verify 自验证
- **PBC 工作流**：Plan-Build-Check 迭代开发工作流，基于 LangGraph 状态图实现
- **自我进化引擎**：经验记录、学习循环、技能精炼（DSPy+GEPA）、用户建模

### 记忆与认知
- **Active Memory 主动记忆**（OpenClaw v2026.8.1-beta.2）：每轮对话前主动检索相关记忆，自动注入上下文
- **三层记忆系统**：短期记忆、情景记忆、语义记忆，自动路由存储与检索

### 工具与沙箱
- **可插拔沙箱**（DeepAgents v0.7.0）：支持 Modal、Daytona、Runloop、Docker 四种后端，安全执行代码
- **MCP 工具适配**：支持 MCP 协议工具接入，内置代码执行、文件操作、HTTP 请求、搜索等工具
- **Provider 插件化**（HermesAgent v0.20.3）：第三方 LLM Provider 通过插件接入，无需修改核心

### 基础设施
- **LLM 路由**：支持 OpenAI、Anthropic、本地模型，轮询/延迟优先/故障回退策略
- **多向量数据库**：支持 Milvus、Qdrant、Elasticsearch、内存向量库
- **RAG 管线**：文档分块、嵌入生成、向量检索的完整检索增强生成管线
- **Docker 沙箱**（默认）：安全的代码执行环境，计算配额管理
- **RBAC 权限** + **风险评估引擎**
- **可观测性**：OpenTelemetry 链路追踪 + Prometheus 指标 + Grafana + ELK

### v0.2.0 新增能力
- **图数据库**（graph_db）：Neo4j / NebulaGraph / 内存三种后端，统一 `BaseGraphStore` 抽象 + 工厂创建，详见 [docs/graph-db.md](docs/graph-db.md)
- **统一记忆系统**（memory_system）：四层记忆（短期/情景/语义/图）+ 智能路由 + 记忆整合/遗忘策略，详见 [docs/memory-system.md](docs/memory-system.md)
- **技能编排与演化**（skills）：SkillChain 链式 / SkillDAG 并行编排、经验提炼自动沉淀候选技能、Nacos 团队级注册同步，详见 [docs/skills-orchestration.md](docs/skills-orchestration.md)
- **Langfuse 可观测 + 成本控制**（observability）：Langfuse v3 链路追踪（LangSmith 已弃用）+ CostTracker 预算控制，详见 [docs/llmops.md](docs/llmops.md)
- **LLMOps**（llm_ops）：成本感知模型选型（CostAwareSelector）、提示词版本管理、A/B 实验稳定分桶
- **评测体系**（eval）：EvalRunner 并发评测 + 精确匹配/关键词/延迟/成本/LLM 裁判五种内置评测器
- **AgentRuntime**（runtime）：Agent 生命周期与运行时状态管理
- **Cube/K8s 沙箱**（compute）：新增 Cube 沙箱与 Kubernetes 计算后端
- **灰度发布**（rollout）：FeatureFlag 百分比放量 + CanaryController 金丝雀评估/自动回滚
- **部署工程化**：多阶段 Dockerfile、docker-compose、K8s 清单（探针/HPA/金丝雀 Ingress）、GitHub Actions CI/CD

### v0.3.0 新增能力（金融级升级）
- **多 Agent 编排引擎**（multi_agent）：AgentMessage/AgentEnvelope 通信协议（7 种 MessageType）、TaskDispatcher 三策略分发 + 幂等去重 + DAG 并行、StateCoordinator 字段级版本号、三种冲突消解器，详见 [docs/multi-agent-orchestration.md](docs/multi-agent-orchestration.md)
- **确定性兜底层**（deterministic）：RuleEngine 九算子白名单规则引擎（deny 优先/决策链）、MoneyAmount Decimal 金额（禁 float）、DeterministicInterceptor pre/post 双层拦截
- **AI 安全围栏**（guardrails）：中英文越狱/注入检测、PII 脱敏（手机号/身份证/银行卡/邮箱）、合规审查，strict/moderate/permissive 三模式
- **金融合规**（compliance）：AuditLogger sha256 哈希链防篡改审计、四级数据分级 + RAG 准入、模型风险登记/用例审批，以上三模块详见 [docs/safety-and-compliance.md](docs/safety-and-compliance.md)
- **指标告警**（alerts）：AlertManager 规则评估 + 去重窗口 + 多渠道回调；配套 k8s/monitoring-alerts.yaml PrometheusRule（心跳/错误率/失败率/P95/内存）
- **LangGraph 1.x**：依赖收紧为 `>=1.0,<2.0`，新增 `checkpoint` extra（SQLite/Redis 真实持久化，未安装自动降级 InMemorySaver）
- **性能优化**：LLMRouter 可选限流 + 熔断、消息总线锁粒度收缩、EmbeddingCache（LRU+TTL）、pytest 性能基准（`@pytest.mark.perf`）

## 上游框架最新特性追踪

> 版本信息截止 2026-08-18，来源为各框架官方 Releases / Changelog。

| 框架 | 最新版本 | 关键特性 | 集成状态 |
|------|----------|----------|----------|
| **HermesAgent** | v0.20.3 (2026.8.16) | 实时语音对话、接地引用与事实核查、A2A v1.0 代理间协议、签名 Webhook、工具自恢复、上下文压缩大修 | ✅ 已集成（含 Kanban / /goal / Provider 插件化） |
| **OpenClaw** | v2026.8.1-beta.2 (2026.8.15) | 密钥出口主机绑定、GPT-5.6 Ultra 运行时切换、通道插件生命周期监控、SQLite 快照备份、配置实例隔离 | ✅ 已集成（含 Active Memory / 渠道白名单） |
| **DeepAgents** | v0.7.0 (2026.7.24) | 提示词精简（输入 token -65%）、中间件实例可覆盖、文件系统工具增强、CodeInterpreter（QuickJS）、异步子代理、多模态 read_file | ✅ 已集成（含可插拔沙箱 / 对话摘要） |
| **LangGraph** | v1.2.0 (2026.5.12) | DeltaChannel 增量检查点、每节点超时、节点级 error_handler、优雅关闭 RunControl、事件流 v3 协议 | ✅ 已集成（依赖 `>=1.2,<2.0`） |

### 上游新特性要点

**HermesAgent v0.14.0 → v0.20.3**
- **The Reach Release (v0.17.0)**：iMessage 免 Mac 中继、后台异步子代理 `delegate_task(background=true)`、Automation Blueprints 免 cron 调度、Skills Hub 重做
- **The Judgment Release (v0.18.0)**：Mixture-of-Agents 成为一等公民模型、代理自验证（`/goal` 完成契约 + pre_verify 钩子）、`/learn` 技能生成、`/journey` 记忆时间线、网关 scale-to-zero
- **The Quicksilver Release (v0.19.0)**：首 token 时间下降约 80%、推理实时流式、智能审批默认开启、Bitwarden/1Password 密源插件、交付义务账本（网关崩溃不丢回复）
- **The Herald Release (v0.20.0)**：实时语音对话（流式 TTS + 打断 + 唤醒词）、接地引用与事实核查技能、出方向签名 Webhook、A2A v1.0 代理间协议、工具自恢复迭代上限 90→500、上下文压缩大修

**OpenClaw v2026.6 → v2026.8.1-beta.2**
- 状态安全与恢复：隔离存储 + 崩溃可恢复快照、`openclaw backup sqlite` 快照备份、macOS 按命名实例隔离配置与钥匙串
- 持久通道投递：重启/崩溃不丢消息（Telegram / Slack 等），通道插件（IRC / Synology Chat / Google Chat）统一生命周期监控
- 会话回退与分支：消息级倒带 / 分叉；交互式 MCP 应用与仪表板
- 安全强化：共享存储密钥绑定精确 HTTPS 目标主机防明文外泄、插件非可信源安装需 `--force`、沙箱路由 + 可信 DNS
- 模型与运行时：GPT-5.6 Ultra（Sol/Terra/Luna）通过 `/model` 原子切换、llama.cpp / Gemma 本地推理

**DeepAgents v0.5.0 → v0.7.0**
- **v0.5.0**：异步子代理（后台任务）、多模态 `read_file`（PDF/音视频/图像）、后端协议支持二进制文件
- **v0.6.0**：CodeInterpreterMiddleware（QuickJS 运行时）、`stream_events` 支持 `version="v3"`、DeltaChannel（beta）降低检查点开销、Harness profiles 按模型自动套配置、ContextHubBackend
- **v0.7.0**：默认提示词精简（单轮输入 token 5395→1895，工具描述 -43%）、可覆盖默认中间件实例、文件系统工具增强（`delete`、覆盖写、工具白名单、read_file 分页、grep/glob 截断保护）、Bedrock/Fireworks 提示词缓存
- **破坏性变更**：TodoListMiddleware 改为按需开启、移除后端兼容层（须传具体 `BackendProtocol` 实例）、`ls/glob` 空结果与 `read_file` 行号输出格式变更

**LangGraph v1.1.0 → v1.2.0**
- **v1.1.0**：类型安全流式 `version="v2"`（StreamPart）、类型安全调用（GraphOutput）、Pydantic/dataclass 自动 coercion、修复含中断与子图的时间旅行，完全向后兼容
- **v1.2.0**：DeltaChannel（beta）仅存增量并支持快照频率、每节点 `timeout=`（硬/空闲超时）、节点级 `error_handler=` 补偿模式、优雅关闭（RunControl 排水 + 可恢复检查点）、事件流 v3 内容块协议

## 项目结构

```
AIAgentInfra/
├── main.py                          # 应用入口
├── pyproject.toml                   # 项目配置
├── Dockerfile                       # ★ 多阶段容器构建 (v0.2.0)
├── docker-compose.yml               # ★ 本地编排（app/redis/postgres + 可选 profile）
├── k8s/                             # ★ Kubernetes 部署清单（探针/HPA/金丝雀 Ingress）
├── .github/workflows/               # ★ CI/CD 流水线（ci.yml / cd.yml）
├── static/                          # 前端静态文件
├── docs/                            # 项目文档
├── tests/                           # 测试用例
│   ├── agent_infra_access/          # 接入层测试
│   ├── agent_infra_orchestration/   # 编排层测试
│   ├── agent_infra_agent/           # 代理层测试
│   ├── agent_infra_capability/      # 能力层测试
│   ├── agent_infra_infrastructure/  # 基础设施层测试
│   └── e2e/                         # 端到端集成测试
└── src/
    ├── agent_infra_access/          # 接入层
    │   ├── api/                     # FastAPI 应用与路由
    │   ├── bus/                     # 消息总线
    │   ├── channels/                # 渠道适配器（Slack/Discord/钉钉/飞书/企业微信）
    │   ├── cli/                     # 命令行接口
    │   ├── context/                 # 执行上下文与注入器
    │   ├── converters/              # 消息格式转换器
    │   ├── intent/                  # 意图分析器
    │   ├── middleware/              # 中间件
    │   │   ├── summarization.py     # ★ 对话历史智能摘要 (DeepAgents v0.7.0)
    │   │   └── ...                  # 限流/缓存/错误处理
    │   ├── permission/              # 权限控制
    │   │   ├── allowlist.py         # ★ 渠道白名单守卫 (OpenClaw)
    │   │   └── ...                  # RBAC/风险评估
    │   ├── plugins/                 # 插件系统
    │   ├── rollout/                 # ★ 灰度发布（FeatureFlag/Canary）
    │   ├── routing/                 # 路由引擎
    │   ├── session/                 # 会话管理
    │   └── websocket/               # WebSocket 连接管理
    ├── agent_infra_orchestration/   # 编排层
    │   ├── coordinator/             # 任务规划器（DeepAgents 风格）
    │   ├── multi_agent/             # ☆ 多 Agent 编排（协议/分发/协调/冲突消解，v0.3.0）
    │   ├── workflows/               # 工作流引擎（线性/条件/循环）
    │   ├── checkpoints/             # 检查点（Redis/SQLite）
    │   └── observability/           # 可观测性（指标/追踪）
    ├── agent_infra_agent/           # 代理层
    │   ├── base.py                  # Agent 基类
    │   ├── config.py                # Agent 配置（含 Kanban/Goal/沙箱/记忆）
    │   ├── models.py                # Agent 数据模型
    │   ├── registry.py              # Agent 注册表
    │   ├── evolution/               # 自我进化引擎
    │   │   ├── engine.py            # 进化引擎（协调学习/精炼/建模）
    │   │   ├── experience_store.py  # 经验存储
    │   │   ├── learning_loop.py     # 学习循环
    │   │   ├── skill_refiner.py     # 技能精炼 (DSPy+GEPA)
    │   │   ├── session_searcher.py  # 会话搜索
    │   │   ├── user_modeler.py      # 用户建模
    │   │   └── user_profile_store.py# 用户画像存储
    │   ├── kanban/                  # ★ Kanban 多代理协作 (HermesAgent v0.20.3)
    │   │   └── __init__.py          # 看板管理/心跳/僵尸回收/幻觉检测
    │   ├── goal/                    # ★ 目标锁定机制 (HermesAgent /goal)
    │   │   └── __init__.py          # Ralph Loop/偏离检测/进度追踪
    │   ├── pbc/                     # PBC 工作流（Plan-Build-Check）
    │   │   ├── planner.py           # 计划器
    │   │   ├── builder.py           # 构建器
    │   │   ├── critic.py            # 审查器
    │   │   └── workflow.py          # LangGraph 状态图工作流
    │   ├── runtime/                 # ★ AgentRuntime 运行时（生命周期/状态管理）
    │   └── sub_agents/              # 子代理
    │       ├── hermes_agent.py      # HermesAgent（集成 Kanban/Goal/ActiveMemory）
    │       ├── code_agent.py        # 代码代理
    │       ├── data.py              # 数据代理
    │       ├── research.py          # 研究代理
    │       ├── ops.py               # 运维代理
    │       └── dispatcher.py        # 子代理调度器
    ├── agent_infra_capability/      # 能力层
    │   ├── rag/                     # RAG 检索增强生成
    │   │   ├── pipeline.py          # 嵌入管线
    │   │   ├── processor.py         # 文档处理器
    │   │   ├── retriever.py         # 检索器
    │   │   └── injector.py          # RAG 注入器
    │   ├── memory/                  # 三层记忆系统
    │   │   ├── active_memory.py     # ★ 主动记忆引擎 (OpenClaw Active Memory)
    │   │   ├── manager.py           # 记忆管理器
    │   │   ├── short_term.py        # 短期记忆
    │   │   ├── episodic.py          # 情景记忆
    │   │   └── semantic.py          # 语义记忆
    │   ├── memory_system/           # ★ 统一记忆系统（四层记忆 + 智能路由 + 整合）
    │   ├── eval/                    # ★ 评测体系（EvalRunner + 内置评测器）
    │   ├── deterministic/           # ☆ 确定性兜底（规则引擎/Decimal 金额/双层拦截，v0.3.0）
    │   ├── guardrails/              # ☆ AI 安全围栏（注入检测/PII 脱敏/合规审查，v0.3.0）
    │   ├── compliance/              # ☆ 金融合规（审计哈希链/数据分级/模型风险，v0.3.0）
    │   ├── tools/                   # 工具系统
    │   │   ├── mcp_adapter.py       # MCP 协议适配器
    │   │   ├── registry.py          # 工具注册表
    │   │   └── builtin/             # 内置工具
    │   │       ├── code_exec.py     # 代码执行
    │   │       ├── file_ops.py      # 文件操作
    │   │       ├── http_request.py  # HTTP 请求
    │   │       └── search.py        # 搜索
    │   ├── skills/                  # 技能管理
    │   │   ├── registry.py          # 技能注册表
    │   │   ├── orchestrator.py      # ★ 技能编排（SkillChain/SkillDAG）
    │   │   ├── evolution.py         # ★ 技能演化引擎（经验提炼/晋升）
    │   │   ├── backends.py          # ★ 注册后端（Local/Nacos）
    │   │   ├── clawhub.py           # ClawHub 技能市场
    │   │   └── local_manager.py     # 本地技能管理
    │   └── observability/           # 可观测性集成
    │       ├── prometheus_exporter.py  # Prometheus 指标导出
    │       ├── grafana_config.py       # Grafana 面板配置
    │       ├── elk_adapter.py          # ELK 日志适配
    │       ├── cost_tracker.py         # ★ CostTracker 成本追踪与预算控制
    │       ├── alerts.py               # ☆ AlertManager 指标告警（v0.3.0）
    │       └── tracing_backend.py      # 追踪后端（★ Langfuse v3，LangSmith 已弃用）
    └── agent_infra_infrastructure/  # 基础设施层
        ├── graph_db/                # ★ 图数据库（Neo4j/NebulaGraph/内存）
        ├── llm_ops/                 # ★ LLMOps（成本选型/提示词版本/A/B 实验）
        ├── llm/                     # LLM 提供者与路由
        │   ├── router.py            # LLM 路由器（支持插件化 Provider）
        │   ├── plugins/             # ★ Provider 插件系统 (HermesAgent v0.20.3)
        │   │   ├── __init__.py      # ProviderProfile ABC + 插件注册表
        │   │   └── model_providers/ # 第三方 Provider 实现目录
        │   ├── openai_provider.py   # OpenAI 提供者
        │   ├── anthropic_provider.py# Anthropic 提供者
        │   └── local_provider.py    # 本地模型提供者
        ├── vector_db/               # 向量数据库
        │   ├── factory.py           # 向量库工厂
        │   ├── milvus_store.py      # Milvus 存储
        │   ├── qdrant_store.py      # Qdrant 存储
        │   ├── elasticsearch_store.py # Elasticsearch 存储
        │   └── memory.py            # 内存向量库
        ├── storage/                 # 存储引擎
        │   ├── manager.py           # 存储管理器
        │   ├── postgresql.py        # PostgreSQL 存储
        │   └── redis_cache.py       # Redis 缓存
        └── compute/                 # 计算资源
            ├── sandbox_backends.py  # ★ 可插拔沙箱后端 (DeepAgents v0.7.0)
            │                        #   Modal/Daytona/Runloop/Docker
            ├── cube_sandbox.py      # ★ Cube 沙箱 (v0.2.0)
            ├── k8s_backend.py       # ★ K8s 计算后端 (v0.2.0)
            ├── docker_sandbox.py    # Docker 沙箱
            └── quota.py             # 计算配额
```

> ★ 标记为 v0.2.0 新增模块（对标三大框架最新版本），☆ 标记为 v0.3.0 金融级升级新增模块

## 快速开始

### 环境要求

- Python >= 3.10
- Redis（可选，用于情景记忆和检查点）
- PostgreSQL（可选，用于持久化存储）
- Docker（可选，用于代码沙箱执行）
- Modal / Daytona / Runloop 账号（可选，用于远程沙箱）

### 安装

```bash
# 克隆项目
git clone https://gitee.com/the-sea-embraces-all-save/AIAgentInfra.git
cd AIAgentInfra

# 安装依赖（推荐使用 uv）
uv pip install -e .

# 或使用 pip
pip install -e .
```

按需安装可选能力（extras 对照表见 [docs/upgrade-guide.md](docs/upgrade-guide.md)）：

```bash
uv pip install -e ".[graph]"          # 图数据库（Neo4j/NebulaGraph 驱动）
uv pip install -e ".[observability]"  # Langfuse v3 链路追踪
uv pip install -e ".[skills]"         # Nacos 技能注册后端
uv pip install -e ".[k8s]"            # Kubernetes 计算后端
uv pip install -e ".[all]"            # 一次安装全部可选能力
```

### 配置

在项目根目录创建 `.env` 文件：

```env
# 基础配置
LOG_LEVEL=INFO
SERVICE_NAME=agent-infra-access

# API 密钥（必须用 JSON 数组；生产环境务必替换为独立密钥，禁用默认 test-key-*）
API_KEYS=["test-key-123","test-key-456"]

# API Key → 角色映射（可选，JSON 对象；不配置时所有 Key 默认拥有 admin 权限）
# 可选角色：admin（全权限）/ user（读写）/ viewer（只读）
# API_KEY_ROLES={"prod-key-1": ["admin"], "prod-key-2": ["viewer"]}

# 渠道配置（按需启用）
SLACK_BOT_TOKEN=your-slack-bot-token
DISCORD_BOT_TOKEN=your-discord-bot-token

# LLM 配置
OPENAI_API_KEY=your-openai-api-key
ANTHROPIC_API_KEY=your-anthropic-api-key

# Agent 配置 (v0.2.0 新增)
AGENT_KANBAN_ENABLED=true         # Kanban 多代理协作
AGENT_GOAL_ENABLED=true           # 目标锁定机制
AGENT_ACTIVE_MEMORY_ENABLED=true   # 主动记忆
AGENT_SANDBOX_BACKEND=docker       # 沙箱后端: docker/modal/daytona/runloop
AGENT_ALLOWLIST_ENABLED=true       # 渠道白名单

# 会话/消息持久化（可选；配置后多副本共享、重启不丢）
# SESSION_STORE=memory            # memory（默认，单副本）| redis（多副本共享）
# REDIS_URL=redis://localhost:6379
# SESSION_TTL=86400              # 会话/消息 TTL（秒），留空表示不过期

# 限流（可选；RATE_LIMIT_STORE=redis 时多副本共享，需 REDIS_URL）
# RATE_LIMIT_STORE=memory        # memory（默认）| redis
# RATE_LIMIT_MAX_REQUESTS=100
# RATE_LIMIT_WINDOW_SECONDS=60

# 下游调用韧性（可选）
# DOWNSTREAM_TIMEOUT_SECONDS=30  # 下游（LLM/工具）单次调用超时
# ENABLE_CIRCUIT_BREAKER=false   # 熔断：下游连续失败达阈值后自动熔断
# CIRCUIT_BREAKER_FAILURE_THRESHOLD=5
# CIRCUIT_BREAKER_RECOVERY_SECONDS=30

# 可观测与运维
# METRICS_ENABLED=true           # 暴露 /metrics（Prometheus 格式）
# GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS=30  # 缩容/发布时等待在途请求完成的上限

# 存储配置（可选，由下游模块按需在自身读取）
REDIS_URL=redis://localhost:6379
POSTGRES_URL=postgresql://user:pass@localhost:5432/agentinfra

# 向量数据库（可选）
VECTOR_STORE_URL=http://localhost:19530
```

### 启动服务

```bash
# 启动 API 服务
python main.py
```

服务启动后访问：
- API 文档：http://localhost:8000/docs
- Web Portal：http://localhost:8000/

## API 接口

### 消息处理

> 鉴权：所有 `/api/*` 与 `/ws/*` 接口均需 `X-API-Key` 头；缺失或错误返回 `401` / WS `1008`。
> 授权：基于 RBAC，Key 可经 `API_KEY_ROLES` 映射为 `admin`/`user`/`viewer` 角色（默认 admin）。

```bash
# 发送消息（POST /api/messages）
curl -X POST http://localhost:8000/api/messages \
  -H "Content-Type: application/json" \
  -H "X-API-Key: test-key-123" \
  -d '{"content": "你好"}'

# WebSocket 流式对话
ws://localhost:8000/ws/messages/{session_id}
```

### 会话管理

```bash
# 获取会话消息历史（GET /api/messages/{session_id}）
curl http://localhost:8000/api/messages/{session_id} \
  -H "X-API-Key: test-key-123"
```

### 管理接口

```bash
# 健康检查（兼容旧探针）
curl http://localhost:8000/health

# 存活探针 / 就绪探针（推荐 K8s 使用）
curl http://localhost:8000/health/live
curl http://localhost:8000/health/ready

# Prometheus 指标（请求数 / 延迟直方图 / 限流 / 在途请求 / WS 连接数）
curl http://localhost:8000/metrics

# 管理面板（需 admin 权限）
curl http://localhost:8000/api/agents -H "X-API-Key: test-key-123"
```

> ⚠️ 多副本（`replicas: 2+`）部署时，必须将 `SESSION_STORE=redis` 与 `REDIS_URL` 配置好，
> 否则各副本会话/消息彼此独立、Pod 重启即丢；同时建议将 `RATE_LIMIT_STORE=redis` 以共享限流。

## 技术栈

| 类别 | 技术 |
|------|------|
| Web 框架 | FastAPI + Uvicorn |
| 数据验证 | Pydantic v2 + Pydantic Settings |
| 工作流引擎 | LangGraph 1.2.x |
| LLM 集成 | LangChain + OpenAI + Anthropic |
| 远程沙箱 | Modal / Daytona / Runloop |
| 可观测性 | OpenTelemetry + Prometheus + Grafana + ELK |
| 缓存 | Redis |
| 数据库 | PostgreSQL |
| 向量数据库 | Milvus / Qdrant / Elasticsearch |
| 容器化 | Docker |
| 日志 | structlog |
| CLI | Click + Rich |

## 设计理念

本项目融合了三大前沿框架的核心设计哲学：

| 框架 | 核心理念 | AIAgentInfra 采用 |
|------|----------|-------------------|
| **HermesAgent** v0.20.3 | 能自我成长的代理 | 自我进化引擎 + Kanban 多代理协作 + /goal 锁定 |
| **OpenClaw** v2026.8.1-beta.2 | 全能型自主代理网关 | 多渠道接入 + Active Memory + 渠道白名单 |
| **DeepAgents** v0.7.0 | batteries-included 代理底座 | PBC 工作流 + 可插拔沙箱 + 智能对话摘要 |
| **LangGraph** v1.2.0 | 有状态图式编排 | 工作流状态图 + 检查点持久化 + 节点级容错 |

## 开发

```bash
# 安装开发依赖
uv pip install -e ".[dev]"

# 运行测试
pytest

# 代码格式化
ruff format .

# 代码检查
ruff check .

# 类型检查
mypy src/
```

## 许可证

本项目基于 LICENSE 文件中指定的许可证发布。