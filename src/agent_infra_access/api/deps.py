"""接入层 HTTP 鉴权与 RBAC 依赖（FastAPI Dependency 工厂）

集中放置可复用的依赖，避免 main.py 与 admin.py 之间的循环导入：
- `verify_api_key`：校验 X-API-Key 是否在 Settings.API_KEYS 中
- `get_current_user`：把 API Key 解析为带角色的用户上下文
- `require_permission`：基于集成管理器的 RBAC 引擎做资源级授权（403）
- `require_admin`：管理员快捷依赖
- `register_api_key_users`：把 API_KEYS 映射为 RBAC 用户（lifespan 与测试共用）
"""
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import APIKeyHeader

from agent_infra_access.config import Settings
from agent_infra_access.integration import AccessIntegrationManager
from agent_infra_access.permission.models import UserPermission

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def get_settings(request: Request) -> Settings:
    """从 app.state 读取运行时 Settings。"""
    return request.app.state.settings


def get_integration_manager(request: Request) -> AccessIntegrationManager:
    """从 app.state 读取集成管理器；未就绪时返回 503。"""
    manager = getattr(request.app.state, "integration_manager", None)
    if manager is None:
        raise HTTPException(status_code=503, detail="服务未就绪")
    return manager


async def verify_api_key(
    api_key: Annotated[str | None, Depends(api_key_header)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> str:
    """校验 API Key，无效或缺失返回 401。"""
    if not api_key or api_key not in settings.API_KEYS:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")
    return api_key


class CurrentUser:
    """解析后的当前用户上下文。"""

    def __init__(self, id: str, roles: list[str]) -> None:
        self.id = id
        self.roles = roles


async def get_current_user(
    api_key: Annotated[str, Depends(verify_api_key)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> CurrentUser:
    """把 API Key 解析为带角色的用户。

    未显式配置角色时默认拥有 admin 权限，保持与原「仅校验 Key」行为兼容；
    配置 API_KEY_ROLES 后即可实现最小权限。
    """
    roles = settings.API_KEY_ROLES.get(api_key)
    if roles is None:
        roles = ["admin"]
    return CurrentUser(id=api_key, roles=roles)


def require_permission(permission: str, resource: str | None = None):
    """依赖工厂：要求当前用户拥有指定权限（资源可选）。

    鉴权失败抛出 403。
    """

    async def dependency(
        user: Annotated[CurrentUser, Depends(get_current_user)],
        integration: Annotated[AccessIntegrationManager, Depends(get_integration_manager)],
    ) -> None:
        if not integration.check_permission(user.id, permission, resource):
            scope = f"{permission}:{resource}" if resource else permission
            raise HTTPException(status_code=403, detail=f"权限不足: 需要 {scope}")

    return dependency


def require_admin():
    """依赖工厂：要求管理员权限。"""
    return require_permission("admin", "*")


def register_api_key_users(
    integration_manager: AccessIntegrationManager, settings: Settings
) -> None:
    """将 API_KEYS 映射为 RBAC 用户，使 check_permission 可解析角色。

    与 get_current_user 的默认角色逻辑保持一致：未配置 API_KEY_ROLES 时
    默认归属 admin（全权限），从而不破坏既有「仅校验 Key」的语义。
    """
    rbac = integration_manager.permission_checker._rbac
    for key in settings.API_KEYS:
        roles = settings.API_KEY_ROLES.get(key, ["admin"])
        rbac.register_user(UserPermission(user_id=key, roles=roles))
