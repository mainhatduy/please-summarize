"""Phát nhạc YouTube trong cuộc gọi thoại, có hàng đợi."""

from app.features.music.cog import MusicCog
from app.features.music.service import MusicService


async def setup(bot) -> None:
    await bot.add_cog(MusicCog(bot, MusicService()))
