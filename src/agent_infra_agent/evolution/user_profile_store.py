from typing import Any, Dict, Optional

import structlog

logger = structlog.get_logger(__name__)


class UserProfileStore:
    """用户画像存储，管理用户偏好和交互历史"""

    def __init__(self):
        self._profiles: Dict[str, Dict[str, Any]] = {}
        self._logger = logger.bind(component="UserProfileStore")

    async def store(self, user_id: str, preferences: Dict[str, Any]) -> None:
        """存储用户偏好"""
        if user_id not in self._profiles:
            self._profiles[user_id] = {"preferences": {}, "interactions": []}
        self._profiles[user_id]["preferences"].update(preferences)
        self._logger.debug("存储用户偏好", user_id=user_id)

    async def get(self, user_id: str) -> Dict[str, Any]:
        """获取用户画像"""
        return self._profiles.get(user_id, {"preferences": {}, "interactions": []})

    async def update(self, user_id: str, interaction_data: Dict[str, Any]) -> None:
        """根据交互数据更新用户画像"""
        if user_id not in self._profiles:
            self._profiles[user_id] = {"preferences": {}, "interactions": []}
        self._profiles[user_id]["interactions"].append(interaction_data)

        # 根据交互数据推断偏好
        inferred_prefs = self._infer_preferences(interaction_data)
        self._profiles[user_id]["preferences"].update(inferred_prefs)

        self._logger.debug("更新用户画像", user_id=user_id)

    def _infer_preferences(self, interaction_data: Dict[str, Any]) -> Dict[str, Any]:
        """从交互数据中推断用户偏好"""
        preferences = {}
        if "task_type" in interaction_data:
            preferences["preferred_task_type"] = interaction_data["task_type"]
        if "feedback" in interaction_data:
            preferences["last_feedback"] = interaction_data["feedback"]
        return preferences

    async def get_preferences(self, user_id: str, dimension: Optional[str] = None) -> Dict[str, Any]:
        """获取用户偏好，支持按维度查询"""
        profile = await self.get(user_id)
        if profile is None:
            return {}
        if dimension:
            return profile.get(dimension, {})
        return profile

    async def update_domain_preference(self, user_id: str, domain: str, weight: float = 1.0) -> None:
        """更新用户的专业领域偏好权重"""
        profile = await self.get(user_id) or {}
        domains = profile.get("domains", {})
        domains[domain] = domains.get(domain, 0) + weight
        profile["domains"] = domains
        await self.store(user_id, profile)
