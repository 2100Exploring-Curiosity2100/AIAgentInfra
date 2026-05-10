from langgraph.checkpoint.memory import InMemorySaver
import redis
from typing import Optional


def create_redis_checkpointer(
    url: str = "redis://localhost:6379",
    namespace: Optional[str] = None,
) -> InMemorySaver:
    # Using InMemorySaver for now (we'll add Redis later)
    return InMemorySaver()
