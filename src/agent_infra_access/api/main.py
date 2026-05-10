from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.security import APIKeyHeader
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import FileResponse

from agent_infra_access.config import Settings
from agent_infra_access.channels import SlackChannelAdapter, DiscordChannelAdapter
from agent_infra_access.converters.rest_api import RestAPIMessage
from agent_infra_access.converters.web_portal import WebPortalMessage
from agent_infra_access.models import ChannelType, User
from agent_infra_access.routing.engine import RoutingEngine
from agent_infra_access.routing.mock_downstream import MockDownstreamService
from agent_infra_access.routing.rule_based_router import RuleBasedRouter
from agent_infra_access.session import (
    SessionManager,
    InMemorySessionStore,
    InMemoryMessageStore,
    MessageStore,
)
from agent_infra_access.integration import AccessIntegrationManager
from agent_infra_access.context.context import ExecutionContext
from agent_infra_access.permission.rbac import PermissionChecker
from agent_infra_access.permission.risk import RiskAssessor
from agent_infra_access.websocket.manager import ConnectionManager, StreamingOutput
from agent_infra_access.middleware.rate_limit import RateLimitMiddleware
from agent_infra_access.middleware.cache import CacheMiddleware
from agent_infra_access.middleware.error_handler import (
    app_exception_handler,
    http_exception_handler,
    validation_exception_handler,
    global_exception_handler,
    AppException,
)
from .admin import router as admin_router


@asynccontextmanager
async def lifespan(app: FastAPI):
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
    app.state.integration_manager = AccessIntegrationManager()
    await app.state.integration_manager.initialize()
    app.state.ws_manager = ConnectionManager()
    app.state.streaming_output = StreamingOutput(app.state.ws_manager)
    slack_adapter = SlackChannelAdapter(settings, app.state.routing_engine)
    discord_adapter = DiscordChannelAdapter(settings, app.state.routing_engine)
    await slack_adapter.start()
    await discord_adapter.start()
    yield
    await slack_adapter.stop()
    await discord_adapter.stop()
    await app.state.integration_manager.shutdown()


app = FastAPI(lifespan=lifespan, title="Agent Infra Access API", version="0.1.0")

# 添加中间件
app.add_middleware(RateLimitMiddleware, max_requests=100, window_seconds=60)
app.add_middleware(CacheMiddleware, default_ttl=300, max_cache_size=1000)

# 注册异常处理器
app.add_exception_handler(AppException, app_exception_handler)
app.add_exception_handler(StarletteHTTPException, http_exception_handler)
app.add_exception_handler(422, validation_exception_handler)
app.add_exception_handler(Exception, global_exception_handler)

app.include_router(admin_router)

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def get_settings(request: Request):
    return request.app.state.settings


async def get_routing_engine(request: Request):
    return request.app.state.routing_engine


async def get_message_store(request: Request) -> MessageStore:
    return request.app.state.message_store


async def get_session_manager(request: Request):
    return request.app.state.session_manager


async def verify_api_key(
    api_key: Annotated[str | None, Depends(api_key_header)],
    settings: Annotated[Settings, Depends(get_settings)]
):
    if not api_key or api_key not in settings.API_KEYS:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")
    return api_key


@app.get("/health")
async def health_check():
    return {"status": "healthy", "service": "agent-infra-access"}


@app.post("/api/messages", dependencies=[Depends(verify_api_key)])
async def send_message(
    message: RestAPIMessage,
    user_id: str | None = None,
    session_id: UUID | None = None,
    routing_engine: RoutingEngine = Depends(get_routing_engine)
):
    user = User(id=user_id or "api-user")
    channel_response, session = await routing_engine.process_channel_message(
        channel_type=ChannelType.REST_API,
        channel_message=message,
        user=user,
        session_id=session_id
    )
    return {"response": channel_response, "session_id": str(session.id)}


@app.get("/api/messages/{session_id}", dependencies=[Depends(verify_api_key)])
async def get_message_history(
    session_id: UUID,
    message_store: MessageStore = Depends(get_message_store)
):
    messages = await message_store.get_by_session(session_id)
    return {"session_id": str(session_id), "messages": messages}


@app.websocket("/ws/messages/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: UUID, user_id: str | None = None):
    ws_manager: ConnectionManager = websocket.app.state.ws_manager
    streaming: StreamingOutput = websocket.app.state.streaming_output
    await ws_manager.connect(websocket, str(session_id), user_id)
    await streaming.start_stream(str(session_id))
    try:
        while True:
            data = await websocket.receive_json()
            
            if data.get("type") == "interrupt":
                await streaming.stop_stream(str(session_id))
                await websocket.send_json({"type": "interrupt_ack"})
                continue

            message = WebPortalMessage(**data.get("message", {}))
            user = User(id=user_id or "web-user")
            routing_engine = websocket.app.state.routing_engine
            
            await streaming.stream_chunk(
                str(session_id),
                "正在处理您的请求...",
                "thought"
            )
            
            channel_response, session = await routing_engine.process_channel_message(
                channel_type=ChannelType.WEB_PORTAL,
                channel_message=message,
                user=user,
                session_id=session_id
            )
            
            await streaming.stream_complete(
                str(session_id),
                channel_response.content if hasattr(channel_response, 'content') else str(channel_response)
            )
            
            await websocket.send_json({
                "type": "response",
                "response": channel_response.model_dump() if hasattr(channel_response, 'model_dump') else str(channel_response),
                "session_id": str(session.id)
            })
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket, str(session_id))
        await streaming.stop_stream(str(session_id))


try:
    app.mount("/static", StaticFiles(directory="static"), name="static")
except Exception:
    pass


@app.get("/")
async def root():
    try:
        return FileResponse("static/index.html")
    except Exception:
        return {"message": "Agent Infra Access API is running. Check /docs for documentation."}
