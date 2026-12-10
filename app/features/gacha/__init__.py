"""Gacha hằng ngày: quay vật phẩm, đánh nhau, sưu tầm, bảng xếp hạng."""

from app.features.gacha.cog import GachaCog
from app.features.gacha.service import GachaService


async def setup(bot) -> None:
    await bot.add_cog(GachaCog(bot, GachaService()))
