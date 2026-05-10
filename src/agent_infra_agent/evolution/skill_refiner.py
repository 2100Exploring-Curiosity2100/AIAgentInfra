from typing import Any, Dict, List

import structlog

logger = structlog.get_logger(__name__)


class SkillRefiner:
    """技能精炼器，从成功执行中提取技能模板并注册"""

    def __init__(self):
        self._skills: Dict[str, Dict[str, Any]] = {}
        self._logger = logger.bind(component="SkillRefiner")

    async def refine(self, agent_id: str, successful_tasks: List[Dict[str, Any]]) -> Dict[str, Any]:
        """从成功的任务执行中提取技能模板"""
        if not successful_tasks:
            return {"skill_id": None, "description": "无成功任务可供精炼"}

        # 提取通用技能模板
        task_types = set()
        capabilities = set()
        tags = set()
        description_parts = []
        for task in successful_tasks:
            task_type = task.get("task_type", "unknown")
            task_types.add(task_type)
            # 将任务类型作为标签
            tags.add(task_type)
            for cap in task.get("capabilities", []):
                capabilities.add(cap)
                tags.add(cap)
            # 从任务描述中提取关键词作为标签
            task_desc = str(task.get("task", {}).get("description", ""))
            if task_desc:
                desc_words = [w for w in task_desc.split() if len(w) > 2]
                tags.update(desc_words[:5])
                if not description_parts:
                    description_parts.append(task_desc[:100])

        # 生成技能描述
        description = f"基于 {len(successful_tasks)} 次成功执行提炼的技能"
        if task_types:
            description += f"，适用于 {', '.join(list(task_types)[:3])} 类型任务"
        if description_parts:
            description += f"：{description_parts[0]}"

        skill_id = f"skill_{agent_id}_{len(self._skills)}"
        skill_template = {
            "skill_id": skill_id,
            "agent_id": agent_id,
            "name": f"{agent_id}_{list(task_types)[0] if task_types else 'general'}_skill",
            "description": description,
            "tags": list(tags),
            "task_types": list(task_types),
            "capabilities": list(capabilities),
            "source_count": len(successful_tasks),
            "refined": True,
        }

        self._logger.info(
            "精炼技能模板",
            skill_id=skill_id,
            agent_id=agent_id,
            task_types=list(task_types),
            tags=list(tags),
        )

        return skill_template

    async def register_skill(self, skill_template: Dict[str, Any]) -> None:
        """注册精炼后的技能模板"""
        skill_id = skill_template.get("skill_id")
        if not skill_id:
            self._logger.warning("技能模板缺少 skill_id，无法注册")
            return
        self._skills[skill_id] = skill_template
        self._logger.info("注册技能模板", skill_id=skill_id)

    def get_skill(self, skill_id: str) -> Dict[str, Any]:
        """获取已注册的技能模板"""
        return self._skills.get(skill_id, {})

    def list_skills(self) -> List[str]:
        """列出所有已注册的技能 ID"""
        return list(self._skills.keys())
