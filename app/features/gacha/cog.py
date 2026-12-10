"""Gacha commands: quay đồ, rương, dùng đồ (đánh/độc/trói...), bảng xếp hạng."""

import asyncio
import re

import discord
from discord.ext import commands

from app.bot.feature import Feature
from app.bot.helpers import apply_channel_rate_limit, is_plain_text, show_error
from app.bot.logging import log
from app.features.gacha.service import BAG_SIZE, ITEMS, KO_MINUTES, MAX_HP, GachaService

_MENTION_RE = re.compile(r"<@!?\d+>")


class GachaCog(Feature):
    title = "⚔️ Gacha"
    help_order = 30

    def __init__(self, bot: commands.Bot, service: GachaService) -> None:
        super().__init__(bot)
        self.service = service
        self._in_flight_use: set[int] = set()

    def _name_of(self, user_id: int) -> str | None:
        user = self.bot.get_user(user_id)
        return user.name if user else None

    def _targets(self, ctx) -> list[tuple[int, str]]:
        return [(m.id, m.name) for m in ctx.message.mentions if m.id != ctx.author.id]

    async def _fetch_channel_context(self, ctx, limit: int = 40) -> list[str]:
        """Lấy tối đa ``limit`` tin nhắn gần nhất (không tính lệnh) làm ngữ cảnh."""
        await apply_channel_rate_limit(ctx.channel.id)
        lines: list[str] = []
        async for message in ctx.channel.history(limit=150):
            if message.id == ctx.message.id:
                continue
            if message.author.bot or not is_plain_text(message):
                continue
            lines.append(f"{message.author.name}: {message.content.strip()[:300]}")
            if len(lines) >= limit:
                break
        lines.reverse()
        return lines

    def _resolve_item(self, user_id: int, query: str) -> tuple[str, None] | tuple[None, str]:
        """Trả về ``(item, lỗi)`` khi tìm vật phẩm trong rương theo tên gõ vào."""
        matches = self.service.find_owned_items(user_id, query)
        if not matches:
            return None, (
                f"🔍 Không tìm thấy món nào khớp **{query}** trong rương của bạn. "
                "Gõ `.tui_do` để xem lại nhé."
            )
        if len(matches) > 1:
            options = "\n".join(f" {item}" for item in matches[:10])
            return None, f"🤔 Có nhiều món khớp **{query}**, bạn gõ rõ hơn nhé:\n{options}"
        return matches[0], None

    @commands.command(
        name="gacha",
        aliases=["quay"],
        brief=f"Quay vật phẩm (1 lần/ngày, rương tối đa {BAG_SIZE} món)",
    )
    async def gacha(self, ctx):
        """Quay 1 vật phẩm mỗi ngày (reset 00:00)."""
        result = self.service.roll(ctx.author.id, user_name=ctx.author.name, name_of=self._name_of)
        prefix = "\n".join(result.events) + "\n" if result.events else ""
        if result.blocked:
            await ctx.send(f"{prefix}**{ctx.author.name}** · {result.blocked}")
            return
        if result.already_rolled:
            await ctx.send(
                f"{prefix}🔒 **{ctx.author.name}** mở rương hôm nay rồi · quay lại sau 00:00"
            )
            return

        await ctx.send(self.service.format_roll(ctx.author.name, result))
        log.info(
            "[gacha] %s -> %s (%s)", ctx.author, result.item, result.rarity and result.rarity.key
        )

    @commands.command(
        name="tui_do",
        aliases=["td", "inventory", "ruong"],
        usage="[@user]",
        brief="Xem rương, máu và trạng thái",
    )
    async def tui_do(self, ctx, user: discord.User | None = None):
        """Xem rương đồ, máu và trạng thái của mình hoặc của người được tag."""
        target = user or ctx.author
        inventory = self.service.get_inventory(target.id, name_of=self._name_of)
        await ctx.send(self.service.format_inventory(target.name, inventory))

    @commands.command(name="bxh_gacha", aliases=["bxh"], brief="Bảng xếp hạng gacha")
    async def bxh_gacha(self, ctx):
        """Bảng xếp hạng sưu tầm + số lần hạ gục."""
        rows = self.service.leaderboard(limit=10)
        if not rows:
            await ctx.send("🏰 Chưa ai mở rương cả. Gõ `.gacha` để mở hàng nào!")
            return

        crests = ["🥇", "🥈", "🥉"]
        lines = ["### 🏰 Bảng xếp hạng gacha", "-# ✨ điểm · 📖 số món · 💀 lần hạ gục"]
        for index, (user_id, score, collected, kills) in enumerate(rows):
            name = self._name_of(user_id) or f"user…{str(user_id)[-4:]}"
            if index < len(crests):
                rank, name_text = crests[index], f"**{name}**"
            else:
                rank, name_text = f"`{index + 1}.`", name
            lines.append(f"{rank} {name_text} · ✨ {score} · 📖 {collected} · 💀 {kills}")
        await ctx.send("\n".join(lines))

    @commands.command(
        name="sd",
        aliases=["sudung", "use"],
        usage="<vật phẩm> [@người]",
        brief="Dùng đồ: đánh, đầu độc, trói, cướp, hồi máu...",
    )
    async def su_dung(self, ctx, *, query: str = ""):
        """Dùng 1 vật phẩm: `.sd <tên vật phẩm> [@người ...]`."""
        user_id = ctx.author.id
        targets = self._targets(ctx)
        query = _MENTION_RE.sub(" ", query).strip()

        inventory = self.service.get_inventory(user_id, name_of=self._name_of)
        if not inventory.items:
            await ctx.send(
                f"🧰 **{ctx.author.name}**, rương của bạn đang trống. Gõ `.gacha` để kiếm đồ nhé!"
            )
            return

        if not query:
            owned = "\n".join(f"{item} · {ITEMS[item].desc}" for item in inventory.items)
            await ctx.send(
                f"{self.service.format_status(inventory)}\n{owned}\n"
                "-# Dùng: `.sd <tên> [@người]` · ví dụ `.sd gay @Bình`"
            )
            return

        item, error = self._resolve_item(user_id, query)
        if item is None:
            await ctx.send(error)
            return

        if user_id in self._in_flight_use:
            await ctx.send(f"⏳ **{ctx.author.name}**, đang dùng món trước, chờ chút nhé!")
            return

        self._in_flight_use.add(user_id)
        wait_msg = None
        try:
            outcome = self.service.use_item(
                user_id, item, targets=targets, user_name=ctx.author.name, name_of=self._name_of
            )
            if outcome.error:
                await ctx.send(f"⚠️ {outcome.error}")
                return

            target_name = ", ".join(name for _, name in targets) or None
            wait_msg = await ctx.send(f"✨ **{ctx.author.name}** rút {item} ra...")
            context = await self._fetch_channel_context(ctx)
            story = await asyncio.to_thread(
                self.service.generate_use_text,
                item,
                ctx.author.name,
                context,
                target_name,
                outcome.summary,
            )
            await wait_msg.edit(
                content=self.service.format_use(
                    ctx.author.name,
                    item,
                    story,
                    target_name=target_name,
                    outcome_lines=outcome.lines,
                )
            )
            log.info("[gacha.sd] %s dùng %s (targets=%s)", ctx.author, item, target_name)
        except Exception as error:
            log.error("[gacha.sd] Lỗi không mong đợi: %s", error, exc_info=True)
            await show_error(
                ctx, wait_msg, "❌ Có lỗi khi kể chuyện, nhưng tác dụng vật phẩm đã được áp dụng."
            )
        finally:
            self._in_flight_use.discard(user_id)

    @commands.command(name="luat_gacha", aliases=["luatgacha"], brief="Luật chơi gacha")
    async def luat_gacha(self, ctx):
        """Giải thích luật chơi gacha."""
        await ctx.send(
            "## ⚔️ Luật chơi gacha\n"
            f"• `.gacha` mỗi ngày 1 lần, rương chứa tối đa **{BAG_SIZE}** món — "
            "đầy thì phải dùng bớt mới quay được\n"
            f"• Mỗi người có **{MAX_HP} ❤️**, hồi đầy lúc 00:00\n"
            "• Vật phẩm là hành động: `.sd gay @Bình` để đánh, `.sd thuoc doc @An` để đầu độc, "
            "`.sd day @Chi` để trói...\n"
            "• Bị trói / bất tỉnh thì không quay, không dùng đồ được\n"
            f"• Hết ❤️ là **bị hạ gục**: bất tỉnh {KO_MINUTES} phút, kẻ ra đòn nhặt 1 món trong rương\n"
            "• Đồ càng hiếm càng mạnh: đánh nhiều người, xuyên khiên, cả nhóm\n"
            "• `.tui_do` xem rương & trạng thái · `.bxh` bảng xếp hạng"
        )
