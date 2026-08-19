from typing import Any

from pydantic import BaseModel, Field

from ..models import SkillSource


class SkillInstallRequest(BaseModel):
    """技能安装请求"""
    name: str = Field(..., description="技能名称")
    source: SkillSource = Field(default=SkillSource.LOCAL, description="技能来源")
    version: str | None = Field(default=None, description="指定版本")
    config: dict[str, Any] = Field(default_factory=dict, description="安装配置")


class SkillInstallResult(BaseModel):
    """技能安装结果"""
    success: bool = Field(..., description="是否成功")
    name: str = Field(..., description="技能名称")
    version: str = Field(..., description="安装的版本")
    message: str = Field(default="", description="附加消息")
