import asyncio
from starlette.websockets import WebSocketDisconnect
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from agent_infra_access.api.deps import register_api_key_users
from agent_infra_access.api.main import app
from agent_infra_access.config import Settings
from agent_infra_access.integration import AccessIntegrationManager
from agent_infra_access.middleware.cache import CacheStrategy
from agent_infra_access.routing.engine import RoutingEngine
from agent_infra_access.routing.mock_downstream import MockDownstreamService
from agent_infra_access.routing.rule_based_router import RuleBasedRouter
from agent_infra_access.session import (
    InMemoryMessageStore,
    InMemorySessionStore,
    SessionManager,
)
from agent_infra_access.websocket.manager import ConnectionManager, StreamingOutput


def _build_state(app, settings: Settings) -> None:
    """构造 app.state（等价于 lifespan 的核心步骤，供测试复用）。"""
    app.state.settings = settings
    app.state.redis_client = None
    app.state.session_store = InMemorySessionStore()
    app.state.message_store = InMemoryMessageStore()
    app.state.session_manager = SessionManager(app.state.session_store)
    app.state.router = RuleBasedRouter()
    app.state.downstream = MockDownstreamService()
    app.state.routing_engine = RoutingEngine(
        router=app.state.router,
        downstream=app.state.downstream,
        session_manager=app.state.session_manager,
        message_store=app.state.message_store,
    )
    integration = AccessIntegrationManager()
    # 仅注册默认角色（admin/user/viewer），无需启动插件/上下文注入
    integration._setup_default_roles()
    app.state.integration_manager = integration
    register_api_key_users(integration, settings)
    app.state.ws_manager = ConnectionManager()
    app.state.streaming_output = StreamingOutput(app.state.ws_manager)
    app.state.ready = True


@pytest.fixture
def client():
    _build_state(app, Settings())
    return TestClient(app)


@pytest.fixture
def rbac_client():
    """同时包含 admin 与 viewer 两个 API Key，用于验证 RBAC 分级。"""
    settings = Settings(
        API_KEYS=["admin-key", "viewer-key"],
        API_KEY_ROLES={"admin-key": ["admin"], "viewer-key": ["viewer"]},
    )
    _build_state(app, settings)
    return TestClient(app)


def test_health_check(client):
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"


def test_health_live(client):
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json()["status"] == "alive"


def test_health_ready(client):
    response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json()["status"] == "ready"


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


def test_websocket_endpoint_unauthorized(client):
    session_id = UUID(int=9)
    # 缺少 X-API-Key 应被拒绝（服务端以 1008 关闭连接）
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/ws/messages/{session_id}") as websocket:
            websocket.receive_json()


def test_websocket_endpoint(client):
    session_id = UUID(int=1)

    with client.websocket_connect(
        f"/ws/messages/{session_id}", headers={"X-API-Key": "test-key-123"}
    ) as websocket:
        websocket.send_json({"content": "Hello from WebSocket"})
        response = websocket.receive_json()
        while response.get("type") != "response":
            response = websocket.receive_json()
        assert "response" in response
        assert "session_id" in response
        assert response["response"]["content"] is not None


def test_cache_key_isolates_tenants():
    """不同 X-API-Key 必须生成不同缓存键，防止跨租户缓存泄漏。"""
    strategy = CacheStrategy()
    from starlette.requests import Request

    def make_request(key: str):
        scope = {
            "type": "http",
            "method": "GET",
            "path": "/api/messages/abc",
            "query_string": b"",
            "headers": [(b"x-api-key", key.encode())],
        }
        return Request(scope)

    key_a = strategy.get_cache_key(make_request("key-a"))
    key_b = strategy.get_cache_key(make_request("key-b"))
    assert key_a != key_b


# ===================== RBAC 分级验证 =====================

def test_rbac_viewer_cannot_write(rbac_client):
    response = rbac_client.post(
        "/api/messages",
        json={"content": "x"},
        headers={"X-API-Key": "viewer-key"},
    )
    assert response.status_code == 403


def test_rbac_viewer_can_read(rbac_client):
    create = rbac_client.post(
        "/api/messages",
        json={"content": "hi"},
        headers={"X-API-Key": "admin-key"},
    )
    session_id = create.json()["session_id"]
    response = rbac_client.get(
        f"/api/messages/{session_id}",
        headers={"X-API-Key": "viewer-key"},
    )
    assert response.status_code == 200


def test_rbac_unknown_key_forbidden(rbac_client):
    response = rbac_client.post(
        "/api/messages",
        json={"content": "x"},
        headers={"X-API-Key": "hacker"},
    )
    assert response.status_code == 401


# ===================== 指标导出 =====================

def test_metrics_endpoint(client):
    # 先制造一些请求，确保指标被采集
    client.get("/health")
    client.post("/api/messages", json={"content": "hi"}, headers={"X-API-Key": "test-key-123"})
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "http_requests_total" in response.text
    assert "app_in_flight_requests" in response.text
