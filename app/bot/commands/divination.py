"""Luck, dice, divination-stick, and Tarot commands."""

import asyncio
import io

import discord

from app.bot.helpers import apply_channel_rate_limit, send_long
from app.bot.logging import log
from app.bot.runtime import (
    bot,
    fortune_service,
    pixel_art_service,
    taixiu_service,
    tarot_service,
    xinkeo_service,
)
from app.services.pixel_art import PixelArtBusyError

_in_flight_v2_users: set[int] = set()


async def _fetch_recent_user_messages(ctx, limit: int = 77) -> list[str]:
    """Fetch up to ``limit`` recent non-command messages authored by ``ctx.author``."""
    await apply_channel_rate_limit(ctx.channel.id)
    user_messages: list[str] = []
    async for message in ctx.channel.history(limit=500):
        if message.id == ctx.message.id or message.author.id != ctx.author.id:
            continue
        content = message.content.strip()
        if not content or content.startswith(bot.command_prefix):
            continue
        user_messages.append(content)
        if len(user_messages) >= limit:
            break

    user_messages.reverse()
    return user_messages


@bot.command(name="get_luck", aliases=["luck", "vanmay"])
async def get_luck(ctx):
    """Roll daily fortune using the fixed symbol table."""
    user_messages = await _fetch_recent_user_messages(ctx, limit=77)
    result = fortune_service.roll(ctx.author.id, messages=user_messages)
    if result.already_rolled:
        await ctx.send(
            f"🎲 **{ctx.author.name}**, bạn đã roll vận may hôm nay rồi!\n"
            "Hãy quay lại vào **00:00 ngày mai** để thử lại nhé. 🌙"
        )
        return

    tier = result.tier
    await ctx.send(
        f"`{ctx.author.name}`\n# **{tier.label}**\n## **{result.symbol}**\n\n{result.fortune_msg}\n"
    )
    log.info("[get_luck] %s rolled Tier %s", ctx.author, tier.name)


@bot.command(name="get_luck_v2", aliases=["luck2", "luck_v2", "vanmay2"])
async def get_luck_v2(ctx):
    """Roll daily fortune v2 with a dynamic Gemini symbol and mini-pixel-art sprite."""
    user_id = ctx.author.id
    if user_id in _in_flight_v2_users:
        await ctx.send(
            f"⏳ **{ctx.author.name}**, lượt `.get_luck_v2` của bạn đang được vẽ rồi, chờ chút nhé!"
        )
        return

    if fortune_service.has_rolled_v2_today(user_id):
        await ctx.send(
            f"🎲 **{ctx.author.name}**, bạn đã roll `.get_luck_v2` hôm nay rồi!\n"
            "Hãy quay lại vào **00:00 ngày mai** để thử lại nhé. 🌙"
        )
        return

    if pixel_art_service.is_queue_full():
        await ctx.send(
            "🐢 Server đang bận vẽ pixel art cho người khác rồi, bạn thử lại sau vài giây nhé!"
        )
        return

    _in_flight_v2_users.add(user_id)
    wait_msg = None
    try:
        wait_msg = await ctx.send(
            f"🎨 **{ctx.author.name}** đang gieo quẻ vận may v2 và vẽ linh vật pixel art..."
        )
        user_messages = await _fetch_recent_user_messages(ctx, limit=77)
        tier = fortune_service.roll_v2_tier()

        loop = asyncio.get_running_loop()
        spec = await loop.run_in_executor(
            None,
            fortune_service.generate_v2_spec,
            tier,
            user_messages,
            pixel_art_service.vocab.keys(),
        )
        png_bytes = await pixel_art_service.generate_png_bytes(spec.pixel_prompt)

        reply_text = (
            f"`{ctx.author.name}`\n"
            f"# **{tier.label}**\n"
            f"## **{spec.symbol}**\n\n"
            f"{spec.fortune_msg}\n"
            f"-# 🎨 `{spec.pixel_prompt}`"
        )
        try:
            await wait_msg.delete()
        except Exception:
            pass
        await ctx.send(
            content=reply_text,
            file=discord.File(io.BytesIO(png_bytes), filename="luck_v2.png"),
        )
        fortune_service.record_v2_roll(user_id)
        log.info(
            "[get_luck_v2] %s rolled Tier %s | prompt=%r | fallback=%s",
            ctx.author,
            tier.name,
            spec.pixel_prompt,
            spec.used_fallback,
        )
    except PixelArtBusyError:
        msg = "🐢 Hàng đợi vẽ ảnh đang quá tải, bạn thử lại sau vài giây nhé!"
        if wait_msg is not None:
            await wait_msg.edit(content=msg)
        else:
            await ctx.send(msg)
    except TimeoutError:
        log.warning("[get_luck_v2] Timeout khi sinh ảnh cho %s", ctx.author)
        msg = "⌛ Quá thời gian vẽ ảnh pixel art, bạn vui lòng thử lại sau nhé!"
        if wait_msg is not None:
            await wait_msg.edit(content=msg)
        else:
            await ctx.send(msg)
    except Exception as error:
        log.error("[get_luck_v2] Lỗi không mong đợi: %s", error, exc_info=True)
        msg = "❌ Có lỗi xảy ra khi tạo quẻ vận may v2, lượt hôm nay của bạn chưa bị tính đâu!"
        if wait_msg is not None:
            try:
                await wait_msg.edit(content=msg)
            except Exception:
                await ctx.send(msg)
        else:
            await ctx.send(msg)
    finally:
        _in_flight_v2_users.discard(user_id)


@bot.command(name="taixiu", aliases=["tx"])
async def taixiu(ctx):
    result = taixiu_service.roll()
    await ctx.send(taixiu_service.get_result_text(ctx.author.name, result))
    log.info("[taixiu] %s -> %s", result["rolls"], result["result_type"])


@bot.command(name="xinkeo", aliases=["xk"])
async def xinkeo(ctx, *, wish: str = ""):
    if not wish.strip():
        await ctx.send(
            "🙏 Vui lòng nhập lời khấn nguyện. Ví dụ: `.xinkeo Con xin sức khỏe bình an.`"
        )
        return

    roll_result = xinkeo_service.roll()
    wait_msg = await ctx.send(
        f"⚪ ⚫ **{ctx.author.name}** đang thành tâm dâng hương khấn nguyện:\n"
        f'*"{wish}"*\n\n*Đang gieo quẻ xin keo...*'
    )
    loop = asyncio.get_event_loop()
    reading = await loop.run_in_executor(None, xinkeo_service.generate_luan_giai, wish, roll_result)
    result_type = roll_result["result"]
    await wait_msg.edit(
        content=(
            "🙏 **Quẻ Xin Keo**\n"
            f"**Người cầu:** {ctx.author.mention}\n"
            f'**Tâm nguyện:** *"{wish}"*\n'
            f"**Quẻ gieo:** {roll_result['icon1']} {roll_result['icon2']} ({result_type})\n\n"
            f"**Lời luận giải:**\n{reading}"
        )
    )
    log.info("[xinkeo] %s: %s", ctx.author.name, result_type)


@bot.command(name="tarot")
async def tarot(ctx, *, question: str = ""):
    if not question.strip():
        await ctx.send(
            "🔮 Vui lòng nhập câu hỏi của bạn. Ví dụ: `.tarot Hôm nay tôi có may mắn về tình duyên không?`"
        )
        return

    wait_msg = await ctx.send(
        f'🔮 **{ctx.author.name}** đang hỏi: *"{question}"*\n'
        "*Đang xáo bài và kết nối với các tinh linh...*"
    )
    draw_result = tarot_service.draw_cards()

    def format_card(card):
        return f"**{card.name}** ({'Ngược' if card.is_reversed else 'Xuôi'})"

    await wait_msg.edit(
        content=(
            f"🔮 **Trải bài của {ctx.author.name}**\n"
            f'**Câu hỏi:** *"{question}"*\n\n'
            f"✨ **Lá bài chính:** {format_card(draw_result['key_card'])}\n"
            "🃏 **3 lá bài phụ:** "
            + ", ".join(format_card(card) for card in draw_result["supporting_cards"])
            + "\n\n*Đang chờ thông điệp từ cõi tâm linh...*"
        )
    )
    loop = asyncio.get_event_loop()
    reading = await loop.run_in_executor(
        None, tarot_service.generate_reading, question, draw_result, ctx.author.name
    )
    final_text = (
        "🔮 **TRẢI BÀI TAROT**\n"
        f"**Người xem:** {ctx.author.mention}\n"
        f'**Câu hỏi:** *"{question}"*\n\n'
        f"✨ **Lá bài chính (Key):** {format_card(draw_result['key_card'])}\n"
        "🃏 **Lá bài phụ (Support):** "
        + ", ".join(format_card(card) for card in draw_result["supporting_cards"])
        + f"\n\n**📜 Lời Luận Giải:**\n{reading}"
    )
    if len(final_text) > 1900:
        await wait_msg.delete()
        await send_long(ctx, final_text)
    else:
        await wait_msg.edit(content=final_text)
