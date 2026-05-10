"""WebSocket 管理器

提供 WebSocket 连接管理、消息广播和流式输出支持
"""
import asyncio
from typing import Any, Dict, List, Optional

import structlog
from fastapi import WebSocket

logger = structlog.get_logger(__name__)


class ConnectionManager:
    """WebSocket 连接管理器"""

    def __init__(self):
        self._active_connections: Dict[str, List[WebSocket]] = {}
        self._connection_metadata: Dict[str, Dict[str, Any]] = {}
        self._logger = logger.bind(component="ConnectionManager")

    async def connect(self, websocket: WebSocket, session_id: str, user_id: Optional[str] = None) -> None:
        """连接 WebSocket

        Args:
            websocket: WebSocket 实例
            session_id: 会话ID
            user_id: 用户ID
        """
        await websocket.accept()

        if session_id not in self._active_connections:
            self._active_connections[session_id] = []

        self._active_connections[session_id].append(websocket)
        self._connection_metadata[str(id(websocket))] = {
            "session_id": session_id,
            "user_id": user_id,
            "connected_at": asyncio.get_event_loop().time(),
        }

        self._logger.info("WebSocket 连接已建立", session_id=session_id, user_id=user_id)

    def disconnect(self, websocket: WebSocket, session_id: str) -> None:
        """断开 WebSocket 连接

        Args:
            websocket: WebSocket 实例
            session_id: 会话ID
        """
        if session_id in self._active_connections:
            try:
                self._active_connections[session_id].remove(websocket)
            except ValueError:
                pass

            if not self._active_connections[session_id]:
                del self._active_connections[session_id]

        metadata_id = str(id(websocket))
        if metadata_id in self._connection_metadata:
            del self._connection_metadata[metadata_id]

        self._logger.info("WebSocket 连接已断开", session_id=session_id)

    async def send_to_session(self, session_id: str, message: Dict[str, Any]) -> None:
        """向指定会话发送消息

        Args:
            session_id: 会话ID
            message: 消息内容
        """
        if session_id not in self._active_connections:
            return

        disconnected = []
        for connection in self._active_connections[session_id]:
            try:
                await connection.send_json(message)
            except Exception as e:
                self._logger.warning("发送消息失败", session_id=session_id, error=str(e))
                disconnected.append(connection)

        for conn in disconnected:
            self.disconnect(conn, session_id)

    async def send_to_user(self, user_id: str, message: Dict[str, Any]) -> None:
        """向指定用户的所有会话发送消息

        Args:
            user_id: 用户ID
            message: 消息内容
        """
        for session_id, connections in self._active_connections.items():
            for conn in connections:
                metadata = self._connection_metadata.get(str(id(conn)), {})
                if metadata.get("user_id") == user_id:
                    try:
                        await conn.send_json(message)
                    except Exception as e:
                        self._logger.warning("发送消息给用户失败", user_id=user_id, error=str(e))

    async def broadcast(self, message: Dict[str, Any]) -> None:
        """广播消息到所有连接

        Args:
            message: 消息内容
        """
        for session_id in list(self._active_connections.keys()):
            await self.send_to_session(session_id, message)

    def get_active_sessions(self) -> List[str]:
        """获取所有活跃会话ID

        Returns:
            会话ID列表
        """
        return list(self._active_connections.keys())

    def get_session_count(self) -> int:
        """获取活跃会话数

        Returns:
            会话数
        """
        return len(self._active_connections)

    def get_connection_count(self) -> int:
        """获取总连接数

        Returns:
            连接数
        """
        return sum(len(conns) for conns in self._active_connections.values())


class StreamingOutput:
    """流式输出管理器

    支持 Agent 生成内容的流式传输和中断
    """

    def __init__(self, manager: ConnectionManager):
        self._manager = manager
        self._active_streams: Dict[str, bool] = {}
        self._lock = asyncio.Lock()
        self._logger = logger.bind(component="StreamingOutput")

    async def start_stream(self, session_id: str) -> None:
        """开始流式输出

        Args:
            session_id: 会话ID
        """
        async with self._lock:
            self._active_streams[session_id] = True
        self._logger.info("流式输出已开始", session_id=session_id)

    async def stop_stream(self, session_id: str) -> None:
        """停止流式输出

        Args:
            session_id: 会话ID
        """
        async with self._lock:
            self._active_streams[session_id] = False
        self._logger.info("流式输出已停止", session_id=session_id)

    def is_streaming(self, session_id: str) -> bool:
        """检查是否正在流式输出

        Args:
            session_id: 会话ID

        Returns:
            是否正在输出
        """
        return self._active_streams.get(session_id, False)

    async def stream_chunk(self, session_id: str, content: str, chunk_type: str = "text") -> None:
        """流式输出单个数据块

        Args:
            session_id: 会话ID
            content: 内容
            chunk_type: 块类型 (text/thought/code)
        """
        if not self.is_streaming(session_id):
            return

        message = {
            "type": "stream_chunk",
            "session_id": session_id,
            "content": content,
            "chunk_type": chunk_type,
            "timestamp": asyncio.get_event_loop().time(),
        }

        await self._manager.send_to_session(session_id, message)

    async def stream_complete(self, session_id: str, full_content: str) -> None:
        """流式输出完成

        Args:
            session_id: 会话ID
            full_content: 完整内容
        """
        await self.stop_stream(session_id)

        message = {
            "type": "stream_complete",
            "session_id": session_id,
            "content": full_content,
            "timestamp": asyncio.get_event_loop().time(),
        }

        await self._manager.send_to_session(session_id, message)
        self._logger.info("流式输出已完成", session_id=session_id)

    async def stream_error(self, session_id: str, error: str) -> None:
        """流式输出错误

        Args:
            session_id: 会话ID
            error: 错误信息
        """
        await self.stop_stream(session_id)

        message = {
            "type": "stream_error",
            "session_id": session_id,
            "error": error,
            "timestamp": asyncio.get_event_loop().time(),
        }

        await self._manager.send_to_session(session_id, message)
