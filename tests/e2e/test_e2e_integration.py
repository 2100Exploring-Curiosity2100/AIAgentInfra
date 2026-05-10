# -*- coding: utf-8 -*-
"""端到端集成测试：验证各层之间的完整消息流和协作"""

import asyncio
import pytest
from uuid import uuid4

try:
    from agent_infra_access.models import Message, User, ChannelType, MessageRole, Session
    from agent_infra_access.routing.engine import RoutingEngine, DownstreamService
    from agent_infra_access.routing.rule_based_router import RuleBasedRouter, RoutingRule, RuleType
    from agent_infra_access.session.manager import SessionManager
    from agent_infra_access.session.message_store import InMemoryMessageStore
    from agent_infra_access.session.store import InMemorySessionStore
    from agent_infra_access.converters.web_portal import WebPortalMessage
    ACCESS_AVAILABLE = True
except ImportError:
    ACCESS_AVAILABLE = False

try:
    from agent_infra_orchestration.access_integration import OrchestrationService
    ORCHESTRATION_AVAILABLE = True
except ImportError:
    ORCHESTRATION_AVAILABLE = False

try:
    from agent_infra_agent.base import BaseAgent
    from agent_infra_agent.models import (
        AgentType, AgentConfig, AgentResult, AgentStatus,
        TaskDefinition, PBCTask, PBCTaskStatus, PBCPlan,
    )
    from agent_infra_agent.sub_agents.dispatcher import SubAgentDispatcher
    from agent_infra_agent.sub_agents.research import ResearchAgent
    from agent_infra_agent.sub_agents.code_agent import CodeAgent
    from agent_infra_agent.sub_agents.ops import OpsAgent
    from agent_infra_agent.sub_agents.data import DataAgent
    from agent_infra_agent.pbc.workflow import PBCWorkflow, PBCWorkflowState, create_pbc_workflow
    from agent_infra_agent.pbc.planner import Planner
    from agent_infra_agent.pbc.builder import Builder
    from agent_infra_agent.pbc.critic import Critic
    from agent_infra_agent.evolution.engine import EvolutionEngine
    from agent_infra_agent.evolution.experience_store import ExperienceStore
    from agent_infra_agent.evolution.learning_loop import LearningLoop
    from agent_infra_agent.evolution.skill_refiner import SkillRefiner
    from agent_infra_agent.config import AgentSettings
    AGENT_AVAILABLE = True
except ImportError:
    AGENT_AVAILABLE = False

try:
    from agent_infra_capability.rag.processor import DocumentProcessor
    from agent_infra_capability.rag.pipeline import EmbeddingPipeline
    from agent_infra_capability.rag.retriever import SemanticRetriever
    from agent_infra_capability.rag.injector import ContextInjector
    from agent_infra_capability.models import RAGDocument, RAGChunk, MemoryItem, MemoryType
    from agent_infra_capability.memory.manager import MemoryManager
    from agent_infra_capability.memory.short_term import ShortTermMemory
    from agent_infra_capability.memory.episodic import EpisodicMemory
    from agent_infra_capability.memory.semantic import SemanticMemory
    from agent_infra_capability.tools.registry import ToolRegistry
    from agent_infra_capability.tools.base import BaseTool
    from agent_infra_capability.tools.mcp_adapter import MCPToolAdapter, register_mcp_tool
    from agent_infra_capability.tools.builtin import (
        FileReadTool, FileWriteTool, HTTPRequestTool, CodeExecuteTool, SearchTool,
    )
    from agent_infra_capability.models import ToolParameter
    CAPABILITY_AVAILABLE = True
except ImportError:
    CAPABILITY_AVAILABLE = False

try:
    from agent_infra_infrastructure.llm.router import LLMRouter
    from agent_infra_infrastructure.llm.base import BaseLLMProvider
    from agent_infra_infrastructure.models import (
        LLMProviderConfig, LLMRouterConfig, VectorDBConfig, StorageConfig, ComputeConfig,
    )
    from agent_infra_infrastructure.vector_db.memory import InMemoryVectorStore
    from agent_infra_infrastructure.storage.manager import StorageManager
    from agent_infra_infrastructure.compute.quota import QuotaManager, ResourceQuota
    INFRA_AVAILABLE = True
except ImportError:
    INFRA_AVAILABLE = False


# ==================== 辅助类 ====================

class MockDownstreamService(DownstreamService):
    """模拟下游服务，记录收到的消息并返回响应"""

    def __init__(self):
        self.received_messages = []
        self.received_agent_ids = []

    async def process_message(self, message, agent_id, metadata):
        self.received_messages.append(message)
        self.received_agent_ids.append(agent_id)
        return Message(
            session_id=message.session_id,
            role=MessageRole.ASSISTANT,
            content=f"已处理: {message.content}",
            metadata={"agent_id": agent_id, **metadata},
        )


class MockLLMProvider(BaseLLMProvider):
    """模拟 LLM 提供者"""

    def __init__(self, provider_name="mock", model_name="mock-model"):
        super().__init__(provider_name=provider_name, model_name=model_name)

    async def generate(self, prompt, **kwargs):
        return f"[模拟生成] {prompt[:100]}"

    async def embed(self, text):
        dim = 64
        embedding = [0.0] * dim
        for ch in text:
            idx = ord(ch) % dim
            embedding[idx] += 1.0
        norm = (sum(x * x for x in embedding)) ** 0.5
        if norm > 0:
            embedding = [x / norm for x in embedding]
        return embedding


# ==================== 测试 1: 全链路消息流 ====================

@pytest.mark.skipif(
    not (ACCESS_AVAILABLE and ORCHESTRATION_AVAILABLE and AGENT_AVAILABLE),
    reason="Access/Orchestration/Agent 层不可用"
)
@pytest.mark.asyncio
async def test_full_chain_message_flow():
    """测试完整消息流：Access → Orchestration → Agent → Capability → Infrastructure"""
    # 构建路由规则
    router = RuleBasedRouter(default_agent_id="general_agent")
    router.add_rule(RoutingRule(
        rule_type=RuleType.CONTENT,
        condition="研究",
        agent_id="research_agent",
        priority=10,
    ))
    router.add_rule(RoutingRule(
        rule_type=RuleType.CONTENT,
        condition="代码",
        agent_id="code_agent",
        priority=10,
    ))
    router.add_rule(RoutingRule(
        rule_type=RuleType.CONTENT,
        condition="运维",
        agent_id="ops_agent",
        priority=10,
    ))
    router.add_rule(RoutingRule(
        rule_type=RuleType.CONTENT,
        condition="数据",
        agent_id="data_agent",
        priority=10,
    ))

    # 构建下游服务
    downstream = MockDownstreamService()

    # 构建会话管理
    session_store = InMemorySessionStore()
    session_manager = SessionManager(store=session_store)
    message_store = InMemoryMessageStore()

    # 创建路由引擎
    engine = RoutingEngine(
        router=router,
        downstream=downstream,
        session_manager=session_manager,
        message_store=message_store,
    )

    # 创建用户
    user = User(id="test_user_001", name="测试用户")

    # 测试不同类型的消息路由
    test_cases = [
        ("帮我研究一下AI发展趋势", "research_agent"),
        ("写一段代码实现排序算法", "code_agent"),
        ("检查服务器运维状态", "ops_agent"),
        ("分析一下数据报表", "data_agent"),
        ("你好，普通问题", "general_agent"),
    ]

    for content, expected_agent_id in test_cases:
        downstream.received_messages.clear()
        downstream.received_agent_ids.clear()

        channel_message = WebPortalMessage(content=content)
        response, session = await engine.process_channel_message(
            channel_type=ChannelType.WEB_PORTAL,
            channel_message=channel_message,
            user=user,
        )

        # 验证消息被路由到正确的 Agent
        assert downstream.received_agent_ids[0] == expected_agent_id, \
            f"消息 '{content}' 应路由到 {expected_agent_id}，实际路由到 {downstream.received_agent_ids[0]}"

        # 验证响应不为空
        assert response is not None

        # 验证会话被创建
        assert session is not None
        assert session.user.id == "test_user_001"


@pytest.mark.skipif(
    not (ACCESS_AVAILABLE and ORCHESTRATION_AVAILABLE and AGENT_AVAILABLE),
    reason="Access/Orchestration/Agent 层不可用"
)
@pytest.mark.asyncio
async def test_different_agent_types():
    """测试不同 Agent 类型（research, code, ops, data）的任务处理"""
    dispatcher = SubAgentDispatcher()

    agent_type_cases = [
        (AgentType.RESEARCH, "研究量子计算的应用前景"),
        (AgentType.CODE, "实现一个快速排序算法"),
        (AgentType.OPS, "检查服务器健康状态"),
        (AgentType.DATA, "分析销售数据趋势"),
    ]

    for agent_type, description in agent_type_cases:
        task = TaskDefinition(
            task_type=agent_type,
            description=description,
        )
        result = await dispatcher.dispatch(task)

        # 验证任务执行完成
        assert result.status == AgentStatus.COMPLETED, \
            f"Agent {agent_type.value} 任务应完成，实际状态: {result.status}"

        # 验证输出不为空
        assert result.output is not None, \
            f"Agent {agent_type.value} 应有输出"


# ==================== 测试 2: PBC 工作流端到端 ====================

@pytest.mark.skipif(not AGENT_AVAILABLE, reason="Agent 层不可用")
@pytest.mark.asyncio
async def test_pbc_workflow_end_to_end():
    """测试 PBC 工作流端到端：Planner → Builder → Critic 完整流程"""
    # 创建 PBC 工作流
    workflow = PBCWorkflow()
    task_description = "开发一个API接口"

    # 执行完整 PBC 工作流
    result = await workflow.execute(task_description)

    # 验证 Planner 分解了任务
    assert isinstance(result, PBCPlan)
    assert len(result.subtasks) > 0, "Planner 应分解出子任务"

    # 验证子任务包含测试代码和实现代码（Builder 工作结果）
    for subtask in result.subtasks:
        # 经过完整工作流后，子任务应有测试代码或实现代码
        assert subtask.test_code is not None or subtask.impl_code is not None, \
            f"子任务 '{subtask.description}' 应有测试代码或实现代码"

    # 验证工作流最终完成
    assert result.status == "completed", f"PBC 工作流应完成，实际状态: {result.status}"


@pytest.mark.skipif(not AGENT_AVAILABLE, reason="Agent 层不可用")
@pytest.mark.asyncio
async def test_pbc_planner_decomposes_task():
    """测试 Planner 能正确分解任务"""
    planner = Planner()

    # 测试 API 相关任务
    plan = await planner.plan("开发一个REST API接口")
    assert len(plan.subtasks) >= 2, "API 任务应分解为至少2个子任务"
    assert plan.status == "planned"

    # 测试数据相关任务
    plan_data = await planner.plan("数据分析处理")
    assert len(plan_data.subtasks) >= 2, "数据任务应分解为至少2个子任务"


@pytest.mark.skipif(not AGENT_AVAILABLE, reason="Agent 层不可用")
@pytest.mark.asyncio
async def test_pbc_builder_writes_tests_then_code():
    """测试 Builder 先写测试再写代码"""
    builder = Builder()

    subtask = PBCTask(description="实现用户认证功能")

    # 先写测试
    subtask_with_test = await builder.write_test(subtask)
    assert subtask_with_test.test_code is not None, "Builder 应生成测试代码"
    assert subtask_with_test.status == PBCTaskStatus.TESTING

    # 再写实现代码
    subtask_with_code = await builder.write_code(subtask_with_test)
    assert subtask_with_code.impl_code is not None, "Builder 应生成实现代码"
    assert subtask_with_code.status == PBCTaskStatus.BUILDING


@pytest.mark.skipif(not AGENT_AVAILABLE, reason="Agent 层不可用")
@pytest.mark.asyncio
async def test_pbc_critic_reviews_code():
    """测试 Critic 审查代码"""
    critic = Critic()

    subtask = PBCTask(
        description="实现排序算法",
        test_code="def test_sort():\n    assert True",
        impl_code="def sort():\n    pass",
    )

    # 审查代码
    review_result = await critic.review(subtask)
    assert "quality_score" in review_result, "审查结果应包含质量分数"
    assert "approved" in review_result, "审查结果应包含是否通过"
    assert isinstance(review_result["quality_score"], float)


# ==================== 测试 3: Evolution Engine 集成 ====================

@pytest.mark.skipif(not AGENT_AVAILABLE, reason="Agent 层不可用")
@pytest.mark.asyncio
async def test_evolution_engine_integration():
    """测试进化引擎集成：经验记录 → 学习循环 → 技能精炼"""
    settings = AgentSettings(EVOLUTION_LEARNING_INTERVAL=2)
    engine = EvolutionEngine(settings=settings)

    agent_id = "test_agent_001"

    # 模拟多次任务完成
    for i in range(5):
        task = {"task_type": "code", "description": f"任务 {i+1}"}
        result = {"status": "completed", "output": f"结果 {i+1}"}
        feedback = {"rating": 0.9, "comment": "执行良好"}
        await engine.on_task_complete(agent_id, task, result, feedback)

    # 验证经验被记录
    stats = await engine.get_evolution_stats()
    assert stats["tasks_completed"] == 5, f"应记录5次任务完成，实际: {stats['tasks_completed']}"

    # 验证学习循环被触发（EVOLUTION_LEARNING_INTERVAL=2，第2次和第4次触发）
    assert stats["lessons_learned"] >= 1, f"应至少触发1次学习，实际: {stats['lessons_learned']}"

    # 验证技能精炼被触发（需要3次以上成功任务）
    assert stats["skills_refined"] >= 1, f"应至少精炼1个技能，实际: {stats['skills_refined']}"


@pytest.mark.skipif(not AGENT_AVAILABLE, reason="Agent 层不可用")
@pytest.mark.asyncio
async def test_evolution_experience_recording():
    """测试经验记录功能"""
    store = ExperienceStore(max_experiences=100)

    agent_id = "test_agent_002"
    task = {"task_type": "research", "description": "研究任务"}
    result = {"status": "completed", "output": "研究结果"}
    feedback = {"rating": 0.85}

    await store.record(agent_id, task, result, feedback)

    experiences = await store.get_experiences(agent_id)
    assert len(experiences) == 1, "应记录1条经验"
    assert experiences[0]["task"]["task_type"] == "research"
    assert experiences[0]["result"]["status"] == "completed"


@pytest.mark.skipif(not AGENT_AVAILABLE, reason="Agent 层不可用")
@pytest.mark.asyncio
async def test_evolution_learning_loop():
    """测试学习循环提取教训"""
    store = ExperienceStore()
    learning_loop = LearningLoop(store)

    # 添加一些经验
    for i in range(5):
        await store.record(
            "agent_001",
            {"task_type": "code", "description": f"任务{i}"},
            {"status": "completed" if i < 3 else "failed"},
        )

    experiences = await store.get_experiences("agent_001")
    lessons = await learning_loop.analyze(experiences)

    assert "lessons" in lessons, "应返回教训列表"
    assert "summary" in lessons, "应返回分析摘要"
    assert len(lessons["lessons"]) > 0, "应提取出教训"


@pytest.mark.skipif(not AGENT_AVAILABLE, reason="Agent 层不可用")
@pytest.mark.asyncio
async def test_evolution_skill_refiner():
    """测试技能精炼器生成模板"""
    refiner = SkillRefiner()

    successful_tasks = [
        {"task_type": "code", "capabilities": ["python", "testing"]},
        {"task_type": "code", "capabilities": ["python", "debugging"]},
        {"task_type": "code", "capabilities": ["python"]},
    ]

    skill = await refiner.refine("agent_001", successful_tasks)
    assert skill.get("skill_id") is not None, "应生成技能ID"
    assert skill.get("refined") is True, "应标记为已精炼"

    # 注册技能
    await refiner.register_skill(skill)
    skills = refiner.list_skills()
    assert len(skills) >= 1, "应至少注册1个技能"


# ==================== 测试 4: RAG 增强对话 ====================

@pytest.mark.skipif(not CAPABILITY_AVAILABLE, reason="Capability 层不可用")
@pytest.mark.asyncio
async def test_rag_enhanced_conversation():
    """测试 RAG 增强对话端到端：文档处理 → 存储 → 检索 → 注入"""
    # 步骤1: 创建文档处理器并处理文档
    processor = DocumentProcessor()
    document = RAGDocument(
        content="人工智能（AI）是计算机科学的一个分支，致力于创建能够执行通常需要人类智能的任务的系统。"
                "机器学习是AI的一个子领域，它使系统能够从数据中学习和改进。"
                "深度学习是机器学习的一个子集，使用多层神经网络来处理复杂的模式识别任务。",
        metadata={"source": "AI百科", "author": "测试作者"},
    )

    chunks = processor.chunk_document(document, chunk_size=100, overlap=20)
    assert len(chunks) > 0, "文档应被分块"
    for chunk in chunks:
        assert chunk.document_id == document.id
        assert len(chunk.content) > 0

    # 步骤2: 通过 EmbeddingPipeline 存储到向量数据库
    pipeline = EmbeddingPipeline()
    embedded_chunks = await pipeline.process_and_store(chunks)
    assert len(embedded_chunks) == len(chunks), "所有块应被嵌入"

    # 步骤3: 使用语义检索器查找相关块
    retriever = SemanticRetriever(pipeline, top_k=3)
    results = await retriever.retrieve("什么是机器学习？")
    assert len(results) > 0, "应检索到相关文档块"

    # 步骤4: 使用上下文注入器格式化上下文
    injector = ContextInjector()
    enriched_query = injector.inject_context("什么是机器学习？", results)
    assert "参考上下文" in enriched_query, "应注入参考上下文"
    assert "什么是机器学习？" in enriched_query, "应保留原始查询"


@pytest.mark.skipif(not CAPABILITY_AVAILABLE, reason="Capability 层不可用")
@pytest.mark.asyncio
async def test_rag_document_processor():
    """测试文档处理器的分块和清洗功能"""
    processor = DocumentProcessor()

    # 测试文本清洗
    dirty_text = "  这是   一段  \n\n  包含  多余空白的  文本  "
    cleaned = processor.clean_text(dirty_text)
    assert "  " not in cleaned, "清洗后不应有连续空格"

    # 测试文档分块
    long_doc = RAGDocument(
        content="A" * 1000,
        metadata={"source": "test"},
    )
    chunks = processor.chunk_document(long_doc, chunk_size=200, overlap=50)
    assert len(chunks) > 1, "长文档应被分成多个块"

    # 测试元数据提取
    doc = RAGDocument(content="测试内容", metadata={"key": "value"})
    metadata = processor.extract_metadata(doc)
    assert "document_id" in metadata
    assert "content_length" in metadata


@pytest.mark.skipif(not CAPABILITY_AVAILABLE, reason="Capability 层不可用")
@pytest.mark.asyncio
async def test_rag_retriever_rerank():
    """测试语义检索器的重排序功能"""
    pipeline = EmbeddingPipeline()

    # 创建并存储一些文档块
    docs = [
        RAGChunk(document_id="doc1", content="Python是一种编程语言", metadata={"source": "编程"}),
        RAGChunk(document_id="doc2", content="Java是一种面向对象的编程语言", metadata={"source": "编程"}),
        RAGChunk(document_id="doc3", content="今天天气晴朗", metadata={"source": "天气"}),
    ]
    await pipeline.process_and_store(docs)

    retriever = SemanticRetriever(pipeline, top_k=3)

    # 检索编程相关内容
    results = await retriever.retrieve("编程语言")
    assert len(results) > 0, "应检索到结果"

    # 重排序
    reranked = await retriever.rerank("编程语言", results)
    assert len(reranked) == len(results), "重排序后数量应不变"


# ==================== 测试 5: 记忆系统集成 ====================

@pytest.mark.skipif(not CAPABILITY_AVAILABLE, reason="Capability 层不可用")
@pytest.mark.asyncio
async def test_memory_system_integration():
    """测试记忆系统集成：三层记忆存储、检索和自动路由"""
    manager = MemoryManager(
        short_term_max_items=100,
        episodic_ttl=86400,
        semantic_top_k=5,
    )

    # 在不同记忆层存储条目
    short_term_item = MemoryItem(
        content="当前会话的临时信息",
        memory_type=MemoryType.SHORT_TERM,
        metadata={"session_id": "session_001"},
    )
    await manager.store(short_term_item)

    episodic_item = MemoryItem(
        content="昨天发生的事件记录",
        memory_type=MemoryType.EPISODIC,
        metadata={"event_type": "daily"},
    )
    await manager.store(episodic_item)

    semantic_item = MemoryItem(
        content="Python是一种解释型编程语言",
        memory_type=MemoryType.SEMANTIC,
        metadata={"domain": "programming"},
    )
    await manager.store(semantic_item)

    # 跨层检索
    results = await manager.retrieve("编程语言", top_k=5)
    assert len(results) > 0, "跨层检索应有结果"

    # 获取完整上下文
    context = await manager.get_context("session_001")
    assert isinstance(context, dict), "上下文应为字典"
    assert MemoryType.SHORT_TERM.value in context
    assert MemoryType.EPISODIC.value in context
    assert MemoryType.SEMANTIC.value in context


@pytest.mark.skipif(not CAPABILITY_AVAILABLE, reason="Capability 层不可用")
@pytest.mark.asyncio
async def test_memory_auto_routing():
    """测试记忆自动路由到正确的层"""
    manager = MemoryManager()

    # 短期记忆路由
    short_item = MemoryItem(
        content="临时数据",
        memory_type=MemoryType.SHORT_TERM,
    )
    await manager.store(short_item)
    retrieved = await manager.short_term.retrieve(short_item.id)
    assert retrieved is not None, "短期记忆应能检索到"

    # 情景记忆路由
    epi_item = MemoryItem(
        content="事件记录",
        memory_type=MemoryType.EPISODIC,
    )
    await manager.store(epi_item)
    retrieved = await manager.episodic.retrieve(epi_item.id)
    assert retrieved is not None, "情景记忆应能检索到"

    # 语义记忆路由
    sem_item = MemoryItem(
        content="知识事实",
        memory_type=MemoryType.SEMANTIC,
    )
    await manager.store(sem_item)
    retrieved = await manager.semantic.retrieve(sem_item.id)
    assert retrieved is not None, "语义记忆应能检索到"


@pytest.mark.skipif(not CAPABILITY_AVAILABLE, reason="Capability 层不可用")
@pytest.mark.asyncio
async def test_memory_short_term_eviction():
    """测试短期记忆的淘汰机制"""
    memory = ShortTermMemory(max_items=3)

    for i in range(5):
        item = MemoryItem(content=f"条目 {i}", memory_type=MemoryType.SHORT_TERM)
        await memory.store(key=item.id, item=item)

    assert memory.size <= 3, f"短期记忆不应超过最大容量，实际: {memory.size}"


# ==================== 测试 6: 工具注册中心集成 ====================

@pytest.mark.skipif(not CAPABILITY_AVAILABLE, reason="Capability 层不可用")
@pytest.mark.asyncio
async def test_tool_registry_integration():
    """测试工具注册中心：注册内置工具、执行工具、MCP 适配器"""
    registry = ToolRegistry()

    # 注册内置工具
    registry.register(SearchTool())
    registry.register(FileReadTool())
    registry.register(FileWriteTool())
    registry.register(HTTPRequestTool())
    registry.register(CodeExecuteTool())

    # 验证工具已注册
    tool_names = registry.list()
    assert "search" in tool_names, "搜索工具应已注册"
    assert "file_read" in tool_names, "文件读取工具应已注册"
    assert "file_write" in tool_names, "文件写入工具应已注册"
    assert "http_request" in tool_names, "HTTP请求工具应已注册"
    assert "code_execute" in tool_names, "代码执行工具应已注册"

    # 执行搜索工具
    search_result = await registry.execute("search", query="AI技术", top_k=3)
    assert search_result is not None
    assert "results" in search_result

    # 执行代码执行工具
    code_result = await registry.execute("code_execute", code="result = 1 + 1")
    assert code_result is not None


@pytest.mark.skipif(not CAPABILITY_AVAILABLE, reason="Capability 层不可用")
@pytest.mark.asyncio
async def test_tool_registry_mcp_adapter():
    """测试 MCP 适配器注册"""
    registry = ToolRegistry()

    # 通过 MCP 适配器注册工具
    mcp_tool = register_mcp_tool({
        "name": "mcp_weather",
        "description": "查询天气信息",
        "parameters": [
            {"name": "city", "type": "str", "description": "城市名称", "required": True},
        ],
    })

    registry.register(mcp_tool)

    # 验证 MCP 工具已注册
    assert "mcp_weather" in registry.list(), "MCP工具应已注册"

    # 执行 MCP 工具
    result = await registry.execute("mcp_weather", city="北京")
    assert result is not None
    assert result.get("tool") == "mcp_weather"


@pytest.mark.skipif(not CAPABILITY_AVAILABLE, reason="Capability 层不可用")
@pytest.mark.asyncio
async def test_tool_registry_definitions():
    """测试工具定义列表"""
    registry = ToolRegistry()
    registry.register(SearchTool())
    registry.register(FileReadTool())

    definitions = registry.list_definitions()
    assert len(definitions) == 2, "应有2个工具定义"
    assert all("name" in d for d in definitions), "每个定义应有name字段"


# ==================== 测试 7: 基础设施层集成 ====================

@pytest.mark.skipif(not INFRA_AVAILABLE, reason="Infrastructure 层不可用")
@pytest.mark.asyncio
async def test_llm_router_with_mock_providers():
    """测试 LLM Router 与模拟提供者"""
    # 创建模拟提供者配置
    config = LLMRouterConfig(
        default_provider="mock-primary",
        providers=[
            LLMProviderConfig(
                provider_name="mock-primary",
                model_name="mock-model-v1",
                metadata={"type": "openai"},
            ),
            LLMProviderConfig(
                provider_name="mock-fallback",
                model_name="mock-model-v2",
                metadata={"type": "anthropic"},
            ),
        ],
        fallback_provider="mock-fallback",
        routing_strategy="round_robin",
    )

    router = LLMRouter(config)

    # 测试生成
    result = await router.generate("测试提示")
    assert result is not None, "LLM Router 应返回生成结果"

    # 测试嵌入
    embedding = await router.embed("测试文本")
    assert len(embedding) > 0, "应返回嵌入向量"


@pytest.mark.skipif(not INFRA_AVAILABLE, reason="Infrastructure 层不可用")
@pytest.mark.asyncio
async def test_in_memory_vector_store_operations():
    """测试 InMemoryVectorStore 操作"""
    store = InMemoryVectorStore(dimension=64)

    # 插入向量
    vec1 = [0.1] * 64
    vec2 = [0.2] * 64
    vec3 = [0.9] * 64

    await store.upsert("doc1", vec1, metadata={"title": "文档1"})
    await store.upsert("doc2", vec2, metadata={"title": "文档2"})
    await store.upsert("doc3", vec3, metadata={"title": "文档3"})

    # 搜索相似向量
    query_vec = [0.15] * 64
    results = await store.search(query_vec, top_k=2)
    assert len(results) == 2, "应返回2个结果"
    assert results[0].score >= results[1].score, "结果应按相似度降序排列"

    # 删除向量
    await store.delete(["doc1"])
    results_after_delete = await store.search(query_vec, top_k=5)
    assert all(r.id != "doc1" for r in results_after_delete), "删除后不应包含doc1"


@pytest.mark.skipif(not INFRA_AVAILABLE, reason="Infrastructure 层不可用")
@pytest.mark.asyncio
async def test_storage_manager_without_connections():
    """测试 StorageManager 在无连接时的优雅降级"""
    config = StorageConfig()
    manager = StorageManager(config)

    # 不调用 initialize()，测试无连接时的行为
    result = await manager.fetch_one("SELECT 1")
    assert result is None, "无连接时 fetch_one 应返回 None"

    results = await manager.fetch_all("SELECT 1")
    assert results == [], "无连接时 fetch_all 应返回空列表"

    cache_result = await manager.cache_get("test_key")
    assert cache_result is None, "无缓存时 cache_get 应返回 None"


@pytest.mark.skipif(not INFRA_AVAILABLE, reason="Infrastructure 层不可用")
@pytest.mark.asyncio
async def test_quota_manager():
    """测试资源配额管理器"""
    manager = QuotaManager()

    # 获取默认配额
    default = manager.get_quota("sandbox_001")
    assert default.cpu_limit == 1.0
    assert default.memory_limit == "512m"
    assert default.timeout == 60

    # 设置自定义配额
    custom_quota = ResourceQuota(cpu_limit=2.0, memory_limit="1g", timeout=120)
    manager.set_quota("sandbox_002", custom_quota)

    retrieved = manager.get_quota("sandbox_002")
    assert retrieved.cpu_limit == 2.0
    assert retrieved.memory_limit == "1g"
    assert retrieved.timeout == 120

    # 列出所有配额
    quotas = manager.list_quotas()
    assert "sandbox_002" in quotas

    # 移除配额
    manager.remove_quota("sandbox_002")
    assert "sandbox_002" not in manager.list_quotas()


# ==================== 跨层集成测试 ====================

@pytest.mark.skipif(
    not (ACCESS_AVAILABLE and AGENT_AVAILABLE and CAPABILITY_AVAILABLE),
    reason="多层依赖不可用"
)
@pytest.mark.asyncio
async def test_access_to_agent_with_tools():
    """测试 Access 层到 Agent 层的集成，Agent 使用工具"""
    # 创建工具注册中心并注册工具
    registry = ToolRegistry()
    registry.register(SearchTool())

    # 创建 Agent 调度器
    dispatcher = SubAgentDispatcher()

    # 创建研究任务
    task = TaskDefinition(
        task_type=AgentType.RESEARCH,
        description="研究人工智能发展趋势",
    )

    result = await dispatcher.dispatch(task)
    assert result.status == AgentStatus.COMPLETED
    assert result.output is not None

    # 验证工具可以独立执行
    search_result = await registry.execute("search", query="AI趋势")
    assert search_result["query"] == "AI趋势"


@pytest.mark.skipif(
    not (AGENT_AVAILABLE and CAPABILITY_AVAILABLE and INFRA_AVAILABLE),
    reason="多层依赖不可用"
)
@pytest.mark.asyncio
async def test_agent_with_rag_and_memory():
    """测试 Agent 层配合 RAG 和记忆系统的集成"""
    # 创建 RAG 管线
    pipeline = EmbeddingPipeline()
    doc = RAGDocument(
        content="深度学习是机器学习的一个子集，使用多层神经网络来处理复杂的模式识别任务。"
                "卷积神经网络（CNN）常用于图像处理，循环神经网络（RNN）常用于序列数据处理。",
        metadata={"source": "AI教程"},
    )
    processor = DocumentProcessor()
    chunks = processor.chunk_document(doc, chunk_size=100, overlap=20)
    await pipeline.process_and_store(chunks)

    # 创建记忆管理器
    memory_manager = MemoryManager()
    memory_item = MemoryItem(
        content="用户偏好使用Python进行AI开发",
        memory_type=MemoryType.SEMANTIC,
    )
    await memory_manager.store(memory_item)

    # 通过语义检索验证 RAG
    retriever = SemanticRetriever(pipeline, top_k=3)
    rag_results = await retriever.retrieve("深度学习")
    assert len(rag_results) > 0, "RAG 应检索到相关内容"

    # 通过记忆管理器验证记忆
    memory_results = await memory_manager.retrieve("Python")
    assert len(memory_results) > 0, "记忆系统应检索到相关内容"


@pytest.mark.skipif(
    not (AGENT_AVAILABLE and INFRA_AVAILABLE),
    reason="Agent/Infrastructure 层不可用"
)
@pytest.mark.asyncio
async def test_evolution_with_infrastructure():
    """测试进化引擎与基础设施层的集成"""
    # 创建进化引擎
    engine = EvolutionEngine()

    # 使用向量存储
    vector_store = InMemoryVectorStore(dimension=64)
    test_vector = [0.5] * 64
    await vector_store.upsert("exp_001", test_vector, metadata={"type": "experience"})

    # 搜索验证
    results = await vector_store.search(test_vector, top_k=1)
    assert len(results) == 1
    assert results[0].id == "exp_001"

    # 模拟进化引擎任务完成
    await engine.on_task_complete(
        "agent_infra_001",
        {"task_type": "code", "description": "实现功能"},
        {"status": "completed", "output": "成功"},
        {"rating": 0.9},
    )

    stats = await engine.get_evolution_stats()
    assert stats["tasks_completed"] == 1
