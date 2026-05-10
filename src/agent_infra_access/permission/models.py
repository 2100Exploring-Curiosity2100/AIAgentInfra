from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class PermissionType(str, Enum):
    """权限类型枚举"""
    READ = "read"
    WRITE = "write"
    EXECUTE = "execute"
    DELETE = "delete"
    ADMIN = "admin"


class RiskLevel(str, Enum):
    """风险等级枚举"""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class Permission(BaseModel):
    """权限模型"""
    name: str = Field(..., description="权限名称")
    permission_type: PermissionType = Field(..., description="权限类型")
    resource: str = Field(..., description="资源类型")
    action: str = Field(..., description="操作类型")
    description: Optional[str] = Field(None, description="权限描述")


class Role(BaseModel):
    """角色模型"""
    name: str = Field(..., description="角色名称")
    permissions: List[str] = Field(default_factory=list, description="权限列表")
    description: Optional[str] = Field(None, description="角色描述")
    inherits_from: List[str] = Field(default_factory=list, description="继承的角色")


class RiskTolerance(BaseModel):
    """风险容忍度配置"""
    risk_level: RiskLevel = Field(..., description="风险等级")
    requires_confirmation: bool = Field(..., description="是否需要确认")
    auto_deny: bool = Field(False, description="是否自动拒绝")
    max_retries: int = Field(3, description="最大重试次数")


class UserPermission(BaseModel):
    """用户权限模型"""
    user_id: str = Field(..., description="用户ID")
    roles: List[str] = Field(default_factory=list, description="角色列表")
    permissions: List[str] = Field(default_factory=list, description="直接授予的权限")
    risk_tolerance: RiskTolerance = Field(
        default_factory=lambda: RiskTolerance(risk_level=RiskLevel.MEDIUM, requires_confirmation=True),
        description="风险容忍度"
    )
    metadata: Dict[str, Any] = Field(default_factory=dict, description="额外元数据")


class RiskToleranceConfig(BaseModel):
    """全局风险容忍度配置"""
    default_level: RiskLevel = Field(RiskLevel.MEDIUM, description="默认风险等级")
    high_risk_threshold: int = Field(70, description="高风险阈值")
    critical_risk_threshold: int = Field(90, description="严重风险阈值")
    allow_auto_deny: bool = Field(True, description="允许自动拒绝高风险操作")
    confirmation_timeout: int = Field(30, description="确认超时时间（秒）")

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RiskToleranceConfig":
        """从字典创建配置"""
        if "default_level" in data and isinstance(data["default_level"], str):
            data["default_level"] = RiskLevel(data["default_level"])
        return cls(**data)
