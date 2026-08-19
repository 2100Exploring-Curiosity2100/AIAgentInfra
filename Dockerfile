# syntax=docker/dockerfile:1
# ==================== 阶段 1：构建层（uv 安装锁定依赖） ====================
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS builder

WORKDIR /app

# 编译字节码加速启动；复制模式保证虚拟环境可跨阶段拷贝；禁止 uv 额外下载 Python
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

# 先仅复制依赖清单与锁文件，充分利用 Docker 层缓存
COPY pyproject.toml uv.lock ./

# 严格按 uv.lock 安装第三方依赖（不含项目本身、不含 dev 依赖）
RUN uv sync --frozen --no-dev --no-install-project

# 复制源码后安装项目本身
COPY src ./src
RUN uv sync --frozen --no-dev

# ==================== 阶段 2：运行层（python:3.12-slim） ====================
FROM python:3.12-slim AS runtime

WORKDIR /app

# 创建非 root 运行用户
RUN groupadd -r appuser && useradd -r -g appuser appuser

# 从构建层复制虚拟环境与源码（路径与构建层保持一致，保证 venv 内引用有效）
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/src /app/src
COPY static ./static

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

USER appuser
EXPOSE 8000

# 健康检查复用 FastAPI 的 /health 端点
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"

CMD ["uvicorn", "agent_infra_access.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
