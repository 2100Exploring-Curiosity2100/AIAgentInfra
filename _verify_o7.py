"""O7 hot-reload verification (temporary, no CJK)."""

import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from agent_infra_agent.config import AgentSettings
from agent_infra_agent.kanban import HeartbeatConfig, KanbanManager
from agent_infra_agent.goal import GoalManager
from agent_infra_capability.memory.active_memory import ActiveMemoryConfig, ActiveMemoryEngine, RecallMode


async def main():
    # AgentSettings.reload returns fresh instance
    s1 = AgentSettings()
    s2 = AgentSettings.reload()
    assert isinstance(s2, AgentSettings)
    print("O7 reload OK")

    # Kanban update_config
    km = KanbanManager()
    km.update_config(HeartbeatConfig(timeout_seconds=120.0, interval_seconds=40.0))
    assert km._heartbeat_config.timeout_seconds == 120.0
    print("O7 kanban update_config OK")

    # Goal update_config
    gm = GoalManager(max_active_goals=3)
    gm.update_config(max_active_goals=7)
    assert gm._max_active_goals == 7
    print("O7 goal update_config OK")

    # ActiveMemory update_config
    eng = ActiveMemoryEngine(config=ActiveMemoryConfig(enabled=False, max_recall_items=3))
    eng.update_config(ActiveMemoryConfig(enabled=False, max_recall_items=9))
    assert eng.config.max_recall_items == 9
    print("O7 active_memory update_config OK")

    print("ALL O7 VERIFY OK")


if __name__ == "__main__":
    asyncio.run(main())
