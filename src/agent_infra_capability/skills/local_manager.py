from typing import Dict, List, Optional

import structlog

from ..models import SkillDefinition, SkillSource

logger = structlog.get_logger(__name__)


class LocalSkillManager:
    """本地技能管理器，管理本地安装的技能"""

    def __init__(self):
        self._installed: Dict[str, SkillDefinition] = {}

    async def install(self, skill: SkillDefinition, source: SkillSource = SkillSource.LOCAL) -> SkillDefinition:
        """安装技能到本地"""
        local_skill = skill.model_copy(update={"source": source})
        self._installed[skill.name] = local_skill
        logger.info("本地技能安装成功", skill_name=skill.name, version=skill.version)
        return local_skill

    async def uninstall(self, name: str) -> bool:
        """卸载本地技能"""
        if name in self._installed:
            del self._installed[name]
            logger.info("本地技能卸载成功", skill_name=name)
            return True
        logger.warning("本地技能不存在，无法卸载", skill_name=name)
        return False

    async def upgrade(self, name: str, version: str) -> Optional[SkillDefinition]:
        """升级本地技能到指定版本"""
        skill = self._installed.get(name)
        if skill is None:
            logger.warning("本地技能不存在，无法升级", skill_name=name)
            return None
        old_version = skill.version
        skill.version = version
        logger.info("本地技能升级成功", skill_name=name, old_version=old_version, new_version=version)
        return skill

    def list_installed(self) -> List[SkillDefinition]:
        """列出所有已安装的本地技能"""
        return list(self._installed.values())

    def get(self, name: str) -> Optional[SkillDefinition]:
        """获取本地技能"""
        return self._installed.get(name)
