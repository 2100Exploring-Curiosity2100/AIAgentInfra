"""多 Agent 编排引擎与通信协议包

导出通信协议、任务分发、共享状态协调、冲突消解与协作编排门面的全部公共类。
"""

from .conflict_resolver import (
    ConflictResolution,
    ConflictResolver,
    LastWriteWinsResolver,
    PriorityResolver,
    VotingResolver,
)
from .coordinator import FieldVersion, StateConflict, StateCoordinator
from .dispatcher import (
    CapabilityMatchStrategy,
    CollaborativeAgent,
    DispatchStrategy,
    DispatchTask,
    PriorityStrategy,
    RoundRobinStrategy,
    TaskDispatcher,
    create_dispatch_strategy,
)
from .orchestrator import CollaborationResult, MultiAgentOrchestrator
from .protocol import AgentEnvelope, AgentMessage, MessageType

__all__ = [
    "AgentEnvelope",
    "AgentMessage",
    "CapabilityMatchStrategy",
    "CollaborationResult",
    "CollaborativeAgent",
    "ConflictResolution",
    "ConflictResolver",
    "DispatchStrategy",
    "DispatchTask",
    "FieldVersion",
    "LastWriteWinsResolver",
    "MessageType",
    "MultiAgentOrchestrator",
    "PriorityResolver",
    "PriorityStrategy",
    "RoundRobinStrategy",
    "StateConflict",
    "StateCoordinator",
    "TaskDispatcher",
    "VotingResolver",
    "create_dispatch_strategy",
]
