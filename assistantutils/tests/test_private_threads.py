import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from assistantutils.common.functions import Functions

SECRET = "only for the people in here"
TOOLS = {
    "fetch_channel_history": {},
    "search_messages": {"query": "people"},
    "get_pinned_messages": {},
}


class Tools(Functions):
    def __init__(self) -> None:
        self.bot = SimpleNamespace()


def make_message() -> MagicMock:
    message = MagicMock(spec=discord.Message)
    message.content = SECRET
    message.created_at = discord.utils.utcnow()
    message.author = SimpleNamespace(name="someone", display_name="someone", id=5)
    message.id = 7
    message.embeds = []
    message.attachments = []
    message.jump_url = "https://discord.test/7"
    return message


def make_thread(private: bool, member_ids: tuple[int, ...], manager_ids: tuple[int, ...] = ()) -> MagicMock:
    thread = MagicMock(spec=discord.Thread)
    thread.id = 99
    thread.name = "talk"
    thread.mention = "<#99>"
    thread.is_private.return_value = private
    thread.permissions_for.side_effect = lambda who: discord.Permissions(
        view_channel=True, read_message_history=True, manage_threads=who.id in manager_ids
    )

    async def fetch_member(user_id: int) -> SimpleNamespace:
        if user_id not in member_ids:
            raise discord.NotFound(MagicMock(status=404, reason="Not Found"), "Unknown Member")
        return SimpleNamespace(id=user_id)

    async def history(**kwargs: object):
        yield make_message()

    thread.fetch_member = AsyncMock(side_effect=fetch_member)
    thread.history = history
    thread.pins = AsyncMock(return_value=[make_message()])
    return thread


def read(tool: str, thread: MagicMock, by_id: bool) -> str:
    guild = MagicMock(spec=discord.Guild)
    guild.me = SimpleNamespace(id=1)
    guild.get_channel_or_thread.return_value = thread
    thread.guild = guild
    user = MagicMock(spec=discord.Member)
    user.id = 11
    kwargs = dict(TOOLS[tool])
    if by_id:
        kwargs["channel_name_or_id"] = "99"
    reply = asyncio.run(getattr(Tools(), tool)(guild=guild, channel=thread, user=user, **kwargs))
    return str(reply)


@pytest.mark.parametrize("by_id", [True, False])
@pytest.mark.parametrize("tool", TOOLS)
def test_private_thread_is_closed_to_others(tool: str, by_id: bool) -> None:
    reply = read(tool, make_thread(private=True, member_ids=(12,)), by_id)
    assert SECRET not in reply
    assert "private thread" in reply


@pytest.mark.parametrize("tool", TOOLS)
def test_private_thread_is_open_to_its_members(tool: str) -> None:
    assert SECRET in read(tool, make_thread(private=True, member_ids=(11,)), True)


@pytest.mark.parametrize("tool", TOOLS)
def test_private_thread_is_open_to_thread_managers(tool: str) -> None:
    assert SECRET in read(tool, make_thread(private=True, member_ids=(), manager_ids=(11,)), True)


@pytest.mark.parametrize("tool", TOOLS)
def test_public_thread_needs_no_membership(tool: str) -> None:
    thread = make_thread(private=False, member_ids=())
    assert SECRET in read(tool, thread, True)
    thread.fetch_member.assert_not_called()
