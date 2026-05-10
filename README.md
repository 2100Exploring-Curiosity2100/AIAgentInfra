# AIAgentInfra

<p align="center">
  <strong>企业级 AI Agent 基础设施平台</strong>
</p>

<p align="center">
  5 层解耦架构 · 持续跟踪三大开源框架前沿 · 开箱即用的企业级 Agent 解决方案
</p>

<p align="center">
  <a href="https://github.com/NousResearch/hermes-agent">HermesAgent v0.13.0</a> ·
  <a href="https://github.com/openclaw/openclaw">OpenClaw v2026.5</a> ·
  <a href="https://github.com/langchain-ai/deepagents">DeepAgents v0.4</a>
</p>

---

## 项目简介

AIAgentInfra 是一个企业级 AI Agent 基础设施平台，通过 5 层解耦架构实现了从多渠道接入、任务编排、智能代理、能力扩展到基础设施的完整技术栈。平台持续跟踪并融合 **HermesAgent**、**OpenClaw**、**DeepAgents** 三大开源前沿框架的最新特性，提供开箱即用的 Kanban 多代理协作、目标锁定、主动记忆、可插拔沙箱、渠道白名单等企业级能力。

**当前版本**：v0.2.0 — 引入三大框架 2026年5月最新更新

## 架构设计

```
┌──────────────────────────────────────────────────────────────────┐
│                      Access Layer（接入层）                        │
│  多渠道适配 · 智能路由 · 会话管理 · 渠道白名单 · 对话摘要 · 插件系统    │
├──────────────────────────────────────────────────────────────────┤
│                  Orchestration Layer（编排层）                      │
│  任务规划 · LangGraph 工作流 · 检查点 · 可观测性                      │
├──────────────────────────────────────────────────────────────────┤
│                      Agent Layer（代理层）                         │
│  HermesAgent · Kanban 多代理协作 · /goal 目标锁定 · PBC 工作流      │
│  自我进化引擎 · 子代理调度 · Provider 插件化                         │
├──────────────────────────────────────────────────────────────────┤
│                   Capability Layer（能力层）                        │
│  主动记忆(Active Memory) · 三层记忆 · RAG 管线 · MCP 工具 · 技能市场   │
├──────────────────────────────────────────────────────────────────┤
│                Infrastructure Layer（基础设施层）                    │
│  LLM 路由(插件化) · 可插拔沙箱(Modal/Daytona/Runloop/Docker)          │
│  多向量数据库 · 存储引擎 · 计算配额                                    │
└──────────────────────────────────────────────────────────────────┘
```

## 核心特性

### 接入与安全
- **多渠道接入**：支持 Slack、Discord、钉钉、飞书、企业微信、Web Portal、REST API、CLI 等渠道
- **渠道白名单**（OpenClaw）：按渠道/聊天室/用户粒度控制消息来源，拒绝未授权的交互
- **智能路由**：基于规则的路由引擎，支持消息分发和下游服务编排
- **对话摘要**（DeepAgents）：上下文溢出前自动压缩对话历史，保留关键信息

### 代理与协作
- **HermesAgent**：融合自我进化能力的智能代理，闭环学习 + 技能提炼 + 会话搜索
- **Kanban 多代理协作**（HermesAgent v0.13.0）：心跳检测、僵尸回收、幻觉恢复、每任务重试预算
- **/goal 目标锁定**（HermesAgent v0.13.0）：Ralph Loop 跨轮次锁定目标，防止代理偏离
- **PBC 工作流**：Plan-Build-Check 迭代开发工作流，基于 LangGraph 状态图实现
- **自我进化引擎**：经验记录、学习循环、技能精炼（DSPy+GEPA）、用户建模

### 记忆与认知
- **Active Memory 主动记忆**（OpenClaw v2026.4.10）：每轮对话前主动检索相关记忆，自动注入上下文
- **三层记忆系统**：短期记忆、情景记忆、语义记忆，自动路由存储与检索

### 工具与沙箱
- **可插拔沙箱**（DeepAgents v0.4）：支持 Modal、Daytona、Runloop、Docker 四种后端，安全执行代码
- **MCP 工具适配**：支持 MCP 协议工具接入，内置代码执行、文件操作、HTTP 请求、搜索等工具
- **Provider 插件化**（HermesAgent v0.13.0）：第三方 LLM Provider 通过插件接入，无需修改核心

### 基础设施
- **LLM 路由**：支持 OpenAI、Anthropic、本地模型，轮询/延迟优先/故障回退策略
- **多向量数据库**：支持 Milvus、Qdrant、Elasticsearch、内存向量库
- **RAG 管线**：文档分块、嵌入生成、向量检索的完整检索增强生成管线
- **Docker 沙箱**（默认）：安全的代码执行环境，计算配额管理
- **RBAC 权限** + **风险评估引擎**
- **可观测性**：OpenTelemetry 链路追踪 + Prometheus 指标 + Grafana + ELK

## 三大框架最新特性追踪

| 框架 | 最新版本 | 关键特性 | 集成状态 |
|------|----------|----------|----------|
| **HermesAgent** | v0.13.0 (2026.5.7) | Kanban 多代理、/goal、Provider 插件化、Checkpoints v2 | ✅ 已集成 |
| **OpenClaw** | v2026.5.9-beta.1 | Active Memory、渠道白名单、iMessage、/steer | ✅ 已集成 |
| **DeepAgents** | v0.4 | 可插拔沙箱(Modal/Daytona/Runloop)、对话摘要、可插拔后端 | ✅ 已集成 |

## 项目结构

```
AIAgentInfra/
├── main.py                          # 应用入口
├── pyproject.toml                   # 项目配置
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
    │   │   ├── summarization.py     # ★ 对话历史智能摘要 (DeepAgents v0.4)
    │   │   └── ...                  # 限流/缓存/错误处理
    │   ├── permission/              # 权限控制
    │   │   ├── allowlist.py         # ★ 渠道白名单守卫 (OpenClaw)
    │   │   └── ...                  # RBAC/风险评估
    │   ├── plugins/                 # 插件系统
    │   ├── routing/                 # 路由引擎
    │   ├── session/                 # 会话管理
    │   └── websocket/               # WebSocket 连接管理
    ├── agent_infra_orchestration/   # 编排层
    │   ├── coordinator/             # 任务规划器（DeepAgents 风格）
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
    │   ├── kanban/                  # ★ Kanban 多代理协作 (HermesAgent v0.13.0)
    │   │   └── __init__.py          # 看板管理/心跳/僵尸回收/幻觉检测
    │   ├── goal/                    # ★ 目标锁定机制 (HermesAgent /goal)
    │   │   └── __init__.py          # Ralph Loop/偏离检测/进度追踪
    │   ├── pbc/                     # PBC 工作流（Plan-Build-Check）
    │   │   ├── planner.py           # 计划器
    │   │   ├── builder.py           # 构建器
    │   │   ├── critic.py            # 审查器
    │   │   └── workflow.py          # LangGraph 状态图工作流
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
    │   ├── memory/                  # 记忆系统
    │   │   ├── active_memory.py     # ★ 主动记忆引擎 (OpenClaw Active Memory)
    │   │   ├── manager.py           # 记忆管理器
    │   │   ├── short_term.py        # 短期记忆
    │   │   ├── episodic.py          # 情景记忆
    │   │   └── semantic.py          # 语义记忆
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
    │   │   ├── clawhub.py           # ClawHub 技能市场
    │   │   └── local_manager.py     # 本地技能管理
    │   └── observability/           # 可观测性集成
    │       ├── prometheus_exporter.py  # Prometheus 指标导出
    │       ├── grafana_config.py       # Grafana 面板配置
    │       ├── elk_adapter.py          # ELK 日志适配
    │       └── tracing_backend.py      # 追踪后端
    └── agent_infra_infrastructure/  # 基础设施层
        ├── llm/                     # LLM 提供者与路由
        │   ├── router.py            # LLM 路由器（支持插件化 Provider）
        │   ├── plugins/             # ★ Provider 插件系统 (HermesAgent v0.13.0)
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
            ├── sandbox_backends.py  # ★ 可插拔沙箱后端 (DeepAgents v0.4)
            │                        #   Modal/Daytona/Runloop/Docker
            ├── docker_sandbox.py    # Docker 沙箱
            └── quota.py             # 计算配额
```

> ★ 标记为 v0.2.0 新增模块，对标三大框架最新版本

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

### 配置

在项目根目录创建 `.env` 文件：

```env
# 基础配置
LOG_LEVEL=INFO
SERVICE_NAME=agent-infra-access

# API 密钥
API_KEYS=["test-key-123","test-key-456"]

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

# 存储配置（可选）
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

```bash
# 发送消息
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -H "X-API-Key: test-key-123" \
  -d '{"message": "你好", "channel_type": "web_portal"}'

# WebSocket 流式对话
ws://localhost:8000/ws/chat/{session_id}
```

### 会话管理

```bash
# 获取会话列表
curl http://localhost:8000/api/sessions \
  -H "X-API-Key: test-key-123"

# 获取会话消息历史
curl http://localhost:8000/api/sessions/{session_id}/messages \
  -H "X-API-Key: test-key-123"
```

### 管理接口

```bash
# 健康检查
curl http://localhost:8000/health

# 管理面板
curl http://localhost:8000/admin/
```

## 技术栈

| 类别 | 技术 |
|------|------|
| Web 框架 | FastAPI + Uvicorn |
| 数据验证 | Pydantic v2 + Pydantic Settings |
| 工作流引擎 | LangGraph |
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
| **HermesAgent** | 能自我成长的代理 | 自我进化引擎 + Kanban 多代理协作 + /goal 锁定 |
| **OpenClaw** | 全能型自主代理网关 | 多渠道接入 + Active Memory + 渠道白名单 |
| **DeepAgents** | batteries-included 代理底座 | PBC 工作流 + 可插拔沙箱 + 智能对话摘要 |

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