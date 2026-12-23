"""The free spin on the payday reply: a button where games can open, and a line where they can't"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from extendedeconomy.overrides import payday
from extendedeconomy.overrides.payday import PaydayOverride

LINE = "You also have a free spin. Games can't open in this thread, so open Vegas in a normal text channel."
BUTTON = object()


class Value:
    """One Red Config value: calling it reads it, and it can be set"""

    def __init__(self, value: int):
        self.value = value
        self.set = AsyncMock()

    async def __call__(self) -> int:
        return self.value


@pytest.fixture(params=[True, False], ids=["global bank", "server bank"])
def claim(request, monkeypatch):
    """Claims a payday in a kind of channel and returns what the reply was sent with"""
    bank = SimpleNamespace(
        get_currency_name=AsyncMock(return_value="credits"),
        get_balance=AsyncMock(return_value=100),
        is_global=AsyncMock(return_value=request.param),
        deposit_credits=AsyncMock(return_value=200),
        get_leaderboard_position=AsyncMock(return_value=1),
    )
    monkeypatch.setattr(payday, "bank", bank)
    account = SimpleNamespace(next_payday=Value(0), PAYDAY_TIME=Value(0), PAYDAY_CREDITS=Value(100))
    config = SimpleNamespace(
        PAYDAY_TIME=Value(0),
        PAYDAY_CREDITS=Value(100),
        user=lambda who: account,
        member=lambda who: account,
        guild=lambda guild: account,
    )
    settings = SimpleNamespace(stack_paydays=False, role_bonuses={}, role_static_bonuses={})

    async def run(kind: discord.ChannelType, vegas: object) -> tuple[str, object]:
        cogs = {
            "Economy": SimpleNamespace(),
            "ExtendedEconomy": SimpleNamespace(db=SimpleNamespace(get_conf=lambda guild: settings)),
            "Vegas": vegas,
        }
        bot = SimpleNamespace(get_cog=cogs.get, dispatch=MagicMock())
        cogs["Economy"].config = config
        ctx = SimpleNamespace(
            author=SimpleNamespace(id=1, mention="<@1>", roles=[]),
            guild=SimpleNamespace(id=2),
            channel=SimpleNamespace(id=3, type=kind),
            message=SimpleNamespace(created_at=discord.utils.utcnow()),
            send=AsyncMock(),
        )
        await PaydayOverride._extendedeconomy_payday_override.callback(SimpleNamespace(bot=bot), ctx)
        ctx.send.assert_awaited_once()
        bot.dispatch.assert_called_once()
        return ctx.send.await_args.args[0], ctx.send.await_args.kwargs["view"]

    return run


def vegas_with(view: object) -> SimpleNamespace:
    return SimpleNamespace(free_spin_view=AsyncMock(return_value=view))


@pytest.mark.asyncio
async def test_a_private_thread_gets_the_line_and_no_button(claim):
    text, view = await claim(discord.ChannelType.private_thread, vegas_with(BUTTON))
    assert view is None
    assert text.startswith("<@1> Here, take some credits.") and text.endswith(f"leaderboard!\n\n{LINE}")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kind", [discord.ChannelType.text, discord.ChannelType.public_thread, discord.ChannelType.voice], ids=str
)
async def test_other_channels_keep_the_button(claim, kind):
    text, view = await claim(kind, vegas_with(BUTTON))
    assert view is BUTTON and LINE not in text


@pytest.mark.asyncio
@pytest.mark.parametrize("vegas", [None, vegas_with(None), SimpleNamespace()], ids=["no Vegas", "no spin", "old Vegas"])
async def test_nobody_without_a_waiting_spin_hears_about_one(claim, vegas):
    text, view = await claim(discord.ChannelType.private_thread, vegas)
    assert view is None and LINE not in text


@pytest.mark.asyncio
async def test_a_dm_is_not_a_thread():
    # payday only runs in servers, and in a DM Vegas has no spin to offer
    dm = SimpleNamespace(author=SimpleNamespace(id=1), channel=SimpleNamespace(type=discord.ChannelType.private))
    for offered in (None, BUTTON):
        bot = SimpleNamespace(get_cog=lambda name, offered=offered: vegas_with(offered))
        assert await payday.spin_offer(bot, dm) == ("", offered)
