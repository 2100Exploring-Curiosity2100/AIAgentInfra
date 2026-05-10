"""接入层集成管理器

统一协调 Context/Plugin/Permission 模块的初始化和生命周期管理
"""
from typing import Any, Dict, Optional

import structlog

from agent_infra_access.context.context import ExecutionContext
from agent_infra_access.context.injector import ContextInjector
from agent_infra_access.plugins.manager import PluginManager
from agent_infra_access.plugins.base import PluginType
from agent_infra_access.permission.rbac import RBACEngine, PermissionChecker
from agent_infra_access.permission.risk import RiskAssessor, RiskToleranceConfig
from agent_infra_access.permission.models import Permission, PermissionType, Role, RiskTolerance

logger = structlog.get_logger(__name__)


class AccessIntegrationManager:
    """接入层集成管理器

    负责统一管理 Context Injector、Plugin System、Permission System 的初始化和协调
    """

    def __init__(self):
        self._context_injector = ContextInjector()
        self._plugin_manager = PluginManager()
        self._rbac_engine = RBACEngine()
        self._permission_checker = PermissionChecker(self._rbac_engine)
        self._risk_assessor = RiskAssessor()
        self._initialized = False
        self._logger = logger.bind(component="AccessIntegrationManager")

    @property
    def context_injector(self) -> ContextInjector:
        """获取上下文注入器"""
        return self._context_injector

    @property
    def plugin_manager(self) -> PluginManager:
        """获取插件管理器"""
        return self._plugin_manager

    @property
    def permission_checker(self) -> PermissionChecker:
        """获取权限检查器"""
        return self._permission_checker

    @property
    def risk_assessor(self) -> RiskAssessor:
        """获取风险评估器"""
        return self._risk_assessor

    async def initialize(self, config: Optional[Dict[str, Any]] = None) -> None:
        """初始化集成管理器

        Args:
            config: 配置字典
        """
        if self._initialized:
            self._logger.warning("集成管理器已初始化，跳过")
            return

        self._logger.info("开始初始化集成管理器")

        self._setup_default_roles()
        self._setup_default_risk_rules()

        self._initialized = True
        self._logger.info("集成管理器初始化完成")

    async def shutdown(self) -> None:
        """关闭集成管理器，释放资源"""
        self._logger.info("开始关闭集成管理器")
        await self._plugin_manager.shutdown_all()
        self._context_injector.clear_all()
        self._initialized = False
        self._logger.info("集成管理器已关闭")

    def _setup_default_roles(self) -> None:
        """设置默认角色"""
        admin_role = Role(
            name="admin",
            permissions=["read:*", "write:*", "execute:*", "delete:*", "admin:*"],
            description="系统管理员",
        )
        user_role = Role(
            name="user",
            permissions=["read:*", "write:*", "execute:low"],
            description="普通用户",
        )
        viewer_role = Role(
            name="viewer",
            permissions=["read:*"],
            description="只读用户",
        )

        self._rbac_engine.register_role(admin_role)
        self._rbac_engine.register_role(user_role)
        self._rbac_engine.register_role(viewer_role)

        self._logger.info("默认角色已注册")

    def _setup_default_risk_rules(self) -> None:
        """设置默认风险规则"""
        self._risk_assessor.register_risk_rule("read_file", 20, {"type": "file", "action": "read"})
        self._risk_assessor.register_risk_rule("write_file", 40, {"type": "file", "action": "write"})
        self._risk_assessor.register_risk_rule("delete_file", 80, {"type": "file", "action": "delete"})
        self._risk_assessor.register_risk_rule("execute_command", 85, {"type": "command", "action": "execute"})
        self._risk_assessor.register_risk_rule("modify_config", 60, {"type": "config", "action": "modify"})

        self._logger.info("默认风险规则已注册")

    def create_execution_context(
        self,
        session_id: str,
        channel_type: str,
        user_id: Optional[str] = None,
        user_name: Optional[str] = None,
        user_roles: Optional[list] = None,
    ) -> ExecutionContext:
        """创建执行上下文

        Args:
            session_id: 会话ID
            channel_type: 渠道类型
            user_id: 用户ID
            user_name: 用户名
            user_roles: 用户角色列表

        Returns:
            ExecutionContext: 执行上下文
        """
        from agent_infra_access.context.context import ChannelType as ContextChannelType

        channel_map = {
            "web_portal": ContextChannelType.WEB_PORTAL,
            "rest_api": ContextChannelType.REST_API,
            "slack": ContextChannelType.SLACK,
            "discord": ContextChannelType.DISCORD,
            "cli": ContextChannelType.CLI,
        }

        ctx = ExecutionContext(
            session_id=session_id,
            channel_type=channel_map.get(channel_type, ContextChannelType.REST_API),
            user_id=user_id,
            user_name=user_name,
            user_roles=user_roles or [],
        )

        self._context_injector.register_context(session_id, ctx)

        self._logger.debug(
            "执行上下文已创建",
            session_id=session_id,
            channel_type=channel_type,
            user_id=user_id,
        )

        return ctx

    def check_permission(self, user_id: str, permission: str, resource: Optional[str] = None) -> bool:
        """检查用户权限

        Args:
            user_id: 用户ID
            permission: 权限名称
            resource: 资源类型

        Returns:
            是否有权限
        """
        return self._permission_checker.check(user_id, permission, resource)

    def assess_operation_risk(
        self,
        operation: str,
        user_id: str,
        context: Optional[Dict[str, Any]] = None,
    ) -> tuple[bool, str]:
        """评估操作风险并检查权限

        Args:
            operation: 操作类型
            user_id: 用户ID
            context: 上下文信息

        Returns:
            (是否允许执行, 原因)
        """
        from agent_infra_access.permission.models import RiskTolerance, RiskLevel

        user_tolerance = RiskTolerance(risk_level=RiskLevel.MEDIUM, requires_confirmation=True)
        needs_confirmation, reason = self._risk_assessor.requires_confirmation(
            operation, user_tolerance, context
        )

        if needs_confirmation:
            return False, reason

        return True, "操作风险可接受"
