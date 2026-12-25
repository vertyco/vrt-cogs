"""Browser play: logging in to the hub from a normal web browser, and every way that has to fail"""

import asyncio
import time
from http.cookies import SimpleCookie
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlencode, urlsplit

import aiohttp
import discord
import pytest
import pytest_asyncio
from aiohttp import WSMsgType
from aiohttp.test_utils import TestServer
from discord.flags import MemberCacheFlags

from activityhub.bundled.games import bundled_games
from activityhub.common import browser as browser_module
from activityhub.common.browser import (
    CALLBACK_PATH,
    LOGINS_PER_PLAYER,
    PROBLEMS,
    Login,
    can_use_activities,
    clean_origin,
)
from activityhub.common.payouts import NONE_LEFT
from activityhub.common.replies import NOT_FOR_YOU, TURNED_OFF
from activityhub.common.sessions import SESSION_TTL, SessionStore
from activityhub.main import ActivityHub
from activityhub.tests.fakes import (
    ADMIN_ID,
    APP_ID,
    GUILD_ID,
    MANAGER_ID,
    MEMBER_ID,
    OUTSIDER_ID,
    DemoCog,
    FakeDiscord,
    FakeGuild,
    add_hiding_game,
    fake_member,
    session_headers,
    write_demo_web,
)

ORIGIN = "https://games.example.com"
CALLBACK = f"{ORIGIN}{CALLBACK_PATH}"
START_COOKIE, LOGIN_COOKIE = "__Host-activityhub-start", "__Host-activityhub-login"
SECOND_ID = 700  # another server the member shares with the bot
ADDRESSES = [
    ("GET", "/hub/login"),
    ("GET", f"{CALLBACK_PATH}?code=c&state=s"),
    ("POST", "/hub/api/browser"),
    ("POST", "/hub/api/logout"),
]


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class Visitor:
    """One web browser on the hub's own address. It keeps the cookies it gets, like a browser does"""

    def __init__(self, client, discord_login: FakeDiscord):
        self.client = client
        self.discord = discord_login
        self.cookies: dict[str, str] = {}
        # Everywhere the hub sent this browser, and every cookie it was given, with its rules
        self.sent_to: list[str] = []
        self.given: list = []

    async def send(self, method: str, path: str, headers: dict | None = None, **kwargs) -> aiohttp.ClientResponse:
        headers = {"Cookie": "; ".join(f"{name}={value}" for name, value in self.cookies.items()), **(headers or {})}
        resp = await self.client.request(method, path, headers=headers, allow_redirects=False, **kwargs)
        for line in resp.headers.getall("Set-Cookie", []):
            (cookie,) = SimpleCookie(line).values()
            self.given.append(cookie)
            self.cookies[cookie.key] = cookie.value
            if cookie["max-age"] == "0":
                del self.cookies[cookie.key]
        if "Location" in resp.headers:
            self.sent_to.append(resp.headers["Location"])
        return resp

    async def start(self, path: str = "/hub/login") -> dict[str, str]:
        """Press the login button. Returns what the hub asks Discord's page for"""
        resp = await self.send("GET", path)
        assert resp.status == 303
        return {name: values[0] for name, values in parse_qs(urlsplit(resp.headers["Location"]).query).items()}

    async def come_back(self, **query) -> aiohttp.ClientResponse:
        """Discord sends the browser back to the hub"""
        return await self.send("GET", f"{CALLBACK_PATH}?{urlencode(query)}")

    async def log_in(self, user_id: int = MEMBER_ID, path: str = "/hub/login") -> str:
        """The whole login. Returns where the browser ends up"""
        asked = await self.start(path)
        code = self.discord.new_code(user_id, asked["redirect_uri"])
        return (await self.come_back(code=code, state=asked["state"])).headers["Location"]

    async def enter(self, server: str | None = None) -> dict:
        """What the hub's page gets when it asks for its session pass"""
        resp = await self.send("POST", "/hub/api/browser", json={"server": server}, headers={"Origin": ORIGIN})
        assert resp.status == 200
        return await resp.json()

    async def headers(self, server: str | None = None) -> dict:
        return {"Authorization": f"Bearer {(await self.enter(server))['session']}"}

    async def log_out(self) -> aiohttp.ClientResponse:
        return await self.send("POST", "/hub/api/logout", json={}, headers={"Origin": ORIGIN})


@pytest.fixture
def clock(hub, server):
    clock = Clock()
    hub.sessions = SessionStore(clock=clock)
    server.browser.clock = clock
    return clock


@pytest_asyncio.fixture(autouse=True)
async def no_leftovers(server, client):
    yield
    # Most tests never stop the server, so this cancels the graces left running after their links closed
    server.presence.stop()


@pytest_asyncio.fixture
async def discord_login(hub, server, clock, monkeypatch):
    """Browser play turned on, with a fake Discord behind it"""
    hub.config.globals["browser_url"] = ORIGIN
    fake = FakeDiscord(CALLBACK)
    async with TestServer(fake.make_app()) as site, aiohttp.ClientSession() as http:
        fake.answer_for(monkeypatch, str(site.make_url("")).rstrip("/"))
        server.http = http
        yield fake


@pytest.fixture
def visitor(client, discord_login):
    return Visitor(client, discord_login)


@pytest.fixture
def second_server(hub):
    """A second server with the member in it, whose name sorts first"""
    guild = FakeGuild(SECOND_ID, "another server")
    guild.members[MEMBER_ID] = fake_member(hub.bot.users[MEMBER_ID], guild)
    hub.bot.guilds[SECOND_ID] = guild
    return guild


async def live(visitor, path: str = "/games/demo/ws", token: str | None = None, origin: str = ORIGIN):
    """A live connection as the hub's own page opens it"""
    ws = await visitor.client.ws_connect(path, origin=origin)
    await ws.send_json({"session": token or (await visitor.enter())["session"]})
    return ws


async def close_code(ws) -> int:
    while True:
        msg = await ws.receive(timeout=2)
        if msg.type == WSMsgType.CLOSE:
            return msg.data
        assert msg.type == WSMsgType.TEXT, msg


async def echo(visitor, headers: dict) -> aiohttp.ClientResponse:
    return await visitor.send("POST", "/games/demo/api/echo", json={}, headers=headers)


# ---------- Off ----------


@pytest.mark.asyncio
async def test_while_off_there_is_nothing_to_log_in_with(client, demo):
    for method, path in ADDRESSES:
        resp = await client.request(method, path, allow_redirects=False, headers={"Origin": ORIGIN})
        assert resp.status == 404 and not resp.cookies, path


@pytest.mark.asyncio
async def test_while_off_the_pages_are_the_same_as_ever(client, demo):
    menu = await (await client.get("/?login=expired&game=demo")).text()
    config = f'{{"client_id": "{APP_ID}", "scopes": ["identify", "guilds.members.read"], "launch": null}}</script>'
    assert config in menu
    resp = await client.get("/games/demo/", headers={"Sec-Fetch-Dest": "document"}, allow_redirects=False)
    assert resp.status == 200


# ---------- A login that works ----------


@pytest.mark.asyncio
async def test_the_login_asks_discord_for_the_name_only(visitor):
    asked = await visitor.start()
    assert asked == {
        "client_id": str(APP_ID),
        "response_type": "code",
        "redirect_uri": CALLBACK,
        "scope": "identify",
        "state": asked["state"],
        "prompt": "none",
    }
    assert len(asked["state"]) >= 43


@pytest.mark.asyncio
async def test_a_logged_in_browser_plays_as_the_member(visitor, demo):
    assert await visitor.log_in() == "/"
    entered = await visitor.enter()
    assert entered["servers"] == [{"id": str(GUILD_ID), "name": "Test Server"}]
    assert entered["player"]["id"] == str(MEMBER_ID) and entered["player"]["guildId"] == str(GUILD_ID)
    data = await (await echo(visitor, await visitor.headers())).json()
    assert data["user"] == MEMBER_ID and data["guild"] == GUILD_ID
    ws = await live(visitor)
    assert (await ws.receive_json()) == {"activityhub": "ready"}
    assert (await ws.receive_json()) == {"joined": MEMBER_ID, "peers": 0}
    menu = await live(visitor, "/hub/ws")
    assert (await menu.receive_json()) == {"activityhub": "ready"}


@pytest.mark.asyncio
async def test_there_is_no_activity_window_or_channel(visitor, hub):
    await visitor.log_in()
    ctx = hub.sessions.get((await visitor.enter())["session"]).ctx
    assert ctx.channel_id is None and ctx.channel is None
    assert ctx.instance_id == f"browser-{GUILD_ID}-{MEMBER_ID}"


@pytest.mark.asyncio
async def test_no_script_or_other_site_gets_near_the_cookies(visitor):
    await visitor.log_in()
    rules = {cookie.key: cookie for cookie in visitor.given}
    assert set(rules) == {START_COOKIE, LOGIN_COOKIE}
    for cookie in rules.values():
        assert cookie["secure"] and cookie["httponly"] and cookie["path"] == "/" and not cookie["domain"]
    assert rules[START_COOKIE]["samesite"] == "Lax" and rules[START_COOKIE]["max-age"] == "600"
    assert rules[LOGIN_COOKIE]["samesite"] == "Strict" and rules[LOGIN_COOKIE]["max-age"] == str(SESSION_TTL)


@pytest.mark.asyncio
async def test_no_secret_is_ever_in_an_address_or_kept_on_the_way(visitor, discord_login):
    asked = await visitor.start()
    code = discord_login.new_code(MEMBER_ID, CALLBACK)
    resp = await visitor.come_back(code=code, state=asked["state"])
    assert resp.headers["Cache-Control"] == "no-store"
    resp = await visitor.send("POST", "/hub/api/browser", json={}, headers={"Origin": ORIGIN})
    assert resp.headers["Cache-Control"] == "no-store"
    text = await resp.text()
    access_token = next(iter(discord_login.tokens))
    # The page gets its session pass in the reply, and never Discord's own token or the cookie's secret
    assert access_token not in text and visitor.cookies[LOGIN_COOKIE] not in text
    session = (await resp.json())["session"]
    addresses = " ".join(visitor.sent_to)
    for secret in (session, access_token, "secret", *visitor.cookies.values()):
        assert secret not in addresses
    # Nor does the address the player ends up at still hold what Discord sent along
    assert visitor.sent_to[-1] == "/"


# ---------- The state ----------


@pytest.mark.asyncio
async def test_a_login_nobody_started_is_refused(visitor, discord_login):
    await visitor.start()
    for query in ({}, {"state": ""}, {"state": "made-up"}):
        resp = await visitor.come_back(code=discord_login.new_code(MEMBER_ID, CALLBACK), **query)
        assert resp.headers["Location"] == "/?login=expired"
    assert LOGIN_COOKIE not in visitor.cookies and not discord_login.asked


@pytest.mark.asyncio
async def test_a_login_started_in_another_browser_is_refused(client, visitor, discord_login):
    """Without this, a link could log a player in as someone else, who then sees whatever they do"""
    attacker = Visitor(client, discord_login)
    asked = await attacker.start()
    code = discord_login.new_code(MANAGER_ID, CALLBACK)
    await visitor.start()
    resp = await visitor.come_back(code=code, state=asked["state"])
    assert resp.headers["Location"] == "/?login=expired" and LOGIN_COOKIE not in visitor.cookies
    # Trying it spent the state, so the attacker's own browser can't go on with it either
    resp = await attacker.come_back(code=code, state=asked["state"])
    assert resp.headers["Location"] == "/?login=expired" and not discord_login.asked


@pytest.mark.asyncio
async def test_a_state_works_once(visitor, discord_login):
    asked = await visitor.start()
    first, second = (discord_login.new_code(MEMBER_ID, CALLBACK) for _ in range(2))
    assert (await visitor.come_back(code=first, state=asked["state"])).headers["Location"] == "/"
    resp = await visitor.come_back(code=second, state=asked["state"])
    assert resp.headers["Location"] == "/?login=expired" and discord_login.asked == [first]


@pytest.mark.asyncio
async def test_a_state_lasts_ten_minutes(visitor, discord_login, clock):
    asked = await visitor.start()
    clock.now += 600
    resp = await visitor.come_back(code=discord_login.new_code(MEMBER_ID, CALLBACK), state=asked["state"])
    assert resp.headers["Location"] == "/?login=expired" and not discord_login.asked


@pytest.mark.asyncio
async def test_two_tabs_can_log_in_at_the_same_time(visitor, discord_login):
    first, second = await visitor.start(), await visitor.start()
    assert first["state"] != second["state"]
    for asked in (first, second):
        resp = await visitor.come_back(code=discord_login.new_code(MEMBER_ID, CALLBACK), state=asked["state"])
        assert resp.headers["Location"] == "/"


@pytest.mark.asyncio
async def test_a_flood_of_started_logins_does_not_fill_the_memory(visitor, server, clock, monkeypatch):
    monkeypatch.setattr(browser_module, "MAX_STARTS", 5)
    for _ in range(12):
        # A made-up cookie of any length is replaced, not remembered
        await visitor.start()
        visitor.cookies[START_COOKIE] = "x" * 5000
    assert len(server.browser.starts) == 5
    assert all(len(start.browser) == 43 for start in server.browser.starts.values())
    clock.now += 600
    await visitor.start()
    assert len(server.browser.starts) == 1


# ---------- Where a login may lead ----------


@pytest.mark.asyncio
async def test_a_login_only_ever_leads_back_to_the_hub(visitor, demo):
    assert await visitor.log_in(path="/hub/login?game=demo") == "/?game=demo"
    for path in (
        "/hub/login?game=https://evil.example",
        "/hub/login?game=//evil.example",
        "/hub/login?game=nothing",
        "/hub/login?next=https://evil.example&redirect_uri=https://evil.example",
    ):
        assert await visitor.log_in(path=path) == "/"


@pytest.mark.asyncio
async def test_the_address_discord_sends_players_to_never_comes_from_the_request(visitor):
    for headers in ({"Host": "evil.example"}, {"X-Forwarded-Host": "evil.example"}):
        resp = await visitor.send("GET", "/hub/login", headers=headers)
        assert parse_qs(urlsplit(resp.headers["Location"]).query)["redirect_uri"] == [CALLBACK]


@pytest.mark.asyncio
async def test_a_game_opened_on_its_own_goes_to_the_menu(client, discord_login, demo):
    async def opened(path: str, **headers) -> aiohttp.ClientResponse:
        return await client.get(path, headers={"Sec-Fetch-Dest": "document", **headers}, allow_redirects=False)

    resp = await opened("/games/demo/")
    assert resp.status == 302 and resp.headers["Location"] == "/?game=demo"
    # Kept by a cache on the way, it would also send away the menu's own frame, which asks for the same address
    assert resp.headers["Cache-Control"] == "no-cache"
    # Neither the menu's own frame nor Discord's phone apps are sent away
    assert (await opened("/games/demo/", **{"Sec-Fetch-Dest": "iframe"})).status == 200
    assert (await opened("/games/demo/?frame_id=f")).status == 200


# ---------- What Discord says ----------


@pytest.mark.asyncio
async def test_cancelling_at_discord_leads_back_with_a_word_about_it(visitor, demo):
    asked = await visitor.start("/hub/login?game=demo")
    resp = await visitor.come_back(error="access_denied", error_description="<b>no</b>", state=asked["state"])
    assert resp.headers["Location"] == "/?login=cancelled&game=demo"
    page = await (await visitor.send("GET", "/?login=cancelled&game=demo")).text()
    assert PROBLEMS["cancelled"] in page and "<b>no</b>" not in page


@pytest.mark.asyncio
async def test_the_page_only_shows_the_hubs_own_words(visitor):
    page = await (await visitor.send("GET", "/?login=<script>alert(1)</script>")).text()
    assert "alert(1)" not in page and '"problem": null' in page


@pytest.mark.asyncio
async def test_a_code_discord_does_not_know_is_refused(visitor, discord_login):
    asked = await visitor.start()
    resp = await visitor.come_back(code="made-up", state=asked["state"])
    assert resp.headers["Location"] == "/?login=failed" and LOGIN_COOKIE not in visitor.cookies
    # Discord itself refuses a code made for any other address
    asked = await visitor.start()
    code = discord_login.new_code(MEMBER_ID, "https://evil.example/hub/login/callback")
    assert (await visitor.come_back(code=code, state=asked["state"])).headers["Location"] == "/?login=failed"


@pytest.mark.asyncio
async def test_a_login_waits_out_discords_rate_limit(visitor, server, discord_login):
    discord_login.trouble = 429
    assert await visitor.log_in() == "/?login=failed"
    discord_login.trouble = None
    assert await visitor.log_in() == "/?login=failed" and len(discord_login.asked) == 1
    server.logins_paused_until = 0.0
    assert await visitor.log_in() == "/"


@pytest.mark.asyncio
async def test_a_login_fails_when_discord_cannot_be_reached(visitor, monkeypatch):
    monkeypatch.setattr(browser_module.discord_api, "TOKEN_URL", "http://127.0.0.1:1/")
    assert await visitor.log_in() == "/?login=failed"


@pytest.mark.asyncio
async def test_a_login_needs_the_client_secret_and_a_bot_that_is_done_starting(visitor, hub, discord_login):
    hub.bot.ready = False
    assert await visitor.log_in() == "/?login=starting"
    hub.bot.ready, hub.bot.tokens = True, {}
    assert await visitor.log_in() == "/?login=setup"
    assert not discord_login.asked


@pytest.mark.asyncio
async def test_a_flood_of_browser_logins_leaves_the_ones_inside_discord_alone(
    visitor, server, discord_login, monkeypatch
):
    for _ in range(browser_module.LOGINS_PER_MINUTE):
        asked = await visitor.start()
        await visitor.come_back(code="made-up", state=asked["state"])
    assert await visitor.log_in() == "/?login=busy"
    assert len(discord_login.asked) == browser_module.LOGINS_PER_MINUTE

    async def locate(instance_id):
        return {"guild_id": GUILD_ID, "channel_id": 77, "users": [str(MEMBER_ID)]}

    monkeypatch.setattr(server, "locate", locate)
    # An Activity's login has no redirect address
    code = discord_login.new_code(MEMBER_ID, None)
    resp = await visitor.client.post("/hub/api/token", json={"code": code, "instance_id": "i-1"})
    assert resp.status == 200


# ---------- Which server, and who is let in ----------


@pytest.mark.asyncio
async def test_someone_in_no_server_with_the_bot_is_refused(visitor, server):
    for user_id in (OUTSIDER_ID, 999):
        assert await visitor.log_in(user_id) == "/?login=no-server"
    assert not server.browser.logins and LOGIN_COOKIE not in visitor.cookies


@pytest.mark.asyncio
async def test_a_player_in_several_servers_picks_one(visitor, hub, demo, second_server):
    await visitor.log_in()
    entered = await visitor.enter()
    names = [{"id": str(SECOND_ID), "name": "another server"}, {"id": str(GUILD_ID), "name": "Test Server"}]
    assert entered == {"servers": names}
    for guild_id in (GUILD_ID, SECOND_ID):
        data = await (await echo(visitor, await visitor.headers(str(guild_id)))).json()
        assert data["guild"] == guild_id


@pytest.mark.asyncio
async def test_nobody_gets_into_a_server_they_are_not_in(visitor, hub):
    hub.bot.guilds[SECOND_ID] = FakeGuild(SECOND_ID, "Not theirs")
    await visitor.log_in()
    # Asking for a server never silently leads into another one
    for asked in (str(SECOND_ID), "600", "0", "abc", "9" * 400, "²", 500, ["500"], {"id": "500"}, True):
        entered = await visitor.enter(asked)
        assert entered == {"servers": [{"id": str(GUILD_ID), "name": "Test Server"}]}, asked


@pytest.mark.parametrize("blocked", [MEMBER_ID, (GUILD_ID, MEMBER_ID)])
@pytest.mark.asyncio
async def test_someone_blocked_from_the_bot_is_refused(visitor, hub, blocked):
    hub.bot.blocked.add(blocked)
    assert await visitor.log_in() == "/?login=no-server"


@pytest.mark.asyncio
async def test_a_block_in_one_server_leaves_the_others(visitor, hub, second_server):
    hub.bot.blocked.add((SECOND_ID, MEMBER_ID))
    await visitor.log_in()
    assert (await visitor.enter())["player"]["guildId"] == str(GUILD_ID)


@pytest.mark.asyncio
async def test_someone_discord_would_not_let_open_the_hub_is_refused(visitor, hub):
    guild = hub.bot.guilds[GUILD_ID]
    member = guild.members[MEMBER_ID]
    member.pending = True  # hasn't agreed to the server's rules yet
    assert await visitor.log_in() == "/?login=no-server"
    member.pending = False
    member.is_timed_out = lambda: True
    assert await visitor.log_in() == "/?login=no-server"
    member.is_timed_out = lambda: False
    guild.default_role.permissions.use_embedded_activities = False
    assert await visitor.log_in() == "/?login=no-server"
    guild.default_role.permissions.use_embedded_activities = True
    assert await visitor.log_in() == "/"


def real_member(allowed: bool, channels: list[dict], timeout: str | None = None) -> discord.Member:
    """A member of a real discord.py server, whose @everyone may use Activities or not"""
    state = SimpleNamespace(
        self_id=1,
        shard_count=None,
        cache_guild_expressions=False,
        member_cache_flags=MemberCacheFlags.all(),
        store_user=lambda data, cache=True: discord.User(state=state, data=data),
    )
    rights = discord.Permissions(view_channel=True, connect=True, use_embedded_activities=allowed)
    colors = {"primary_color": 0, "secondary_color": None, "tertiary_color": None}
    everyone = {"id": "500", "name": "@everyone", "permissions": str(rights.value), "position": 0, "colors": colors}
    user = {"id": "2", "username": "member", "discriminator": "0", "global_name": None, "avatar": None}
    member = {"user": user, "roles": [], "joined_at": "2024-01-01T00:00:00+00:00", "flags": 0}
    member["communication_disabled_until"] = timeout
    data = {
        "id": "500",
        "name": "Real",
        "owner_id": "9",
        "roles": [everyone],
        "channels": channels,
        "members": [member],
    }
    return discord.Guild(data=data, state=state).get_member(2)


def channel(kind: discord.ChannelType, allow: tuple = (), deny: tuple = ()) -> dict:
    """A channel that changes these rights for everyone in it"""
    allowed, denied = (discord.Permissions(**dict.fromkeys(names, True)).value for names in (allow, deny))
    overwrite = {"id": "500", "type": 0, "allow": str(allowed), "deny": str(denied)}
    return {
        "id": str(kind.value + 10),
        "type": kind.value,
        "name": "c",
        "position": 0,
        "permission_overwrites": [overwrite],
    }


ACTIVITIES = ("use_embedded_activities",)
TEXT, CATEGORY = discord.ChannelType.text, discord.ChannelType.category
FAR_AWAY = "2999-01-01T00:00:00+00:00"


@pytest.mark.parametrize(
    "allowed, channels, timeout, answer",
    [
        (True, [channel(TEXT)], None, True),
        (False, [channel(TEXT)], None, False),
        # Off for the server but on in one channel, and the other way around
        (False, [channel(CATEGORY), channel(TEXT, allow=ACTIVITIES)], None, True),
        (True, [channel(TEXT, deny=ACTIVITIES)], None, False),
        # Nobody opens an Activity in a channel they can't see, or in a category
        (True, [channel(TEXT, deny=("view_channel",))], None, False),
        (True, [channel(CATEGORY)], None, False),
        (True, [], None, False),
        (True, [channel(TEXT)], FAR_AWAY, False),
    ],
)
def test_the_right_to_use_activities_as_discord_works_it_out(allowed, channels, timeout, answer):
    assert can_use_activities(real_member(allowed, channels, timeout)) is answer


# ---------- Thrown out while playing ----------


async def playing(visitor) -> tuple:
    """A player with the menu and a game open: their pass and both live connections"""
    headers = await visitor.headers()
    game, menu = await live(visitor), await live(visitor, "/hub/ws")
    # Each has joined once its first message is there
    await game.receive_json()
    await menu.receive_json()
    assert (await echo(visitor, headers)).status == 200
    return headers, game, menu


async def assert_sent_away(visitor, headers: dict, game, menu) -> None:
    assert (await echo(visitor, headers)).status == 401
    assert await close_code(game) == 4001 and await close_code(menu) == 4001


@pytest.mark.parametrize("reason", ["left", "blocked", "blocked here", "timed out", "bot left", "12 hours"])
@pytest.mark.asyncio
async def test_a_player_is_sent_away_when_they_may_no_longer_play(visitor, hub, server, demo, clock, reason):
    guild = hub.bot.guilds[GUILD_ID]
    await visitor.log_in()
    open_pages = await playing(visitor)
    if reason == "left":  # by themselves, or kicked or banned
        del guild.members[MEMBER_ID]
    elif reason == "blocked":
        hub.bot.blocked.add(MEMBER_ID)
    elif reason == "blocked here":
        hub.bot.blocked.add((GUILD_ID, MEMBER_ID))
    elif reason == "timed out":
        guild.members[MEMBER_ID].is_timed_out = lambda: True
    elif reason == "bot left":
        del hub.bot.guilds[GUILD_ID]
    else:
        clock.now += SESSION_TTL
    await server.browser.check_logins()
    await assert_sent_away(visitor, *open_pages)
    assert not hub.sessions.sessions


@pytest.mark.asyncio
async def test_a_ban_in_one_server_leaves_the_player_in_the_other(visitor, hub, server, demo, second_server):
    await visitor.log_in()
    here, there = await visitor.headers(str(GUILD_ID)), await visitor.headers(str(SECOND_ID))
    del second_server.members[MEMBER_ID]
    await server.browser.check_logins()
    assert (await echo(visitor, here)).status == 200 and (await echo(visitor, there)).status == 401
    assert (await visitor.enter(str(SECOND_ID)))["servers"] == [{"id": str(GUILD_ID), "name": "Test Server"}]


@pytest.mark.asyncio
async def test_nobody_is_sent_away_while_the_bot_gets_its_servers_again(visitor, hub, server, demo):
    """After a lost connection the bot knows no members for a while, so Discord has the last word"""
    guild = hub.bot.guilds[GUILD_ID]
    await visitor.log_in()
    headers = await visitor.headers()
    guild.get_member = lambda user_id: None
    await server.browser.check_logins()
    assert (await echo(visitor, headers)).status == 200

    down = discord.HTTPException(SimpleNamespace(status=503, reason="Unavailable"), "Discord is down")
    for problem in (down, aiohttp.ClientConnectionError("No network"), asyncio.TimeoutError()):
        guild.fetch_member = AsyncMock(side_effect=problem)
        await server.browser.check_logins()
        assert (await echo(visitor, headers)).status == 200
    guild.unavailable, guild.channels = True, []
    await server.browser.check_logins()
    assert (await echo(visitor, headers)).status == 200


@pytest.mark.asyncio
async def test_a_new_pass_does_not_make_the_login_last_longer(visitor, hub, server, clock, demo, second_server):
    await visitor.log_in()
    clock.now += SESSION_TTL - 60
    headers = await visitor.headers(str(SECOND_ID))
    clock.now += 60
    await server.browser.check_logins()
    assert (await echo(visitor, headers)).status == 401
    assert await visitor.enter() == {"servers": None} and not server.browser.logins


@pytest.mark.asyncio
async def test_the_rest_of_the_bot_gets_its_turn_between_the_checks(visitor, server):
    for number in range(50):
        server.browser.logins[str(number)] = Login(MEMBER_ID, ORIGIN, server.browser.clock(), {GUILD_ID: "pass"})
    turns = 0

    async def rest_of_the_bot():
        nonlocal turns
        while True:
            turns += 1
            await asyncio.sleep(0)

    task = asyncio.create_task(rest_of_the_bot())
    await server.browser.check_logins()
    task.cancel()
    assert turns >= 50


@pytest.mark.asyncio
async def test_the_checks_go_on_after_one_fails(server, monkeypatch, caplog):
    monkeypatch.setattr(browser_module, "CHECK_SECONDS", 0.01)
    checked = []

    async def check():
        checked.append(1)
        if len(checked) == 1:
            raise RuntimeError("lookup broke")

    monkeypatch.setattr(server.browser, "check_logins", check)
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(server.browser.watch(), 0.5)
    assert len(checked) > 1 and "lookup broke" in caplog.text


# ---------- Other websites ----------


@pytest.mark.parametrize("origin", [None, "null", "https://evil.example", "http://games.example.com", f"{ORIGIN}.evil"])
@pytest.mark.asyncio
async def test_the_cookie_only_counts_from_the_hubs_own_pages(visitor, server, origin):
    await visitor.log_in()
    headers = {"Origin": origin} if origin else {}
    for path in ("/hub/api/browser", "/hub/api/logout"):
        resp = await visitor.send("POST", path, json={}, headers=headers)
        assert resp.status == 403 and "session" not in await resp.text()
    assert len(server.browser.logins) == 1


@pytest.mark.asyncio
async def test_the_cookie_alone_does_nothing_anywhere_else(visitor, demo):
    """A browser may send cookies along with another site's request, so nothing but the pass may count"""
    await visitor.log_in()
    await visitor.enter()
    assert (await echo(visitor, {"Origin": ORIGIN})).status == 401
    resp = await visitor.send("POST", "/hub/api/settings", json={"tab": "look"}, headers={"Origin": ORIGIN})
    assert resp.status == 401
    assert (await (await visitor.send("GET", "/games/demo/raw/hello")).json()) == {"user": None}
    cookies = {"Cookie": f"{LOGIN_COOKIE}={visitor.cookies[LOGIN_COOKIE]}"}
    for path in ("/games/demo/ws", "/hub/ws"):
        ws = await visitor.client.ws_connect(path, origin="https://evil.example", headers=cookies)
        await ws.send_json({})
        assert await close_code(ws) == 4001


@pytest.mark.asyncio
async def test_a_pass_does_not_work_from_another_websites_page(visitor, hub, demo):
    await visitor.log_in()
    headers = await visitor.headers()
    assert (await echo(visitor, {**headers, "Origin": ORIGIN})).status == 200
    assert (await echo(visitor, {**headers, "Origin": "https://evil.example"})).status == 401
    token = headers["Authorization"].removeprefix("Bearer ")
    for path in ("/games/demo/ws", "/hub/ws"):
        assert await close_code(await live(visitor, path, token, origin="https://evil.example")) == 4001
    # A player inside Discord comes from Discord's address, as ever
    inside = {**session_headers(hub), "Origin": f"https://{APP_ID}.discordsays.com"}
    assert (await echo(visitor, inside)).status == 200


@pytest.mark.asyncio
async def test_other_websites_may_not_read_anything(visitor, demo):
    await visitor.log_in()
    headers = {"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"}
    for path in ("/hub/api/browser", "/hub/api/logout", "/games/demo/api/echo"):
        resp = await visitor.send("OPTIONS", path, headers=headers)
        assert resp.status == 405 and not any(name.startswith("Access-Control") for name in resp.headers)


@pytest.mark.asyncio
async def test_a_made_up_cookie_is_nobody(visitor):
    for secret in ("", "x", "x" * 43, "ü" * 43, '"' * 43):
        visitor.cookies[LOGIN_COOKIE] = visitor.cookies[START_COOKIE] = secret
        assert await visitor.enter() == {"servers": None}
        assert (await visitor.start())["state"] and (await visitor.log_out()).status == 200


@pytest.mark.parametrize(
    "name, value",
    [("prefs", '{"a": 1}'), ("path", "/"), ("flag; more", "1"), ("name", "Joe Smith"), ("ü", "1"), ("open", '"half')],
)
@pytest.mark.asyncio
async def test_other_sites_cookies_do_not_hide_the_login(visitor, server, name, value):
    """A site can set cookies for its whole domain, so the hub gets them too, in front of its own"""
    visitor.cookies[name] = value
    assert await visitor.log_in() == "/"
    assert "session" in await visitor.enter()
    await visitor.log_out()
    assert not server.browser.logins


@pytest.mark.asyncio
async def test_a_made_up_cookie_does_not_hold_up_the_bot(visitor):
    visitor.cookies["x"] = '"' + "\\\\" * 3900 + '"'
    started = time.process_time()
    for method, path in ADDRESSES * 10:
        await visitor.send(method, path, headers={"Origin": ORIGIN})
    # Python 3.11's own cookie reader needs several seconds for these 40 requests
    assert time.process_time() - started < 1


# ---------- Logging out, and more than one browser ----------


@pytest.mark.asyncio
async def test_logging_out_ends_this_browser_only(client, visitor, demo, discord_login):
    phone = Visitor(client, discord_login)
    await visitor.log_in()
    await phone.log_in()
    assert await visitor.headers() != await phone.headers()
    open_pages, cookies = await playing(visitor), dict(visitor.cookies)
    assert (await visitor.log_out()).status == 200
    await assert_sent_away(visitor, *open_pages)
    assert LOGIN_COOKIE not in visitor.cookies
    # The bot forgot it too, so a copy of the cookie is worth nothing
    visitor.cookies = cookies
    assert await visitor.enter() == {"servers": None}
    assert (await echo(phone, await phone.headers())).status == 200


@pytest.mark.asyncio
async def test_every_tab_shares_one_pass_and_every_browser_one_window(client, visitor, hub, demo, discord_login):
    phone = Visitor(client, discord_login)
    await visitor.log_in()
    await phone.log_in()
    assert await visitor.headers() == await visitor.headers()
    windows = {(await (await echo(who, await who.headers())).json())["instance"] for who in (visitor, phone)}
    assert len(windows) == 1 and len(hub.sessions.sessions) == 2


@pytest.mark.asyncio
async def test_nobody_can_pile_up_logins(client, visitor, server, discord_login, demo):
    """The bot looks at every login again and again until it ends, so thousands of them would keep it busy"""
    other, newest = Visitor(client, discord_login), Visitor(client, discord_login)
    await other.log_in(ADMIN_ID)
    await visitor.log_in()
    headers = await visitor.headers()
    for _ in range(LOGINS_PER_PLAYER - 1):
        await newest.log_in()
    assert (await echo(visitor, headers)).status == 200
    await newest.log_in()
    assert (await echo(visitor, headers)).status == 401 and await visitor.enter() == {"servers": None}
    for who in (newest, other):
        assert (await echo(who, await who.headers())).status == 200
    assert len(server.browser.logins) == LOGINS_PER_PLAYER + 1


@pytest.mark.asyncio
async def test_opening_the_page_again_brings_the_members_newest_roles(visitor, hub):
    await visitor.log_in()
    token = (await visitor.enter())["session"]
    guild = hub.bot.guilds[GUILD_ID]
    guild.members[MEMBER_ID] = newest = fake_member(hub.bot.users[MEMBER_ID], guild)
    assert (await visitor.enter())["session"] == token
    assert hub.sessions.get(token).ctx.author is newest


@pytest.mark.asyncio
async def test_a_logout_while_the_page_asks_for_its_pass_wins(visitor, hub, server):
    await visitor.log_in()
    allowed = hub.bot.allowed_by_whitelist_blacklist

    async def log_out_meanwhile(member):
        await server.browser.end_all()
        return await allowed(member)

    hub.bot.allowed_by_whitelist_blacklist = log_out_meanwhile
    assert await visitor.enter() == {"servers": None}
    assert not hub.sessions.sessions


@pytest.mark.asyncio
async def test_a_data_deletion_request_ends_the_players_logins(client, visitor, hub, server, discord_login, demo):
    other = Visitor(client, discord_login)
    await visitor.log_in()
    await other.log_in(ADMIN_ID)
    headers = await visitor.headers()
    hub.server = server
    hub.playlog.failed()
    await ActivityHub.red_delete_data_for_user(hub, requester="user", user_id=MEMBER_ID)
    assert (await echo(visitor, headers)).status == 401 and await visitor.enter() == {"servers": None}
    assert (await echo(other, await other.headers())).status == 200


# ---------- The same rules as inside Discord ----------


@pytest.mark.asyncio
async def test_a_browser_leaves_a_launch_for_discords_window(visitor, hub, demo):
    hub.launches.remember(MEMBER_ID, "demo")
    await visitor.log_in()
    resp = await visitor.send("GET", "/hub/api/menu?launch=skip", headers=await visitor.headers())
    assert (await resp.json())["launch"] is None
    assert hub.launches.take(MEMBER_ID) == "demo"


@pytest.mark.asyncio
async def test_hidden_and_turned_off_games_stay_shut(visitor, hub, demo, second_server, tmp_path):
    await add_hiding_game(hub, tmp_path / "secret", ADMIN_ID)
    await hub.config.guild_from_id(SECOND_ID).disabled.set(["demo"])
    await visitor.log_in()
    here, there = await visitor.headers(str(GUILD_ID)), await visitor.headers(str(SECOND_ID))
    resp = await visitor.send("POST", "/games/secret/api/echo", json={}, headers=here)
    assert resp.status == 403 and (await resp.json())["error"] == NOT_FOR_YOU
    assert (await echo(visitor, here)).status == 200
    resp = await echo(visitor, there)
    assert resp.status == 403 and (await resp.json())["error"] == TURNED_OFF
    games = await (await visitor.send("GET", "/hub/api/menu?launch=skip", headers=there)).json()
    assert games["games"] == []


@pytest.mark.asyncio
async def test_a_games_visible_check_goes_by_the_picked_server(visitor, hub, second_server, tmp_path):
    async def visible(ctx):
        return ctx.guild_id == SECOND_ID

    cog = DemoCog(write_demo_web(tmp_path / "picky"), key="picky", cog_name="Picky", visible=visible)
    assert await hub.registry.add(cog)
    await visitor.log_in()
    for guild_id, status in ((GUILD_ID, 403), (SECOND_ID, 200)):
        headers = await visitor.headers(str(guild_id))
        assert (await visitor.send("POST", "/games/picky/api/echo", json={}, headers=headers)).status == status


@pytest.mark.asyncio
async def test_a_browser_gives_nobody_extra_cash_ins(client, visitor, hub, discord_login):
    """The day's cash-ins are counted for the player, wherever they play"""
    for game in bundled_games(hub.scores, hub.payouts):
        await hub.registry.add(game, included=True)
    paying = {"on": True, "rate": 1.0, "cap": 10, "plays": 2}
    await hub.config.guild_from_id(GUILD_ID).payouts.set({"snake": paying})
    member = hub.bot.guilds[GUILD_ID].members[MEMBER_ID]
    # One inside Discord, one from a browser, and then none from any other browser
    assert (await hub.payouts.cash_in(member, "snake", 500))["left"] == 1
    await visitor.log_in()
    ctx = hub.sessions.get((await visitor.enter())["session"]).ctx
    assert (await hub.payouts.cash_in(ctx.author, "snake", 500))["paid"] == 10
    phone = Visitor(client, discord_login)
    await phone.log_in()
    ctx = hub.sessions.get((await phone.enter())["session"]).ctx
    assert await hub.payouts.cash_in(ctx.author, "snake", 500) == {"error": NONE_LEFT}
    assert hub.payouts.bank.balances == {MEMBER_ID: 20}


# ---------- The hub's own address ----------


@pytest.mark.parametrize(
    "typed, origin",
    [
        ("games.example.com", ORIGIN),
        (" https://Games.Example.com:443/ ", ORIGIN),
        ("https://games.example.com/hub?x=1#y", ORIGIN),
        ("games.example.com:8443", f"{ORIGIN}:8443"),
        ("https://bücher.example", "https://xn--bcher-kva.example"),
        ("http://localhost:8742", "http://localhost:8742"),
        ("http://127.0.0.1:8742", "http://127.0.0.1:8742"),
        # Anyone on the way can read a login sent over plain http
        ("http://games.example.com", None),
        ("http://localhost.evil.example", None),
        # What a proxy that hides the public address passes on
        ("127.0.0.1:8742", None),
        ("192.168.1.50:8742", None),
        ("activityhub:8742", None),
        ("ftp://games.example.com", None),
        ("javascript:alert(1)", None),
        ("<games.example.com>", None),
        ("games example.com", None),
        ("https://", None),
        ("", None),
    ],
)
def test_the_address_is_written_the_way_browsers_do(typed, origin):
    assert clean_origin(typed) == origin


@pytest.mark.asyncio
async def test_on_the_bots_own_machine_the_cookies_do_without_https(visitor, hub, discord_login):
    hub.config.globals["browser_url"] = "http://localhost:8742"
    await visitor.start()
    (cookie,) = visitor.given
    assert cookie.key == "activityhub-start" and not cookie["secure"] and cookie["httponly"]
