"""插件架构模块

提供可扩展的插件体系，支持：
- Channel 插件：扩展新的渠道适配器
- Tool 插件：扩展新的工具
- Skill 插件：扩展新的技能
- Agent 插件：扩展新的 Agent 类型
"""
from .base import BasePlugin, PluginMetadata, PluginType
from .manager import PluginManager
from .registry import PluginRegistration, PluginRegistry

__all__ = [
    "BasePlugin",
    "PluginType",
    "PluginMetadata",
    "PluginRegistry",
    "PluginRegistration",
    "PluginManager",
]
