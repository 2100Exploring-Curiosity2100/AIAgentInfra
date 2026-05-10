import pytest

from agent_infra_agent.models import (
    AgentConfig,
    AgentContext,
    AgentResult,
    AgentStatus,
    AgentType,
    PBCPlan,
    PBCTask,
    PBCTaskStatus,
    TaskDefinition,
)


class TestAgentType:
    """Agent 类型枚举测试"""

    def test_agent_types(self):
        assert AgentType.RESEARCH == "research"
        assert AgentType.CODE == "code"
        assert AgentType.OPS == "ops"
        assert AgentType.DATA == "data"
        assert AgentType.GENERAL == "general"

    def test_agent_type_values(self):
        values = [t.value for t in AgentType]
        assert "research" in values
        assert "code" in values
        assert "ops" in values
        assert "data" in values
        assert "general" in values


class TestAgentStatus:
    """Agent 状态枚举测试"""

    def test_agent_statuses(self):
        assert AgentStatus.IDLE == "idle"
        assert AgentStatus.RUNNING == "running"
        assert AgentStatus.WAITING == "waiting"
        assert AgentStatus.COMPLETED == "completed"
        assert AgentStatus.FAILED == "failed"


class TestPBCTaskStatus:
    """PBC 任务状态枚举测试"""

    def test_pbc_task_statuses(self):
        assert PBCTaskStatus.PLANNED == "planned"
        assert PBCTaskStatus.TESTING == "testing"
        assert PBCTaskStatus.BUILDING == "building"
        assert PBCTaskStatus.REVIEWING == "reviewing"
        assert PBCTaskStatus.FIXING == "fixing"
        assert PBCTaskStatus.COMPLETED == "completed"
        assert PBCTaskStatus.FAILED == "failed"


class TestAgentConfig:
    """Agent 配置模型测试"""

    def test_default_config(self):
        config = AgentConfig()
        assert config.agent_type == AgentType.GENERAL
        assert config.name == "Unnamed Agent"
        assert config.description == ""
        assert config.capabilities == []
        assert config.max_retries == 3
        assert config.timeout == 300
        assert config.metadata == {}

    def test_custom_config(self):
        config = AgentConfig(
            agent_type=AgentType.CODE,
            name="测试Agent",
            description="用于测试的Agent",
            capabilities=["code_gen", "review"],
            max_retries=5,
            timeout=600,
        )
        assert config.agent_type == AgentType.CODE
        assert config.name == "测试Agent"
        assert config.description == "用于测试的Agent"
        assert len(config.capabilities) == 2
        assert config.max_retries == 5
        assert config.timeout == 600

    def test_config_auto_id(self):
        config1 = AgentConfig()
        config2 = AgentConfig()
        assert config1.agent_id != config2.agent_id


class TestAgentContext:
    """Agent 上下文模型测试"""

    def test_context_creation(self):
        ctx = AgentContext(agent_id="agent-1", session_id="session-1")
        assert ctx.agent_id == "agent-1"
        assert ctx.session_id == "session-1"
        assert ctx.messages == []
        assert ctx.tools == []
        assert ctx.memory_ref is None
        assert ctx.metadata == {}

    def test_context_with_data(self):
        ctx = AgentContext(
            agent_id="agent-1",
            session_id="session-1",
            messages=[{"role": "user", "content": "hello"}],
            tools=["search", "calculator"],
            memory_ref="mem-001",
            metadata={"key": "value"},
        )
        assert len(ctx.messages) == 1
        assert len(ctx.tools) == 2
        assert ctx.memory_ref == "mem-001"
        assert ctx.metadata["key"] == "value"

    def test_context_isolation(self):
        """测试不同 Agent 实例的上下文隔离"""
        ctx1 = AgentContext(agent_id="agent-1", session_id="session-1")
        ctx2 = AgentContext(agent_id="agent-2", session_id="session-2")

        ctx1.messages.append({"role": "user", "content": "消息1"})
        ctx2.messages.append({"role": "user", "content": "消息2"})

        assert len(ctx1.messages) == 1
        assert len(ctx2.messages) == 1
        assert ctx1.messages[0]["content"] == "消息1"
        assert ctx2.messages[0]["content"] == "消息2"
        assert ctx1.agent_id != ctx2.agent_id

    def test_context_auto_id(self):
        ctx1 = AgentContext(agent_id="a", session_id="s")
        ctx2 = AgentContext(agent_id="a", session_id="s")
        assert ctx1.context_id != ctx2.context_id


class TestAgentResult:
    """Agent 执行结果模型测试"""

    def test_result_creation(self):
        result = AgentResult(agent_id="agent-1", task_id="task-1")
        assert result.agent_id == "agent-1"
        assert result.task_id == "task-1"
        assert result.status == AgentStatus.COMPLETED
        assert result.output is None
        assert result.error is None
        assert result.duration_ms == 0

    def test_result_with_error(self):
        result = AgentResult(
            agent_id="agent-1",
            task_id="task-1",
            status=AgentStatus.FAILED,
            error="执行出错",
            duration_ms=1500,
        )
        assert result.status == AgentStatus.FAILED
        assert result.error == "执行出错"
        assert result.duration_ms == 1500


class TestTaskDefinition:
    """任务定义模型测试"""

    def test_task_creation(self):
        task = TaskDefinition(description="测试任务")
        assert task.task_type == AgentType.GENERAL
        assert task.description == "测试任务"
        assert task.input_data is None
        assert task.dependencies == []
        assert task.priority == 0

    def test_task_with_data(self):
        task = TaskDefinition(
            task_type=AgentType.CODE,
            description="编写代码",
            input_data={"language": "python"},
            dependencies=["task-1"],
            priority=5,
        )
        assert task.task_type == AgentType.CODE
        assert task.input_data["language"] == "python"
        assert len(task.dependencies) == 1
        assert task.priority == 5


class TestPBCTask:
    """PBC 子任务模型测试"""

    def test_pbc_task_creation(self):
        task = PBCTask(description="实现功能")
        assert task.description == "实现功能"
        assert task.test_code is None
        assert task.impl_code is None
        assert task.review_result is None
        assert task.status == PBCTaskStatus.PLANNED

    def test_pbc_task_with_code(self):
        task = PBCTask(
            description="实现功能",
            test_code="def test_func(): pass",
            impl_code="def func(): pass",
            status=PBCTaskStatus.BUILDING,
        )
        assert task.test_code == "def test_func(): pass"
        assert task.impl_code == "def func(): pass"
        assert task.status == PBCTaskStatus.BUILDING


class TestPBCPlan:
    """PBC 计划模型测试"""

    def test_pbc_plan_creation(self):
        plan = PBCPlan(task_description="构建API")
        assert plan.task_description == "构建API"
        assert plan.subtasks == []
        assert plan.status == "planned"

    def test_pbc_plan_with_subtasks(self):
        subtasks = [
            PBCTask(description="步骤1"),
            PBCTask(description="步骤2"),
        ]
        plan = PBCPlan(task_description="构建API", subtasks=subtasks)
        assert len(plan.subtasks) == 2
