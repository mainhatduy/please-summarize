"""Auto-generated ``.help`` built from the loaded features."""

from discord.ext import commands

from app.bot.feature import Feature
from app.bot.helpers import COMMAND_PREFIX, send_long


def format_command(command: commands.Command) -> str:
    usage = f" {command.usage}" if command.usage else ""
    alias = f" (hoặc `{COMMAND_PREFIX}{command.aliases[0]}`)" if command.aliases else ""
    brief = f" – {command.brief}" if command.brief else ""
    return f"`{COMMAND_PREFIX}{command.name}{usage}`{alias}{brief}"


def build_help(bot: commands.Bot) -> str:
    features = sorted(
        (cog for cog in bot.cogs.values() if isinstance(cog, Feature)),
        key=lambda cog: (cog.help_order, cog.title),
    )
    lines = ["**📋 Danh sách lệnh:**"]
    for feature in features:
        entries = [*feature.help_notes]
        entries += [format_command(c) for c in feature.get_commands() if not c.hidden]
        if not entries:
            continue
        lines.append(f"\n**{feature.title or feature.qualified_name}**")
        lines.extend(entries)
    lines.append(f"\n`{COMMAND_PREFIX}help` – Hiển thị danh sách lệnh này")
    return "\n".join(lines)


class HelpCog(commands.Cog, name="Help"):
    """Always loaded; cannot be disabled."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.command(name="help")
    async def help_cmd(self, ctx: commands.Context) -> None:
        await send_long(ctx, build_help(self.bot))
