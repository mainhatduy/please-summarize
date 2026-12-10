"""Trao danh hiệu hài hước cho cả nhóm dựa trên chat 24h (1 lần/ngày/kênh)."""

from app.features.danh_hieu.cog import DanhHieuCog
from app.features.danh_hieu.service import DanhHieuService


async def setup(bot) -> None:
    await bot.add_cog(DanhHieuCog(bot, DanhHieuService()))
