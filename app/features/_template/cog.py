"""Lệnh Discord của feature: chỉ đọc input, gọi service, gửi kết quả."""

import asyncio

from discord.ext import commands

from app.bot.feature import Feature
from app.bot.logging import log
from app.features._template.service import TemplateService


class TemplateCog(Feature):
    # Hiển thị trong `.help`: tiêu đề nhóm lệnh, ghi chú thêm và thứ tự (nhỏ lên trước).
    title = "🧩 Ví dụ"
    help_notes = ()
    help_order = 100

    def __init__(self, bot: commands.Bot, service: TemplateService) -> None:
        super().__init__(bot)
        self.service = service

    @commands.command(
        name="vidu_chon",
        aliases=["vdc"],
        usage="<a | b | c>",
        brief="Chọn ngẫu nhiên 1 lựa chọn",  # bắt buộc: dòng mô tả trong .help
    )
    async def vidu_chon(self, ctx: commands.Context, *, raw: str = "") -> None:
        # Việc chặn (gọi Gemini, mạng, file lớn) phải chạy qua asyncio.to_thread.
        choice = await asyncio.to_thread(self.service.pick, raw)
        if choice is None:
            await ctx.send("Ví dụ: `.vidu_chon phở | cơm | bún`")
            return
        await ctx.send(f"🎯 **{ctx.author.name}** nên chọn: **{choice}**")
        log.info("[vidu_chon] %s -> %s", ctx.author, choice)
