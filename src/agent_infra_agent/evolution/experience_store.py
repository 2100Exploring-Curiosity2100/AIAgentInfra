import json
from typing import Any, Dict, List, Optional

import structlog

logger = structlog.get_logger(__name__)


class ExperienceStore:
    """经验存储，记录 Agent 的执行经验，支持内存存储和可选持久化"""

    def __init__(self, max_experiences: int = 1000, persist_path: Optional[str] = None):
        self._experiences: Dict[str, List[Dict[str, Any]]] = {}
        self._max_experiences = max_experiences
        self._persist_path = persist_path
        self._logger = logger.bind(component="ExperienceStore")

    async def record(
        self,
        agent_id: str,
        task: Dict[str, Any],
        result: Dict[str, Any],
        feedback: Optional[Dict[str, Any]] = None,
    ) -> None:
        """记录一条执行经验"""
        experience = {
            "agent_id": agent_id,
            "task": task,
            "result": result,
            "feedback": feedback or {},
        }
        if agent_id not in self._experiences:
            self._experiences[agent_id] = []
        self._experiences[agent_id].append(experience)

        # 超出上限时移除最旧的经验
        if len(self._experiences[agent_id]) > self._max_experiences:
            self._experiences[agent_id] = self._experiences[agent_id][-self._max_experiences:]

        self._logger.debug("记录经验", agent_id=agent_id, total=len(self._experiences[agent_id]))

        # 可选持久化
        if self._persist_path:
            await self._persist()

    async def get_experiences(self, agent_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        """获取指定 Agent 的历史经验"""
        experiences = self._experiences.get(agent_id, [])
        return experiences[-limit:]

    async def _persist(self) -> None:
        """将经验持久化到文件"""
        try:
            with open(self._persist_path, "w", encoding="utf-8") as f:
                json.dump(self._experiences, f, ensure_ascii=False, indent=2)
        except Exception as e:
            self._logger.error("持久化经验失败", error=str(e))
