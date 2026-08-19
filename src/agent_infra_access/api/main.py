import asyncio
import time
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

import redis.asyncio as aioredis
import structlog
from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response
from fastapi.security import APIKeyHeader
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import FileResponse
from starlette.websockets import WebSocketState

from agent_infra_access import __version__
from agent_infra_access.channels import DiscordChannelAdapter, SlackChannelAdapter
from agent_infra_access.config import Settings
from agent_infra_access.converters.rest_api import RestAPIMessage
from agent_infra_access.converters.web_portal import WebPortalMessage
from agent_infra_access.integration import AccessIntegrationManager
from agent_infra_access.middleware.cache import CacheMiddleware
from agent_infra_access.middleware.error_handler import (
    AppException,
    app_exception_handler,
    global_exception_handler,
    http_exception_handler,
    validation_exception_handler,
)
from agent_infra_access.middleware.metrics import (
    MetricsMiddleware,
    metrics,
    render_prometheus,
)
from agent_infra_access.middleware.rate_limit import RateLimitMiddleware
from agent_infra_access.middleware.safety import (
    check_inbound_safe,
    guardrails_enabled_from_env,
    SafetyMiddleware,
)
from agent_infra_access.models import ChannelType, User
from agent_infra_access.routing.circuit_breaker import (
    CircuitBreaker,
    ResilientDownstream,
)
from agent_infra_access.routing.engine import RoutingEngine
from agent_infra_access.routing.mock_downstream import MockDownstreamService
from agent_infra_access.routing.rule_based_router import RuleBasedRouter
from agent_infra_access.session import (
    InMemoryMessageStore,
    InMemorySessionStore,
    MessageStore,
    RedisMessageStore,
    RedisSessionStore,
    SessionManager,
    SessionStore,
)
from agent_infra_access.websocket.manager import ConnectionManager, StreamingOutput

from .admin import router as admin_router
from .deps import (
    get_settings,
    register_api_key_users,
    require_permission,
    verify_api_key,
)

logger = structlog.get_logger(__name__)


def _build_redis_client(settings: Settings):
    """构建共享 Redis 客户端；未配置或初始化失败时返回 None（降级为内存）。"""
    if settings.SESSION_STORE == "redis" and settings.REDIS_URL:
        try:
            client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
            logger.info("Redis 客户端已初始化", redis_url=settings.REDIS_URL)
            return client
        except Exception as exc:  # noqa: BLE001
            logger.warning("Redis 客户端初始化失败，已降级为内存", error=str(exc))
    return None


def _build_session_store(settings: Settings, redis_client) -> SessionStore:
    if redis_client is not None:
        logger.info("会话存储已切换为 Redis（多副本共享）")
        return RedisSessionStore(redis_client, ttl=settings.SESSION_TTL)
    logger.info("使用内存会话存储（单副本，重启即丢失）")
    return InMemorySessionStore()


def _build_message_store(settings: Settings, redis_client) -> MessageStore:
    if redis_client is not None:
        logger.info("消息存储已切换为 Redis（多副本共享、可恢复）")
        return RedisMessageStore(redis_client, ttl=settings.SESSION_TTL)
    return InMemoryMessageStore()


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings()
    app.state.settings = settings

    redis_client = _build_redis_client(settings)
    app.state.redis_client = redis_client
    app.state.session_store: SessionStore = _build_session_store(settings, redis_client)
    app.state.message_store = _build_message_store(settings, redis_client)
    app.state.session_manager = SessionManager(app.state.session_store)
    app.state.router = RuleBasedRouter()
    app.state.downstream = MockDownstreamService()

    # 下游韧性包装：超时（必选，默认 30s）+ 可选熔断
    breaker = None
    if settings.ENABLE_CIRCUIT_BREAKER:
        breaker = CircuitBreaker(
            failure_threshold=settings.CIRCUIT_BREAKER_FAILURE_THRESHOLD,
            recovery_seconds=settings.CIRCUIT_BREAKER_RECOVERY_SECONDS,
        )
        logger.info("已启用下游熔断", threshold=settings.CIRCUIT_BREAKER_FAILURE_THRESHOLD)
    if settings.DOWNSTREAM_TIMEOUT_SECONDS or breaker:
        app.state.downstream = ResilientDownstream(
            app.state.downstream,
            timeout=settings.DOWNSTREAM_TIMEOUT_SECONDS or None,
            breaker=breaker,
        )

    app.state.routing_engine = RoutingEngine(
        router=app.state.router,
        downstream=app.state.downstream,
        session_manager=app.state.session_manager,
        message_store=app.state.message_store,
    )
    app.state.integration_manager = AccessIntegrationManager()
    await app.state.integration_manager.initialize()
    # 将 API Key 映射为 RBAC 用户，使资源级授权可解析角色
    register_api_key_users(app.state.integration_manager, settings)

    app.state.ws_manager = ConnectionManager()
    app.state.streaming_output = StreamingOutput(app.state.ws_manager)

    # 默认测试密钥告警（生产必须通过 API_KEYS 环境变量配置独立密钥）
    if settings.using_default_api_keys:
        logger.warning(
            "检测到默认测试 API 密钥，生产环境必须设置 API_KEYS 环境变量配置独立密钥",
            default_keys=settings.API_KEYS,
        )

    # 渠道适配器：启动失败仅降级，不阻断主服务
    slack_adapter = SlackChannelAdapter(settings, app.state.routing_engine)
    discord_adapter = DiscordChannelAdapter(settings, app.state.routing_engine)
    for adapter in (slack_adapter, discord_adapter):
        try:
            await adapter.start()
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "渠道适配器启动失败，已降级为不可用",
                adapter=type(adapter).__name__,
                error=str(exc),
            )
    app.state.slack_adapter = slack_adapter
    app.state.discord_adapter = discord_adapter

    app.state.ready = True
    yield
    app.state.ready = False

    # 优雅关闭：等待在途 HTTP 请求与 WS 消息处理完成（最多 GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS）
    deadline = time.time() + settings.GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS
    while metrics.in_flight > 0 and time.time() < deadline:
        await asyncio.sleep(0.2)
    if metrics.in_flight > 0:
        logger.warning(
            "优雅关闭超时，仍有在途请求被强制终止", in_flight=metrics.in_flight
        )

    try:
        await slack_adapter.stop()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Slack 适配器关闭异常", error=str(exc))
    try:
        await discord_adapter.stop()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Discord 适配器关闭异常", error=str(exc))
    await app.state.integration_manager.shutdown()


app = FastAPI(lifespan=lifespan, title="Agent Infra Access API", version=__version__)

# 中间件顺序（自外向内 = 最先执行 → 最后执行）：
#   指标(Metrics) → 安全围栏(Safety) → 限流(RateLimit) → 缓存(Cache)
# 说明：Starlette 中最后 add_middleware 的在最外层，故此处 Metrics 在后、Cache 在前。
# SafetyMiddleware 默认关闭，仅在 ENABLE_AI_GUARDRAILS=true 且能力层可用时生效。
app.add_middleware(CacheMiddleware, default_ttl=300, max_cache_size=1000)
app.add_middleware(RateLimitMiddleware, max_requests=100, window_seconds=60)
app.add_middleware(SafetyMiddleware)
app.add_middleware(MetricsMiddleware)

# 注册异常处理器
app.add_exception_handler(AppException, app_exception_handler)
app.add_exception_handler(StarletteHTTPException, http_exception_handler)
app.add_exception_handler(422, validation_exception_handler)
app.add_exception_handler(Exception, global_exception_handler)

app.include_router(admin_router)

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def get_routing_engine(request: Request):
    return request.app.state.routing_engine


async def get_message_store(request: Request) -> MessageStore:
    return request.app.state.message_store


async def get_session_manager(request: Request):
    return request.app.state.session_manager


async def verify_ws_api_key(websocket: WebSocket) -> str | None:
    """校验 WebSocket 连接的 API Key，失败返回 None（调用方应关闭连接）。"""
    api_key = websocket.headers.get("X-API-Key")
    settings: Settings = websocket.app.state.settings
    if not api_key or api_key not in settings.API_KEYS:
        return None
    return api_key


@app.get("/health")
async def health_check():
    return {"status": "healthy", "service": "agent-infra-access"}


@app.get("/health/live")
async def liveness():
    """存活探针：进程未崩溃即返回 200。"""
    return {"status": "alive", "service": "agent-infra-access"}


@app.get("/health/ready")
async def readiness(request: Request):
    """就绪探针：集成管理器初始化完成、核心依赖可用时返回 200，否则 503。"""
    ready = getattr(request.app.state, "ready", False)
    if not ready:
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "service": "agent-infra-access"},
        )
    return {"status": "ready", "service": "agent-infra-access"}


@app.get("/metrics")
async def prometheus_metrics(request: Request):
    """Prometheus 指标导出（文本格式）。"""
    return Response(render_prometheus(request.app), media_type="text/plain; version=0.0.4")


@app.post(
    "/api/messages",
    dependencies=[Depends(require_permission("write", "*"))],
)
async def send_message(
    message: RestAPIMessage,
    user_id: str | None = None,
    session_id: UUID | None = None,
    routing_engine: RoutingEngine = Depends(get_routing_engine),
):
    user = User(id=user_id or "api-user")
    channel_response, session = await routing_engine.process_channel_message(
        channel_type=ChannelType.REST_API,
        channel_message=message,
        user=user,
        session_id=session_id,
    )
    return {"response": channel_response, "session_id": str(session.id)}


@app.get(
    "/api/messages/{session_id}",
    dependencies=[Depends(require_permission("read", "*"))],
)
async def get_message_history(
    session_id: UUID,
    message_store: MessageStore = Depends(get_message_store),
):
    messages = await message_store.get_by_session(session_id)
    return {"session_id": str(session_id), "messages": messages}


@app.websocket("/ws/messages/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: UUID, user_id: str | None = None):
    # 鉴权：缺失或错误直接关闭（1008 = Policy Violation）
    if not await verify_ws_api_key(websocket):
        await websocket.close(code=1008)
        return

    ws_manager: ConnectionManager = websocket.app.state.ws_manager
    streaming: StreamingOutput = websocket.app.state.streaming_output
    await ws_manager.connect(websocket, str(session_id), user_id)
    await streaming.start_stream(str(session_id))
    guardrails_on = guardrails_enabled_from_env()
    try:
        while True:
            data = await websocket.receive_json()
            await metrics.inc_in_flight()
            try:
                if data.get("type") == "interrupt":
                    await streaming.stop_stream(str(session_id))
                    await websocket.send_json({"type": "interrupt_ack"})
                    continue

                message = WebPortalMessage(**data.get("message", data))
                content = getattr(message, "content", "") or ""

                # 消息级安全围栏（与 HTTP 共用同一管线；未启用则直通）
                if guardrails_on and not await check_inbound_safe(content):
                    await streaming.stream_error(
                        str(session_id), "消息包含不安全内容，已被安全围栏拦截"
                    )
                    await websocket.send_json({
                        "type": "response",
                        "error": "消息包含不安全内容，已被安全围栏拦截",
                        "session_id": str(session_id),
                    })
                    continue

                user = User(id=user_id or "web-user")
                routing_engine = websocket.app.state.routing_engine

                await streaming.stream_chunk(
                    str(session_id), "正在处理您的请求...", "thought"
                )

                channel_response, session = await routing_engine.process_channel_message(
                    channel_type=ChannelType.WEB_PORTAL,
                    channel_message=message,
                    user=user,
                    session_id=session_id,
                )

                await streaming.stream_complete(
                    str(session_id),
                    channel_response.content
                    if hasattr(channel_response, "content")
                    else str(channel_response),
                )

                await websocket.send_json({
                    "type": "response",
                    "response": channel_response.model_dump()
                    if hasattr(channel_response, "model_dump")
                    else str(channel_response),
                    "session_id": str(session.id),
                })
            except WebSocketDisconnect:
                raise
            finally:
                await metrics.dec_in_flight()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket, str(session_id))
        await streaming.stop_stream(str(session_id))
    finally:
        # 若连接仍处于异常状态，确保最终关闭
        if websocket.application_state != WebSocketState.DISCONNECTED:
            try:
                await websocket.close()
            except RuntimeError:
                pass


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
