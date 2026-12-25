import asyncio
import copy
import secrets
from pathlib import Path
from types import SimpleNamespace
import typing as t

import discord
from aiohttp import web
from yarl import URL

from activityhub.bundled.scores import ScoreBoard
from redbot.core.errors import BalanceTooHigh

from activityhub.common import discord_api
from activityhub.common.games import GameRegistry
from activityhub.common.payouts import Payouts
from activityhub.common.playlog import PlayLog
from activityhub.common.server import HubServer
from activityhub.common.sessions import ActivityContext, LaunchMemory, SessionStore
from activityhub.main import ActivityHub

APP_ID = 1000
OWNER_ID = 1
MEMBER_ID = 2
MANAGER_ID = 3
ADMIN_ID = 4
OUTSIDER_ID = 5  # a Discord user who isn't in the test server
GUILD_ID = 500
UNKNOWN_GUILD_ID = 600  # a server the bot isn't in
GUILD_OWNER_ID = 6  # owns the test server, with no Manage Server role permission or Red admin role
MOD_ID = 7  # holds Red's mod role in the test server, and no admin rights


def not_found(what: str) -> discord.NotFound:
    return discord.NotFound(SimpleNamespace(status=404, reason="Not Found"), f"Unknown {what}")


class FakeValue:
    def __init__(self, data: dict, name: str):
        self.data = data
        self.name = name

    def __call__(self):
        return self.read()

    async def read(self):
        return copy.deepcopy(self.data[self.name])

    async def set(self, value):
        self.data[self.name] = copy.deepcopy(value)


class FakeGroup:
    def __init__(self, data: dict, lock: asyncio.Lock | None = None):
        self.data = data
        self.lock = lock

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return self.get_attr(name)

    def get_attr(self, name):
        return FakeValue(self.data, name)

    def get_lock(self) -> asyncio.Lock:
        return self.lock

    async def all(self):
        return copy.deepcopy(self.data)

    async def clear(self):
        self.data.clear()


class FakeConfig:
    """Dict-backed stand-in for Red's Config with ActivityHub's defaults"""

    def __init__(self):
        self.globals = {
            "host": "127.0.0.1",
            "port": 8742,
            "browser_url": "",
            "look": {},
            "disabled": [],
            "payouts": {},
            "economy_labels": True,
        }
        self.guilds: dict[int, dict] = {}
        self.users: dict[int, dict] = {}
        self.user_locks: dict[int, asyncio.Lock] = {}
        self.members: dict[int, dict[int, dict]] = {}

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return FakeValue(self.globals, name)

    def guild_from_id(self, guild_id: int) -> FakeGroup:
        defaults = {"look": {}, "disabled": [], "payouts": {}, "economy_labels": True}
        return FakeGroup(self.guilds.setdefault(guild_id, defaults))

    def guild(self, guild) -> FakeGroup:
        return self.guild_from_id(guild.id)

    def user_from_id(self, user_id: int) -> FakeGroup:
        defaults = {"look": {}, "order": [], "folders": [], "hidden": [], "cashed": {}}
        return FakeGroup(self.users.setdefault(user_id, defaults), self.user_locks.setdefault(user_id, asyncio.Lock()))

    def user(self, user) -> FakeGroup:
        return self.user_from_id(user.id)

    def member_from_ids(self, guild_id: int, user_id: int) -> FakeGroup:
        return FakeGroup(self.members.setdefault(guild_id, {}).setdefault(user_id, {"best": {}, "cashed": {}}))

    def member(self, member) -> FakeGroup:
        return self.member_from_ids(member.guild.id, member.id)

    async def all_members(self, guild=None) -> dict:
        if guild is None:
            return copy.deepcopy(self.members)
        return copy.deepcopy(self.members.get(guild.id, {}))


def fake_user(user_id: int, name: str) -> SimpleNamespace:
    avatar = SimpleNamespace(url=f"https://cdn.discordapp.com/embed/avatars/{user_id % 5}.png")
    # A user with no display name of their own, so Discord shows the username
    return SimpleNamespace(id=user_id, name=name, display_name=name, global_name=None, display_avatar=avatar)


def fake_member(user: SimpleNamespace, guild: "FakeGuild", manage: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        id=user.id,
        name=user.name,
        display_name=user.name.title(),
        global_name=user.global_name,
        display_avatar=user.display_avatar,
        guild=guild,
        guild_permissions=SimpleNamespace(manage_guild=manage),
        pending=False,
        # What discord.py's channel permissions ask a member
        _roles=[],
        is_timed_out=lambda: False,
    )


class FakeGuild:
    def __init__(self, guild_id: int, name: str):
        self.id = guild_id
        self.name = name
        self.icon = None
        self.owner_id = GUILD_OWNER_ID
        self.members: dict[int, SimpleNamespace] = {}
        # Discord's outages, and the moments after a lost connection
        self.unavailable = False
        # One channel, where everyone may use Activities
        rights = discord.Permissions(view_channel=True, use_embedded_activities=True)
        self.default_role = SimpleNamespace(permissions=rights)
        self.channels = [SimpleNamespace(guild=self, _overwrites=[])]

    def get_role(self, role_id: int):
        return None

    def get_member(self, user_id: int):
        return self.members.get(user_id)

    async def fetch_member(self, user_id: int):
        if user_id not in self.members:
            raise not_found("Member")
        return self.members[user_id]


class FakeBot:
    def __init__(self):
        self.application_id = APP_ID
        self.users = {
            user_id: fake_user(user_id, name)
            for user_id, name in [
                (OWNER_ID, "owner"),
                (MEMBER_ID, "member"),
                (MANAGER_ID, "manager"),
                (ADMIN_ID, "admin"),
                (OUTSIDER_ID, "outsider"),
                (GUILD_OWNER_ID, "guildowner"),
                (MOD_ID, "mod"),
            ]
        }
        guild = FakeGuild(GUILD_ID, "Test Server")
        for user_id in (OWNER_ID, MEMBER_ID, ADMIN_ID, GUILD_OWNER_ID, MOD_ID):
            guild.members[user_id] = fake_member(self.users[user_id], guild)
        guild.members[MANAGER_ID] = fake_member(self.users[MANAGER_ID], guild, manage=True)
        self.guilds = {GUILD_ID: guild}
        self.admins = {ADMIN_ID}  # members holding Red's admin role
        self.mods = {MOD_ID}  # members holding Red's mod role
        self.tokens = {"client_secret": "secret"}
        self.ready = True
        # Red's blocklists: a user id for the bot-wide one, (server id, user id) for a server's own
        self.blocked: set[int | tuple[int, int]] = set()
        # Discord's app settings: whether User Install is on, the OAuth2 redirects, and the app's global commands
        self.user_install = False
        self.redirect_uris: list[str] = []
        self.commands = [{"type": 4, "name": "launch", "integration_types": [0]}]
        self.http = SimpleNamespace(get_global_commands=self.global_commands)

    async def application_info(self):
        return SimpleNamespace(
            flags=SimpleNamespace(embedded=True),
            guild_integration_config=SimpleNamespace(),
            user_integration_config=SimpleNamespace() if self.user_install else None,
            redirect_uris=self.redirect_uris,
        )

    async def global_commands(self, application_id: int) -> list[dict]:
        return self.commands

    def is_ready(self) -> bool:
        return self.ready

    async def allowed_by_whitelist_blacklist(self, member) -> bool:
        return not {member.id, (member.guild.id, member.id)} & self.blocked

    def get_user(self, user_id: int):
        user = self.users.get(user_id)
        if user is not None:
            # discord.py looks through its servers each time it is asked
            user.mutual_guilds = [guild for guild in self.guilds.values() if guild.get_member(user_id)]
        return user

    async def fetch_user(self, user_id: int):
        if user_id not in self.users:
            raise not_found("User")
        return self.users[user_id]

    def get_guild(self, guild_id: int):
        return self.guilds.get(guild_id)

    async def is_owner(self, user) -> bool:
        return user.id == OWNER_ID

    async def is_admin(self, member) -> bool:
        return member.id in self.admins

    async def is_mod(self, member) -> bool:
        # Red's own is_mod counts its admin role too
        return member.id in self.mods or member.id in self.admins

    async def get_shared_api_tokens(self, service: str) -> dict:
        return dict(self.tokens) if service == "activityhub" else {}

    async def wait_until_red_ready(self) -> None:
        return None


class FakeBank:
    """Red's bank functions the payouts use, keyed by user id. One balance per user, global or not"""

    def __init__(self):
        self.global_bank = False
        self.balances: dict[int, int] = {}
        self.max_balance = 1_000_000

    async def is_global(self) -> bool:
        return self.global_bank

    async def get_currency_name(self, guild=None) -> str:
        return "credits"

    async def get_balance(self, member) -> int:
        return self.balances.get(member.id, 0)

    async def deposit_credits(self, member, amount: int) -> int:
        balance = self.balances.get(member.id, 0) + amount
        if balance > self.max_balance:
            raise BalanceTooHigh(member, self.max_balance, "credits")
        self.balances[member.id] = balance
        return balance

    async def set_balance(self, member, amount: int) -> int:
        self.balances[member.id] = amount
        return amount


class Today:
    def __init__(self):
        self.day = "2026-10-10"

    def __call__(self) -> str:
        return self.day


async def no_database() -> None:
    """Stands in for opening the play log's database. Tests that need one use the playdb fixture"""


def make_hub() -> SimpleNamespace:
    config = FakeConfig()
    bot = FakeBot()
    hub = SimpleNamespace(
        bot=bot,
        config=config,
        registry=GameRegistry(ActivityHub.__version__),
        sessions=SessionStore(),
        launches=LaunchMemory(),
        scores=ScoreBoard(config),
        payouts=Payouts(config, bot, money=FakeBank(), today=Today()),
        playlog=PlayLog(),
        opening=None,
        open_playlog=no_database,
    )
    hub.server = HubServer(hub)
    return hub


AUTHORIZE_PAGE = """<!doctype html>
<html><head><title>Discord login</title></head>
<body><p>Activities wants to know who you are.</p><a id="yes" href="{yes}">Authorize</a> <a id="no" href="{no}">Cancel</a>
</body></html>"""


class FakeDiscord:
    """
    Discord's login page for browsers and the two requests the bot makes after it, as Discord's OAuth2 docs describe
    them. A code works once, and only with the redirect address it was made for
    """

    def __init__(self, *redirects: str):
        # The redirects listed in the Developer Portal
        self.redirects = redirects
        # Who is logged in to Discord in the browser, and who said yes to this bot before
        self.user_id = MEMBER_ID
        self.approved: set[int] = set()
        self.codes: dict[str, tuple[int, str]] = {}
        self.tokens: dict[str, int] = {}
        # Every code the bot asked about, and a status to answer them with instead (429 when it asks too often)
        self.asked: list[str] = []
        self.trouble: int | None = None

    def make_app(self) -> web.Application:
        app = web.Application()
        app.router.add_get("/oauth2/authorize", self.authorize)
        app.router.add_post("/oauth2/token", self.token)
        app.router.add_get("/users/@me", self.me)
        return app

    def answer_for(self, monkeypatch, address: str) -> None:
        """Make the hub take the server at this address for Discord"""
        monkeypatch.setattr(discord_api, "AUTHORIZE_URL", f"{address}/oauth2/authorize")
        monkeypatch.setattr(discord_api, "TOKEN_URL", f"{address}/oauth2/token")
        monkeypatch.setattr(discord_api, "ME_URL", f"{address}/users/@me")

    def new_code(self, user_id: int, redirect_uri: str) -> str:
        code = secrets.token_urlsafe(16)
        self.codes[code] = (user_id, redirect_uri)
        return code

    async def authorize(self, request: web.Request) -> web.Response:
        asked = request.query
        if asked.get("client_id") != str(APP_ID) or asked.get("redirect_uri") not in self.redirects:
            return web.Response(status=400, text="Invalid OAuth2 redirect_uri")
        back = URL(asked["redirect_uri"])
        yes = back.with_query(code=self.new_code(self.user_id, asked["redirect_uri"]), state=asked["state"])
        no = back.with_query(error="access_denied", state=asked["state"])
        if asked.get("prompt") == "none" and self.user_id in self.approved:
            raise web.HTTPFound(yes)
        return web.Response(text=AUTHORIZE_PAGE.format(yes=yes, no=no), content_type="text/html")

    async def token(self, request: web.Request) -> web.Response:
        form = await request.post()
        self.asked.append(form["code"])
        if self.trouble:
            return web.json_response({}, status=self.trouble, headers={"Retry-After": "30"})
        if (form["client_id"], form["client_secret"]) != (str(APP_ID), "secret"):
            return web.json_response({"error": "invalid_client"}, status=401)
        user_id, redirect_uri = self.codes.pop(form["code"], (None, None))
        if user_id is None or form["grant_type"] != "authorization_code" or form.get("redirect_uri") != redirect_uri:
            return web.json_response({"error": "invalid_grant"}, status=400)
        access_token = f"discord-{secrets.token_urlsafe(16)}"
        self.tokens[access_token] = user_id
        self.approved.add(user_id)
        return web.json_response({"access_token": access_token, "token_type": "Bearer", "scope": "identify"})

    async def me(self, request: web.Request) -> web.Response:
        user_id = self.tokens.get(request.headers.get("Authorization", "").removeprefix("Bearer "))
        if user_id is None:
            return web.json_response({"message": "401: Unauthorized"}, status=401)
        return web.json_response({"id": str(user_id)})


def context_for(
    hub, user_id: int = MEMBER_ID, guild_id: int | None = GUILD_ID, instance_id: str = "i-1"
) -> ActivityContext:
    user = hub.bot.get_user(user_id)
    guild = hub.bot.get_guild(guild_id) if guild_id else None
    member = guild.get_member(user_id) if guild else None
    return ActivityContext(
        author=member or user,
        guild=guild,
        channel_id=77,
        instance_id=instance_id,
        bot=hub.bot,
    )


def session_headers(hub, **kwargs) -> dict:
    return {"Authorization": f"Bearer {hub.sessions.create(context_for(hub, **kwargs))}"}


DEMO_INDEX = """<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <title>Demo</title>
  </head>
  <body>
    <button id="back" type="button">Back</button>
    <p id="status">loading</p>
    <script type="module" src="game.js"></script>
  </body>
</html>
"""

# Used by the browser tests: logs in through sdk.js, calls an action, opens the live connection
DEMO_JS = """import { connect, backToMenu } from "activityhub";

document.getElementById("back").addEventListener("click", backToMenu);
window.demo = { done: false, messages: [] };
try {
  const hub = await connect();
  window.demo.offline = hub.offline;
  window.demo.player = hub.player;
  if (!hub.offline) {
    window.demo.echo = await hub.api("echo", { n: 1 });
    const conn = await hub.socket();
    conn.on((data) => window.demo.messages.push(data));
    conn.send({ ping: 1 });
  }
} catch (e) {
  window.demo.error = e.message;
}
window.demo.done = true;
document.getElementById("status").textContent = "done";
"""

DEMO_ICON = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8"><rect width="8" height="8" fill="#5865F2"/></svg>'
)
DEMO_THUMBNAIL = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 9"><rect width="16" height="9" fill="#ED4245"/>'
    '<circle cx="8" cy="4.5" r="3" fill="#FEE75C"/></svg>'
)


def register(hub, cog, included: bool = False) -> t.Any:
    """Register a game from synchronous test code, where no event loop is running"""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(hub.registry.add(cog, included=included))
    finally:
        loop.close()


def write_demo_web(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "index.html").write_text(DEMO_INDEX, encoding="utf-8")
    (folder / "game.js").write_text(DEMO_JS, encoding="utf-8")
    (folder / "icon.svg").write_text(DEMO_ICON, encoding="utf-8")
    (folder / "thumb.svg").write_text(DEMO_THUMBNAIL, encoding="utf-8")
    return folder


async def add_hiding_game(hub, folder: Path, *allowed: int) -> "DemoCog":
    """Register a game with the key "secret" that hides itself from everyone but the players in allowed"""

    async def visible(ctx):
        return ctx.author.id in allowed

    cog = DemoCog(write_demo_web(folder), key="secret", name="Secret", cog_name="Secret", visible=visible)
    assert await hub.registry.add(cog)
    return cog


class DemoCog:
    """A game cog using every hook, recording what the hub hands it"""

    def __init__(
        self,
        web_dir: Path,
        key="demo",
        name="Demo",
        cog_name="Demo",
        with_socket=True,
        thumbnail=None,
        economy=None,
        platforms=None,
        room=None,
        opens_in=None,
        visible=None,
    ):
        self.qualified_name = cog_name
        self.web_dir = web_dir
        self.key = key
        self.name = name
        self.with_socket = with_socket
        self.thumbnail = thumbnail
        self.economy = economy
        self.platforms = platforms
        self.room = room
        self.opens_in = opens_in
        self.visible = visible
        self.events: list[tuple] = []
        self.join_error = False
        self.result: t.Any = None  # what the "give" action returns

    async def activityhub_game(self) -> dict:
        desc = {
            "key": self.key,
            "name": self.name,
            "description": f"{self.name} for tests",
            "icon": "icon.svg",
            "web_dir": self.web_dir,
            "actions": {
                "echo": self.echo,
                "none": self.give_none,
                "refuse": self.refuse,
                "crash": self.crash,
                "list": self.give_list,
                "weird": self.weird,
                "give": self.give,
            },
            "routes": {
                "GET hello": self.hello,
                "POST teapot": self.teapot,
                "GET crash": self.raw_crash,
                "GET notaresponse": self.not_a_response,
            },
            "scopes": ["guilds.members.read"],
        }
        if self.thumbnail:
            desc["thumbnail"] = self.thumbnail
        if self.with_socket:
            desc["socket"] = {"join": self.on_join, "message": self.on_message, "leave": self.on_leave}
        if self.economy is not None:
            desc["economy"] = self.economy
        if self.platforms is not None:
            desc["platforms"] = self.platforms
        if self.room is not None:
            desc["room"] = self.room
        if self.opens_in is not None:
            desc["opens_in"] = self.opens_in
        if self.visible is not None:
            desc["visible"] = self.visible
        return desc

    async def echo(self, ctx, data):
        return {
            "user": ctx.author.id,
            "guild": ctx.guild_id,
            "instance": ctx.instance_id,
            "room": ctx.room_id,
            "data": data,
        }

    async def give_none(self, ctx, data):
        return None

    async def refuse(self, ctx, data):
        return {"error": "Not today.", "extra": 1}

    async def crash(self, ctx, data):
        raise RuntimeError("action broke")

    async def give_list(self, ctx, data):
        return [1, 2]

    async def weird(self, ctx, data):
        return {"when": object()}

    async def give(self, ctx, data):
        return self.result

    async def hello(self, ctx, request):
        self.events.append(("hello", ctx.author.id if ctx else None))
        if ctx is None:
            return web.json_response({"user": None})
        return web.json_response({"user": ctx.author.id, "room": ctx.room_id})

    async def teapot(self, ctx, request):
        raise web.HTTPForbidden(text="no tea")

    async def raw_crash(self, ctx, request):
        raise RuntimeError("raw broke")

    async def not_a_response(self, ctx, request):
        return {"oops": True}

    async def on_join(self, ctx, conn):
        self.events.append(("join", ctx.author.id))
        if self.join_error:
            raise RuntimeError("join broke")
        await conn.send({"joined": ctx.author.id, "peers": len(conn.peers())})

    async def on_message(self, ctx, conn, data):
        self.events.append(("message", ctx.author.id, data))
        if data == "boom":
            raise RuntimeError("message broke")
        if isinstance(data, dict) and "shout" in data:
            await conn.broadcast({"shout": data["shout"], "from": ctx.author.id})
        else:
            await conn.send({"echo": data})

    async def on_leave(self, ctx, conn):
        self.events.append(("leave", ctx.author.id))
