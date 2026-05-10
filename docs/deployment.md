# Deployment Guide

## Docker Deployment

### Build the Docker Image

```bash
docker build -t openclaw .
```

### Run with Docker

```bash
docker run -d \
  -p 8000:8000 \
  -e API_KEYS=your-api-key-1,your-api-key-2 \
  -e SLACK_BOT_TOKEN=xoxb-your-slack-token \
  -e DISCORD_BOT_TOKEN=your-discord-token \
  openclaw
```

### Run with Docker Compose

1. Create a `.env` file with your configuration
2. Start the services:
   ```bash
   docker-compose up -d
   ```

## Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| LOG_LEVEL | Log level | INFO |
| SERVICE_NAME | Service name | agent-infra-access |
| API_KEYS | Comma-separated list of valid API keys | test-key-123,test-key-456 |
| STATIC_DIR | Static files directory | static |
| SLACK_BOT_TOKEN | Slack bot token | (optional) |
| DISCORD_BOT_TOKEN | Discord bot token | (optional) |

## Health Check

The service provides a health check endpoint at `/health`.

## Production Considerations

- Use a proper secret management system instead of hardcoding API keys
- Use Redis for session and message storage instead of the in-memory backend
- Set up HTTPS with a valid certificate
- Configure logging and monitoring
- Set up rate limiting
