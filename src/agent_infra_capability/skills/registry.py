from typing import Dict, List, Optional

import structlog

from ..models import SkillDefinition, SkillSource

logger = structlog.get_logger(__name__)


class SkillRegistry:
    """技能注册中心，管理技能的注册、安装、卸载和查询"""

    def __init__(self):
        self._skills: Dict[str, SkillDefinition] = {}

    def register(self, skill: SkillDefinition) -> None:
        """注册技能"""
        if skill.name in self._skills:
            logger.warning("技能已存在，将被覆盖", skill_name=skill.name)
        self._skills[skill.name] = skill
        logger.info("技能注册成功", skill_name=skill.name, version=skill.version)

    def install(self, skill_name: str, source: SkillSource = SkillSource.LOCAL) -> Optional[SkillDefinition]:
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
            return True
        logger.warning("技能不存在，无法卸载", skill_name=skill_name)
        return False

    def list(self) -> List[SkillDefinition]:
        """列出所有已注册的技能"""
        return list(self._skills.values())

    def get(self, name: str) -> Optional[SkillDefinition]:
        """获取技能定义"""
        return self._skills.get(name)

    def search(self, query: str) -> List[SkillDefinition]:
        """搜索技能（简单关键词匹配）"""
        query_lower = query.lower()
        return [
            skill for skill in self._skills.values()
            if query_lower in skill.name.lower()
            or query_lower in skill.description.lower()
            or any(query_lower in tag.lower() for tag in skill.tags)
        ]
