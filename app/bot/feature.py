"""Feature plugin system.

Every package in ``app/features`` (except names starting with ``_``) is a feature.
A feature package exposes ``async def setup(bot)`` that adds one :class:`Feature` cog.
Features are discovered and loaded automatically; see CONTRIBUTING.md.
"""

import pkgutil

from discord.ext import commands

import app.features
from app.bot.logging import log

FEATURES_PACKAGE = app.features.__name__


class Feature(commands.Cog):
    """Base class for feature cogs.

    Class attributes describe the feature in the auto-generated ``.help``:

    - ``title``: section heading, e.g. ``"🔮 Tarot"``.
    - ``help_notes``: extra lines shown under the heading (behaviour without a command).
    - ``help_order``: lower numbers are listed first.

    Each command's ``brief`` (one line) and ``usage`` (arguments) are shown too.
    """

    title: str = ""
    help_notes: tuple[str, ...] = ()
    help_order: int = 100

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot


def discover_features() -> list[str]:
    """Names of all feature packages, sorted alphabetically."""
    return sorted(
        module.name
        for module in pkgutil.iter_modules(app.features.__path__)
        if module.ispkg and not module.name.startswith("_")
    )


async def load_features(bot: commands.Bot, disabled: frozenset[str] = frozenset()) -> list[str]:
    """Load every enabled feature; a broken feature is logged and skipped."""
    loaded = []
    for name in discover_features():
        if name in disabled:
            log.info("[features] Bỏ qua feature bị tắt: %s", name)
            continue
        try:
            await bot.load_extension(f"{FEATURES_PACKAGE}.{name}")
        except Exception as error:
            log.error("[features] Không load được feature '%s': %s", name, error, exc_info=True)
            continue
        loaded.append(name)
    unknown = disabled - set(discover_features())
    if unknown:
        log.warning("[features] DISABLED_FEATURES chứa tên không tồn tại: %s", sorted(unknown))
    log.info("[features] Đã load: %s", ", ".join(loaded) or "(không có)")
    return loaded
