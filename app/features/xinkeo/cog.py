"""Xin keo command."""

import asyncio

from discord.ext import commands

from app.bot.feature import Feature
from app.bot.logging import log
from app.features.xinkeo.service import XinKeoService


class XinKeoCog(Feature):
    title = "🙏 Xin keo"
    help_order = 50

    def __init__(self, bot: commands.Bot, service: XinKeoService) -> None:
        super().__init__(bot)
        self.service = service

    @commands.command(
        name="xinkeo", aliases=["xk"], usage="<lời khấn>", brief="Xin keo truyền thống"
    )
    async def xinkeo(self, ctx, *, wish: str = ""):
        if not wish.strip():
            await ctx.send(
                "🙏 Vui lòng nhập lời khấn nguyện. Ví dụ: `.xinkeo Con xin sức khỏe bình an.`"
            )
            return

        roll_result = self.service.roll()
        wait_msg = await ctx.send(
            f"⚪ ⚫ **{ctx.author.name}** đang thành tâm dâng hương khấn nguyện:\n"
            f'*"{wish}"*\n\n*Đang gieo quẻ xin keo...*'
        )
        reading = await asyncio.to_thread(self.service.generate_luan_giai, wish, roll_result)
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
