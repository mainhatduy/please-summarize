"""Text summarization and conversation-question commands."""

import asyncio
import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from discord.ext import commands

from app.bot.feature import Feature
from app.bot.helpers import (
    COOLDOWN_SECONDS,
    apply_channel_rate_limit,
    check_cooldown,
    is_own_message,
    is_plain_text,
    send_long,
)
from app.bot.logging import log
from app.features.summarize.service import SummarizeService

MAX_MESSAGES = 500
MAX_HOURS = 12
TARGETED_FETCH_LIMIT = 2000
DRAMA_WINDOW_HOURS = 4


@dataclass
class _Collected:
    lines: list[str]
    skipped_files: int = 0
    skipped_bots: int = 0

    def stats(self) -> str:
        return (f" (bỏ qua {self.skipped_files} ảnh/file)" if self.skipped_files else "") + (
            f" (bỏ qua {self.skipped_bots} tin nhắn bot)" if self.skipped_bots else ""
        )


def _parse_args(
    args: tuple[str, ...], default: float, cast: Callable[[str], float]
) -> tuple[float, str | None]:
    """Split ``[number] [target...]``; a non-numeric first arg means the whole input is a target."""
    if not args:
        return default, None
    try:
        return cast(args[0]), " ".join(args[1:]) or None
    except ValueError:
        return default, " ".join(args)


def _target_matcher(ctx, target_str: str | None):
    """Return a predicate selecting messages from the mentioned user or a name substring."""
    if ctx.message.mentions:
        target_id = ctx.message.mentions[0].id
        return lambda message: message.author.id == target_id
    if target_str:
        name = target_str.removeprefix("@").lower()

        def matches_name(message) -> bool:
            author_name = message.author.name.lower()
            display_name = getattr(message.author, "display_name", "").lower()
            return name in author_name or name in display_name

        return matches_name
    return lambda _message: True


async def _cooldown_blocked(ctx) -> bool:
    remaining = check_cooldown(ctx.author.id)
    if remaining is None:
        return False
    await ctx.send(f"⏳ Bạn cần chờ **{remaining:.0f} giây** nữa để dùng lệnh này.")
    return True


class SummarizeCog(Feature):
    title = "📝 Tóm tắt & trò chuyện"
    help_notes = (f"-# ⏱️ Cooldown: {COOLDOWN_SECONDS}s/user cho các lệnh trong nhóm này.",)
    help_order = 10

    def __init__(self, bot: commands.Bot, service: SummarizeService) -> None:
        super().__init__(bot)
        self.service = service

    async def _collect(
        self, ctx, matches, *, limit: int | None, max_count: int, after=None
    ) -> _Collected:
        """Collect ``author: content`` lines (oldest first) from the channel history."""
        await apply_channel_rate_limit(ctx.channel.id)
        collected = _Collected(lines=[])
        async for message in ctx.channel.history(limit=limit):
            if message.id == ctx.message.id:
                continue
            if after is not None and message.created_at < after:
                break
            if not matches(message):
                continue
            if is_own_message(self.bot, message):
                collected.skipped_bots += 1
                continue
            if not is_plain_text(message):
                collected.skipped_files += 1
                continue
            collected.lines.append(f"{message.author.name}: {message.content}")
            if len(collected.lines) >= max_count:
                break
        collected.lines.reverse()
        return collected

    async def _send_summary(self, ctx, lines: list[str]) -> None:
        summary = await asyncio.to_thread(self.service.summarize, lines)
        await send_long(ctx, f"**Tóm tắt:**\n{summary}")

    @commands.command(
        name="tomtat",
        aliases=["sum_msgs"],
        usage="[n] [@user]",
        brief=f"Tóm tắt n tin nhắn gần nhất (mặc định 50, tối đa {MAX_MESSAGES})",
    )
    async def tomtat(self, ctx, *args):
        n, target_str = _parse_args(args, 50, int)
        n = int(n)
        log.info("[tomtat] n=%s | target=%s | channel=%s", n, target_str, ctx.channel.id)
        if not 0 < n <= MAX_MESSAGES:
            await ctx.send(f"Vui lòng nhập n từ 1 đến {MAX_MESSAGES}.")
            return
        if await _cooldown_blocked(ctx):
            return

        fetch_limit = TARGETED_FETCH_LIMIT if target_str else n + 1
        collected = await self._collect(
            ctx, _target_matcher(ctx, target_str), limit=fetch_limit, max_count=n
        )
        target_info = f" của **{target_str}**" if target_str else ""
        await ctx.send(
            f"📊 Thu thập được **{len(collected.lines)}/{n}** tin nhắn text{target_info}"
            f"{collected.stats()}\nĐang gọi Gemini..."
        )
        await self._send_summary(ctx, collected.lines)
        log.info("[tomtat] Hoàn thành.")

    @commands.command(
        name="tomtat_time",
        aliases=["sum_time"],
        usage="[giờ] [@user]",
        brief=f"Tóm tắt tin nhắn trong n giờ qua (mặc định 1, tối đa {MAX_HOURS})",
    )
    async def tomtat_time(self, ctx, *args):
        hours, target_str = _parse_args(args, 1.0, float)
        if not 0 < hours <= MAX_HOURS:
            await ctx.send(f"Vui lòng nhập số giờ hợp lệ (từ 0.1 đến {MAX_HOURS}).")
            return
        if await _cooldown_blocked(ctx):
            return

        collected = await self._collect(
            ctx,
            _target_matcher(ctx, target_str),
            limit=None,
            max_count=MAX_MESSAGES,
            after=datetime.now(UTC) - timedelta(hours=hours),
        )
        if not collected.lines:
            await ctx.send("Không có đoạn hội thoại nào trong thời gian này.")
            return
        target_info = f" của **{target_str}**" if target_str else ""
        await ctx.send(
            f"📊 Thu thập được **{len(collected.lines)}** tin nhắn text trong {hours} giờ qua"
            f"{target_info}{collected.stats()}\nĐang gọi Gemini..."
        )
        await self._send_summary(ctx, collected.lines)
        log.info("[tomtat_time] Hoàn thành.")

    @commands.command(
        name="cau_hoi",
        brief=f"Tạo câu hỏi drama/thả thính từ ngữ cảnh {DRAMA_WINDOW_HOURS}h qua",
    )
    async def cau_hoi(self, ctx, *args):
        if await _cooldown_blocked(ctx):
            return

        after_time = datetime.now(UTC) - timedelta(hours=DRAMA_WINDOW_HOURS)
        await apply_channel_rate_limit(ctx.channel.id)
        messages: list[str] = []
        active_users: dict[int, str] = {}
        async for message in ctx.channel.history(limit=None):
            if message.id == ctx.message.id:
                continue
            if message.created_at < after_time:
                break
            if is_own_message(self.bot, message) or not is_plain_text(message):
                continue
            messages.append(f"{message.author.name}: {message.content}")
            active_users[message.author.id] = message.author.name
            if len(messages) >= MAX_MESSAGES:
                break

        if not messages:
            await ctx.send("Không có ai nói chuyện trong 4 giờ qua để đặt câu hỏi cả.")
            return
        target_id, target_name = random.choice(list(active_users.items()))
        messages.reverse()
        wait_msg = await ctx.send(
            f"Đang ngẫm nghĩ một câu hỏi thật sâu sắc dành cho **{target_name}**..."
        )
        question = await asyncio.to_thread(
            self.service.generate_drama_question, messages, target_name
        )
        await wait_msg.delete()
        await send_long(ctx, f"<@{target_id}> {question}")
