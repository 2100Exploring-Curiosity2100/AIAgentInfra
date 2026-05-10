import pytest
from fastapi.testclient import TestClient
from uuid import UUID

from src.agent_infra_access.api.main import app
from src.agent_infra_access.config import Settings
from src.agent_infra_access.session import (
    SessionManager,
    InMemorySessionStore,
    InMemoryMessageStore,
)
from src.agent_infra_access.routing.engine import RoutingEngine
from src.agent_infra_access.routing.mock_downstream import MockDownstreamService
from src.agent_infra_access.routing.rule_based_router import RuleBasedRouter


@pytest.fixture
def client():
    settings = Settings()
    app.state.settings = settings
    app.state.session_store = InMemorySessionStore()
    app.state.message_store = InMemoryMessageStore()
    app.state.session_manager = SessionManager(app.state.session_store)
    app.state.router = RuleBasedRouter()
    app.state.downstream = MockDownstreamService()
    app.state.routing_engine = RoutingEngine(
        router=app.state.router,
        downstream=app.state.downstream,
        session_manager=app.state.session_manager,
        message_store=app.state.message_store
    )
    return TestClient(app)


def test_health_check(client):
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"


def test_send_message_unauthorized(client):
    response = client.post("/api/messages", json={"content": "Hello"})
    assert response.status_code == 401


def test_send_message_authorized(client):
    response = client.post(
        "/api/messages",
        json={"content": "Hello"},
        headers={"X-API-Key": "test-key-123"}
    )
    assert response.status_code == 200
    data = response.json()
    assert "response" in data
    assert "session_id" in data
    assert UUID(data["session_id"])
    assert data["response"]["content"] is not None


def test_get_message_history(client):
    send_response = client.post(
        "/api/messages",
        json={"content": "Test history"},
        headers={"X-API-Key": "test-key-123"}
    )
    session_id = send_response.json()["session_id"]
    history_response = client.get(
        f"/api/messages/{session_id}",
        headers={"X-API-Key": "test-key-123"}
    )
    assert history_response.status_code == 200
    data = history_response.json()
    assert data["session_id"] == session_id
    assert len(data["messages"]) == 2


def test_websocket_endpoint(client):
    session_id = UUID(int=1)

    with client.websocket_connect(f"/ws/messages/{session_id}") as websocket:
        websocket.send_json({"content": "Hello from WebSocket"})
        response = websocket.receive_json()
        assert "response" in response
        assert "session_id" in response
        assert response["response"]["content"] is not None
