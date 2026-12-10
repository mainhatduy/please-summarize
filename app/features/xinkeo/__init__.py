"""Xin keo truyền thống, luận giải bằng Gemini."""

from app.features.xinkeo.cog import XinKeoCog
from app.features.xinkeo.service import XinKeoService


async def setup(bot) -> None:
    await bot.add_cog(XinKeoCog(bot, XinKeoService()))
