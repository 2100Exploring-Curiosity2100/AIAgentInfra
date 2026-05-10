from langgraph.checkpoint.memory import InMemorySaver
from typing import Optional


def create_sqlite_checkpointer(
    db_path: str = ":memory:",
) -> InMemorySaver:
    # Using InMemorySaver for now (we'll add SQLite later)
    return InMemorySaver()
