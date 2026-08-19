"""SubAgentDispatcher 委派深度超限拒绝单测（O10 / O14 核心单测）。"""

from agent_infra_agent.config import AgentSettings
from agent_infra_agent.models import TaskDefinition
from agent_infra_agent.sub_agents.dispatcher import SubAgentDispatcher


def _make_task() -> TaskDefinition:
    return TaskDefinition(description="测试任务", metadata={"session_id": "s"})


async def test_depth_over_limit_rejected():
    """委派深度超过配置上限时，dispatch 应拒绝并返回 failed，且不执行子 agent"""
    settings = AgentSettings()
    settings.MAX_DISPATCH_DEPTH = 2
    dispatcher = SubAgentDispatcher(settings=settings)
    assert dispatcher._max_dispatch_depth == 2

    result = await dispatcher.dispatch(_make_task(), depth=3)
    assert result.status == "failed"
    assert "深度" in (result.error or "")


async def test_depth_at_limit_allowed():
    """深度等于上限时应被放行（不立即拒绝）"""
    settings = AgentSettings()
    settings.MAX_DISPATCH_DEPTH = 2
    dispatcher = SubAgentDispatcher(settings=settings)
    # 深度恰好等于上限，不触发超限拒绝（这里只验证不返回深度超限错误）
    result = await dispatcher.dispatch(_make_task(), depth=2)
    assert result.status != "failed" or "深度" not in (result.error or "")


def test_default_depth_configurable():
    """MAX_DISPATCH_DEPTH 可通过配置修改"""
    settings = AgentSettings()
    settings.MAX_DISPATCH_DEPTH = 5
    dispatcher = SubAgentDispatcher(settings=settings)
    assert dispatcher._max_dispatch_depth == 5
