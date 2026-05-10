# Slack Channel Setup Guide

## Prerequisites

- A Slack workspace
- Admin access to create apps in the workspace

## Step 1: Create a Slack App

1. Go to [https://api.slack.com/apps](https://api.slack.com/apps)
2. Click "Create New App"
3. Select "From scratch"
4. Enter your app name and select your workspace
5. Click "Create App"

## Step 2: Add Bot Token Scopes

1. In your app settings, go to "OAuth & Permissions"
2. Under "Scopes" > "Bot Token Scopes", add:
   - `app_mentions:read`
   - `channels:history`
   - `chat:write`
   - `groups:history`
   - `im:history`
   - `mpim:history`

## Step 3: Install App to Workspace

1. Click "Install to Workspace" at the top of the "OAuth & Permissions" page
2. Follow the prompts to authorize the app
3. Copy the "Bot User OAuth Token" (starts with `xoxb-`)

## Step 4: Enable Event Subscriptions

1. Go to "Event Subscriptions" in your app settings
2. Toggle "Enable Events" on
3. Set the "Request URL" to your OpenClaw server URL with `/slack/events` (Slack Bolt handles this)
4. Under "Subscribe to bot events", add:
   - `app_mention`
   - `message.im`

## Step 5: Configure OpenClaw

Add your Slack bot token to your environment variables or `.env` file:

```env
SLACK_BOT_TOKEN=xoxb-your-token-here
```

## Step 6: Test the Integration

1. Start OpenClaw
2. Invite your bot to a channel or send a direct message
3. The bot should respond to your messages
