"""Tarot command."""

import asyncio

from discord.ext import commands

from app.bot.feature import Feature
from app.bot.helpers import replace_message
from app.features.tarot.service import TarotService


class TarotCog(Feature):
    title = "🔮 Tarot"
    help_order = 60

    def __init__(self, bot: commands.Bot, service: TarotService) -> None:
        super().__init__(bot)
        self.service = service

    @commands.command(name="tarot", usage="<câu hỏi>", brief="Xem bói Tarot (1 lá chính, 3 lá phụ)")
    async def tarot(self, ctx, *, question: str = ""):
        if not question.strip():
            await ctx.send(
                "🔮 Vui lòng nhập câu hỏi của bạn. "
                "Ví dụ: `.tarot Hôm nay tôi có may mắn về tình duyên không?`"
            )
            return

        wait_msg = await ctx.send(
            f'🔮 **{ctx.author.name}** đang hỏi: *"{question}"*\n'
            "*Đang xáo bài và kết nối với các tinh linh...*"
        )
        draw_result = self.service.draw_cards()
        if not draw_result:
            await wait_msg.edit(content="Đã xảy ra lỗi khi rút bài. Xin hãy thử lại sau.")
            return

        key_card = draw_result["key_card"].markdown
        supporting = ", ".join(card.markdown for card in draw_result["supporting_cards"])
        await wait_msg.edit(
            content=(
                f"🔮 **Trải bài của {ctx.author.name}**\n"
                f'**Câu hỏi:** *"{question}"*\n\n'
                f"✨ **Lá bài chính:** {key_card}\n"
                f"🃏 **3 lá bài phụ:** {supporting}\n\n"
                "*Đang chờ thông điệp từ cõi tâm linh...*"
            )
        )
        reading = await asyncio.to_thread(
            self.service.generate_reading, question, draw_result, ctx.author.name
        )
        await replace_message(
            ctx,
            wait_msg,
            "🔮 **TRẢI BÀI TAROT**\n"
            f"**Người xem:** {ctx.author.mention}\n"
            f'**Câu hỏi:** *"{question}"*\n\n'
            f"✨ **Lá bài chính (Key):** {key_card}\n"
            f"🃏 **Lá bài phụ (Support):** {supporting}\n\n"
            f"**📜 Lời Luận Giải:**\n{reading}",
        )
