"""Reusable command throttling and Discord message helpers."""

import asyncio
import random
import time
from collections.abc import Awaitable, Callable

from app.bot.logging import log
from app.core.config import Config

COMMAND_PREFIX = "."
COOLDOWN_SECONDS = 60
SEND_JITTER_MIN = 0.3
SEND_JITTER_MAX = 0.8
CHANNEL_RATE_LIMIT_SECONDS = 5
DISCORD_MESSAGE_LIMIT = 1900
DISCORD_UPLOAD_LIMIT_MB = 10

_cooldown_tracker: dict[int, float] = {}
_channel_last_fetch: dict[int, float] = {}


def is_own_message(bot, message) -> bool:
    """True for messages sent by bots or by the account running this self-bot."""
    return message.author.bot or (bot.user is not None and message.author.id == bot.user.id)


def is_plain_text(message) -> bool:
    """True for non-empty messages that are not bot commands."""
    content = message.content.strip()
    return bool(content) and not content.startswith(COMMAND_PREFIX)


def in_allowed_channel(message) -> bool:
    """Respect the optional ``CHANNEL_ID`` restriction."""
    return Config.CHANNEL_ID is None or message.channel.id == Config.CHANNEL_ID


async def send_jitter() -> None:
    """Small random pause between consecutive sends to look less bot-like."""
    await asyncio.sleep(random.uniform(SEND_JITTER_MIN, SEND_JITTER_MAX))


def split_message(text: str, chunk_size: int = DISCORD_MESSAGE_LIMIT) -> list[str]:
    """Split text into chunks of at most ``chunk_size``, preferring line breaks."""
    chunks = []
    while len(text) > chunk_size:
        cut = text.rfind("\n", 0, chunk_size + 1)
        if cut <= 0:
            cut = chunk_size
        chunks.append(text[:cut])
        text = text[cut:].lstrip("\n")
    if text:
        chunks.append(text)
    return chunks


async def send_long(ctx, text: str, chunk_size: int = DISCORD_MESSAGE_LIMIT) -> None:
    """Send long text in Discord-sized chunks with a small random delay."""
    chunks = split_message(text, chunk_size)
    for index, chunk in enumerate(chunks):
        await ctx.send(chunk)
        if index < len(chunks) - 1:
            await send_jitter()


async def replace_message(ctx, message, text: str) -> bool:
    """Edit ``message`` to ``text``; if too long, delete it and send in chunks.

    Returns True when ``message`` now holds the full text.
    """
    if len(text) <= DISCORD_MESSAGE_LIMIT:
        await message.edit(content=text)
        return True
    await message.delete()
    await send_long(ctx, text)
    return False


async def show_error(ctx, message, text: str) -> None:
    """Show an error by editing the status ``message`` (if any), else send a new one."""
    if message is not None:
        try:
            await message.edit(content=text)
            return
        except Exception:
            pass
    await ctx.send(text)


async def delete_quietly(message) -> None:
    try:
        await message.delete()
    except Exception:
        pass


def check_cooldown(user_id: int) -> float | None:
    """Return remaining cooldown seconds, or ``None`` when the command may run."""
    now = time.monotonic()
    last_used = _cooldown_tracker.get(user_id)
    if last_used is not None and now - last_used < COOLDOWN_SECONDS:
        return COOLDOWN_SECONDS - (now - last_used)
    _cooldown_tracker[user_id] = now
    return None


async def apply_channel_rate_limit(channel_id: int) -> None:
    """Space history fetches per channel to avoid Discord API bursts."""
    last_fetch = _channel_last_fetch.get(channel_id)
    if last_fetch is not None:
        elapsed = time.monotonic() - last_fetch
        if elapsed < CHANNEL_RATE_LIMIT_SECONDS:
            wait = CHANNEL_RATE_LIMIT_SECONDS - elapsed + random.uniform(0.2, 1.0)
            log.info("[rate_limit] Channel %s: chờ %.1fs...", channel_id, wait)
            await asyncio.sleep(wait)
    _channel_last_fetch[channel_id] = time.monotonic()


async def run_with_reactions(
    message, bot_user, source: str, work: Callable[[], Awaitable[None]]
) -> None:
    """React ⏳ while ``work`` runs, then ✅ on success or ❌ on failure (errors are logged)."""
    await message.add_reaction("⏳")
    try:
        await work()
        await message.remove_reaction("⏳", bot_user)
        await message.add_reaction("✅")
    except Exception as error:
        log.error("[%s] Error: %s", source, error, exc_info=True)
        try:
            await message.remove_reaction("⏳", bot_user)
            await message.add_reaction("❌")
        except Exception:
            pass
