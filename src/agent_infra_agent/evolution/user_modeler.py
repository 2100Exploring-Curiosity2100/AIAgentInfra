from datetime import datetime, timezone
from typing import Any

import structlog

from agent_infra_agent.evolution.user_profile_store import UserProfileStore

logger = structlog.get_logger(__name__)


class UserModeler:
    """用户建模器，构建用户偏好模型并生成个性化推荐"""

    def __init__(self, profile_store: UserProfileStore):
        self._profile_store = profile_store
        self._logger = logger.bind(component="UserModeler")

    async def build_profile(
        self, user_id: str, interactions: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """根据交互历史构建用户偏好模型"""
        # 先将交互数据存入画像
        for interaction in interactions:
            await self._profile_store.update(user_id, interaction)

        # 获取当前画像
        profile = await self._profile_store.get(user_id)

        # 构建偏好模型
        task_type_counts: dict[str, int] = {}
        for interaction in profile.get("interactions", []):
            task_type = interaction.get("task_type", "unknown")
            task_type_counts[task_type] = task_type_counts.get(task_type, 0) + 1

        preference_model = {
            "user_id": user_id,
            "interaction_count": len(profile.get("interactions", [])),
            "task_type_distribution": task_type_counts,
            "stored_preferences": profile.get("preferences", {}),
        }

        self._logger.info(
            "构建用户偏好模型",
            user_id=user_id,
            interaction_count=preference_model["interaction_count"],
        )

        return preference_model

    async def get_recommendations(self, user_id: str) -> list[dict[str, Any]]:
        """根据用户画像生成个性化推荐"""
        profile = await self._profile_store.get(user_id)
        preferences = profile.get("preferences", {})
        interactions = profile.get("interactions", [])

        recommendations = []

        # 基于偏好任务类型推荐
        preferred_type = preferences.get("preferred_task_type")
        if preferred_type:
            recommendations.append({
                "type": "task_type",
                "value": preferred_type,
                "reason": "基于用户历史偏好",
            })

        # 基于交互频率推荐
        if len(interactions) > 5:
            recommendations.append({
                "type": "engagement",
                "value": "high",
                "reason": "用户交互频繁，建议提供高级功能",
            })

        if not recommendations:
            recommendations.append({
                "type": "default",
                "value": "general",
                "reason": "暂无足够数据，使用默认推荐",
            })

        self._logger.debug("生成个性化推荐", user_id=user_id, count=len(recommendations))
        return recommendations

    async def build_deep_profile(
        self, user_id: str, interactions: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """构建 Honcho 风格的深度用户画像

        包含多维度偏好：专业领域、交互风格、任务偏好、技术栈偏好
        """
        profile = await self._profile_store.get(user_id) or {}

        # 分析专业领域
        domains = {}
        # 分析交互风格
        interaction_styles = {"concise": 0, "detailed": 0, "technical": 0}
        # 分析任务偏好
        task_preferences = {}
        # 分析技术栈偏好
        tech_stack = {}

        for interaction in interactions:
            task_type = interaction.get("task_type", "unknown")
            task_preferences[task_type] = task_preferences.get(task_type, 0) + 1

            content = str(interaction.get("content", "")).lower()
            if any(w in content for w in ["代码", "编程", "code", "develop"]):
                domains["development"] = domains.get("development", 0) + 1
                tech_stack["programming"] = tech_stack.get("programming", 0) + 1
            if any(w in content for w in ["数据", "分析", "data", "analyze"]):
                domains["data_science"] = domains.get("data_science", 0) + 1
            if any(w in content for w in ["运维", "部署", "ops", "deploy"]):
                domains["operations"] = domains.get("operations", 0) + 1
            if any(w in content for w in ["研究", "research"]):
                domains["research"] = domains.get("research", 0) + 1

            # 交互风格推断
            if len(content) < 50:
                interaction_styles["concise"] += 1
            elif len(content) > 200:
                interaction_styles["detailed"] += 1
            if any(w in content for w in ["api", "架构", "架构", "系统", "性能"]):
                interaction_styles["technical"] += 1

        deep_profile = {
            "user_id": user_id,
            "domains": domains,
            "interaction_style": (
                max(interaction_styles, key=interaction_styles.get)
                if any(interaction_styles.values())
                else "balanced"
            ),
            "task_preferences": task_preferences,
            "tech_stack": tech_stack,
            "total_interactions": len(interactions),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

        # 合并到现有画像
        profile["deep_profile"] = deep_profile
        await self._profile_store.store(user_id, profile)
        return deep_profile

    async def get_personalized_recommendations(self, user_id: str) -> dict[str, Any]:
        """基于深度用户画像的个性化推荐"""
        profile = await self._profile_store.get(user_id) or {}
        deep_profile = profile.get("deep_profile", {})

        recommendations = {
            "preferred_agent_types": [],
            "suggested_tools": [],
            "suggested_skills": [],
        }

        # 基于专业领域推荐 Agent 类型
        domains = deep_profile.get("domains", {})
        if domains.get("development", 0) > 2:
            recommendations["preferred_agent_types"].append("code")
        if domains.get("data_science", 0) > 2:
            recommendations["preferred_agent_types"].append("data")
        if domains.get("operations", 0) > 2:
            recommendations["preferred_agent_types"].append("ops")
        if domains.get("research", 0) > 2:
            recommendations["preferred_agent_types"].append("research")

        # 基于技术栈推荐工具
        tech_stack = deep_profile.get("tech_stack", {})
        if tech_stack.get("programming", 0) > 0:
            recommendations["suggested_tools"].extend(["code_execute", "file_write"])
        if domains.get("data_science", 0) > 0:
            recommendations["suggested_tools"].extend(["data_query", "visualization"])

        return recommendations
