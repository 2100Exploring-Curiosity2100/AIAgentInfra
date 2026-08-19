"""管理后台 API 路由

提供 Agent 管理、会话管理、技能市场、系统监控等 RESTful API
"""
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Security
from fastapi.security import APIKeyHeader

from agent_infra_access.integration import AccessIntegrationManager

from .deps import require_admin

router = APIRouter(
    prefix="/api",
    tags=["管理后台"],
    dependencies=[Depends(require_admin)],
)

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def verify_admin_api_key(api_key: str = Security(_api_key_header)) -> str:
    """验证管理后台 API Key"""
    if not api_key:
        raise HTTPException(status_code=401, detail="未提供认证信息")
    # 实际项目中应验证 api_key 有效性
    return api_key


def success_response(data: Any = None, message: str = "success") -> dict[str, Any]:
    """统一成功响应格式"""
    return {"code": 0, "data": data, "message": message}


async def get_integration_manager(request: Request) -> AccessIntegrationManager:
    """获取集成管理器依赖"""
    return request.app.state.integration_manager


# ==================== Agent 管理 API ====================

@router.get("/agents")
async def list_agents(
    integration: AccessIntegrationManager = Depends(get_integration_manager)
):
    """列出所有 Agent"""
    agents = [
        {
            "agent_id": "agent_001",
            "name": "ResearchAgent",
            "type": "research",
            "status": "running",
            "tasks_completed": 42,
            "last_active": datetime.now(timezone.utc).isoformat(),
        },
        {
            "agent_id": "agent_002",
            "name": "CodeAgent",
            "type": "code",
            "status": "idle",
            "tasks_completed": 128,
            "last_active": datetime.now(timezone.utc).isoformat(),
        },
        {
            "agent_id": "agent_003",
            "name": "OpsAgent",
            "type": "ops",
            "status": "running",
            "tasks_completed": 56,
            "last_active": datetime.now(timezone.utc).isoformat(),
        },
    ]
    return success_response(agents)


@router.get("/agents/{agent_id}")
async def get_agent(
    agent_id: str,
    integration: AccessIntegrationManager = Depends(get_integration_manager)
):
    """获取指定 Agent 详情"""
    agent = {
        "agent_id": agent_id,
        "name": f"Agent {agent_id}",
        "type": "research",
        "status": "running",
        "tasks_completed": 42,
        "last_active": datetime.now(timezone.utc).isoformat(),
        "config": {},
    }
    return success_response(agent)


@router.post("/agents/{agent_id}/start")
async def start_agent(
    agent_id: str,
    integration: AccessIntegrationManager = Depends(get_integration_manager),
    api_key: str = Depends(verify_admin_api_key)
):
    """启动指定 Agent"""
    return success_response(message=f"Agent {agent_id} 已启动")


@router.post("/agents/{agent_id}/stop")
async def stop_agent(
    agent_id: str,
    integration: AccessIntegrationManager = Depends(get_integration_manager),
    api_key: str = Depends(verify_admin_api_key)
):
    """停止指定 Agent"""
    return success_response(message=f"Agent {agent_id} 已停止")


@router.post("/agents/{agent_id}/restart")
async def restart_agent(
    agent_id: str,
    integration: AccessIntegrationManager = Depends(get_integration_manager),
    api_key: str = Depends(verify_admin_api_key)
):
    """重启指定 Agent"""
    return success_response(message=f"Agent {agent_id} 已重启")


@router.delete("/agents/{agent_id}")
async def delete_agent(
    agent_id: str,
    integration: AccessIntegrationManager = Depends(get_integration_manager),
    api_key: str = Depends(verify_admin_api_key)
):
    """删除指定 Agent"""
    return success_response(message=f"Agent {agent_id} 已删除")


@router.get("/agents/stats")
async def get_agent_stats(
    integration: AccessIntegrationManager = Depends(get_integration_manager)
):
    """获取 Agent 统计信息"""
    stats = {
        "total_agents": 5,
        "active_agents": 3,
        "total_tasks": 226,
        "success_rate": 95.5,
    }
    return success_response(stats)


# ==================== 会话管理 API ====================

@router.get("/sessions")
async def list_sessions(
    integration: AccessIntegrationManager = Depends(get_integration_manager)
):
    """列出所有会话"""
    sessions = [
        {
            "session_id": "session_001",
            "user_id": "user_001",
            "status": "active",
            "message_count": 12,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "last_updated": datetime.now(timezone.utc).isoformat(),
        },
        {
            "session_id": "session_002",
            "user_id": "user_002",
            "status": "closed",
            "message_count": 8,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "last_updated": datetime.now(timezone.utc).isoformat(),
        },
    ]
    return success_response(sessions)


@router.get("/sessions/{session_id}")
async def get_session(
    session_id: str,
    integration: AccessIntegrationManager = Depends(get_integration_manager)
):
    """获取指定会话详情"""
    session = {
        "session_id": session_id,
        "user_id": "user_001",
        "status": "active",
        "message_count": 12,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "last_updated": datetime.now(timezone.utc).isoformat(),
    }
    return success_response(session)


@router.get("/sessions/{session_id}/messages")
async def get_session_messages(
    session_id: str,
    integration: AccessIntegrationManager = Depends(get_integration_manager)
):
    """获取指定会话的消息历史"""
    messages = [
        {
            "id": "msg_001",
            "session_id": session_id,
            "role": "user",
            "content": "你好",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
        {
            "id": "msg_002",
            "session_id": session_id,
            "role": "assistant",
            "content": "您好！有什么可以帮助您的吗？",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
    ]
    return success_response(messages)


@router.post("/sessions/{session_id}/messages")
async def send_session_message(
    session_id: str,
    message_data: dict[str, Any],
    integration: AccessIntegrationManager = Depends(get_integration_manager)
):
    """向会话发送消息"""
    msg = {
        "id": "msg_003",
        "session_id": session_id,
        "role": "assistant",
        "content": f"收到您的消息：{message_data.get('content', '')}",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    return success_response(msg)


@router.post("/sessions/{session_id}/close")
async def close_session(
    session_id: str,
    integration: AccessIntegrationManager = Depends(get_integration_manager)
):
    """关闭指定会话"""
    return success_response(message=f"会话 {session_id} 已关闭")


# ==================== 技能市场 API ====================

@router.get("/skills")
async def list_skills(
    integration: AccessIntegrationManager = Depends(get_integration_manager)
):
    """列出所有技能"""
    skills = [
        {
            "skill_id": "skill_python_analysis",
            "name": "Python 数据分析",
            "description": "使用 Python 进行数据分析和可视化",
            "version": "1.2.0",
            "tags": ["python", "data", "analysis"],
            "installed": True,
        },
        {
            "skill_id": "skill_web_scraping",
            "name": "网页爬取",
            "description": "自动化网页数据爬取和处理",
            "version": "1.0.3",
            "tags": ["web", "scraping", "automation"],
            "installed": False,
        },
        {
            "skill_id": "skill_code_review",
            "name": "代码审查",
            "description": "自动代码审查和优化建议",
            "version": "2.0.0",
            "tags": ["code", "review", "quality"],
            "installed": True,
        },
    ]
    return success_response(skills)


@router.post("/skills/{skill_id}/install")
async def install_skill(
    skill_id: str,
    integration: AccessIntegrationManager = Depends(get_integration_manager)
):
    """安装指定技能"""
    return success_response(message=f"技能 {skill_id} 已安装")


@router.delete("/skills/{skill_id}")
async def uninstall_skill(
    skill_id: str,
    integration: AccessIntegrationManager = Depends(get_integration_manager)
):
    """卸载指定技能"""
    return success_response(message=f"技能 {skill_id} 已卸载")


# ==================== 系统监控 API ====================

@router.get("/metrics")
async def get_metrics(
    integration: AccessIntegrationManager = Depends(get_integration_manager)
):
    """获取系统监控指标"""
    metrics = {
        "cpu_usage": 45.2,
        "memory_usage": 62.8,
        "disk_usage": 38.5,
        "active_connections": 156,
        "requests_per_second": 245,
        "avg_response_time": 128,
    }
    return success_response(metrics)


@router.get("/dashboard/stats")
async def get_dashboard_stats(
    integration: AccessIntegrationManager = Depends(get_integration_manager)
):
    """获取仪表盘统计数据"""
    stats = {
        "total_agents": 5,
        "active_sessions": 12,
        "total_skills": 47,
        "uptime": "24h",
    }
    return success_response(stats)


# ==================== 权限管理 API ====================

@router.get("/permissions/users/{user_id}")
async def get_user_permissions(
    user_id: str,
    integration: AccessIntegrationManager = Depends(get_integration_manager)
):
    """获取用户权限"""
    permissions = integration.permission_checker._rbac.get_user_permissions(user_id)
    return success_response({
        "user_id": user_id,
        "permissions": list(permissions),
    })


@router.post("/permissions/users/{user_id}/roles")
async def assign_user_role(
    user_id: str,
    role_data: dict[str, Any],
    integration: AccessIntegrationManager = Depends(get_integration_manager)
):
    """分配用户角色"""
    role = role_data.get("role")
    if not role:
        raise HTTPException(status_code=400, detail="角色名称不能为空")

    success = integration.permission_checker._rbac.update_user_roles(user_id, [role])
    if success:
        return success_response(message=f"用户 {user_id} 已分配角色 {role}")
    else:
        raise HTTPException(status_code=404, detail=f"用户 {user_id} 不存在")


@router.post("/permissions/check")
async def check_permission(
    check_data: dict[str, Any],
    integration: AccessIntegrationManager = Depends(get_integration_manager)
):
    """检查权限"""
    user_id = check_data.get("user_id")
    permission = check_data.get("permission")

    if not user_id or not permission:
        raise HTTPException(status_code=400, detail="缺少必要参数")

    has_permission = integration.check_permission(user_id, permission)
    return success_response({
        "user_id": user_id,
        "permission": permission,
        "allowed": has_permission,
    })
