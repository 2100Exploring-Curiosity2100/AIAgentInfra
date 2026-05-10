# Discord Channel Setup Guide

## Prerequisites

- A Discord account
- A server to test the bot

## Step 1: Create a Discord Application

1. Go to [https://discord.com/developers/applications](https://discord.com/developers/applications)
2. Click "New Application"
3. Enter your app name and click "Create"

## Step 2: Add a Bot User

1. In your app settings, go to "Bot"
2. Click "Add Bot"
3. Click "Yes, do it!" to confirm
4. Under "Privileged Gateway Intents", enable:
   - "Message Content Intent"
   - "Server Members Intent" (optional, but recommended)

## Step 3: Get Bot Token

1. On the "Bot" page, click "Reset Token"
2. Copy the token (keep this secret!)

## Step 4: Invite Bot to Your Server

1. Go to "OAuth2" > "URL Generator"
2. Under "Scopes", check:
   - `bot`
3. Under "Bot Permissions", check:
   - "Send Messages"
   - "Read Message History"
   - "Read Messages/View Channels"
4. Copy the generated URL, open it in a browser, and invite the bot to your server

## Step 5: Configure OpenClaw

Add your Discord bot token to your environment variables or `.env` file:

```env
DISCORD_BOT_TOKEN=your-token-here
```

## Step 6: Test the Integration

1. Start OpenClaw
2. Send a message in a channel the bot has access to, or send a direct message
3. The bot should respond to your messages
