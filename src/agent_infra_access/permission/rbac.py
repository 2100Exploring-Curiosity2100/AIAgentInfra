from typing import Any, Dict, List, Optional, Set

import structlog

from .models import Permission, PermissionType, Role, UserPermission

logger = structlog.get_logger(__name__)


class RBACEngine:
    """基于角色的访问控制引擎"""

    def __init__(self):
        self._roles: Dict[str, Role] = {}
        self._users: Dict[str, UserPermission] = {}
        self._permission_index: Dict[str, Set[str]] = {}

    def register_role(self, role: Role) -> None:
        """注册角色

        Args:
            role: 角色对象
        """
        self._roles[role.name] = role
        self._update_permission_index(role.name)
        logger.info("角色已注册", role=role.name)

    def unregister_role(self, name: str) -> None:
        """注销角色

        Args:
            name: 角色名称
        """
        if name in self._roles:
            del self._roles[name]
            if name in self._permission_index:
                del self._permission_index[name]
            logger.info("角色已注销", role=name)

    def get_role(self, name: str) -> Optional[Role]:
        """获取角色

        Args:
            name: 角色名称

        Returns:
            角色对象
        """
        return self._roles.get(name)

    def list_roles(self) -> List[str]:
        """列出所有角色

        Returns:
            角色名称列表
        """
        return list(self._roles.keys())

    def register_user(self, user: UserPermission) -> None:
        """注册用户

        Args:
            user: 用户权限对象
        """
        self._users[user.user_id] = user
        logger.info("用户已注册", user_id=user.user_id)

    def unregister_user(self, user_id: str) -> None:
        """注销用户

        Args:
            user_id: 用户ID
        """
        if user_id in self._users:
            del self._users[user_id]
            logger.info("用户已注销", user_id=user_id)

    def get_user(self, user_id: str) -> Optional[UserPermission]:
        """获取用户权限

        Args:
            user_id: 用户ID

        Returns:
            用户权限对象
        """
        return self._users.get(user_id)

    def update_user_roles(self, user_id: str, roles: List[str]) -> bool:
        """更新用户角色

        Args:
            user_id: 用户ID
            roles: 新角色列表

        Returns:
            是否成功
        """
        user = self._users.get(user_id)
        if not user:
            return False
        user.roles = roles
        return True

    def grant_permission(self, user_id: str, permission: str) -> bool:
        """授予用户权限

        Args:
            user_id: 用户ID
            permission: 权限名称

        Returns:
            是否成功
        """
        user = self._users.get(user_id)
        if not user:
            return False
        if permission not in user.permissions:
            user.permissions.append(permission)
        return True

    def revoke_permission(self, user_id: str, permission: str) -> bool:
        """撤销用户权限

        Args:
            user_id: 用户ID
            permission: 权限名称

        Returns:
            是否成功
        """
        user = self._users.get(user_id)
        if not user:
            return False
        if permission in user.permissions:
            user.permissions.remove(permission)
        return True

    def get_user_permissions(self, user_id: str) -> Set[str]:
        """获取用户所有权限（含继承）

        Args:
            user_id: 用户ID

        Returns:
            权限集合
        """
        user = self._users.get(user_id)
        if not user:
            return set()

        permissions = set(user.permissions)

        for role_name in user.roles:
            role_permissions = self._get_role_permissions(role_name)
            permissions.update(role_permissions)

        return permissions

    def _get_role_permissions(self, role_name: str) -> Set[str]:
        """获取角色权限（含继承）

        Args:
            role_name: 角色名称

        Returns:
            权限集合
        """
        role = self._roles.get(role_name)
        if not role:
            return set()

        permissions = set(role.permissions)

        for inherited_role in role.inherits_from:
            inherited_permissions = self._get_role_permissions(inherited_role)
            permissions.update(inherited_permissions)

        return permissions

    def _update_permission_index(self, role_name: str) -> None:
        """更新权限索引

        Args:
            role_name: 角色名称
        """
        permissions = self._get_role_permissions(role_name)
        self._permission_index[role_name] = permissions

    def has_permission(self, user_id: str, permission: str) -> bool:
        """检查用户是否有指定权限

        Args:
            user_id: 用户ID
            permission: 权限名称

        Returns:
            是否有权限
        """
        permissions = self.get_user_permissions(user_id)
        return permission in permissions

    def has_role(self, user_id: str, role_name: str) -> bool:
        """检查用户是否有指定角色

        Args:
            user_id: 用户ID
            role_name: 角色名称

        Returns:
            是否有角色
        """
        user = self._users.get(user_id)
        if not user:
            return False
        return role_name in user.roles


class PermissionChecker:
    """权限检查器"""

    def __init__(self, rbac_engine: RBACEngine):
        self._rbac = rbac_engine

    def check(self, user_id: str, permission: str, resource: Optional[str] = None) -> bool:
        """检查权限

        Args:
            user_id: 用户ID
            permission: 权限名称
            resource: 资源类型

        Returns:
            是否有权限
        """
        if not resource:
            return self._rbac.has_permission(user_id, permission)

        full_permission = f"{permission}:{resource}"
        return self._rbac.has_permission(user_id, full_permission)

    def check_any(self, user_id: str, permissions: List[str]) -> bool:
        """检查是否有任意一个权限

        Args:
            user_id: 用户ID
            permissions: 权限列表

        Returns:
            是否有任意权限
        """
        return any(self._rbac.has_permission(user_id, p) for p in permissions)

    def check_all(self, user_id: str, permissions: List[str]) -> bool:
        """检查是否拥有所有权限

        Args:
            user_id: 用户ID
            permissions: 权限列表

        Returns:
            是否拥有所有权限
        """
        return all(self._rbac.has_permission(user_id, p) for p in permissions)

    def require(self, user_id: str, permission: str, resource: Optional[str] = None) -> None:
        """要求权限，失败则抛出异常

        Args:
            user_id: 用户ID
            permission: 权限名称
            resource: 资源类型

        Raises:
            PermissionError: 权限不足
        """
        if not self.check(user_id, permission, resource):
            raise PermissionError(f"权限不足: {permission}")
