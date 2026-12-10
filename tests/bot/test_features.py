"""Contract tests every feature must pass. They run automatically for new features."""

import asyncio

import pytest
from discord.ext import commands

from app.bot.client import Bot
from app.bot.feature import Feature, discover_features, load_features
from app.bot.help import HelpCog, build_help

EXPECTED_FEATURES = {
    "danh_hieu",
    "gacha",
    "kinhdich",
    "luck",
    "media",
    "music",
    "summarize",
    "taixiu",
    "tarot",
    "xinkeo",
}


def _load(disabled: frozenset[str] = frozenset()) -> tuple[Bot, list[str]]:
    bot = Bot(disabled_features=disabled)

    async def setup() -> list[str]:
        await bot.add_cog(HelpCog(bot))
        return await load_features(bot, disabled)

    return bot, asyncio.run(setup())


def test_discovery_finds_features_and_skips_template() -> None:
    names = discover_features()
    assert EXPECTED_FEATURES <= set(names)
    assert not any(name.startswith("_") for name in names)


def test_every_feature_loads_one_feature_cog() -> None:
    bot, loaded = _load()
    assert loaded == discover_features()
    features = [cog for cog in bot.cogs.values() if isinstance(cog, Feature)]
    assert len(features) == len(loaded)
    for feature in features:
        assert feature.title, f"{type(feature).__name__} needs a `title` for .help"


def test_every_command_documents_itself() -> None:
    bot, _ = _load()
    for command in bot.walk_commands():
        if command.cog_name == "Help" or command.hidden:
            continue
        assert command.brief, f"`.{command.name}` needs `brief=` for .help"


def test_command_names_and_aliases_are_unique() -> None:
    # discord.py raises on duplicates while loading; loading every feature proves uniqueness.
    bot, loaded = _load()
    assert len(loaded) == len(discover_features())
    assert bot.get_command("help") is not None


def test_disabled_features_are_skipped() -> None:
    bot, loaded = _load(frozenset({"gacha", "music"}))
    assert "gacha" not in loaded and "music" not in loaded
    assert bot.get_command("gacha") is None
    assert bot.get_command("play") is None
    assert bot.get_command("tarot") is not None


def test_help_lists_every_visible_command() -> None:
    bot, _ = _load()
    text = build_help(bot)
    for command in bot.walk_commands():
        if not command.hidden:
            assert f".{command.name}" in text


@pytest.mark.parametrize("raw", ["", " gacha , MUSIC ,", "tarot"])
def test_disabled_features_setting_parsing(raw: str) -> None:
    from app.core.config import Settings

    parsed = Settings(DISABLED_FEATURES=raw).disabled_features
    assert parsed == {name.strip().lower() for name in raw.split(",") if name.strip()}


def test_feature_base_is_a_cog() -> None:
    assert issubclass(Feature, commands.Cog)


def test_template_feature_loads_when_copied() -> None:
    """The template must stay a working feature so contributors can copy it."""
    bot = Bot()

    async def setup() -> None:
        await bot.load_extension("app.features._template")

    asyncio.run(setup())
    assert bot.get_command("vidu_chon") is not None
    assert bot.get_command("vidu_chon").brief
