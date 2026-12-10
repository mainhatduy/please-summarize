"""Tóm tắt hội thoại và đặt câu hỏi drama bằng Gemini."""

from app.features.summarize.cog import SummarizeCog
from app.features.summarize.service import SummarizeService


async def setup(bot) -> None:
    await bot.add_cog(SummarizeCog(bot, SummarizeService()))
