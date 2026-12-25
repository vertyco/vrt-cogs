import asyncio
import logging
import os
import socket
import time
import typing as t
from pathlib import Path

import aiohttp
import discord
from aiohttp import web

from . import discord_api
from .browser import BrowserPlay
from .files import build_id
from .game_routes import GameRoutes
from .hub_routes import HubRoutes
from .presence import Presence
from .replies import MAX_BODY, NOT_FOR_YOU, SERVER_ONLY, TURNED_OFF
from .sessions import ActivityContext
from .sockets import CLOSE_GOING_AWAY, Rooms, end_each

log = logging.getLogger("red.vrt.activityhub.server")

HUB_WEB_DIR = Path(__file__).parent.parent / "web"
# Where the web server listens until the owner picks another address
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8742
# How often the worker the whole bot shares is checked. A check that runs late means some code ran without reaching
# an await for that long, and every live game stalled meanwhile
LAG_CHECK_SECONDS = 0.5
LAG_WARN_SECONDS = 0.25
# At most one warning this often, so a bot that keeps freezing doesn't fill its log
LAG_WARN_EVERY = 60
# How often the web server's port is checked. On Windows, Python closes a listening port for good when one client
# drops while connecting, and the bot runs on with nobody new able to reach any game
PORT_CHECK_SECONDS = 0.25
PORT_RETRY_SECONDS = 5
# The bot outlives reloads of this cog, so the running server is kept on it. A copy whose unload never stopped its
# server would otherwise hold the port until the bot restarts
LIVE_SERVER = "activityhub_server"


class HubServer:
    """The hub's web server: the menu, the hub's files and requests, and every game"""

    def __init__(self, hub: t.Any, web_dir: Path = HUB_WEB_DIR):
        self.hub = hub
        self.bot = hub.bot
        self.web_dir = web_dir
        self.rooms = Rooms()
        self.presence = Presence(self.game_on, self.private, hub.playlog)
        self.runner: web.AppRunner | None = None
        self.http: aiohttp.ClientSession | None = None
        self.watchdog: asyncio.Task | None = None
        self.port_watch: asyncio.Task | None = None
        self.browser = BrowserPlay(self)
        self.browser_watch: asyncio.Task | None = None
        self.lag_quiet_until = 0.0
        # The token endpoint is public, so a flood of fake codes could keep Discord answering 429. Logins pause
        # until this time.monotonic() after one, instead of piling up 429s against the bot's IP address
        self.logins_paused_until = 0.0

    @property
    def running(self) -> bool:
        return self.runner is not None

    def make_app(self) -> web.Application:
        app = web.Application(client_max_size=MAX_BODY)
        # First, since a hub file's address (/hub/{build}/{path}) would also match the login's
        self.browser.register(app)
        HubRoutes(self).register(app)
        GameRoutes(self).register(app)
        # aiohttp waits up to 60 seconds for open WebSocket handlers on shutdown, so close them first
        app.on_shutdown.append(self.on_shutdown)
        return app

    async def on_shutdown(self, app: web.Application) -> None:
        await end_each(self.presence.links(), CLOSE_GOING_AWAY)
        await self.rooms.close_all()

    async def start(self, host: str, port: int) -> None:
        await self.stop_orphan()
        self.http = aiohttp.ClientSession(timeout=discord_api.DISCORD_TIMEOUT)
        # No access log: a game page fetches dozens of files, and a line per file buries the bot's log
        runner = web.AppRunner(self.make_app(), access_log=None)
        try:
            await runner.setup()
            await web.TCPSite(runner, host, port).start()
        except Exception as e:
            # Not only OSError: a port past 65535 or an overlong host name fail with other types
            log.debug("ActivityHub web server failed to start on %s:%s: %r", host, port, e)
            await runner.cleanup()
            await self.http.close()
            self.http = None
            raise
        self.runner = runner
        setattr(self.bot, LIVE_SERVER, self)
        self.watchdog = asyncio.create_task(self.watch_lag())
        self.port_watch = asyncio.create_task(self.watch_port(host, port))
        self.browser_watch = asyncio.create_task(self.browser.watch())
        log.info("ActivityHub web server listening on %s:%s", host, port)

    def end_listening(self) -> None:
        """
        Free the port even when another process holds a copy of the listening socket. A worker another cog forked
        (multiprocessing) has one, and closing ours alone leaves the port taken until that worker exits
        """
        if os.name == "nt":
            return  # Nothing forks there, and os.dup can't copy a socket
        for site in self.runner.sites:
            # aiohttp has no public way from a site to its sockets, and uvloop's stand-ins can't shut down
            server = getattr(site, "_server", None)
            for sock in getattr(server, "sockets", None) or ():
                try:
                    with socket.socket(fileno=os.dup(sock.fileno())) as copy:
                        copy.shutdown(socket.SHUT_RDWR)
                except OSError as e:
                    log.debug("Couldn't shut down the listening socket: %r", e)

    async def stop(self) -> None:
        if self.watchdog:
            self.watchdog.cancel()
            self.watchdog = None
        if self.port_watch:
            self.port_watch.cancel()
            self.port_watch = None
        if self.browser_watch:
            self.browser_watch.cancel()
            self.browser_watch = None
        if self.runner:
            self.end_listening()
            await self.runner.cleanup()
            self.runner = None
        self.presence.stop()
        if self.http:
            await self.http.close()
            self.http = None
        if getattr(self.bot, LIVE_SERVER, None) is self:
            delattr(self.bot, LIVE_SERVER)

    async def stop_orphan(self) -> None:
        """Stop the server an earlier copy of this cog left running when its unload didn't stop it"""
        orphan = getattr(self.bot, LIVE_SERVER, None)
        if orphan is None or orphan is self:
            return
        log.warning("An earlier copy of ActivityHub left its web server running, so it was stopped")
        try:
            await orphan.stop()
        except Exception as e:
            log.error("Couldn't stop the web server an earlier copy of ActivityHub left running", exc_info=e)

    async def watch_lag(self) -> None:
        """Warn in the bot's log when the bot froze while players were in live games"""
        loop = asyncio.get_running_loop()
        while True:
            due = loop.time() + LAG_CHECK_SECONDS
            await asyncio.sleep(LAG_CHECK_SECONDS)
            lag = loop.time() - due
            players = len(self.rooms.all())
            if lag < LAG_WARN_SECONDS or not players or loop.time() < self.lag_quiet_until:
                continue
            self.lag_quiet_until = loop.time() + LAG_WARN_EVERY
            log.warning(
                "The bot froze for %d ms while players were in live games (%d connected), so their games stalled. "
                "Some code ran without reaching an await for that long. DEVELOPERS.md in ActivityHub's folder shows "
                'how to find it, under "Keep the bot\'s worker free"',
                lag * 1000,
                players,
            )

    def port_open(self) -> bool:
        """Whether the web server still listens. Asking a socket Python closed for its address raises OSError"""
        try:
            return bool(self.runner.addresses)
        except OSError as e:
            log.debug("The web server's port is closed: %s", e)
            return False

    async def reopen_port(self, host: str, port: int) -> None:
        """A new listening socket on the same server, so players already connected aren't touched"""
        for site in self.runner.sites:
            await site.stop()
        await web.TCPSite(self.runner, host, port).start()

    async def watch_port(self, host: str, port: int) -> None:
        """Reopen the web server's port whenever it closes while the server is meant to be running"""
        while True:
            await asyncio.sleep(PORT_CHECK_SECONDS)
            if self.port_open():
                continue
            try:
                await self.reopen_port(host, port)
            except OSError as e:
                log.error("Couldn't reopen the web server's port %s:%s, trying again soon", host, port, exc_info=e)
                await asyncio.sleep(PORT_RETRY_SECONDS)
            else:
                log.warning(
                    "Python closed the web server's port %s:%s after a connection failed, so it was reopened. "
                    "Players already connected weren't affected",
                    host,
                    port,
                )

    def hub_build(self) -> str:
        return build_id(self.web_dir)

    def context_for(self, token: str | None, request: web.Request) -> ActivityContext | None:
        """The player behind a session pass, or None when it isn't good here (any more)"""
        session = self.hub.sessions.get(token)
        if session is None:
            return None
        login = session.ctx.login
        if login is not None and request.headers.get("Origin", login.origin) != login.origin:
            # Browsers name the page behind every live connection and every request that changes something. Inside
            # Discord that page is Discord's own copy of the hub, but a browser player's is always the hub itself
            log.warning("Refused browser player %s: their pass came from another website's page", login.user_id)
            return None
        return session.ctx

    def request_context(self, request: web.Request) -> ActivityContext | None:
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return None
        return self.context_for(header.removeprefix("Bearer "), request)

    async def game_off(self, guild_id: int | None, key: str) -> bool:
        """
        Whether the bot owner turned this game off everywhere, an admin turned it off in that server, or it only
        opens in the bot's servers and guild_id is None (a DM, or a server the bot isn't in)
        """
        return await self.why_off(guild_id, key) is not None

    async def off_everywhere(self, key: str) -> bool:
        """Whether the bot owner turned this game off for every server"""
        return key in await self.hub.config.disabled()

    async def why_off(self, guild_id: int | None, key: str) -> str | None:
        """What game_off is True for, worded for the player, or None when the game can be played there"""
        if await self.off_everywhere(key):
            return TURNED_OFF
        if guild_id is None:
            game = self.hub.registry.games.get(key)
            return SERVER_ONLY if game is not None and game.opens_in == "server" else None
        return TURNED_OFF if key in await self.hub.config.guild_from_id(guild_id).disabled() else None

    async def why_closed(self, ctx: ActivityContext, key: str) -> str | None:
        """
        Why a logged-in player can't use a game, worded for them, or None when they can: why_off where they are,
        then the game's own "visible" check
        """
        reason = await self.why_off(ctx.guild_id, key)
        if reason:
            return reason
        game = self.hub.registry.games.get(key)
        return NOT_FOR_YOU if game is not None and not await game.visible_to(ctx) else None

    async def game_on(self, ctx: ActivityContext, key: str) -> bool:
        """Whether a game is installed, on where the player is, and not hidden from them"""
        return key in self.hub.registry.games and await self.why_closed(ctx, key) is None

    def private(self, key: str | None) -> bool:
        """Whether a game hides itself from some players with "visible\""""
        game = self.hub.registry.games.get(key)
        return game is not None and game.visible is not None

    async def exchange_code(self, code: str, redirect_uri: str | None = None) -> tuple[str, int] | None:
        if time.monotonic() < self.logins_paused_until:
            return None
        tokens = await self.bot.get_shared_api_tokens("activityhub")
        client_id, secret = str(self.bot.application_id), tokens.get("client_secret", "")
        try:
            return await discord_api.exchange_code(self.http, client_id, secret, code, redirect_uri)
        except discord_api.RateLimited as e:
            self.logins_paused_until = time.monotonic() + e.retry_after
            log.warning("Discord is rate limiting logins, pausing them for %.1f seconds", e.retry_after)
            return None
        except (aiohttp.ClientError, asyncio.TimeoutError, KeyError, ValueError) as e:
            log.error("Discord login exchange failed", exc_info=e)
            return None

    async def locate(self, instance_id: str) -> dict | None:
        return await discord_api.instance_location(self.bot, instance_id)

    async def make_context(self, user_id: int, location: dict, instance_id: str) -> ActivityContext | None:
        """The proven ctx, or None when they aren't a member of the server Discord named"""
        user = self.bot.get_user(user_id) or await self.bot.fetch_user(user_id)
        # A server the bot isn't in (possible with user-installed apps) counts as no server
        guild = self.bot.get_guild(location["guild_id"]) if location["guild_id"] else None
        member = None
        if guild is not None:
            member = guild.get_member(user_id)
            if member is None:
                try:
                    member = await guild.fetch_member(user_id)
                except discord.NotFound as e:
                    log.info("User %s isn't in %s: %s", user_id, guild.id, e)
                    return None
        return ActivityContext(
            author=member or user,
            guild=guild,
            channel_id=location["channel_id"],
            instance_id=instance_id,
            bot=self.bot,
        )
