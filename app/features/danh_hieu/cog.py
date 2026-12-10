"""Daily group title awards (`.danh_hieu`)."""

import asyncio
from datetime import UTC, datetime, timedelta

from discord.ext import commands

from app.bot.feature import Feature
from app.bot.helpers import apply_channel_rate_limit, is_plain_text, replace_message, show_error
from app.bot.logging import log
from app.features.danh_hieu.service import MIN_MESSAGES, DanhHieuService


class DanhHieuCog(Feature):
    title = "🏅 Danh hiệu"
    help_order = 80

    def __init__(self, bot: commands.Bot, service: DanhHieuService) -> None:
        super().__init__(bot)
        self.service = service
        self._in_flight_channels: set[int] = set()

    async def _fetch_last_24h(self, ctx) -> list[tuple[str, str]]:
        """Lấy tin nhắn 24 giờ qua (bỏ lệnh và bot), theo thứ tự cũ → mới."""
        after_time = datetime.now(UTC) - timedelta(hours=24)
        await apply_channel_rate_limit(ctx.channel.id)
        messages: list[tuple[str, str]] = []
        async for message in ctx.channel.history(limit=1000, after=after_time, oldest_first=False):
            if message.id == ctx.message.id or message.author.bot or not is_plain_text(message):
                continue
            messages.append((message.author.name, message.content.strip()[:300]))
        messages.reverse()
        return messages

    @commands.command(
        name="danh_hieu",
        aliases=["dh", "danhhieu"],
        brief="Trao danh hiệu cho cả nhóm từ chat 24h (1 lần/ngày, ai mở trước thì được)",
    )
    async def danh_hieu(self, ctx):
        """Trao danh hiệu cho cả nhóm dựa trên chat 24h qua (1 lần/ngày/kênh)."""
        channel_id = ctx.channel.id

        status = self.service.status(channel_id)
        if status.used:
            await ctx.send(self.service.format_already_used(status))
            return

        if channel_id in self._in_flight_channels:
            await ctx.send("⏳ Lễ trao danh hiệu đang diễn ra rồi, chờ chút nhé!")
            return

        self._in_flight_channels.add(channel_id)
        wait_msg = None
        try:
            wait_msg = await ctx.send(
                f"🏅 `{ctx.author.name}` mở lễ trao danh hiệu... đang lật lại chat 24 giờ qua 📜"
            )
            messages = await self._fetch_last_24h(ctx)
            if len(messages) < MIN_MESSAGES:
                await wait_msg.edit(
                    content="🍃 Nhóm im ắng quá, 24 giờ qua chưa đủ chuyện để trao danh hiệu. "
                    "Lượt hôm nay vẫn còn nguyên nhé!"
                )
                return

            awards = await asyncio.to_thread(self.service.generate, messages)
            text = self.service.format_awards(awards, ctx.author.name, len(messages))
            kept = await replace_message(ctx, wait_msg, text)
            jump_url = wait_msg.jump_url if kept else None

            self.service.mark_used(channel_id, ctx.author.id, ctx.author.name, jump_url=jump_url)
            log.info("[danh_hieu] %s mở danh hiệu, %d người", ctx.author, len(awards))
        except Exception as error:
            log.error("[danh_hieu] Lỗi: %s", error, exc_info=True)
            await show_error(
                ctx,
                wait_msg,
                "❌ Lễ trao danh hiệu gặp sự cố, lượt hôm nay chưa bị tính đâu, thử lại sau nhé!",
            )
        finally:
            self._in_flight_channels.discard(channel_id)
