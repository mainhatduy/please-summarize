"""The Discord client: feature loading and manual command dispatch."""

from discord.ext import commands

from app.bot.feature import load_features
from app.bot.help import HelpCog
from app.bot.helpers import COMMAND_PREFIX, in_allowed_channel, is_own_message
from app.bot.logging import log


class Bot(commands.Bot):
    def __init__(self, disabled_features: frozenset[str] = frozenset()) -> None:
        super().__init__(command_prefix=COMMAND_PREFIX, self_bot=True, help_command=None)
        self.disabled_features = disabled_features

    async def setup_hook(self) -> None:
        await self.add_cog(HelpCog(self))
        await load_features(self, self.disabled_features)

    async def on_ready(self) -> None:
        log.info("Đã đăng nhập: %s (ID: %s)", self.user, self.user.id if self.user else None)

    async def on_message(self, message) -> None:
        # The self-bot only answers other people, so its own messages never trigger commands.
        # Features can still react to messages through ``@commands.Cog.listener()``.
        if is_own_message(self, message) or not in_allowed_channel(message):
            return
        content = message.content
        if not content.startswith(COMMAND_PREFIX):
            return
        parts = content[len(COMMAND_PREFIX) :].split(maxsplit=1)
        if not parts:
            return
        command_name = parts[0].lower()
        command = self.get_command(command_name)
        if command is None:
            log.debug("Lệnh '%s' không tồn tại.", command_name)
            return

        # discord.py-self only dispatches commands written by the account itself,
        # so build the context manually for messages from other users.
        ctx = await self.get_context(message)
        ctx.command = command
        ctx.prefix = COMMAND_PREFIX
        ctx.invoked_with = command_name
        skip_length = len(COMMAND_PREFIX) + len(command_name)
        ctx.view.index = skip_length
        ctx.view.previous = skip_length
        try:
            await command.invoke(ctx)
        except Exception as error:
            log.error("Lỗi khi invoke '%s': %s", command_name, error, exc_info=True)
            await message.channel.send(f"⚠️ Có lỗi xảy ra: {error}")

    async def on_command_error(self, ctx, error) -> None:
        log.error("Lỗi lệnh '%s': %s", ctx.command, error, exc_info=True)
        await ctx.send(f"⚠️ Có lỗi xảy ra khi thực hiện lệnh: {error}")
