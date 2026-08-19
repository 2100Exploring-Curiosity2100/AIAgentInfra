"""提示词版本注册表

提供提示词模板的版本管理（版本自增）、激活切换（同名仅一个激活）
与变量校验渲染。纯内存实现，无外部依赖。
"""

from datetime import datetime, timezone
from typing import Any

import structlog
from pydantic import BaseModel, Field

logger = structlog.get_logger(__name__)


class PromptVersion(BaseModel):
    """提示词版本"""

    name: str = Field(description="提示词名称")
    version: int = Field(description="版本号（从1自增）")
    template: str = Field(description="模板内容（str.format 语法）")
    variables: list[str] = Field(default_factory=list, description="模板变量名列表")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc), description="创建时间"
    )
    active: bool = Field(default=False, description="是否为激活版本")
    metadata: dict[str, Any] = Field(default_factory=dict, description="额外元数据")


class PromptRegistry:
    """提示词注册表，支持版本自增、激活切换与渲染"""

    def __init__(self) -> None:
        self._prompts: dict[str, list[PromptVersion]] = {}

    def register(self, name: str, template: str, variables: list[str]) -> PromptVersion:
        """注册新版本提示词，版本号自增"""
        versions = self._prompts.setdefault(name, [])
        prompt = PromptVersion(
            name=name,
            version=len(versions) + 1,
            template=template,
            variables=list(variables),
        )
        versions.append(prompt)
        logger.info("已注册提示词版本", name=name, version=prompt.version)
        return prompt

    def activate(self, name: str, version: int) -> None:
        """激活指定版本，同名提示词仅保留一个激活版本"""
        versions = self._prompts.get(name)
        if not versions:
            raise ValueError(f"提示词不存在: {name}")
        target = next((v for v in versions if v.version == version), None)
        if target is None:
            raise ValueError(f"提示词 {name} 不存在版本 {version}")
        for v in versions:
            v.active = v.version == version
        logger.info("已激活提示词版本", name=name, version=version)

    def get_active(self, name: str) -> PromptVersion | None:
        """获取当前激活版本，无激活版本返回 None"""
        versions = self._prompts.get(name, [])
        return next((v for v in versions if v.active), None)

    def render(self, name: str, /, **kwargs: Any) -> str:
        """用激活版本渲染提示词，变量缺失时抛出 ValueError

        name 为仅限位置参数，避免与模板变量同名冲突。
        """
        prompt = self.get_active(name)
        if prompt is None:
            raise ValueError(f"提示词 {name} 没有激活版本")
        missing = [var for var in prompt.variables if var not in kwargs]
        if missing:
            raise ValueError(f"提示词 {name} 渲染缺少变量: {missing}")
        return prompt.template.format(**kwargs)

    def history(self, name: str) -> list[PromptVersion]:
        """返回指定提示词的全部历史版本"""
        return list(self._prompts.get(name, []))
