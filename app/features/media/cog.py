"""Automatic TikTok / Facebook Reel link handling (no commands)."""

import discord
from discord.ext import commands

from app.bot.feature import Feature
from app.bot.helpers import (
    DISCORD_UPLOAD_LIMIT_MB,
    in_allowed_channel,
    is_own_message,
    run_with_reactions,
    send_jitter,
)
from app.bot.logging import log
from app.features.media.facebook import FacebookResult, FacebookService
from app.features.media.tiktok import TikTokResult, TikTokService

_ATTACHMENTS_PER_MESSAGE = 10


async def _send_video(channel, file_path: str, size_mb: float, direct_url: str | None) -> None:
    """Upload the file, or post its URL when it is too large for Discord."""
    if size_mb > DISCORD_UPLOAD_LIMIT_MB:
        await channel.send(direct_url)
    else:
        await channel.send(file=discord.File(file_path))


class MediaCog(Feature):
    title = "🎬 Tự động tải media"
    help_notes = ("Paste link TikTok hoặc Facebook Reel → bot tự gửi video/ảnh",)
    help_order = 0

    def __init__(self, bot: commands.Bot, tiktok: TikTokService, facebook: FacebookService) -> None:
        super().__init__(bot)
        self.tiktok = tiktok
        self.facebook = facebook

    @commands.Cog.listener()
    async def on_message(self, message) -> None:
        if is_own_message(self.bot, message) or not in_allowed_channel(message):
            return
        if url := self.tiktok.detect_tiktok_url(message.content):
            await self.handle_tiktok(message, url)
        elif url := self.facebook.detect_facebook_reel_url(message.content):
            await self.handle_facebook_reel(message, url)

    async def handle_tiktok(self, message, url: str) -> None:
        log.info("[tiktok] Detected URL: %s | channel_id=%s", url, message.channel.id)
        result: TikTokResult | None = None

        async def deliver() -> None:
            nonlocal result
            result = await self.tiktok.download(url)
            if result.content_type == "video" and result.file_path:
                await _send_video(
                    message.channel, result.file_path, result.file_size_mb, result.direct_url
                )
            elif result.content_type == "slideshow":
                images = result.image_paths
                for start in range(0, len(images), _ATTACHMENTS_PER_MESSAGE):
                    if start:
                        await send_jitter()
                    batch = images[start : start + _ATTACHMENTS_PER_MESSAGE]
                    await message.channel.send(files=[discord.File(path) for path in batch])
            log.info("[tiktok] Hoàn thành gửi %s", result.content_type)

        try:
            await run_with_reactions(message, self.bot.user, "tiktok", deliver)
        finally:
            if result is not None:
                self.tiktok.cleanup(*result.paths)

    async def handle_facebook_reel(self, message, url: str) -> None:
        log.info("[facebook] Detected Reel URL: %s | channel_id=%s", url, message.channel.id)
        result: FacebookResult | None = None

        async def deliver() -> None:
            nonlocal result
            result = await self.facebook.download(url)
            await _send_video(
                message.channel, result.file_path, result.file_size_mb, result.direct_url
            )
            log.info("[facebook] Hoàn thành gửi Reel")

        try:
            await run_with_reactions(message, self.bot.user, "facebook", deliver)
        finally:
            if result is not None:
                self.facebook.cleanup(result.file_path)
