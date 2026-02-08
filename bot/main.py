import os
import logging

import aiohttp
import discord

DISCORD_TOKEN = os.environ["DISCORD_TOKEN"]
CLOUD_RUN_URL = os.environ["CLOUD_RUN_URL"].rstrip("/")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("onene-bot")

intents = discord.Intents.default()
intents.message_content = True

client = discord.Client(intents=intents)

http_session: aiohttp.ClientSession | None = None


@client.event
async def on_ready():
    global http_session
    http_session = aiohttp.ClientSession()
    logger.info("Logged in as %s (ID: %s)", client.user, client.user.id)


@client.event
async def on_message(message: discord.Message):
    if message.author.id == client.user.id:
        return

    payload = {
        "user_id": str(message.author.id),
        "channel_id": str(message.channel.id),
        "message_id": str(message.id),
        "timestamp": message.created_at.isoformat(),
        "is_bot": message.author.bot,
    }

    try:
        async with http_session.post(
            f"{CLOUD_RUN_URL}/check-message",
            json=payload,
            timeout=aiohttp.ClientTimeout(total=10),
        ) as resp:
            if resp.status != 200:
                logger.error("API returned status %d", resp.status)
                return

            data = await resp.json()

            if data.get("noop", False):
                return

            reply_text = data.get("message")
            if reply_text:
                await message.reply(reply_text, mention_author=True)

    except Exception:
        logger.exception("Error calling check-message API")


@client.event
async def on_close():
    if http_session and not http_session.closed:
        await http_session.close()


client.run(DISCORD_TOKEN)
