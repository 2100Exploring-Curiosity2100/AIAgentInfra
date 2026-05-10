# Access Layer (OpenClaw) - User Guide

## Overview

OpenClaw is a unified multi-channel access layer for enterprise AI Agent Infrastructure. It provides a single interface to connect to multiple channels including REST API, WebSocket, Slack, Discord, CLI, and a web portal.

## Quick Start

1. Install dependencies:
   ```bash
   uv sync
   ```

2. Run the service:
   ```bash
   python main.py
   ```

3. Visit the API documentation at `http://localhost:8000/docs`

## API Endpoints

- `GET /health` - Health check endpoint
- `POST /api/messages` - Send a message (requires API key in `X-API-Key` header)
- `GET /api/messages/{session_id}` - Get message history for a session (requires API key)
- `WS /ws/messages/{session_id}` - WebSocket endpoint for real-time communication

## Environment Variables

- `LOG_LEVEL` - Log level (default: INFO)
- `SERVICE_NAME` - Service name (default: agent-infra-access)
- `API_KEYS` - Comma-separated list of valid API keys (default: test-key-123,test-key-456)
- `STATIC_DIR` - Static files directory (default: static)
- `SLACK_BOT_TOKEN` - Slack bot token (optional)
- `DISCORD_BOT_TOKEN` - Discord bot token (optional)
