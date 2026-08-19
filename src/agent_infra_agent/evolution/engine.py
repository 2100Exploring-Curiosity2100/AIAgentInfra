from typing import Any

import structlog

from agent_infra_agent.config import AgentSettings
from agent_infra_agent.evolution.experience_store import ExperienceStore
from agent_infra_agent.evolution.learning_loop import LearningLoop
from agent_infra_agent.evolution.session_searcher import SessionSearcher
from agent_infra_agent.evolution.skill_refiner import SkillRefiner
from agent_infra_agent.evolution.user_modeler import UserModeler
from agent_infra_agent.evolution.user_profile_store import UserProfileStore

logger = structlog.get_logger(__name__)


class EvolutionEngine:
    """进化引擎，协调学习循环、技能精炼和用户建模"""

    def __init__(self, settings: AgentSettings | None = None):
        self._settings = settings or AgentSettings()
        self._experience_store = ExperienceStore(
            max_experiences=self._settings.EVOLUTION_MAX_EXPERIENCES
        )
        self._learning_loop = LearningLoop(self._experience_store)
        self._skill_refiner = SkillRefiner()
        self._user_profile_store = UserProfileStore()
        self._user_modeler = UserModeler(self._user_profile_store)
        self._session_searcher = SessionSearcher()
        self._stats = {
            "tasks_completed": 0,
            "lessons_learned": 0,
            "skills_refined": 0,
            "user_profiles_built": 0,
        }
        self._logger = logger.bind(component="EvolutionEngine")

    async def on_task_complete(
        self,
        agent_id: str,
        task: dict[str, Any],
        result: dict[str, Any],
        feedback: dict[str, Any] | None = None,
    ) -> None:
        """任务完成后的回调，触发学习和精炼"""
        # 记录经验
        await self._experience_store.record(agent_id, task, result, feedback)
        self._stats["tasks_completed"] += 1

        # 记录会话摘要
        await self._session_searcher.record_session(
            session_id=task.get("task_id", "unknown"),
            agent_id=agent_id,
            messages_summary=str(task.get("description", ""))[:500],
            metadata={"result_status": result.get("status")},
        )

        # 定期触发学习
        if self._stats["tasks_completed"] % self._settings.EVOLUTION_LEARNING_INTERVAL == 0:
            experiences = await self._experience_store.get_experiences(agent_id)
            lessons = await self._learning_loop.analyze(experiences)
            await self._learning_loop.update_strategy(agent_id, lessons)
            self._stats["lessons_learned"] += 1
            self._logger.info("触发定期学习", agent_id=agent_id)

        # 成功任务触发技能精炼
        if result.get("status") == "completed":
            successful = await self._experience_store.get_experiences(agent_id, limit=20)
            successful_tasks = [
                e for e in successful
                if e.get("result", {}).get("status") == "completed"
            ]
            if len(successful_tasks) >= 3:
                skill = await self._skill_refiner.refine(agent_id, successful_tasks)
                if skill.get("skill_id"):
                    await self._skill_refiner.register_skill(skill)
                    self._stats["skills_refined"] += 1

        self._logger.debug("任务完成回调处理完毕", agent_id=agent_id)

    async def on_user_interaction(self, user_id: str, interaction_data: dict[str, Any]) -> None:
        """用户交互后的回调，更新用户画像"""
        await self._user_profile_store.update(user_id, interaction_data)
        self._stats["user_profiles_built"] += 1
        self._logger.debug("用户交互回调处理完毕", user_id=user_id)

    async def get_evolution_stats(self) -> dict[str, Any]:
        """获取进化统计信息"""
        return {
            **self._stats,
            "evolution_enabled": self._settings.EVOLUTION_ENABLED,
            "registered_skills": len(self._skill_refiner.list_skills()),
            "session_searcher": self._session_searcher.get_stats(),
        }

    async def get_relevant_skills(self, task_description: str) -> list[dict[str, Any]]:
        """技能提醒：根据任务描述查找相关技能

        Hermes 风格的 skill nudge 机制，
        在 Agent 开始新任务时主动推荐已提炼的技能
        """
        all_skills = self._skill_refiner.list_skills()
        relevant = []
        lower_desc = task_description.lower()

        for skill_id in all_skills:
            skill = self._skill_refiner.get_skill(skill_id)
            if skill is None:
                continue

            # 基于关键词匹配
            skill_tags = skill.get("tags", [])
            skill_name = skill.get("name", skill_id).lower()
            skill_desc = skill.get("description", "").lower()

            match_score = 0.0
            desc_words = set(lower_desc.split())

            # 标签匹配
            for tag in skill_tags:
                if tag.lower() in desc_words:
                    match_score += 0.3

            # 名称匹配
            if any(w in skill_name for w in desc_words if len(w) > 2):
                match_score += 0.4

            # 描述匹配
            if any(w in skill_desc for w in desc_words if len(w) > 2):
                match_score += 0.2

            if match_score > 0.2:
                relevant.append({
                    "skill_id": skill_id,
                    "name": skill.get("name", skill_id),
                    "description": skill.get("description", ""),
                    "match_score": match_score,
                    "suggestion": (
                        f"建议使用技能 '{skill.get('name', skill_id)}'："
                        f"{skill.get('description', '无描述')}"
                    ),
                })

        # 按匹配度排序
        relevant.sort(key=lambda x: x["match_score"], reverse=True)
        return relevant[:5]

    async def search_sessions(
        self, query: str, agent_id: str | None = None, limit: int = 5
    ) -> list[dict[str, Any]]:
        """搜索历史会话记录"""
        return await self._session_searcher.search(query, agent_id=agent_id, limit=limit)
