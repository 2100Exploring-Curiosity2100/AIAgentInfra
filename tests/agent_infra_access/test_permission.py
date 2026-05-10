"""Permission 模块测试用例"""
import pytest
from agent_infra_access.permission.models import (
    Permission, PermissionType, Role, RiskLevel, RiskTolerance, UserPermission
)
from agent_infra_access.permission.rbac import RBACEngine, PermissionChecker
from agent_infra_access.permission.risk import RiskAssessor, RiskToleranceConfig


class TestModels:
    """测试权限模型"""

    def test_permission_model(self):
        """测试权限模型"""
        perm = Permission(
            name="read_file",
            permission_type=PermissionType.READ,
            resource="file",
            action="read",
            description="读取文件权限"
        )
        assert perm.name == "read_file"
        assert perm.permission_type == PermissionType.READ
        assert perm.resource == "file"
        assert perm.action == "read"

    def test_role_model(self):
        """测试角色模型"""
        role = Role(
            name="admin",
            permissions=["read:*", "write:*", "admin:*"],
            description="系统管理员",
            inherits_from=["viewer"]
        )
        assert role.name == "admin"
        assert len(role.permissions) == 3
        assert "viewer" in role.inherits_from

    def test_risk_tolerance_model(self):
        """测试风险容忍度模型"""
        tolerance = RiskTolerance(
            risk_level=RiskLevel.HIGH,
            requires_confirmation=True,
            auto_deny=True
        )
        assert tolerance.risk_level == RiskLevel.HIGH
        assert tolerance.requires_confirmation
        assert tolerance.auto_deny

    def test_user_permission_model(self):
        """测试用户权限模型"""
        user_perm = UserPermission(
            user_id="user_001",
            roles=["admin"],
            permissions=["execute:high"],
            risk_tolerance=RiskTolerance(risk_level=RiskLevel.HIGH, requires_confirmation=False)
        )
        assert user_perm.user_id == "user_001"
        assert user_perm.roles == ["admin"]
        assert user_perm.risk_tolerance.risk_level == RiskLevel.HIGH


class TestRBACEngine:
    """测试 RBAC 引擎"""

    def test_register_role(self):
        """测试注册角色"""
        rbac = RBACEngine()
        role = Role(
            name="admin",
            permissions=["read:*", "write:*", "admin:*"],
            description="系统管理员"
        )
        rbac.register_role(role)
        assert rbac.get_role("admin") == role

    def test_register_user(self):
        """测试注册用户"""
        rbac = RBACEngine()
        user = UserPermission(
            user_id="user_001",
            roles=["admin"],
        )
        rbac.register_user(user)
        assert rbac.get_user("user_001") == user

    def test_user_permissions_with_role(self):
        """测试用户通过角色获得权限"""
        rbac = RBACEngine()
        admin_role = Role(
            name="admin",
            permissions=["read:*", "write:*", "admin:*"],
        )
        rbac.register_role(admin_role)
        
        user = UserPermission(
            user_id="user_001",
            roles=["admin"],
        )
        rbac.register_user(user)
        
        permissions = rbac.get_user_permissions("user_001")
        assert "read:*" in permissions
        assert "write:*" in permissions
        assert "admin:*" in permissions

    def test_has_permission(self):
        """测试权限检查"""
        rbac = RBACEngine()
        admin_role = Role(
            name="admin",
            permissions=["read:*", "write:*"],
        )
        rbac.register_role(admin_role)
        
        user = UserPermission(
            user_id="user_001",
            roles=["admin"],
        )
        rbac.register_user(user)
        
        assert rbac.has_permission("user_001", "read:*")
        assert rbac.has_permission("user_001", "write:*")
        assert not rbac.has_permission("user_001", "delete:*")

    def test_grant_and_revoke_permission(self):
        """测试授予和撤销权限"""
        rbac = RBACEngine()
        user = UserPermission(
            user_id="user_001",
            roles=[],
        )
        rbac.register_user(user)
        
        rbac.grant_permission("user_001", "read:file")
        assert rbac.has_permission("user_001", "read:file")
        
        rbac.revoke_permission("user_001", "read:file")
        assert not rbac.has_permission("user_001", "read:file")

    def test_role_inheritance(self):
        """测试角色继承"""
        rbac = RBACEngine()
        
        viewer_role = Role(
            name="viewer",
            permissions=["read:*"],
        )
        editor_role = Role(
            name="editor",
            permissions=["write:*"],
            inherits_from=["viewer"],
        )
        
        rbac.register_role(viewer_role)
        rbac.register_role(editor_role)
        
        user = UserPermission(
            user_id="user_001",
            roles=["editor"],
        )
        rbac.register_user(user)
        
        permissions = rbac.get_user_permissions("user_001")
        assert "read:*" in permissions
        assert "write:*" in permissions


class TestPermissionChecker:
    """测试权限检查器"""

    def test_check_permission(self):
        """测试权限检查"""
        rbac = RBACEngine()
        admin_role = Role(
            name="admin",
            permissions=["read:*", "write:*"],
        )
        rbac.register_role(admin_role)
        
        user = UserPermission(
            user_id="user_001",
            roles=["admin"],
        )
        rbac.register_user(user)
        
        checker = PermissionChecker(rbac)
        assert checker.check("user_001", "read:*")
        assert not checker.check("user_001", "delete:*")

    def test_require_permission(self):
        """测试要求权限"""
        rbac = RBACEngine()
        admin_role = Role(
            name="admin",
            permissions=["read:*"],
        )
        rbac.register_role(admin_role)
        
        user = UserPermission(
            user_id="user_001",
            roles=["admin"],
        )
        rbac.register_user(user)
        
        checker = PermissionChecker(rbac)
        checker.require("user_001", "read:*")
        
        with pytest.raises(PermissionError):
            checker.require("user_001", "delete:*")


class TestRiskAssessor:
    """测试风险评估器"""

    def test_assess_low_risk_operation(self):
        """测试低风险操作评估"""
        assessor = RiskAssessor()
        level, score = assessor.assess("read_file")
        assert level == RiskLevel.LOW
        assert score == 20

    def test_assess_high_risk_operation(self):
        """测试高风险操作评估"""
        assessor = RiskAssessor()
        level, score = assessor.assess("delete_file")
        assert level == RiskLevel.HIGH
        assert score == 80

    def test_assess_with_production_context(self):
        """测试生产环境上下文风险评估"""
        assessor = RiskAssessor()
        level, score = assessor.assess(
            "delete_file",
            context={"is_production": True}
        )
        assert score >= 100 or level in [RiskLevel.CRITICAL, RiskLevel.HIGH]

    def test_requires_confirmation(self):
        """测试是否需要确认"""
        assessor = RiskAssessor()
        tolerance = RiskTolerance(
            risk_level=RiskLevel.LOW,
            requires_confirmation=True,
        )
        
        needs_confirmation, reason = assessor.requires_confirmation(
            "delete_file",
            tolerance
        )
        assert needs_confirmation

    def test_no_confirmation_for_low_risk(self):
        """测试低风险操作不需要确认"""
        assessor = RiskAssessor()
        tolerance = RiskTolerance(
            risk_level=RiskLevel.MEDIUM,
            requires_confirmation=False,
        )
        
        needs_confirmation, reason = assessor.requires_confirmation(
            "read_file",
            tolerance
        )
        assert not needs_confirmation

    def test_register_risk_rule(self):
        """测试注册风险规则"""
        assessor = RiskAssessor()
        assessor.register_risk_rule("custom_operation", 75, {"type": "custom"})
        rules = assessor.evaluate_all_rules("custom_operation")
        assert len(rules) == 1
        assert rules[0]["score"] == 75
