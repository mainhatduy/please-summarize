"""Voice connection and music queue commands."""

import asyncio
import time

import discord
from discord.ext import commands

from app.bot.feature import Feature
from app.bot.helpers import delete_quietly
from app.bot.logging import log
from app.features.music.service import MusicService

ALONE_TIMEOUT_SECONDS = 5


def _connected_members(voice_client) -> list:
    channel = voice_client.channel
    if isinstance(channel, (discord.GroupChannel, discord.DMChannel)):
        recipients = (
            channel.recipients if isinstance(channel, discord.GroupChannel) else [channel.recipient]
        )
        candidates = [channel.me, *recipients]
        return [u for u in candidates if u and u.voice and u.voice.channel == channel]
    return getattr(channel, "members", [])


async def _connect(channel) -> discord.VoiceClient:
    if isinstance(channel, (discord.GroupChannel, discord.DMChannel)):
        return await channel.connect(ring=False)
    return await channel.connect()


class MusicCog(Feature):
    title = "🎵 Nhạc"
    help_order = 90

    def __init__(self, bot: commands.Bot, service: MusicService) -> None:
        super().__init__(bot)
        self.service = service
        self._song_queues: dict[int, list[dict]] = {}
        self._currently_playing: dict[int, dict] = {}
        self._queue_text_channels: dict[int, discord.abc.Messageable] = {}
        self._queue_messages: dict[int, discord.Message] = {}
        self._skip_requests: set[int] = set()
        self._alone_since: dict[int, float] = {}
        self._alone_checker: asyncio.Task | None = None

    async def cog_load(self) -> None:
        self._alone_checker = asyncio.create_task(self._check_alone_voice_clients())

    async def cog_unload(self) -> None:
        if self._alone_checker is not None:
            self._alone_checker.cancel()

    # ── Queue state ───────────────────────────────────────────────────────────

    def _build_queue_text(self, channel_id: int, header: str = "") -> str:
        current = self._currently_playing.get(channel_id)
        queue = self._song_queues.get(channel_id, [])
        parts = [header] if header else []
        parts.extend(["", "🎵 **Danh sách phát nhạc:**", ""])
        if current:
            parts.append(f"▶️ **Đang phát:** {current['title']}")
        if queue:
            listing = "\n".join(f"{i}. {item['title']}" for i, item in enumerate(queue, start=1))
            parts.extend(["", "**📜 Hàng đợi:**", listing])
        elif current:
            parts.extend(["", "*(Không có bài nào trong hàng đợi)*"])
        return "\n".join(parts)

    async def _update_queue_message(self, channel_id: int, header: str = "") -> None:
        text_channel = self._queue_text_channels.get(channel_id)
        if not text_channel:
            return
        content = self._build_queue_text(channel_id, header)
        existing = self._queue_messages.get(channel_id)
        if existing:
            try:
                await existing.edit(content=content)
                return
            except Exception as error:
                log.warning("[queue] Không thể edit tin nhắn cũ: %s", error)
        try:
            self._queue_messages[channel_id] = await text_channel.send(content)
        except Exception as error:
            log.error("[queue] Không thể gửi tin nhắn: %s", error, exc_info=True)

    def _clear_channel(self, channel_id: int) -> None:
        self._song_queues.pop(channel_id, None)
        self._currently_playing.pop(channel_id, None)
        self._queue_text_channels.pop(channel_id, None)
        self._queue_messages.pop(channel_id, None)

    # ── Playback ──────────────────────────────────────────────────────────────

    def _voice_client_in(self, channel) -> discord.VoiceClient | None:
        """The connected voice client for ``channel``, if any."""
        client = discord.utils.get(self.bot.voice_clients, channel=channel)
        if isinstance(client, discord.VoiceClient) and client.is_connected():
            return client
        return None

    def _start_track(self, voice_client: discord.VoiceClient, track: dict) -> None:
        channel_id = voice_client.channel.id
        options = self.service.ffmpeg_options
        source = discord.FFmpegPCMAudio(
            track["audio_url"],
            before_options=options["before_options"],
            options=options["options"],
        )
        voice_client.play(source, after=lambda error: self._play_after(channel_id, error))
        self._currently_playing[channel_id] = track

    def _play_after(self, channel_id: int, error) -> None:
        """Called by discord.py from the audio thread when a track ends."""
        if error:
            log.error("[play] Lỗi khi phát: %s", error)
        if channel_id in self._skip_requests:
            self._skip_requests.discard(channel_id)
            return
        asyncio.run_coroutine_threadsafe(self._play_next_track(channel_id), self.bot.loop)

    async def _play_next_track(self, channel_id: int) -> None:
        voice_client = next((c for c in self.bot.voice_clients if c.channel.id == channel_id), None)
        if not isinstance(voice_client, discord.VoiceClient) or not voice_client.is_connected():
            self._clear_channel(channel_id)
            return
        queue = self._song_queues.get(channel_id, [])
        if not queue:
            self._currently_playing.pop(channel_id, None)
            return
        track = queue.pop(0)
        if not queue:
            self._song_queues.pop(channel_id, None)
        try:
            self._start_track(voice_client, track)
            await self._update_queue_message(
                channel_id, header=f"▶️ Đang phát tiếp: **{track['title']}**"
            )
        except Exception as error:
            log.error("[play] Lỗi khi phát bài tiếp: %s", error, exc_info=True)
            if text_channel := self._queue_text_channels.get(channel_id):
                await text_channel.send(f"Có lỗi khi phát bài tiếp theo: {error}")

    async def _check_alone_voice_clients(self) -> None:
        """Leave voice after the account has been alone for a few seconds."""
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                await self._leave_if_alone()
            except asyncio.CancelledError:
                raise
            except Exception as error:
                log.error("Lỗi kiểm tra voice: %s", error, exc_info=True)
            await asyncio.sleep(1)

    async def _leave_if_alone(self) -> None:
        self_id = self.bot.user.id if self.bot.user else None
        for voice_client in list(self.bot.voice_clients):
            channel_id = voice_client.channel.id
            if not isinstance(voice_client, discord.VoiceClient) or not voice_client.is_connected():
                self._alone_since.pop(channel_id, None)
                continue
            if any(
                not member.bot and member.id != self_id
                for member in _connected_members(voice_client)
            ):
                self._alone_since.pop(channel_id, None)
                continue
            alone_since = self._alone_since.setdefault(channel_id, time.monotonic())
            if time.monotonic() - alone_since >= ALONE_TIMEOUT_SECONDS:
                await voice_client.disconnect()
                self._alone_since.pop(channel_id, None)
                self._clear_channel(channel_id)

    # ── Commands ──────────────────────────────────────────────────────────────

    @commands.command(name="play", usage="<tên bài/link YouTube>", brief="Phát nhạc trong voice")
    async def play(self, ctx, *, query: str):
        voice_client = self._voice_client_in(ctx.channel)
        if voice_client is None:
            try:
                voice_client = await _connect(ctx.channel)
            except Exception as error:
                await ctx.send(f"Không thể kết nối vào cuộc gọi thoại để phát nhạc: {error}")
                return

        search_msg = await ctx.send(f"Đang tìm kiếm bài hát: `{query}`...")
        try:
            info = await self.service.extract_info(query)
            await delete_quietly(search_msg)
            audio_url = info.get("url")
            title = info.get("title", "Không rõ tiêu đề")
            if not audio_url:
                await ctx.send("Không thể lấy đường dẫn audio từ video này.")
                return
            channel_id = voice_client.channel.id
            self._queue_text_channels[channel_id] = ctx.channel
            track = {"query": query, "title": title, "audio_url": audio_url}
            if voice_client.is_playing():
                self._song_queues.setdefault(channel_id, []).append(track)
                await self._update_queue_message(
                    channel_id, header=f"⏳ Đã thêm vào hàng đợi: **{title}**"
                )
                return
            self._start_track(voice_client, track)
            await self._update_queue_message(channel_id, header=f"🎶 Đang phát: **{title}**")
        except Exception as error:
            log.error("[play] Lỗi: %s", error, exc_info=True)
            await ctx.send(f"Có lỗi xảy ra khi phát nhạc: {error}")

    @commands.command(name="next", aliases=["skip"], brief="Chuyển sang bài tiếp theo")
    async def next_track(self, ctx):
        voice_client = self._voice_client_in(ctx.channel)
        if not voice_client:
            await ctx.send("❌ Bot không ở trong cuộc gọi thoại nào. Hãy dùng `.play` trước.")
            return
        if not voice_client.is_playing():
            await ctx.send("❌ Không có bài hát nào đang phát. Hãy dùng `.play` trước.")
            return
        if not self._song_queues.get(voice_client.channel.id):
            await ctx.send("❌ Không có bài kế tiếp trong hàng đợi.")
            return
        voice_client.stop()

    @commands.command(name="queue", brief="Xem danh sách hàng đợi nhạc")
    async def show_queue(self, ctx):
        voice_client = self._voice_client_in(ctx.channel)
        if not voice_client:
            await ctx.send("❌ Bot không ở trong cuộc gọi thoại nào.")
            return
        channel_id = voice_client.channel.id
        if not self._currently_playing.get(channel_id) and not self._song_queues.get(channel_id):
            await ctx.send("Không có bài hát nào đang phát hoặc trong hàng đợi.")
            return
        self._queue_messages[channel_id] = await ctx.send(self._build_queue_text(channel_id))

    @commands.command(name="join", brief="Tham gia cuộc gọi thoại")
    async def join(self, ctx):
        if self._voice_client_in(ctx.channel):
            await ctx.send("Bot đã ở trong cuộc gọi thoại.")
            return
        try:
            await _connect(ctx.channel)
            await ctx.send("Đã kết nối vào cuộc gọi thoại.")
        except Exception as error:
            log.error("[join] Không thể kết nối: %s", error, exc_info=True)
            await ctx.send(f"Không thể tham gia cuộc gọi thoại: {error}")

    @commands.command(name="leave", aliases=["stop"], brief="Rời cuộc gọi thoại")
    async def leave(self, ctx):
        voice_client = self._voice_client_in(ctx.channel)
        if not voice_client:
            await ctx.send("Bot không ở trong cuộc gọi thoại nào của kênh này.")
            return
        channel_id = voice_client.channel.id
        if voice_client.is_playing():
            self._skip_requests.add(channel_id)
            voice_client.stop()
        await voice_client.disconnect()
        self._clear_channel(channel_id)
        await ctx.send("Đã rời cuộc gọi thoại.")
