"""Context 模块测试用例"""
import pytest
from agent_infra_access.context.context import ExecutionContext, ContextData, ChannelType
from agent_infra_access.context.injector import ContextInjector


class TestExecutionContext:
    """测试执行上下文"""

    def test_create_context(self):
        """测试创建执行上下文"""
        ctx = ExecutionContext(
            session_id="session_001",
            channel_type=ChannelType.WEB_PORTAL,
            user_id="user_001",
            user_name="测试用户",
            user_roles=["admin"],
        )
        assert ctx.session_id == "session_001"
        assert ctx.channel_type == ChannelType.WEB_PORTAL
        assert ctx.user_id == "user_001"
        assert ctx.user_name == "测试用户"
        assert ctx.user_roles == ["admin"]

    def test_context_metadata(self):
        """测试上下文元数据操作"""
        ctx = ExecutionContext(
            session_id="session_001",
            channel_type=ChannelType.REST_API,
        )
        ctx.set_metadata("key1", "value1")
        ctx.set_metadata("key2", 123)
        
        assert ctx.get_metadata("key1") == "value1"
        assert ctx.get_metadata("key2") == 123
        assert ctx.get_metadata("nonexistent", "default") == "default"

    def test_tool_params(self):
        """测试工具参数操作"""
        ctx = ExecutionContext(
            session_id="session_001",
            channel_type=ChannelType.SLACK,
        )
        ctx.set_tool_params({"param1": "value1", "param2": 456})
        
        assert ctx.get_tool_param("param1") == "value1"
        assert ctx.get_tool_param("param2") == 456
        assert ctx.get_tool_param("nonexistent", "default") == "default"

    def test_execution_history(self):
        """测试执行历史记录"""
        ctx = ExecutionContext(
            session_id="session_001",
            channel_type=ChannelType.DISCORD,
        )
        ctx.record_execution("test_tool", {"input": "data"}, {"output": "result"})
        ctx.record_execution("test_tool2", {"input": "data2"}, {"output": "result2"})
        
        history = ctx.get_execution_history()
        assert len(history) == 2
        assert history[0]["tool_name"] == "test_tool"
        assert history[1]["tool_name"] == "test_tool2"

    def test_to_dict(self):
        """测试转换为字典"""
        ctx = ExecutionContext(
            session_id="session_001",
            channel_type=ChannelType.WEB_PORTAL,
            user_id="user_001",
        )
        ctx.set_metadata("custom_key", "custom_value")
        
        result = ctx.to_dict()
        assert result["session_id"] == "session_001"
        assert result["channel_type"] == "web_portal"
        assert result["user_id"] == "user_001"
        assert result["metadata"]["custom_key"] == "custom_value"

    def test_to_tool_context(self):
        """测试转换为工具上下文"""
        ctx = ExecutionContext(
            session_id="session_001",
            channel_type=ChannelType.REST_API,
            user_id="user_001",
            user_name="测试用户",
            user_roles=["admin", "user"],
        )
        ctx.set_tool_params({"tool_param": "value"})
        
        result = ctx.to_tool_context()
        assert result["session_id"] == "session_001"
        assert result["channel"] == "rest_api"
        assert result["user"]["id"] == "user_001"
        assert result["user"]["name"] == "测试用户"
        assert result["user"]["roles"] == ["admin", "user"]
        assert result["tool_params"]["tool_param"] == "value"


class TestContextInjector:
    """测试上下文注入器"""

    def test_register_context(self):
        """测试注册上下文"""
        injector = ContextInjector()
        ctx = ExecutionContext(
            session_id="session_001",
            channel_type=ChannelType.WEB_PORTAL,
        )
        injector.register_context("session_001", ctx)
        assert injector.get_context("session_001") == ctx

    def test_unregister_context(self):
        """测试注销上下文"""
        injector = ContextInjector()
        ctx = ExecutionContext(
            session_id="session_001",
            channel_type=ChannelType.REST_API,
        )
        injector.register_context("session_001", ctx)
        injector.unregister_context("session_001")
        assert injector.get_context("session_001") is None

    def test_inject_to_tool_params(self):
        """测试注入到工具参数"""
        injector = ContextInjector()
        ctx = ExecutionContext(
            session_id="session_001",
            channel_type=ChannelType.SLACK,
            user_id="user_001",
            user_name="测试用户",
            user_roles=["admin"],
        )
        injector.register_context("session_001", ctx)
        
        params = injector.inject_to_tool_params("session_001", "test_tool", {"param1": "value1"})
        assert params["param1"] == "value1"
        assert params["_channel"] == "slack"
        assert params["_user_id"] == "user_001"
        assert params["_user_name"] == "测试用户"
        assert params["_user_roles"] == ["admin"]
        assert params["_session_id"] == "session_001"

    def test_inject_to_tool_params_without_context(self):
        """测试无上下文时注入到工具参数"""
        injector = ContextInjector()
        params = injector.inject_to_tool_params("nonexistent", "test_tool", {"param1": "value1"})
        assert params == {"param1": "value1"}

    def test_build_execution_dict(self):
        """测试构建执行字典"""
        injector = ContextInjector()
        ctx = ExecutionContext(
            session_id="session_001",
            channel_type=ChannelType.WEB_PORTAL,
            user_id="user_001",
        )
        injector.register_context("session_001", ctx)
        
        result = injector.build_execution_dict("session_001")
        assert result["session_id"] == "session_001"
        assert result["channel"] == "web_portal"
        assert result["user"]["id"] == "user_001"

    def test_build_execution_dict_without_context(self):
        """测试无上下文时构建执行字典"""
        injector = ContextInjector()
        result = injector.build_execution_dict("nonexistent")
        assert result["session_id"] == "nonexistent"
        assert result["error"] == "context_not_found"

    def test_clear_all(self):
        """测试清除所有上下文"""
        injector = ContextInjector()
        ctx1 = ExecutionContext(session_id="session_001", channel_type=ChannelType.WEB_PORTAL)
        ctx2 = ExecutionContext(session_id="session_002", channel_type=ChannelType.REST_API)
        injector.register_context("session_001", ctx1)
        injector.register_context("session_002", ctx2)
        
        injector.clear_all()
        assert injector.get_context("session_001") is None
        assert injector.get_context("session_002") is None
