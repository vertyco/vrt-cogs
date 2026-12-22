"""What the player-level info tools name, for somebody without staff permissions and for staff."""

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from assistantutils.common.functions import Functions

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
PLAYER, MEMBER, STAFF = 11, 12, 13


class Tools(Functions):
    def __init__(self) -> None:
        self.bot = SimpleNamespace()


def make_user(user_id: int) -> MagicMock:
    user = MagicMock(spec=discord.Member)
    user.id = user_id
    user.guild_permissions = discord.Permissions(manage_roles=user_id == STAFF)
    return user


def add_basics(channel: MagicMock, name: str, channel_id: int, kind: discord.ChannelType, viewers: set[int]) -> None:
    channel.name = name
    channel.id = channel_id
    channel.mention = f"<#{channel_id}>"
    channel.type = kind
    channel.topic = None
    channel.category = None
    channel.position = 0
    channel.created_at = NOW
    channel.permissions_for.side_effect = lambda who: discord.Permissions(
        view_channel=who.id in viewers, manage_threads=who.id == STAFF, manage_roles=who.id == STAFF
    )


def make_channel(name: str, channel_id: int, viewers: set[int]) -> MagicMock:
    channel = MagicMock(spec=discord.TextChannel)
    add_basics(channel, name, channel_id, discord.ChannelType.text, viewers)
    target = MagicMock(spec=discord.Role, mention="<@&777>")
    channel.overwrites = {target: discord.PermissionOverwrite(send_messages=False)}
    return channel


def make_thread(name: str, channel_id: int, parent: MagicMock, private: bool, lookup: Exception | None) -> MagicMock:
    """MEMBER is in the thread. `lookup` is what Discord answers when asked about anybody else."""
    thread = MagicMock(spec=discord.Thread)
    kind = discord.ChannelType.private_thread if private else discord.ChannelType.public_thread
    add_basics(thread, name, channel_id, kind, {PLAYER, MEMBER, STAFF})
    thread.parent = parent
    thread.is_private.return_value = private
    thread.members = [SimpleNamespace(id=MEMBER)]

    async def fetch_member(user_id: int) -> SimpleNamespace:
        if user_id != MEMBER:
            raise lookup
        return SimpleNamespace(id=user_id)

    thread.fetch_member = AsyncMock(side_effect=fetch_member)
    return thread


def not_found() -> discord.NotFound:
    return discord.NotFound(MagicMock(status=404, reason="Not Found"), "Unknown Member")


def server_error() -> discord.HTTPException:
    return discord.HTTPException(MagicMock(status=500, reason="Server Error"), "oops")


def make_category(name: str, channel_id: int, channels: list[MagicMock], viewers: set[int]) -> MagicMock:
    category = MagicMock(spec=discord.CategoryChannel)
    add_basics(category, name, channel_id, discord.ChannelType.category, viewers)
    category.channels = channels
    return category


def make_guild(lookup: Exception | None = None) -> MagicMock:
    everyone = {PLAYER, MEMBER, STAFF}
    hall = make_channel("hall", 1, everyone)
    office = make_channel("office", 2, {STAFF})
    guild = MagicMock(spec=discord.Guild)
    guild.channels = [hall, office]
    guild.threads = [
        make_thread("open-talk", 3, hall, False, None),
        make_thread("quiet-talk", 4, hall, True, lookup or not_found()),
    ]
    guild.forums = []
    guild.voice_channels = []
    guild.categories = [
        make_category("Lobby", 5, [hall], set()),
        make_category("Backstage", 6, [office], {STAFF}),
        make_category("Attic", 7, [], {STAFF}),
    ]
    everything = guild.channels + guild.threads + guild.categories
    guild.get_channel_or_thread.side_effect = lambda i: next((c for c in everything if c.id == i), None)
    role = MagicMock(spec=discord.Role)
    role.name, role.id, role.mention, role.created_at = "Helpers", 777, "<@&777>", NOW
    role.color = discord.Color(0)
    role.members = []
    role.permissions = discord.Permissions(ban_members=True)
    guild.roles = [role]
    guild.get_role.return_value = role
    return guild


def ask(tool: str, user_id: int, guild: MagicMock | None = None, **kwargs: object) -> str:
    return asyncio.run(getattr(Tools(), tool)(guild=guild or make_guild(), user=make_user(user_id), **kwargs))


def test_channel_list_hides_private_threads_from_others() -> None:
    guild = make_guild()
    reply = ask("get_channel_list", PLAYER, guild)
    assert "quiet-talk" not in reply
    assert "<#4>" not in reply
    assert "open-talk" in reply
    assert "can be missing here" in reply
    guild.threads[1].fetch_member.assert_not_called()


@pytest.mark.parametrize("user_id", [MEMBER, STAFF])
def test_channel_list_shows_private_threads_to_members_and_managers(user_id: int) -> None:
    reply = ask("get_channel_list", user_id)
    assert "quiet-talk" in reply
    assert "can be missing here" not in reply


@pytest.mark.parametrize("lookup", [not_found, server_error])
@pytest.mark.parametrize("query", ["4", "quiet-talk", "quiet-tal"])
def test_channel_info_hides_private_threads_from_others(query: str, lookup) -> None:
    reply = ask("get_channel_info", PLAYER, make_guild(lookup()), channel_name_or_id=query)
    assert reply == "The user you are talking to isn't in that private thread"


@pytest.mark.parametrize("user_id", [MEMBER, STAFF])
def test_channel_info_shows_private_threads_to_members_and_managers(user_id: int) -> None:
    assert "Channel Name: quiet-talk" in ask("get_channel_info", user_id, channel_name_or_id="4")


def test_channel_info_overwrites_need_manage_roles() -> None:
    player = ask("get_channel_info", PLAYER, channel_name_or_id="1")
    assert "Channel Name: hall" in player
    assert "<@&777>" not in player
    assert "<@&777>" in ask("get_channel_info", STAFF, channel_name_or_id="1")


def test_role_permissions_need_manage_roles() -> None:
    player = ask("get_role_info", PLAYER, role_name_or_id="777")
    assert "Role Name: Helpers" in player
    assert "Ban Members" not in player
    assert "Ban Members" in ask("get_role_info", STAFF, role_name_or_id="777")


@pytest.mark.parametrize("query", ["Backstage", "backstag", "6", "Attic", "nothing like it"])
def test_hidden_categories_are_not_named(query: str) -> None:
    reply = ask("fetch_category_channels", PLAYER, category_name_or_id=query)
    assert reply == f"No category found matching '{query}'. Available categories: Lobby"


def test_visible_categories_are_listed() -> None:
    assert "hall" in ask("fetch_category_channels", PLAYER, category_name_or_id="Lobby")
    assert "office" in ask("fetch_category_channels", STAFF, category_name_or_id="Backstage")
