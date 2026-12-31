"""Daily luck commands."""

import asyncio
import io

import discord
from discord.ext import commands

from app.bot.feature import Feature
from app.bot.helpers import apply_channel_rate_limit, delete_quietly, is_plain_text, show_error
from app.bot.logging import log
from app.features.luck.pixel_art import PixelArtBusyError, PixelArtService
from app.features.luck.service import FortuneService

FORTUNE_MESSAGE_COUNT = 77
_ALREADY_ROLLED = "Hãy quay lại vào **00:00 ngày mai (GMT+7)** để thử lại nhé. 🌙"


class LuckCog(Feature):
    title = "🍀 Vận may"
    help_order = 20

    def __init__(
        self, bot: commands.Bot, fortune: FortuneService, pixel_art: PixelArtService
    ) -> None:
        super().__init__(bot)
        self.fortune = fortune
        self.pixel_art = pixel_art
        self._in_flight_v2_users: set[int] = set()

    async def _fetch_recent_user_messages(self, ctx) -> list[str]:
        """Fetch recent non-command messages authored by ``ctx.author`` (oldest first)."""
        await apply_channel_rate_limit(ctx.channel.id)
        user_messages: list[str] = []
        async for message in ctx.channel.history(limit=500):
            if message.id == ctx.message.id or message.author.id != ctx.author.id:
                continue
            if not is_plain_text(message):
                continue
            user_messages.append(message.content.strip())
            if len(user_messages) >= FORTUNE_MESSAGE_COUNT:
                break
        user_messages.reverse()
        return user_messages

    @commands.command(
        name="get_luck",
        aliases=["luck", "vanmay"],
        brief="Roll vận may hôm nay (1 lần/ngày, reset 00:00 GMT+7)",
    )
    async def get_luck(self, ctx):
        user_messages = await self._fetch_recent_user_messages(ctx)
        result = await asyncio.to_thread(
            self.fortune.roll, ctx.author.id, user_messages, requested_at=ctx.message.created_at
        )
        if result.already_rolled or result.tier is None:
            await ctx.send(
                f"🎲 **{ctx.author.name}**, bạn đã roll vận may hôm nay rồi!\n{_ALREADY_ROLLED}"
            )
            return

        tier = result.tier
        await ctx.send(
            f"`{ctx.author.name}`\n# **{tier.label}**\n## **{result.symbol}**\n\n"
            f"{result.fortune_msg}\n"
        )
        log.info("[get_luck] %s rolled Tier %s", ctx.author, tier.name)

    @commands.command(
        name="get_luck_v2",
        aliases=["luck2", "luck_v2", "vanmay2"],
        brief="Roll vận may kèm ảnh pixel art do AI sinh (1 lần/ngày)",
    )
    async def get_luck_v2(self, ctx):
        user_id = ctx.author.id
        requested_at = ctx.message.created_at
        if user_id in self._in_flight_v2_users:
            await ctx.send(
                f"⏳ **{ctx.author.name}**, lượt `.get_luck_v2` của bạn đang được vẽ rồi, "
                "chờ chút nhé!"
            )
            return
        if self.fortune.has_rolled_v2_today(user_id, requested_at=requested_at):
            await ctx.send(
                f"🎲 **{ctx.author.name}**, bạn đã roll `.get_luck_v2` hôm nay rồi!\n"
                f"{_ALREADY_ROLLED}"
            )
            return
        if self.pixel_art.is_queue_full():
            await ctx.send(
                "🐢 Server đang bận vẽ pixel art cho người khác rồi, bạn thử lại sau vài giây nhé!"
            )
            return

        self._in_flight_v2_users.add(user_id)
        wait_msg = None
        try:
            wait_msg = await ctx.send(
                f"🎨 **{ctx.author.name}** đang gieo quẻ vận may v2 và vẽ linh vật pixel art..."
            )
            user_messages = await self._fetch_recent_user_messages(ctx)
            tier = self.fortune.roll_v2_tier(requested_at=requested_at)
            spec = await asyncio.to_thread(
                self.fortune.generate_v2_spec, tier, user_messages, self.pixel_art.vocab.keys()
            )
            png_bytes = await self.pixel_art.generate_png_bytes(spec.pixel_prompt)

            await delete_quietly(wait_msg)
            await ctx.send(
                content=(
                    f"`{ctx.author.name}`\n"
                    f"# **{tier.label}**\n"
                    f"## **{spec.symbol}**\n\n"
                    f"{spec.fortune_msg}\n"
                    f"-# 🎨 `{spec.pixel_prompt}`"
                ),
                file=discord.File(io.BytesIO(png_bytes), filename="luck_v2.png"),
            )
            self.fortune.record_v2_roll(user_id, requested_at=requested_at)
            log.info(
                "[get_luck_v2] %s rolled Tier %s | prompt=%r | fallback=%s",
                ctx.author,
                tier.name,
                spec.pixel_prompt,
                spec.used_fallback,
            )
        except PixelArtBusyError:
            await show_error(
                ctx, wait_msg, "🐢 Hàng đợi vẽ ảnh đang quá tải, bạn thử lại sau vài giây nhé!"
            )
        except TimeoutError:
            log.warning("[get_luck_v2] Timeout khi sinh ảnh cho %s", ctx.author)
            await show_error(
                ctx, wait_msg, "⌛ Quá thời gian vẽ ảnh pixel art, bạn vui lòng thử lại sau nhé!"
            )
        except Exception as error:
            log.error("[get_luck_v2] Lỗi không mong đợi: %s", error, exc_info=True)
            await show_error(
                ctx,
                wait_msg,
                "❌ Có lỗi xảy ra khi tạo quẻ vận may v2, lượt hôm nay của bạn chưa bị tính đâu!",
            )
        finally:
            self._in_flight_v2_users.discard(user_id)
