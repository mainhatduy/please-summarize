"""Daily group title awards (`.danh_hieu`)."""

import asyncio
from datetime import UTC, datetime, timedelta

from app.bot.helpers import apply_channel_rate_limit, send_long
from app.bot.logging import log
from app.bot.runtime import bot, danh_hieu_service
from app.services.danh_hieu import MIN_MESSAGES

_in_flight_channels: set[int] = set()


async def _fetch_last_24h(ctx) -> list[tuple[str, str]]:
    """Lấy tin nhắn 24 giờ qua (bỏ lệnh và bot), theo thứ tự cũ → mới."""
    after_time = datetime.now(UTC) - timedelta(hours=24)
    await apply_channel_rate_limit(ctx.channel.id)
    messages: list[tuple[str, str]] = []
    async for message in ctx.channel.history(limit=1000, after=after_time, oldest_first=False):
        if message.id == ctx.message.id or message.author.bot:
            continue
        content = message.content.strip()
        if not content or content.startswith(bot.command_prefix):
            continue
        messages.append((message.author.name, content[:300]))
    messages.reverse()
    return messages


@bot.command(name="danh_hieu", aliases=["dh", "danhhieu"])
async def danh_hieu(ctx):
    """Trao danh hiệu cho cả nhóm dựa trên chat 24h qua (1 lần/ngày/kênh)."""
    channel_id = ctx.channel.id

    status = danh_hieu_service.status(channel_id)
    if status.used:
        await ctx.send(danh_hieu_service.format_already_used(status))
        return

    if channel_id in _in_flight_channels:
        await ctx.send("⏳ Lễ trao danh hiệu đang diễn ra rồi, chờ chút nhé!")
        return

    _in_flight_channels.add(channel_id)
    wait_msg = None
    try:
        wait_msg = await ctx.send(
            f"🏅 `{ctx.author.name}` mở lễ trao danh hiệu... đang lật lại chat 24 giờ qua 📜"
        )
        messages = await _fetch_last_24h(ctx)
        if len(messages) < MIN_MESSAGES:
            await wait_msg.edit(
                content="🍃 Nhóm im ắng quá, 24 giờ qua chưa đủ chuyện để trao danh hiệu. "
                "Lượt hôm nay vẫn còn nguyên nhé!"
            )
            return

        loop = asyncio.get_running_loop()
        awards = await loop.run_in_executor(None, danh_hieu_service.generate, messages)
        text = danh_hieu_service.format_awards(awards, ctx.author.name, len(messages))

        if len(text) <= 1900:
            await wait_msg.edit(content=text)
            jump_url = wait_msg.jump_url
        else:
            await wait_msg.delete()
            await send_long(ctx, text)
            jump_url = None

        danh_hieu_service.mark_used(channel_id, ctx.author.id, ctx.author.name, jump_url=jump_url)
        log.info("[danh_hieu] %s mở danh hiệu, %d người", ctx.author, len(awards))
    except Exception as error:
        log.error("[danh_hieu] Lỗi: %s", error, exc_info=True)
        msg = "❌ Lễ trao danh hiệu gặp sự cố, lượt hôm nay chưa bị tính đâu, thử lại sau nhé!"
        if wait_msg is not None:
            try:
                await wait_msg.edit(content=msg)
            except Exception:
                await ctx.send(msg)
        else:
            await ctx.send(msg)
    finally:
        _in_flight_channels.discard(channel_id)
