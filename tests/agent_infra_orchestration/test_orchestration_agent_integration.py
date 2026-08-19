import json
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from agent_infra_access.models import Message, MessageRole
from agent_infra_orchestration.access_integration import OrchestrationService
from agent_infra_orchestration.coordinator.planner import TaskPlan, TaskPlanner, TaskStatus

# ============================================================
# OrchestrationService 测试
# ============================================================


@pytest.fixture
def test_session_id():
    return uuid4()


@pytest.fixture
def make_message():
    def _make(content: str, session_id=None, role=MessageRole.USER):
        return Message(
            session_id=session_id or uuid4(),
            role=role,
            content=content,
            metadata={}
        )
    return _make


class TestOrchestrationServiceDisabled:
    """Agent 层禁用时的向后兼容测试"""

    @pytest.mark.asyncio
    async def test_process_message_without_agent_layer(self, test_session_id, make_message):
        """禁用 Agent 层时，应使用简单工作流处理消息"""
        service = OrchestrationService(use_agent_layer=False)
        message = make_message("Hello", session_id=test_session_id)

        response = await service.process_message(
            message=message,
            agent_id="test_agent",
            metadata={}
        )

        assert response is not None
        assert response.session_id == test_session_id
        assert response.role == MessageRole.ASSISTANT
        assert "Orchestration Layer" in response.content
        assert response.metadata["agent_id"] == "test_agent"

    @pytest.mark.asyncio
    async def test_backward_compatible_with_original(self, test_session_id, make_message):
        """向后兼容：与原始 OrchestrationService 行为一致"""
        service = OrchestrationService(use_agent_layer=False)
        message = make_message("Test message for orchestration", session_id=test_session_id)

        response = await service.process_message(
            message=message,
            agent_id="test_agent",
            metadata={"test_key": "test_value"}
        )

        assert response.session_id == test_session_id
        assert response.role == MessageRole.ASSISTANT
        assert response.metadata["agent_id"] == "test_agent"
        assert response.metadata["test_key"] == "test_value"


class TestOrchestrationServiceAgentLayer:
    """Agent 层启用时的测试"""

    @pytest.mark.asyncio
    async def test_agent_layer_enabled_with_mock(self, test_session_id, make_message):
        """Agent 层启用时，通过 mock dispatcher 处理消息"""
        mock_result = MagicMock()
        mock_result.output = "Agent 处理结果"
        mock_result.error = None
        mock_result.task_id = "task_123"
        mock_result.duration_ms = 100

        with patch.object(
            OrchestrationService,
            '__init__',
            lambda self, **kwargs: _init_service_with_mock(self, mock_result, **kwargs),
        ):
            service = OrchestrationService(use_agent_layer=True)
            message = make_message("普通问题", session_id=test_session_id)

            response = await service.process_message(
                message=message,
                agent_id="general_agent",
                metadata={}
            )

            assert response.content == "Agent 处理结果"
            assert response.metadata["agent_type"] == "general"
            assert response.metadata["task_id"] == "task_123"

    @pytest.mark.asyncio
    async def test_fallback_to_workflow_on_agent_failure(self, test_session_id, make_message):
        """Agent 层处理失败时，应回退到简单工作流"""
        service = OrchestrationService(use_agent_layer=False)
        service._use_agent_layer = True
        service._dispatcher = MagicMock()
        service._dispatcher.dispatch = AsyncMock(side_effect=Exception("Agent 层异常"))

        message = make_message("普通问题", session_id=test_session_id)

        response = await service.process_message(
            message=message,
            agent_id="general_agent",
            metadata={}
        )

        assert "Orchestration Layer" in response.content
        assert response.session_id == test_session_id


class TestAgentTypeDetermination:
    """任务类型判断逻辑测试"""

    @pytest.fixture
    def service(self):
        return OrchestrationService(use_agent_layer=False)

    def test_research_agent_type_by_id(self, service, make_message):
        """通过 agent_id 判断为 RESEARCH 类型"""
        message = make_message("普通问题")
        agent_type = service._determine_agent_type("research_agent", message)
        assert agent_type.value == "research"

    def test_research_agent_type_by_content(self, service, make_message):
        """通过消息内容判断为 RESEARCH 类型"""
        message = make_message("帮我研究一下这个问题")
        agent_type = service._determine_agent_type("general", message)
        assert agent_type.value == "research"

    def test_code_agent_type_by_id(self, service, make_message):
        """通过 agent_id 判断为 CODE 类型"""
        message = make_message("普通问题")
        agent_type = service._determine_agent_type("code_agent", message)
        assert agent_type.value == "code"

    def test_code_agent_type_by_content(self, service, make_message):
        """通过消息内容判断为 CODE 类型"""
        message = make_message("帮我写一段代码")
        agent_type = service._determine_agent_type("general", message)
        assert agent_type.value == "code"

    def test_ops_agent_type_by_id(self, service, make_message):
        """通过 agent_id 判断为 OPS 类型"""
        message = make_message("普通问题")
        agent_type = service._determine_agent_type("ops_agent", message)
        assert agent_type.value == "ops"

    def test_ops_agent_type_by_content(self, service, make_message):
        """通过消息内容判断为 OPS 类型"""
        message = make_message("服务器运维问题")
        agent_type = service._determine_agent_type("general", message)
        assert agent_type.value == "ops"

    def test_data_agent_type_by_id(self, service, make_message):
        """通过 agent_id 判断为 DATA 类型"""
        message = make_message("普通问题")
        agent_type = service._determine_agent_type("data_agent", message)
        assert agent_type.value == "data"

    def test_data_agent_type_by_content(self, service, make_message):
        """通过消息内容判断为 DATA 类型"""
        message = make_message("数据分析需求")
        agent_type = service._determine_agent_type("general", message)
        assert agent_type.value == "data"

    def test_general_agent_type_default(self, service, make_message):
        """默认判断为 GENERAL 类型"""
        message = make_message("你好")
        agent_type = service._determine_agent_type("unknown", message)
        assert agent_type.value == "general"


class TestPBCWorkflowTrigger:
    """PBC 工作流触发逻辑测试"""

    @pytest.fixture
    def service(self):
        return OrchestrationService(use_agent_layer=False)

    def test_should_use_pbc_with_develop(self, service, make_message):
        """包含'开发'关键词应触发 PBC"""
        message = make_message("开发一个新功能")
        assert service._should_use_pbc("agent", message) is True

    def test_should_use_pbc_with_code(self, service, make_message):
        """包含'写代码'关键词应触发 PBC"""
        message = make_message("写代码实现功能")
        assert service._should_use_pbc("agent", message) is True

    def test_should_use_pbc_with_implement(self, service, make_message):
        """包含'implement'关键词应触发 PBC"""
        message = make_message("implement the feature")
        assert service._should_use_pbc("agent", message) is True

    def test_should_use_pbc_with_build(self, service, make_message):
        """包含'build'关键词应触发 PBC"""
        message = make_message("build a project")
        assert service._should_use_pbc("agent", message) is True

    def test_should_not_use_pbc_for_general(self, service, make_message):
        """普通问题不应触发 PBC"""
        message = make_message("你好，请帮我解答问题")
        assert service._should_use_pbc("agent", message) is False

    def test_should_not_use_pbc_for_research(self, service, make_message):
        """研究类问题不应触发 PBC"""
        message = make_message("研究一下市场趋势")
        assert service._should_use_pbc("agent", message) is False


# ============================================================
# TaskPlanner LLM 分解测试
# ============================================================


class TestTaskPlannerLLMDecomposition:
    """LLM 驱动的任务分解测试"""

    def test_init_without_llm_router(self):
        """不传 llm_router 时应正常初始化"""
        planner = TaskPlanner()
        assert planner._llm_router is None

    def test_init_with_llm_router(self):
        """传入 llm_router 时应保存引用"""
        mock_router = MagicMock()
        planner = TaskPlanner(llm_router=mock_router)
        assert planner._llm_router is mock_router

    @pytest.mark.asyncio
    async def test_decompose_with_llm_fallback_when_no_router(self):
        """无 LLM 路由器时应回退到硬编码分解"""
        planner = TaskPlanner(llm_router=None)
        plan = await planner.decompose_task_with_llm("Write a report on AI")

        assert plan is not None
        assert isinstance(plan, TaskPlan)
        assert "research" in plan.subtasks

    @pytest.mark.asyncio
    async def test_decompose_with_llm_success(self):
        """LLM 成功返回时应解析为 TaskPlan"""
        mock_router = MagicMock()
        mock_router.generate = AsyncMock(return_value=json.dumps({
            "subtasks": [
                {"id": "gather", "description": "收集数据", "dependencies": []},
                {"id": "analyze", "description": "分析数据", "dependencies": ["gather"]},
                {"id": "report", "description": "生成报告", "dependencies": ["analyze"]},
            ]
        }))

        planner = TaskPlanner(llm_router=mock_router)
        plan = await planner.decompose_task_with_llm("分析销售数据并生成报告")

        assert plan is not None
        assert len(plan.subtasks) == 3
        assert "gather" in plan.subtasks
        assert "analyze" in plan.subtasks
        assert "report" in plan.subtasks
        assert plan.subtasks["analyze"].dependencies == ["gather"]
        assert plan.subtasks["report"].dependencies == ["analyze"]
        assert "llm" in plan.id

    @pytest.mark.asyncio
    async def test_decompose_with_llm_markdown_wrapped(self):
        """LLM 返回被 markdown 代码块包裹时应正确解析"""
        llm_response = (
            '```json\n{"subtasks": [{"id": "step1", '
            '"description": "步骤1", "dependencies": []}]}\n```'
        )
        mock_router = MagicMock()
        mock_router.generate = AsyncMock(return_value=llm_response)

        planner = TaskPlanner(llm_router=mock_router)
        plan = await planner.decompose_task_with_llm("简单任务")

        assert plan is not None
        assert "step1" in plan.subtasks

    @pytest.mark.asyncio
    async def test_decompose_with_llm_empty_subtasks_fallback(self):
        """LLM 返回空子任务时应回退到硬编码分解"""
        mock_router = MagicMock()
        mock_router.generate = AsyncMock(return_value=json.dumps({"subtasks": []}))

        planner = TaskPlanner(llm_router=mock_router)
        plan = await planner.decompose_task_with_llm("未知任务")

        assert plan is not None
        assert len(plan.subtasks) > 0

    @pytest.mark.asyncio
    async def test_decompose_with_llm_invalid_json_fallback(self):
        """LLM 返回无效 JSON 时应回退到硬编码分解"""
        mock_router = MagicMock()
        mock_router.generate = AsyncMock(return_value="这不是有效的JSON")

        planner = TaskPlanner(llm_router=mock_router)
        plan = await planner.decompose_task_with_llm("未知任务")

        assert plan is not None
        assert isinstance(plan, TaskPlan)
        assert len(plan.subtasks) > 0

    @pytest.mark.asyncio
    async def test_decompose_with_llm_exception_fallback(self):
        """LLM 调用异常时应回退到硬编码分解"""
        mock_router = MagicMock()
        mock_router.generate = AsyncMock(side_effect=Exception("LLM 服务不可用"))

        planner = TaskPlanner(llm_router=mock_router)
        plan = await planner.decompose_task_with_llm("未知任务")

        assert plan is not None
        assert isinstance(plan, TaskPlan)

    @pytest.mark.asyncio
    async def test_decompose_with_llm_list_format(self):
        """LLM 返回列表格式时应正确解析"""
        mock_router = MagicMock()
        mock_router.generate = AsyncMock(return_value=json.dumps([
            {"id": "a", "description": "任务A", "dependencies": []},
            {"id": "b", "description": "任务B", "dependencies": ["a"]},
        ]))

        planner = TaskPlanner(llm_router=mock_router)
        plan = await planner.decompose_task_with_llm("两步任务")

        assert plan is not None
        assert len(plan.subtasks) == 2
        assert "a" in plan.subtasks
        assert "b" in plan.subtasks


class TestTaskPlannerExistingMethods:
    """确保现有方法仍然正常工作"""

    @pytest.fixture
    def planner(self):
        return TaskPlanner()

    def test_decompose_task_still_works(self, planner):
        """硬编码的 decompose_task 方法仍应正常工作"""
        plan = planner.decompose_task("Write a report on AI ethics")
        assert plan.description == "Write a report on AI ethics"
        assert len(plan.subtasks) == 4
        assert "research" in plan.subtasks

    @pytest.mark.asyncio
    async def test_execute_plan_still_works(self, planner):
        """execute_plan 方法仍应正常工作"""
        plan = planner.decompose_task("Write a report on AI ethics")
        executed_plan = await planner.execute_plan(plan.id)
        assert executed_plan.status == TaskStatus.COMPLETED

    @pytest.mark.asyncio
    async def test_execute_plan_not_found(self, planner):
        """不存在的 plan_id 应抛出 ValueError"""
        with pytest.raises(ValueError, match="Plan with id non_existent not found"):
            await planner.execute_plan("non_existent")


# ============================================================
# 辅助函数
# ============================================================


def _init_service_with_mock(self, mock_result, use_agent_layer=True):
    """初始化 OrchestrationService 并注入 mock dispatcher"""
    from agent_infra_orchestration.workflows.simple_linear import create_simple_linear_workflow

    self._use_agent_layer = use_agent_layer
    self._workflow = create_simple_linear_workflow().compile()
    self._dispatcher = MagicMock()
    self._dispatcher.dispatch = AsyncMock(return_value=mock_result)
    self._pbc_workflow = None
