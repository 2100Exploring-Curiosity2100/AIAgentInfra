from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver

from agent_infra_orchestration.checkpoints.sqlite import create_sqlite_checkpointer

try:
    from agent_infra_orchestration.checkpoints.redis import create_redis_checkpointer
    HAS_REDIS = True
except ImportError:
    HAS_REDIS = False


def create_checkpointer(
    backend: str = "sqlite",
    **kwargs: Any,
) -> BaseCheckpointSaver:
    if backend == "sqlite":
        return create_sqlite_checkpointer(**kwargs)
    elif backend == "redis":
        if not HAS_REDIS:
            raise ImportError(
                "Redis checkpointer requires redis dependency. "
                "Please install it or use sqlite backend."
            )
        return create_redis_checkpointer(**kwargs)
    else:
        raise ValueError(
            f"Unsupported backend: {backend}. Supported backends: sqlite, redis (optional)"
        )
