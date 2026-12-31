"""
Playing in a normal web browser, logged in with Discord. It is on while the Developer Portal lists this hub's
/hub/login/callback under OAuth2 > Redirects. Without that entry every address here answers 404.

Inside Discord, the Activity's window proves who a player is and which server they are in. A browser has no such
window, so:

1. /hub/login sends the browser to Discord, with a one-time state that only this same browser can come back with.
2. /hub/login/callback trades the code Discord sends along for the player's id, and gives the browser a login cookie.
3. The page trades the cookie for a session pass like the ones inside Discord, for one server the bot knows the
   player is in. Payouts, scores, switches and hidden games go by that server, the same as inside Discord.

The cookie only counts for getting a pass and for logging out, and only from the hub's own pages. Everything else
needs the pass, which a page keeps to itself, so no other website can do anything as the player.
"""

import asyncio
import logging
import re
import secrets
import time
import typing as t
from dataclasses import dataclass, field
from urllib.parse import urlencode

import aiohttp
import discord
from aiohttp import web
from discord.ext.commands import Cooldown
from yarl import URL

from . import discord_api
from .menu import player_json
from .replies import NOT_SET_UP, discord_id, read_object
from .sessions import SESSION_TTL, ActivityContext
from .sockets import CLOSE_SESSION, end_each

if t.TYPE_CHECKING:
    from .server import HubServer

log = logging.getLogger("red.vrt.activityhub.browser")

CALLBACK_PATH = "/hub/login/callback"
START_COOKIE, LOGIN_COOKIE = "activityhub-start", "activityhub-login"
# A cookie's secret, as secrets.token_urlsafe(32) writes it
SECRET = re.compile(r"[\w-]{43}", re.ASCII)
# How long a player may take on Discord's login page
START_SECONDS = 600
# Unfinished logins kept at most. A flood of new ones pushes out the oldest instead of filling the bot's memory
MAX_STARTS = 10_000
# Logins a minute that may ask Discord who a code belongs to. A flood that went on until Discord said no would pause
# the logins inside Discord too
LOGINS_PER_MINUTE = 60
# Logins one player can have at once, each in another browser. One more ends the oldest, so nobody can pile up
# thousands of them, and the bot looks at every single one each CHECK_SECONDS
LOGINS_PER_PLAYER = 10
# How often the bot looks again at whether each browser player may still play in their server
CHECK_SECONDS = 15
# How often the bot looks for the hub's address in the Developer Portal, since Discord doesn't say when it changes
ADDRESS_SECONDS = 300
# These replies are for one browser, so nothing on the way may keep them
NO_STORE = {"Cache-Control": "no-store"}
# A name on the internet. An IP address or a name without a dot is how a proxy reaches the bot in the owner's network
HOST_NAME = re.compile(r"[a-z0-9.-]+\.[a-z][a-z0-9-]*")
# Reached without any network, so nobody can listen in on plain http
THIS_MACHINE = ("localhost", "127.0.0.1")
# Why a player is back on the menu without a login: the word in its address, and what the menu says
PROBLEMS = {
    "expired": "That login took too long, or it started in another browser. Try again.",
    "cancelled": "You cancelled the login.",
    "failed": "Discord login failed. Try again in a moment.",
    "busy": "Too many players are logging in right now. Try again in a minute.",
    "starting": "The bot just started. Try again in a minute.",
    "setup": NOT_SET_UP,
    "no-server": (
        "There's no server you can play in. You need to be in a server this bot is in, and allowed to use Activities "
        "there."
    ),
    "ended": "Your login ended. Log in again to keep playing.",
}


class LoginRefused(Exception):
    """Why a login can't go through, as one of PROBLEMS' words"""


@dataclass
class Start:
    """A login on its way through Discord"""

    # The secret in the cookie of the browser it started in
    browser: str
    # The key of the game to open afterwards, or empty for the menu
    game: str
    at: float


@dataclass
class Login:
    """One browser that is logged in, for SESSION_TTL at most"""

    user_id: int
    # The hub's address at the time, the only place its passes work from
    origin: str
    at: float
    # Its session pass for each server the player opened, by server id. Without one, a connection there has ended
    passes: dict[int, str] = field(default_factory=dict)


def clean_origin(text: str) -> str | None:
    """
    The hub's own address from what the owner entered, written the way browsers write it, like
    https://games.example.com. None when it can't be used. It has to be https, since anyone on the way can read a
    login sent over plain http. Only the bot's own machine does without, for trying it out, and never with it: that
    is a proxy passing on the bot's local address in place of the public one, as is any address HOST_NAME refuses
    """
    text = text.strip()
    try:
        url = URL(text if "://" in text else f"https://{text}")
        origin = str(url.origin())
    except ValueError as e:
        log.debug("%r isn't an address: %s", text, e)
        return None
    if url.raw_host in THIS_MACHINE:
        return origin if url.scheme == "http" else None
    return origin if url.scheme == "https" and HOST_NAME.fullmatch(url.raw_host) else None


def callback_url(origin: str) -> str:
    """Where Discord sends the browser back to. The Developer Portal has to list it, letter for letter"""
    return f"{origin}{CALLBACK_PATH}"


def listed_address(redirects: t.Iterable[str]) -> str:
    """
    The hub's own address from the app's redirects in the Developer Portal, or "" when none of them leads to this hub's
    login. Discord compares a login's address with them letter for letter, so one written another way doesn't count. A
    public address goes before one on the bot's own machine
    """
    pairs = [(uri, clean_origin(uri.removesuffix(CALLBACK_PATH))) for uri in redirects]
    usable = [origin for uri, origin in pairs if origin and callback_url(origin) == uri]
    return min(usable, key=lambda origin: not origin.startswith("https:"), default="")


def cookie_name(name: str, origin: str) -> str:
    # A browser only takes a __Host- cookie over https from this very host, so no other site on the domain can plant one
    return f"__Host-{name}" if origin.startswith("https:") else name


def read_cookie(request: web.Request, name: str, origin: str) -> str:
    """
    A cookie's secret, or "" without one. Not from request.cookies: Python stops reading at the first cookie it can't
    make sense of, which another site on the same domain may have set, and a made-up one can keep it busy for long
    """
    wanted = cookie_name(name, origin)
    for part in request.headers.get("Cookie", "").split(";"):
        key, _, value = part.strip().partition("=")
        if key == wanted and SECRET.fullmatch(value):
            return value
    return ""


def give_cookie(response: web.Response, name: str, secret: str, origin: str, seconds: int, samesite: str) -> None:
    """Out of reach of every script (HttpOnly), and with a limit on which requests from other sites carry it"""
    response.set_cookie(
        cookie_name(name, origin),
        secret,
        max_age=seconds,
        path="/",
        secure=origin.startswith("https:"),
        httponly=True,
        samesite=samesite,
    )


def go(address: str) -> web.Response:
    return web.Response(status=303, headers={"Location": address, **NO_STORE})


def to_menu(game: str = "", problem: str = "") -> web.Response:
    """
    Back to the menu on this same host. The address only ever holds an installed game's key and one of PROBLEMS'
    words, never a secret and never somewhere else to go
    """
    query = urlencode({name: value for name, value in (("login", problem), ("game", game)) if value})
    return go(f"/?{query}" if query else "/")


def can_use_activities(member: discord.Member) -> bool:
    """Whether a member may open an Activity in at least one channel they see. A timeout takes that away everywhere"""
    for channel in member.guild.channels:
        if isinstance(channel, discord.CategoryChannel):
            continue
        # Not channel.permissions_for(member): discord.py counts Use Activities as a voice permission, so a text
        # channel's own version always says no
        rights = discord.abc.GuildChannel.permissions_for(channel, member)
        if rights.view_channel and rights.use_embedded_activities:
            return True
    return False


class BrowserPlay:
    """Everyone playing in a normal web browser: their logins, where they may play, and the addresses behind it"""

    def __init__(self, server: "HubServer", clock: t.Callable[[], float] = time.monotonic):
        self.server = server
        self.hub = server.hub
        self.bot = server.bot
        self.clock = clock
        # The hub's own address while players may log in from a normal web browser, and empty otherwise
        self.address = ""
        # Logins on their way through Discord by their state, oldest first, and finished ones by their cookie's
        # secret. Memory only, like the session passes, so a bot restart logs everyone out
        self.starts: dict[str, Start] = {}
        self.logins: dict[str, Login] = {}
        self.exchanges = Cooldown(LOGINS_PER_MINUTE, 60)

    def register(self, app: web.Application) -> None:
        app.router.add_get("/hub/login", self.log_in)
        app.router.add_get(CALLBACK_PATH, self.callback)
        app.router.add_post("/hub/api/browser", self.enter)
        app.router.add_post("/hub/api/logout", self.log_out)

    async def find_address(self) -> None:
        """Turn browser play on or off by the app's redirects. When Discord doesn't answer, it stays as it was"""
        try:
            info = await self.bot.application_info()
        except (discord.HTTPException, aiohttp.ClientError, asyncio.TimeoutError) as e:
            log.warning("Couldn't ask Discord for this app's redirects, so browser play stays as it was", exc_info=e)
            return
        address = listed_address(info.redirect_uris)
        if address == self.address:
            return
        log.info("Browser play is %s", f"on at {address}" if address else "off")
        self.address = address
        # A login only works at the address it was made on
        await self.end_all()

    def page_config(self, request: web.Request) -> dict:
        """What the menu page needs to offer the login. Nothing while browser play is off"""
        if not self.address:
            return {}
        return {"browser": self.address, "problem": PROBLEMS.get(request.query.get("login", ""))}

    def origin(self) -> str:
        """The hub's own address. Never taken from the request, whose Host header anyone can write"""
        if not self.address:
            raise web.HTTPNotFound()
        return self.address

    def own_page(self, request: web.Request) -> str:
        """The hub's own address, once the request turns out to come from one of its pages. Browsers fill in Origin"""
        origin = self.origin()
        if request.headers.get("Origin") != origin:
            raise web.HTTPForbidden(text="This only works from the hub's own pages.")
        return origin

    # ---------- Logging in ----------

    async def log_in(self, request: web.Request) -> web.Response:
        """Send the browser to Discord's login page"""
        origin = self.origin()
        # A login under way in another tab keeps its cookie, so both tabs can finish
        browser = read_cookie(request, START_COOKIE, origin) or secrets.token_urlsafe(32)
        game = request.query.get("game", "")
        query = {
            "client_id": str(self.bot.application_id),
            "response_type": "code",
            "redirect_uri": callback_url(origin),
            "scope": "identify",
            "state": self.new_state(browser, game if game in self.hub.registry.games else ""),
            # Only skips the question for a player who already said yes to this bot
            "prompt": "none",
        }
        response = go(f"{discord_api.AUTHORIZE_URL}?{urlencode(query)}")
        # Lax, since the browser comes back from Discord's site with it
        give_cookie(response, START_COOKIE, browser, origin, START_SECONDS, "Lax")
        return response

    def new_state(self, browser: str, game: str) -> str:
        now = self.clock()
        while self.starts:
            oldest = next(iter(self.starts))
            if len(self.starts) < MAX_STARTS and now - self.starts[oldest].at < START_SECONDS:
                break
            del self.starts[oldest]
        state = secrets.token_urlsafe(32)
        self.starts[state] = Start(browser, game, now)
        return state

    def use_state(self, state: str, browser: str) -> Start | None:
        """The login a state belongs to, once. None for one that is made up, used, too old or another browser's"""
        start = self.starts.pop(state, None)
        if start is None or start.browser != browser or self.clock() - start.at >= START_SECONDS:
            return None
        return start

    async def callback(self, request: web.Request) -> web.Response:
        """Where Discord sends the browser back to. However it goes, the browser ends up at a plain menu address"""
        origin = self.origin()
        start = self.use_state(request.query.get("state", ""), read_cookie(request, START_COOKIE, origin))
        if start is None:
            return to_menu(problem="expired")
        code = request.query.get("code")
        if not code:
            # Discord sends an error in its place when the player presses Cancel
            return to_menu(start.game, "cancelled")
        try:
            user_id = await self.player_behind(code, origin)
        except LoginRefused as e:
            # The player reads why on the page. Anyone can cause this as often as they like, so it stays out of the log
            log.debug("Refused a login from a browser: %s", e)
            return to_menu(start.game, str(e))
        secret = secrets.token_urlsafe(32)
        self.logins[secret] = Login(user_id, origin, self.clock())
        # Oldest first
        theirs = [key for key, login in self.logins.items() if login.user_id == user_id]
        await self.end(theirs[:-LOGINS_PER_PLAYER])
        response = to_menu(start.game)
        give_cookie(response, LOGIN_COOKIE, secret, origin, SESSION_TTL, "Strict")
        return response

    async def player_behind(self, code: str, origin: str) -> int:
        """The Discord user id a login code belongs to, once that player may play somewhere"""
        if not (await self.bot.get_shared_api_tokens("activityhub")).get("client_secret"):
            raise LoginRefused("setup")
        if not self.bot.is_ready():
            # Nobody looks like a member of anything until Discord has sent the bot its servers
            raise LoginRefused("starting")
        if self.exchanges.update_rate_limit() is not None:
            raise LoginRefused("busy")
        login = await self.server.exchange_code(code, callback_url(origin))
        if login is None:
            raise LoginRefused("failed")
        # The access token that comes with the id is dropped here. Nothing in a browser needs it
        user_id = login[1]
        if not await self.members_of(user_id):
            raise LoginRefused("no-server")
        return user_id

    # ---------- Where a player may play ----------

    async def may_play(self, member: discord.Member) -> bool:
        """
        Whether a member could open the hub inside Discord, so a browser is no way around a server's rules: past the
        server's entry screen, allowed to use Activities, and not blocked from the bot
        """
        if member.pending or not can_use_activities(member):
            return False
        return await self.bot.allowed_by_whitelist_blacklist(member)

    async def members_of(self, user_id: int) -> dict[int, discord.Member]:
        """The player as a member of every server they may play in, by server id, sorted by the servers' names"""
        user = self.bot.get_user(user_id)
        members = [guild.get_member(user_id) for guild in user.mutual_guilds] if user else []
        members.sort(key=lambda member: member.guild.name.casefold())
        return {member.guild.id: member for member in members if await self.may_play(member)}

    async def may_stay(self, user_id: int, guild_id: int) -> bool:
        """
        Whether a player may go on playing in a server. After a lost connection Discord sends the bot all its servers
        anew, and until then it knows no members, so Discord itself is asked before anyone is sent away
        """
        guild = self.bot.get_guild(guild_id)
        if guild is None:
            return False
        if guild.unavailable:
            return True
        member = guild.get_member(user_id)
        if member is None:
            try:
                member = await guild.fetch_member(user_id)
            except discord.NotFound as e:
                log.info("Browser player %s isn't in %s any more: %s", user_id, guild_id, e)
                return False
            except (discord.HTTPException, aiohttp.ClientError, asyncio.TimeoutError) as e:
                log.warning("Couldn't ask Discord if %s is still in %s", user_id, guild_id, exc_info=e)
                return True
        return await self.may_play(member)

    # ---------- Session passes ----------

    def login_with(self, secret: str) -> Login | None:
        login = self.logins.get(secret)
        return login if login is not None and self.clock() - login.at < SESSION_TTL else None

    async def enter(self, request: web.Request) -> web.Response:
        """
        The page's session pass, for the server it asks for, or for the only one there is when it asks for none.
        Otherwise just the servers to pick from, or {"servers": null} when its browser isn't logged in
        """
        origin = self.own_page(request)
        secret = read_cookie(request, LOGIN_COOKIE, origin)
        login = self.login_with(secret)
        members = await self.members_of(login.user_id) if login else {}
        body = await read_object(request) or {}
        # Another tab may have logged out meanwhile
        if self.login_with(secret) is None:
            return web.json_response({"servers": None}, headers=NO_STORE)
        reply: dict = {"servers": [{"id": str(key), "name": member.guild.name} for key, member in members.items()]}
        wanted = body.get("server")
        if wanted is None and len(members) == 1:
            (member,) = members.values()
        else:
            member = members.get(discord_id(wanted))
        if member is not None:
            reply["session"], ctx = self.pass_for(login, member)
            reply["player"] = player_json(ctx)
        elif not members:
            reply["problem"] = PROBLEMS["no-server"]
        return web.json_response(reply, headers=NO_STORE)

    def pass_for(self, login: Login, member: discord.Member) -> tuple[str, ActivityContext]:
        """
        The login's pass for a server, the same one in every tab. All of a player's browsers share one window there,
        like all their devices in one Activity do, so another browser is no second seat in a game
        """
        guild = member.guild
        session = self.hub.sessions.get(login.passes.get(guild.id))
        if session is None:
            window = f"browser-{guild.id}-{member.id}"
            ctx = ActivityContext(author=member, guild=guild, instance_id=window, bot=self.bot, login=login)
            login.passes[guild.id] = self.hub.sessions.create(ctx)
            return login.passes[guild.id], ctx
        # Discord may have sent the bot this server anew since, so opening the page again also gets today's roles
        session.ctx.author, session.ctx.guild = member, guild
        return login.passes[guild.id], session.ctx

    # ---------- Ending ----------

    async def log_out(self, request: web.Request) -> web.Response:
        origin = self.own_page(request)
        await self.end([read_cookie(request, LOGIN_COOKIE, origin)])
        response = web.json_response({}, headers=NO_STORE)
        give_cookie(response, LOGIN_COOKIE, "", origin, 0, "Strict")
        return response

    async def end(self, gone: t.Iterable[str]) -> None:
        """End logins by their cookies' secrets, with their passes and live connections"""
        for secret in gone:
            login = self.logins.pop(secret, None)
            if login is not None:
                self.end_passes(login, list(login.passes))
        await self.close_ended()

    async def end_all(self) -> None:
        await self.end(list(self.logins))

    async def forget_user(self, user_id: int) -> None:
        await self.end([secret for secret, login in self.logins.items() if login.user_id == user_id])

    def end_passes(self, login: Login, guild_ids: t.Iterable[int]) -> None:
        for guild_id in guild_ids:
            self.hub.sessions.end(login.passes.pop(guild_id, ""))

    async def close_ended(self) -> None:
        """Close every live connection of a browser player whose pass for that server is gone"""
        connections = self.server.rooms.all() + self.server.presence.links()
        ended = [conn for conn in connections if conn.ctx.login and conn.ctx.guild_id not in conn.ctx.login.passes]
        await end_each(ended, CLOSE_SESSION)

    async def check_logins(self) -> None:
        """End what a ban, a block, a timeout or 12 hours took away from browser players since the last look"""
        for secret, login in list(self.logins.items()):
            # Going through all of a server's channels takes a while, so the rest of the bot gets its turn in between
            await asyncio.sleep(0)
            if self.login_with(secret) is None:
                await self.end([secret])
                continue
            for guild_id in list(login.passes):
                if not await self.may_stay(login.user_id, guild_id):
                    self.end_passes(login, [guild_id])
        await self.close_ended()

    async def watch(self) -> None:
        look_at = self.clock()
        while True:
            try:
                if self.clock() >= look_at:
                    look_at = self.clock() + ADDRESS_SECONDS
                    await self.find_address()
                await self.check_logins()
            except Exception as e:
                # Without this the first error would end the checks for good, and nobody would be sent away any more
                log.error("Couldn't check who may still play in a browser", exc_info=e)
            await asyncio.sleep(CHECK_SECONDS)
