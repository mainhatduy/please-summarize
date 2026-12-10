"""I Ching commands."""

import asyncio
from datetime import UTC, datetime, timedelta, timezone

from discord.ext import commands

from app.bot.feature import Feature
from app.bot.helpers import apply_channel_rate_limit, replace_message
from app.bot.logging import log
from app.features.kinhdich.service import KinhDichService

VN_TIMEZONE = timezone(timedelta(hours=7))

# Text fragments that identify the bot's own divination results in channel history.
_RESULT_MARKERS = (
    "QUẺ KINH DỊCH",
    "QUYẾT ĐỊNH TỪ KINH DỊCH",
    "Quẻ Xin Keo",
    "Trải bài của",
    "TRẢI BÀI TAROT",
    "Tier",
    "Quẻ gieo:",
)


class KinhDichCog(Feature):
    title = "☰ Kinh Dịch"
    help_order = 70

    def __init__(self, bot: commands.Bot, service: KinhDichService) -> None:
        super().__init__(bot)
        self.service = service

    @commands.command(
        name="rutque",
        aliases=["rq", "kinhdich"],
        usage="<câu hỏi>",
        brief="Rút quẻ Kinh Dịch",
    )
    async def rutque(self, ctx, *, question: str = ""):
        if not question.strip():
            await ctx.send(
                "☰ Vui lòng nhập câu hỏi của bạn. Ví dụ: `.rutque Hôm nay tôi có nên đầu tư không?`"
            )
            return
        wait_msg = await ctx.send(
            f'☰ **{ctx.author.name}** đang hỏi: *"{question}"*\n*Đang thành tâm rút quẻ Kinh Dịch...*'
        )
        hexagram = self.service.draw_hexagram(question)
        hex_text = self.service.format_hexagram_text(hexagram)
        await wait_msg.edit(
            content=(
                f"☰ **Quẻ Kinh Dịch của {ctx.author.name}**\n"
                f'**Câu hỏi:** *"{question}"*\n\n{hex_text}\n'
                "*Đang luận giải quẻ dịch...*"
            )
        )
        reading = await asyncio.to_thread(
            self.service.generate_reading, question, hexagram, ctx.author.name
        )
        await replace_message(
            ctx,
            wait_msg,
            "☰ **QUẺ KINH DỊCH**\n"
            f"**Người hỏi:** {ctx.author.mention}\n"
            f'**Câu hỏi:** *"{question}"*\n\n{hex_text}\n'
            f"**📜 Lời Luận Giải:**\n{reading}",
        )

    @commands.command(
        name="luachon",
        aliases=["lc", "chon"],
        usage="<câu hỏi và các lựa chọn>",
        brief="Kinh Dịch đưa ra quyết định",
    )
    async def luachon(self, ctx, *, question_and_choices: str = ""):
        if not question_and_choices.strip():
            await ctx.send(
                "☰ Vui lòng nhập câu hỏi và các lựa chọn. "
                "Ví dụ: `.luachon Trưa nay ăn gì? Phở hay Cơm tấm?`"
            )
            return
        wait_msg = await ctx.send(
            f'☰ **{ctx.author.name}** đang phân vân: *"{question_and_choices}"*\n'
            "*Đang rút quẻ Kinh Dịch để tìm ra lựa chọn tốt nhất...*"
        )
        hexagram = self.service.draw_hexagram(question_and_choices)
        hex_text = self.service.format_hexagram_text(hexagram)
        await wait_msg.edit(
            content=(
                f"☰ **Quẻ Kinh Dịch của {ctx.author.name}**\n"
                f'**Phân vân:** *"{question_and_choices}"*\n\n{hex_text}\n'
                "*Đang xin lời khuyên từ cõi tâm linh để đưa ra quyết định...*"
            )
        )
        reading = await asyncio.to_thread(
            self.service.generate_choice_reading,
            question_and_choices,
            hexagram,
            ctx.author.name,
        )
        await replace_message(
            ctx,
            wait_msg,
            "☰ **QUYẾT ĐỊNH TỪ KINH DỊCH**\n"
            f"**Người hỏi:** {ctx.author.mention}\n"
            f'**Phân vân:** *"{question_and_choices}"*\n\n{hex_text}\n{reading}',
        )

    @commands.command(
        name="thongke_kinhdich",
        aliases=["tk_kd"],
        usage="[@user]",
        brief="Thống kê & luận giải Kinh Dịch trong ngày",
    )
    async def thongke_kinhdich(self, ctx, *, target_str: str = ""):
        if ctx.message.mentions:
            target = ctx.message.mentions[0]
            mention = f"<@{target.id}>"
            target_name = target.name.lower()
        elif target_str:
            mention = ""
            target_name = target_str.removeprefix("@").lower()
        else:
            await ctx.send("Vui lòng nhập người cần thống kê. Ví dụ: `.thongke_kinhdich @huuannnn`")
            return

        start_of_day = (
            datetime.now(VN_TIMEZONE)
            .replace(hour=0, minute=0, second=0, microsecond=0)
            .astimezone(UTC)
        )
        await apply_channel_rate_limit(ctx.channel.id)
        display_name = target_str or f"@{target_name}"
        wait_msg = await ctx.send(f"Đang thu thập dữ liệu gieo quẻ hôm nay của {display_name}...")

        self_id = self.bot.user.id if self.bot.user else None
        history_texts = []
        async for message in ctx.channel.history(limit=None):
            if message.created_at < start_of_day:
                break
            if message.author.id != self_id:
                continue
            content = message.content
            refers_to_target = bool(target_name and target_name in content.lower()) or bool(
                mention and mention in content
            )
            if refers_to_target and any(marker in content for marker in _RESULT_MARKERS):
                history_texts.append(content)

        if not history_texts:
            await wait_msg.edit(
                content=f"Không tìm thấy lịch sử gieo quẻ nào của {display_name} trong ngày hôm nay."
            )
            return
        history_texts.reverse()
        await wait_msg.edit(
            content=(
                f"Đã tìm thấy {len(history_texts)} lần gieo quẻ/vận may của "
                f"{display_name} hôm nay. Đang phân tích và luận giải..."
            )
        )
        reading = await asyncio.to_thread(
            self.service.generate_thongke, display_name, history_texts
        )
        await replace_message(
            ctx,
            wait_msg,
            f"📊 **THỐNG KÊ KINH DỊCH TRONG NGÀY**\n**Người xem:** {display_name}\n\n{reading}",
        )
        log.info("[thongke_kinhdich] Hoàn thành cho %s", target_name)
