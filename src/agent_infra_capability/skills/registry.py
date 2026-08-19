from __future__ import annotations

import structlog

from ..models import SkillDefinition, SkillSource
from .backends import SkillRegistryBackend

logger = structlog.get_logger(__name__)


class SkillRegistry:
    """技能注册中心，管理技能的注册、安装、卸载和查询"""

    def __init__(self, backend: SkillRegistryBackend | None = None):
        self._skills: dict[str, SkillDefinition] = {}
        self._backend = backend

    def register(self, skill: SkillDefinition) -> None:
        """注册技能"""
        if skill.name in self._skills:
            logger.warning("技能已存在，将被覆盖", skill_name=skill.name)
        self._skills[skill.name] = skill
        logger.info("技能注册成功", skill_name=skill.name, version=skill.version)
        if self._backend is not None:
            try:
                self._backend.publish(skill)
            except Exception as exc:
                logger.warning("技能同步到后端失败", skill_name=skill.name, error=str(exc))

    def install(
        self, skill_name: str, source: SkillSource = SkillSource.LOCAL
    ) -> SkillDefinition | None:
        """安装技能（标记为已安装）"""
        skill = self._skills.get(skill_name)
        if skill is None:
            logger.warning("技能不存在，无法安装", skill_name=skill_name)
            return None
        logger.info("技能安装成功", skill_name=skill_name, source=source.value)
        return skill

    def uninstall(self, skill_name: str) -> bool:
        """卸载技能"""
        if skill_name in self._skills:
            del self._skills[skill_name]
            logger.info("技能卸载成功", skill_name=skill_name)
            if self._backend is not None:
                try:
                    self._backend.remove(skill_name)
                except Exception as exc:
                    logger.warning("技能从后端移除失败", skill_name=skill_name, error=str(exc))
            return True
        logger.warning("技能不存在，无法卸载", skill_name=skill_name)
        return False

    def sync_from_backend(self) -> int:
        """从后端拉取团队技能并注册到本地，返回同步数量"""
        if self._backend is None:
            return 0
        try:
            skills = self._backend.fetch_all()
        except Exception as exc:
            logger.warning("从后端拉取技能失败", error=str(exc))
            return 0
        for skill in skills:
            if skill.name in self._skills:
                logger.warning("技能已存在，将被覆盖", skill_name=skill.name)
            self._skills[skill.name] = skill
        logger.info("从后端同步技能完成", count=len(skills))
        return len(skills)

    def get(self, name: str) -> SkillDefinition | None:
        """获取技能定义"""
        return self._skills.get(name)

    def search(self, query: str) -> list[SkillDefinition]:
        """搜索技能（简单关键词匹配）"""
        query_lower = query.lower()
        return [
            skill for skill in self._skills.values()
            if query_lower in skill.name.lower()
            or query_lower in skill.description.lower()
            or any(query_lower in tag.lower() for tag in skill.tags)
        ]

    def list(self) -> list[SkillDefinition]:
        """列出所有已注册的技能"""
        return list(self._skills.values())
