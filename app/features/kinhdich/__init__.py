"""Rút quẻ, ra quyết định và thống kê Kinh Dịch trong ngày."""

from app.features.kinhdich.cog import KinhDichCog
from app.features.kinhdich.service import KinhDichService


async def setup(bot) -> None:
    await bot.add_cog(KinhDichCog(bot, KinhDichService()))
