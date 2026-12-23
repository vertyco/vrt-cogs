import asyncio
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from redbot.core import commands

from activityhub.commands import user as user_commands
from activityhub.commands.user import UserCommands
from activityhub.common.sessions import NOTE_TTL
from activityhub.tests.fakes import GUILD_ID, MEMBER_ID, DemoCog, make_hub, register, write_demo_web


class HubCog(UserCommands):
    """Just enough of the cog to run launch()"""

    def __init__(self, hub):
        self.bot = hub.bot
        self.config = hub.config
        self.registry = hub.registry
        self.launches = hub.launches


class FakeResponse:
    def __init__(self):
        self.sent = []
        self.deferred = False

    async def send_message(self, content, ephemeral=False, delete_after=None):
        self.sent.append((content, ephemeral))

    async def defer(self):
        self.deferred = True

    def is_done(self):
        return self.deferred or bool(self.sent)


def interaction(in_guild=True):
    return SimpleNamespace(
        id=1,
        token="token",
        user=SimpleNamespace(id=MEMBER_ID),
        guild=SimpleNamespace(id=GUILD_ID) if in_guild else None,
        guild_id=GUILD_ID if in_guild else None,
        channel_id=77,
        channel=None,
        response=FakeResponse(),
    )


@pytest.fixture
def discord_calls(monkeypatch):
    calls = {"enabled": True, "launched": [], "fail": False}

    async def activities_enabled(bot):
        return calls["enabled"]

    async def launch_activity(bot, inter):
        if calls["fail"]:
            raise discord.HTTPException(SimpleNamespace(status=400, reason="Bad Request"), "nope")
        calls["launched"].append(inter)

    monkeypatch.setattr(user_commands, "activities_enabled", activities_enabled)
    monkeypatch.setattr(user_commands, "launch_activity", launch_activity)
    return calls


@pytest.fixture
def cog(tmp_path):
    hub = make_hub()
    register(hub, DemoCog(write_demo_web(tmp_path / "demo")))
    return HubCog(hub)


@pytest.mark.asyncio
async def test_activities_off_for_the_bot(cog, discord_calls):
    discord_calls["enabled"] = False
    inter = interaction()
    await cog.launch(inter, "demo")
    assert discord_calls["launched"] == []
    assert inter.response.sent and inter.response.sent[0][1] is True
    assert cog.launches.take(MEMBER_ID) is None


@pytest.mark.asyncio
async def test_menu_launch_remembers_nothing(cog, discord_calls):
    inter = interaction()
    assert await cog.launch(inter) is True
    assert discord_calls["launched"] == [inter]
    assert cog.launches.take(MEMBER_ID) is None


@pytest.mark.asyncio
async def test_game_launch_remembers_the_game(cog, discord_calls):
    assert await cog.launch(interaction(), "demo") is True
    assert len(discord_calls["launched"]) == 1
    assert cog.launches.take(MEMBER_ID) == "demo"


@pytest.mark.asyncio
async def test_unknown_game_is_refused(cog, discord_calls):
    inter = interaction()
    assert await cog.launch(inter, "nope") is False
    assert discord_calls["launched"] == [] and "isn't installed" in inter.response.sent[0][0]


@pytest.mark.asyncio
async def test_turned_off_game_is_refused(cog, discord_calls):
    await cog.config.guild_from_id(GUILD_ID).disabled.set(["demo"])
    inter = interaction()
    assert await cog.launch(inter, "demo") is False
    assert discord_calls["launched"] == [] and "turned off" in inter.response.sent[0][0]
    assert cog.launches.take(MEMBER_ID) is None


@pytest.mark.asyncio
async def test_dms_ignore_server_switches(cog, discord_calls):
    await cog.config.guild_from_id(GUILD_ID).disabled.set(["demo"])
    await cog.launch(interaction(in_guild=False), "demo")
    assert len(discord_calls["launched"]) == 1


@pytest.mark.asyncio
async def test_game_off_everywhere_is_refused_in_dms_too(cog, discord_calls):
    await cog.config.disabled.set(["demo"])
    for in_guild in (True, False):
        inter = interaction(in_guild)
        await cog.launch(inter, "demo")
        assert "turned off on this bot" in inter.response.sent[0][0]
    assert discord_calls["launched"] == [] and cog.launches.take(MEMBER_ID) is None


@pytest.mark.asyncio
async def test_a_refused_launch_is_logged_not_raised(cog, discord_calls, caplog):
    discord_calls["fail"] = True
    assert await cog.launch(interaction(), "demo") is False
    assert "Activity launch failed" in caplog.text


@pytest.mark.asyncio
async def test_a_failed_launch_forgets_the_game(cog, discord_calls):
    # Remembered, it would open by itself the next time the player opens the menu, maybe much later
    discord_calls["fail"] = True
    await cog.launch(interaction(), "demo")
    assert cog.launches.wanted == {}


@pytest.mark.asyncio
async def test_activities_off_returns_false(cog, discord_calls):
    discord_calls["enabled"] = False
    assert await cog.launch(interaction()) is False


def command_context(inter) -> commands.Context:
    """A Red command context, as a hybrid command gets: inter is None when it ran as a text command"""
    ctx = commands.Context.__new__(commands.Context)
    ctx.interaction = inter
    return ctx


@pytest.mark.asyncio
async def test_a_text_command_context_is_refused_with_a_fix(cog, discord_calls):
    with pytest.raises(TypeError) as caught:
        await cog.launch(command_context(None), "demo")
    assert str(caught.value) == (
        "hub.launch() needs the discord.Interaction from a button press or slash command. "
        "A text command has none: post a button that calls launch instead "
        "(DEVELOPERS.md, 'Opening your game from a command or button')."
    )
    assert discord_calls["launched"] == [] and cog.launches.wanted == {}


@pytest.mark.asyncio
async def test_a_hybrid_command_run_as_a_slash_command_launches(cog, discord_calls):
    inter = interaction()
    assert await cog.launch(command_context(inter), "demo") is True
    assert discord_calls["launched"] == [inter]
    assert cog.launches.take(MEMBER_ID) == "demo"


@pytest.mark.asyncio
async def test_a_hybrid_command_refusal_answers_its_interaction(cog, discord_calls):
    inter = interaction()
    assert await cog.launch(command_context(inter), "nope") is False
    assert "isn't installed" in inter.response.sent[0][0]


@pytest.mark.asyncio
@pytest.mark.parametrize("first_reply", ["defer", "send_message"])
async def test_launch_must_be_the_first_reply(cog, discord_calls, first_reply):
    inter = interaction()
    if first_reply == "defer":
        await inter.response.defer()
    else:
        await inter.response.send_message("Opening...")
    with pytest.raises(RuntimeError) as caught:
        await cog.launch(inter, "demo")
    assert str(caught.value) == (
        "hub.launch() must be the first reply to this interaction. Remove the defer() or send_message() before it."
    )
    assert discord_calls["launched"] == [] and cog.launches.wanted == {}


@pytest.mark.asyncio
async def test_a_servers_only_game_wont_launch_outside_the_bots_servers(tmp_path, discord_calls):
    hub = make_hub()
    local = DemoCog(write_demo_web(tmp_path / "local"), key="local", name="Local", cog_name="Local", opens_in="server")
    assert await hub.registry.add(local)
    cog = HubCog(hub)
    refused = "This activity only opens in a server this bot is in."
    for inter in (interaction(in_guild=False), SimpleNamespace(**{**vars(interaction(False)), "guild_id": 999})):
        assert await cog.launch(inter, "local") is False
        assert inter.response.sent == [(refused, True)]
    assert not discord_calls["launched"]
    assert await cog.launch(interaction(), "local") is True


# ---------- What the player is told when Discord refuses the launch ----------

DEVICE_LINE = "Your Discord app can't open this. Try it in Discord on a PC, or on a phone with the newest Discord app."
CHANNEL_LINE = "Games can't open in this kind of channel. Open it in a normal text channel instead."
GENERAL_LINE = "That didn't open. Please try again in a moment."


def discord_error(code: int, status: int = 400) -> discord.HTTPException:
    kind = {403: discord.Forbidden, 404: discord.NotFound}.get(status, discord.HTTPException)
    return kind(SimpleNamespace(status=status, reason="Refused"), {"code": code, "message": "Refused"})


def refused_press(channel, void=True, user_id=MEMBER_ID, in_guild=True):
    """A press whose launch Discord refuses. With void, the interaction can't be answered afterwards either"""
    inter = interaction(in_guild)
    inter.user = SimpleNamespace(id=user_id, mention=f"<@{user_id}>")
    inter.channel = channel
    inter.channel_id = channel.id if channel is not None else None
    inter.response.send_message = AsyncMock(side_effect=discord_error(10062, 404) if void else None)
    return inter


def text_channel(channel_id=77):
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = channel_id
    channel.type = discord.ChannelType.text
    channel.send = AsyncMock()
    return channel


@pytest.fixture
def refuse(monkeypatch):
    """Makes Discord refuse every launch with this error"""

    def refuse_with(code, status=400):
        monkeypatch.setattr(user_commands, "launch_activity", AsyncMock(side_effect=discord_error(code, status)))

    return refuse_with


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "code, status, line",
    [
        (50230, 403, DEVICE_LINE),
        (50024, 400, CHANNEL_LINE),
        (50001, 403, GENERAL_LINE),
        (0, 503, GENERAL_LINE),
        (10062, 404, GENERAL_LINE),
    ],
)
async def test_a_refusal_is_explained_in_the_channel(cog, discord_calls, refuse, code, status, line):
    refuse(code, status)
    channel = text_channel()
    assert await cog.launch(refused_press(channel), "demo") is False
    channel.send.assert_awaited_once()
    assert channel.send.await_args.args == (f"<@{MEMBER_ID}> {line}",)
    options = channel.send.await_args.kwargs
    assert options["delete_after"] == NOTE_TTL
    # Only the presser is ever pinged
    assert options["allowed_mentions"].to_dict() == {"parse": [], "users": [MEMBER_ID]}


@pytest.mark.asyncio
async def test_a_refusal_is_a_private_reply_when_discord_still_takes_one(cog, discord_calls, refuse):
    refuse(50230, 403)
    channel = text_channel()
    inter = refused_press(channel, void=False)
    assert await cog.launch(inter, "demo") is False
    inter.response.send_message.assert_awaited_once_with(DEVICE_LINE, ephemeral=True, delete_after=NOTE_TTL)
    channel.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_device_that_cant_open_it_is_no_error_in_the_log(cog, discord_calls, refuse, caplog):
    caplog.set_level(logging.INFO, logger="red.vrt.activityhub")
    refuse(50230, 403)
    await cog.launch(refused_press(text_channel()), "demo")
    [record] = caplog.records
    assert record.levelno == logging.INFO and not record.exc_info
    caplog.clear()
    refuse(50001, 403)
    await cog.launch(refused_press(text_channel(78)), "demo")
    [record] = caplog.records
    assert record.levelno == logging.ERROR and record.exc_info


@pytest.mark.asyncio
@pytest.mark.parametrize("void", [True, False])
async def test_five_presses_get_one_line(cog, discord_calls, refuse, void):
    refuse(50230, 403)
    channel = text_channel()
    presses = [refused_press(channel, void) for _ in range(5)]
    # At once, so the first line is still being sent when the others are pressed
    assert await asyncio.gather(*(cog.launch(press, "demo") for press in presses)) == [False] * 5
    replies = sum(press.response.send_message.await_count for press in presses)
    assert (replies, channel.send.await_count) == ((1, 1) if void else (1, 0))


@pytest.mark.asyncio
async def test_a_line_is_per_player_and_channel_and_comes_back_once_gone(cog, discord_calls, refuse):
    refuse(50230, 403)
    now = [0.0]
    cog.launches.clock = lambda: now[0]
    here, there = text_channel(77), text_channel(78)

    async def slow_send(*args, **kwargs):
        now[0] += 10

    here.send.side_effect = slow_send
    await cog.launch(refused_press(here), "demo")
    await cog.launch(refused_press(there), "demo")
    await cog.launch(refused_press(there, user_id=3), "demo")
    assert (here.send.await_count, there.send.await_count) == (1, 2)
    # The line went up at 10 seconds, so it stands until then plus its time
    now[0] = 9 + NOTE_TTL
    await cog.launch(refused_press(here), "demo")
    assert here.send.await_count == 1
    now[0] = 10 + NOTE_TTL
    await cog.launch(refused_press(here), "demo")
    assert here.send.await_count == 2


@pytest.mark.asyncio
async def test_no_permission_to_write_only_logs(cog, discord_calls, refuse, caplog):
    refuse(50001, 403)
    channel = text_channel()
    channel.send.side_effect = discord_error(50013, 403)
    assert await cog.launch(refused_press(channel), "demo") is False
    channel.send.assert_awaited_once()
    assert [record.getMessage() for record in caplog.records if record.levelno >= logging.INFO] == [
        f"Activity launch failed in {GUILD_ID}, channel 77 (type: text)"
    ]
    # No line stands, so the next press may try again
    channel.send.side_effect = None
    await cog.launch(refused_press(channel), "demo")
    assert channel.send.await_count == 2


@pytest.mark.asyncio
async def test_a_dm_gets_no_line_in_the_channel(cog, discord_calls, refuse):
    refuse(50230, 403)
    dm = MagicMock(spec=discord.DMChannel)
    dm.id, dm.type, dm.send = 79, discord.ChannelType.private, AsyncMock()
    inter = refused_press(dm, in_guild=False)
    assert await cog.launch(inter, "demo") is False
    inter.response.send_message.assert_awaited_once()
    dm.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_missing_channel_doesnt_crash(cog, discord_calls, refuse):
    refuse(50230, 403)
    inter = refused_press(None)
    assert await cog.launch(inter, "demo") is False
    inter.response.send_message.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("code, status, start", [(50024, 400, "failed"), (50230, 403, "refused")])
async def test_the_log_names_the_channel_and_its_type(cog, discord_calls, refuse, caplog, code, status, start):
    caplog.set_level(logging.INFO, logger="red.vrt.activityhub")
    refuse(code, status)
    thread = MagicMock(spec=discord.Thread)
    thread.id, thread.type, thread.send = 80, discord.ChannelType.public_thread, AsyncMock()
    await cog.launch(refused_press(thread), "demo")
    await cog.launch(refused_press(None), "demo")
    first, second = [record.getMessage() for record in caplog.records]
    assert first.startswith(f"Activity launch {start} in {GUILD_ID}, channel 80 (type: public_thread)")
    assert second.startswith(f"Activity launch {start} in {GUILD_ID}, channel None (type: unknown)")
    thread.send.assert_awaited_once()
