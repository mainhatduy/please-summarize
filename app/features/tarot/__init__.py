"""Bói Tarot: 1 lá chính + 3 lá phụ, luận giải bằng Gemini."""

from app.features.tarot.cog import TarotCog
from app.features.tarot.service import TarotService


async def setup(bot) -> None:
    await bot.add_cog(TarotCog(bot, TarotService()))
