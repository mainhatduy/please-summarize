"""Tài Xỉu 3 xúc xắc (kèm chẵn lẻ)."""

from app.features.taixiu.cog import TaiXiuCog
from app.features.taixiu.service import TaiXiuService


async def setup(bot) -> None:
    await bot.add_cog(TaiXiuCog(bot, TaiXiuService()))
