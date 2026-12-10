"""Tự động tải video/ảnh từ link TikTok và Facebook Reel gửi trong kênh."""

from app.features.media.cog import MediaCog
from app.features.media.facebook import FacebookService
from app.features.media.tiktok import TikTokService


async def setup(bot) -> None:
    await bot.add_cog(MediaCog(bot, TikTokService(), FacebookService()))
