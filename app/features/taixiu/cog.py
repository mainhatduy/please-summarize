"""Tài Xỉu command."""

from discord.ext import commands

from app.bot.feature import Feature
from app.bot.logging import log
from app.features.taixiu.service import TaiXiuService


class TaiXiuCog(Feature):
    title = "🎲 Tài Xỉu"
    help_order = 40

    def __init__(self, bot: commands.Bot, service: TaiXiuService) -> None:
        super().__init__(bot)
        self.service = service

    @commands.command(name="taixiu", aliases=["tx"], brief="Chơi Tài Xỉu 3 xúc xắc (kèm chẵn lẻ)")
    async def taixiu(self, ctx):
        result = self.service.roll()
        await ctx.send(self.service.get_result_text(ctx.author.name, result))
        log.info("[taixiu] %s -> %s", result["rolls"], result["result_type"])
