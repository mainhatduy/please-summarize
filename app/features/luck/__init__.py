"""Vận may hằng ngày: `.get_luck` (bảng biểu tượng) và `.get_luck_v2` (kèm ảnh pixel art AI)."""

from app.features.luck.cog import LuckCog
from app.features.luck.pixel_art import PixelArtService
from app.features.luck.service import FortuneService


async def setup(bot) -> None:
    await bot.add_cog(LuckCog(bot, FortuneService(), PixelArtService()))
