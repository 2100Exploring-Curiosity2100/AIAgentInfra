"""Plugin 模块测试用例"""
import pytest
from agent_infra_access.plugins.base import BasePlugin, PluginType, PluginMetadata
from agent_infra_access.plugins.registry import PluginRegistry
from agent_infra_access.plugins.manager import PluginManager


class MockPlugin(BasePlugin):
    """模拟插件用于测试"""

    @property
    def metadata(self) -> PluginMetadata:
        return PluginMetadata(
            name="mock_plugin",
            version="1.0.0",
            description="Mock plugin for testing",
            plugin_type=PluginType.TOOL,
        )

    async def initialize(self, config: dict) -> None:
        self._config.update(config)

    async def shutdown(self) -> None:
        pass


class TestPluginRegistry:
    """测试插件注册中心"""

    def test_register_plugin(self):
        """测试注册插件"""
        registry = PluginRegistry()
        plugin = MockPlugin()
        registry.register(plugin)
        assert registry.get("mock_plugin") == plugin
        assert registry.is_registered("mock_plugin")

    def test_register_duplicate_plugin(self):
        """测试注册重复插件"""
        registry = PluginRegistry()
        plugin = MockPlugin()
        registry.register(plugin)
        
        with pytest.raises(ValueError, match="插件已存在"):
            registry.register(plugin)

    def test_unregister_plugin(self):
        """测试注销插件"""
        registry = PluginRegistry()
        plugin = MockPlugin()
        registry.register(plugin)
        registry.unregister("mock_plugin")
        assert not registry.is_registered("mock_plugin")

    def test_list_plugins(self):
        """测试列出插件"""
        registry = PluginRegistry()
        plugin1 = MockPlugin()
        registry.register(plugin1)
        
        all_plugins = registry.list()
        assert "mock_plugin" in all_plugins

    def test_list_plugins_by_type(self):
        """测试按类型列出插件"""
        registry = PluginRegistry()
        plugin = MockPlugin()
        registry.register(plugin)
        
        tool_plugins = registry.list(PluginType.TOOL)
        assert "mock_plugin" in tool_plugins
        
        channel_plugins = registry.list(PluginType.CHANNEL)
        assert "mock_plugin" not in channel_plugins

    def test_get_metadata(self):
        """测试获取插件元数据"""
        registry = PluginRegistry()
        plugin = MockPlugin()
        registry.register(plugin)
        
        metadata = registry.get_metadata("mock_plugin")
        assert metadata is not None
        assert metadata.name == "mock_plugin"
        assert metadata.version == "1.0.0"


class TestPluginManager:
    """测试插件管理器"""

    @pytest.mark.asyncio
    async def test_load_plugin(self):
        """测试加载插件"""
        manager = PluginManager()
        manager.register_loader(PluginType.TOOL, self.mock_loader)
        
        plugin = await manager.load_plugin("mock_plugin", PluginType.TOOL, {"key": "value"})
        assert plugin is not None
        assert plugin.enabled
        assert plugin.config.get("key") == "value"

    @pytest.mark.asyncio
    async def test_shutdown_plugin(self):
        """测试关闭插件"""
        manager = PluginManager()
        manager.register_loader(PluginType.TOOL, self.mock_loader)
        
        plugin = await manager.load_plugin("mock_plugin", PluginType.TOOL)
        await manager.shutdown_plugin("mock_plugin")
        assert not plugin.enabled

    @pytest.mark.asyncio
    async def test_enable_disable_plugin(self):
        """测试启用禁用插件"""
        manager = PluginManager()
        manager.register_loader(PluginType.TOOL, self.mock_loader)
        
        plugin = await manager.load_plugin("mock_plugin", PluginType.TOOL)
        assert plugin.enabled
        
        await manager.disable_plugin("mock_plugin")
        assert not plugin.enabled
        
        await manager.enable_plugin("mock_plugin")
        assert plugin.enabled

    @pytest.mark.asyncio
    async def test_reload_plugin(self):
        """测试重新加载插件"""
        manager = PluginManager()
        manager.register_loader(PluginType.TOOL, self.mock_loader)
        
        plugin = await manager.load_plugin("mock_plugin", PluginType.TOOL, {"key": "value1"})
        assert plugin.config.get("key") == "value1"
        
        success = await manager.reload_plugin("mock_plugin")
        assert success

    def test_list_plugins_info(self):
        """测试列出插件信息"""
        manager = PluginManager()
        plugin = MockPlugin()
        plugin.enable()
        manager.registry.register(plugin)
        
        plugins = manager.list_plugins()
        assert len(plugins) == 1
        assert plugins[0]["name"] == "mock_plugin"
        assert plugins[0]["enabled"]

    async def mock_loader(self, name: str, plugin_type: PluginType, config: dict, **kwargs):
        """模拟加载器"""
        plugin = MockPlugin()
        await plugin.initialize(config)
        return plugin
