import asyncio
import json
import logging
import time
import typing as t

import discord
from aiohttp import web

from . import economy
from .files import file_response, inject_head, is_current, resolve_inside
from .game_routes import first_message, pump, session_pass
from .games import Game
from .looks import BUILTIN_LOOK, SettingsError, apply_look_change, effective_look
from .menu import (
    HOME,
    allowed_tabs,
    check_home,
    check_labels,
    games_json,
    home_games,
    merge_disabled,
    ordered_games,
    player_json,
    read_home,
)
from .playstats import Period, read_query, scope_for, stats_json
from .replies import (
    BAD_REQUEST,
    INSTANCE_FAILED,
    LOG_UNAVAILABLE,
    LOGIN_FAILED,
    MAX_BODY,
    NO_CACHE,
    NOT_ALLOWED,
    NOT_IN_SERVER,
    NOT_SET_UP,
    NOT_YOUR_STATS,
    NOTHING_TO_SAVE,
    SESSION_EXPIRED,
    error,
    read_object,
)
from .sessions import ActivityContext
from .sockets import CLOSE_SESSION, READY, Connection

if t.TYPE_CHECKING:
    from .server import HubServer

log = logging.getLogger("red.vrt.activityhub.hub_routes")

# How many characters of Discord's error text the log keeps when a login left scopes out. The page sends that
# text, so a page can't fill the log with it
REASON_LIMIT = 200


def switch_list(games: t.Iterable[Game], off: t.Collection[str]) -> list[dict]:
    """An on/off switch for each game, in the menu's alphabetical order"""
    return [{"key": game.key, "name": game.name, "on": game.key not in off} for game in ordered_games(games)]


class HubRoutes:
    """The menu page, the hub's own files, and the /hub/api requests"""

    def __init__(self, server: "HubServer"):
        self.server = server
        self.hub = server.hub
        self.bot = server.bot

    def register(self, app: web.Application) -> None:
        # The API routes go first, since /hub/{build}/{path} would also match them
        app.router.add_get("/hub/api/config", self.config)
        app.router.add_post("/hub/api/token", self.token)
        app.router.add_get("/hub/api/menu", self.menu_state)
        app.router.add_post("/hub/api/settings", self.settings)
        app.router.add_post("/hub/api/home", self.save_home)
        app.router.add_get("/hub/api/stats", self.stats)
        app.router.add_get("/hub/api/ping", self.ping)
        app.router.add_get("/hub/ws", self.menu_link)
        app.router.add_get("/hub/{build}/{path:.+}", self.hub_file)
        app.router.add_get("/", self.menu_page)

    async def menu_page(self, request: web.Request) -> web.Response:
        """
        The menu, with the login settings written in so the page doesn't wait on a request for them, and the game a
        launch button asked for, so the page loads that game during the login instead of showing the menu first
        """
        html = (self.server.web_dir / "index.html").read_text(encoding="utf-8")
        # Escaping "<" keeps the JSON from closing the script tag early
        launch = await self.expected_launch(request.query.get("instance_id"))
        browser = await self.server.browser.page_config(request)
        config = json.dumps({**self.client_config(), "launch": launch, **browser}).replace("<", "\\u003c")
        # The mark hides the menu from the very first frame (menu.css)
        mark = " data-launch" if launch else ""
        tags = (
            f'<base href="/hub/{self.server.hub_build()}/" />'
            f'<script type="application/json" id="hub-config"{mark}>{config}</script>'
        )
        return web.Response(text=inject_head(html, tags), content_type="text/html", headers=NO_CACHE)

    async def expected_launch(self, instance_id: str | None) -> dict | None:
        """
        The menu's entry for the game this window was opened for. A launch only has a window once its presser passed
        the game's "visible" check (UserCommands.launch). Nobody is logged in yet, so the login still decides
        """
        key = self.hub.launches.expected(instance_id) if instance_id else None
        game = self.hub.registry.games.get(key)
        if game is None:
            return None
        return (await asyncio.to_thread(games_json, [game]))[0]

    async def hub_file(self, request: web.Request) -> web.StreamResponse:
        # Any build code is accepted: it only exists so caches see a new address when files change. Only the
        # newest one marks the file as safe to keep, since an older page may ask for a file that has changed since
        web_dir = self.server.web_dir
        target = resolve_inside(web_dir, request.match_info["path"])
        if target is None:
            raise web.HTTPNotFound()
        return file_response(target, lasting=is_current(web_dir, request.match_info["build"]))

    def client_config(self) -> dict:
        scopes = ["identify"] + [scope for scope in self.hub.registry.scopes() if scope != "identify"]
        return {"client_id": str(self.bot.application_id), "scopes": scopes}

    async def config(self, request: web.Request) -> web.Response:
        return web.json_response(self.client_config())

    async def ping(self, request: web.Request) -> web.Response:
        # The host tells the setup check which address Discord's URL mapping points at
        return web.json_response({"application_id": str(self.bot.application_id), "host": request.host})

    async def menu_link(self, request: web.Request) -> web.WebSocketResponse:
        """The menu's live connection for the whole session: where its player is, and who else is in the window"""
        ws = web.WebSocketResponse(max_msg_size=MAX_BODY, autoping=False)
        await ws.prepare(request)
        ctx = self.server.context_for(session_pass(await first_message(ws)), request)
        if ctx is None:
            await ws.close(code=CLOSE_SESSION, message=b"Session missing or expired")
            return ws
        conn = Connection(ws, ctx, None)
        await conn.send(READY)
        presence = self.server.presence
        await presence.connect(conn)
        try:
            await pump(conn, self.menu_message)
        finally:
            presence.disconnect(conn)
            if not ws.closed:
                await conn.end(conn.closing or 1000)
        return ws

    async def menu_message(self, conn: Connection, data: t.Any) -> None:
        try:
            await self.server.presence.update(conn, data)
        except Exception as e:
            log.error("Live connection message handler of %s failed", conn.label, exc_info=e)

    async def token(self, request: web.Request) -> web.Response:
        body = await read_object(request) or {}
        code, instance_id = body.get("code"), body.get("instance_id")
        if not isinstance(code, str) or not isinstance(instance_id, str):
            return error(BAD_REQUEST, 400)
        if not (await self.bot.get_shared_api_tokens("activityhub")).get("client_secret"):
            return error(NOT_SET_UP, 503)
        # The instance lookup only needs the bot's own token, so it runs alongside the login
        login, location = await asyncio.gather(self.server.exchange_code(code), self.server.locate(instance_id))
        if login is None:
            return error(LOGIN_FAILED, 401)
        access_token, user_id = login
        # Failing here instead of treating the player as in a DM keeps turned-off games off.
        # The user must be one of the instance's participants, so a client can't borrow another instance's id
        if location is None:
            return error(INSTANCE_FAILED, 502)
        if str(user_id) not in location["users"]:
            log.info("User %s isn't in activity instance %s", user_id, instance_id)
            return error(INSTANCE_FAILED, 502)
        try:
            ctx = await self.server.make_context(user_id, location, instance_id)
        except discord.HTTPException as e:
            log.error("Couldn't look up Discord user %s", user_id, exc_info=e)
            return error(LOGIN_FAILED, 502)
        if ctx is None:
            return error(NOT_IN_SERVER, 403)
        self.log_dropped(user_id, body.get("dropped"))
        session = self.hub.sessions.create(ctx)
        # The menu comes back with the login, which saves the page a second request before it can show anything
        return web.json_response(
            {
                "session": session,
                "access_token": access_token,
                "player": player_json(ctx),
                "menu": await self.full_state(ctx),
            }
        )

    def log_dropped(self, user_id: int, dropped: t.Any) -> None:
        """
        Log the extra scopes Discord refused at this player's login, and the games that ask for each. Only the page
        says what it left out, so only scopes an installed game asks for are named
        """
        if not isinstance(dropped, dict) or not isinstance(dropped.get("scopes"), list):
            return
        asked = set(self.hub.registry.scopes())
        games = list(self.hub.registry.games.values())
        named = [
            f"{scope} (asked for by {', '.join(sorted(game.key for game in games if scope in game.scopes))})"
            for scope in dict.fromkeys(item for item in dropped["scopes"] if isinstance(item, str))
            if scope in asked
        ]
        if not named:
            return
        reason = dropped.get("reason")
        log.warning(
            "Discord refused a login that asked for extra permissions, so player %s logged in with identify only. "
            "Games still open, but hub.discord calls that need these fail: %s. Discord said: %r",
            user_id,
            "; ".join(named),
            reason[:REASON_LIMIT] if isinstance(reason, str) else None,
        )

    async def menu_state(self, request: web.Request) -> web.Response:
        if "Authorization" not in request.headers:
            return web.json_response(await self.preview_state())
        ctx = self.server.request_context(request)
        if ctx is None:
            return error(SESSION_EXPIRED, 401)
        # The menu's badge refresh after a game asks with launch=skip, so a remembered launch waits for a real load
        if request.query.get("launch") == "skip":
            return web.json_response(await self.player_state(ctx))
        return web.json_response(await self.full_state(ctx))

    async def full_state(self, ctx: ActivityContext) -> dict:
        """What the menu shows a logged-in player, including a game to open right away"""
        state = await self.player_state(ctx)
        state["launch"] = await self.take_launch(ctx)
        return state

    async def preview_state(self) -> dict:
        """What the menu shows outside Discord: every game that doesn't hide itself, the owner's look, no settings"""
        global_look = await self.hub.config.look()
        # Nobody is logged in to ask a game's "visible" about, so a game that has one is left out
        shown = [game for game in await self.allowed_games() if game.visible is None]
        # Fingerprinting walks every file of every game, which can be thousands, so it runs off the bot's worker
        games = await asyncio.to_thread(games_json, ordered_games(shown))
        return {
            "player": None,
            "games": games,
            "look": effective_look(global_look),
            "looks": {"builtin": BUILTIN_LOOK, "global": global_look, "guild": {}, "user": {}},
            "home": {part: [] for part in HOME},
            "tabs": [],
            "switches": [],
            "globalSwitches": [],
            "economyLabels": None,
            "launch": None,
            "version": self.hub.registry.hub_version,
        }

    async def player_state(self, ctx: ActivityContext) -> dict:
        disabled = await self.hub.config.guild(ctx.guild).disabled() if ctx.guild else []
        blocked = await self.hub.config.disabled()
        # A game hidden from this player has no card and no switch in either settings tab
        seen = await self.seen_games(ctx)
        installed = [game for game in seen if game.key not in blocked]
        looks = await self.player_looks(ctx)
        tabs = await self.player_tabs(ctx)
        shown = ordered_games(game for game in installed if game.key not in disabled)
        # Off the bot's worker, like the preview's
        games = await asyncio.to_thread(games_json, shown, await self.economy_lines(ctx, shown))
        return {
            "player": player_json(ctx),
            "games": games,
            "look": effective_look(looks["global"], looks["guild"], looks["user"]),
            "looks": looks,
            # How this player arranged them, which the page puts together. Hidden games stay in "games", so people lists
            # can name them and Join still opens them. Games in it that aren't listed here keep their places
            "home": await self.home(ctx),
            "tabs": tabs,
            "switches": switch_list(installed, disabled) if "server" in tabs else [],
            "globalSwitches": switch_list(seen, blocked) if "defaults" in tabs else [],
            "economyLabels": await self.labels_switch(ctx, tabs),
            "launch": None,
            "version": self.hub.registry.hub_version,
        }

    async def home(self, ctx: ActivityContext) -> dict:
        """How this player arranged their menu"""
        saved = self.hub.config.user(ctx.author)
        return read_home({part: await saved.get_attr(part)() for part in HOME})

    async def seen_games(self, ctx: ActivityContext) -> list[Game]:
        """Installed games that don't hide themselves from this player, with every game's "visible" asked at once"""
        games = list(self.hub.registry.games.values())
        answers = await asyncio.gather(*(game.visible_to(ctx) for game in games))
        return [game for game, seen in zip(games, answers, strict=True) if seen]

    async def labels_switch(self, ctx: ActivityContext, tabs: list[str]) -> dict | None:
        """The currency labels switch and the tab holding it, or None when this player has no such tab"""
        tab = "defaults" if await self.hub.payouts.bank.is_global() else "server"
        if tab not in tabs:
            return None
        # The switch is saved where the payouts are: once for every server when they share one balance
        return {"tab": tab, "on": await (await self.hub.payouts.group(ctx.guild)).economy_labels()}

    async def economy_lines(self, ctx: ActivityContext, games: list[Game]) -> dict[str, str | None]:
        """
        Each shown game's currency line for this player. None outside a server, since a server's bank is what it
        ties into
        """
        if ctx.guild is None or not await (await self.hub.payouts.group(ctx.guild)).economy_labels():
            return {}
        return await economy.lines(games, ctx)

    async def allowed_games(self) -> list[Game]:
        """Installed games the bot owner hasn't turned off everywhere"""
        blocked = await self.hub.config.disabled()
        return [game for game in self.hub.registry.games.values() if game.key not in blocked]

    async def player_looks(self, ctx: ActivityContext) -> dict:
        config = self.hub.config
        return {
            "builtin": BUILTIN_LOOK,
            "global": await config.look(),
            "guild": await config.guild(ctx.guild).look() if ctx.guild else {},
            "user": await config.user(ctx.author).look(),
        }

    async def player_tabs(self, ctx: ActivityContext) -> list[str]:
        return allowed_tabs(await ctx.is_admin(), await self.bot.is_owner(ctx.author))

    async def take_launch(self, ctx: ActivityContext) -> str | None:
        key = self.hub.launches.take(ctx.author.id)
        if key is None or key not in self.hub.registry.games:
            return None
        if await self.server.why_closed(ctx, key):
            return None
        return key

    async def settings(self, request: web.Request) -> web.Response:
        ctx = self.server.request_context(request)
        if ctx is None:
            return error(SESSION_EXPIRED, 401)
        body = await read_object(request)
        if body is None:
            return error(BAD_REQUEST, 400)
        # Checked on every save: a hidden tab in the page is not the only lock
        tab = body.get("tab")
        if not isinstance(tab, str) or tab not in await self.player_tabs(ctx):
            return error(NOT_ALLOWED, 403)
        if tab == "stats":
            return error(NOTHING_TO_SAVE, 400)
        try:
            await self.save_tab(ctx, tab, body)
        except SettingsError as e:
            log.debug("Refused a %s settings save: %s", tab, e)
            return error(str(e), 400)
        return web.json_response(await self.player_state(ctx))

    async def save_tab(self, ctx: ActivityContext, tab: str, body: dict) -> None:
        config = self.hub.config
        if tab == "look":
            group = config.user(ctx.author)
            # A missing look keeps its saved value
            look = await group.look()
            if "look" in body:
                look = apply_look_change(look, body["look"], player=True)
            await group.look.set(look)
        elif tab == "server":
            await self.save_server(ctx, body)
        elif tab == "defaults":
            await self.save_defaults(ctx, body)

    async def save_home(self, request: web.Request) -> web.Response:
        """
        Save how a player arranged their menu. The page sends the arrangement it started from ("was") along with the new
        one. When another device of theirs saved in between, nothing is saved: the page gets the newest one back and
        makes its change on that, so no device undoes what another one did
        """
        ctx = self.server.request_context(request)
        if ctx is None:
            return error(SESSION_EXPIRED, 401)
        body = await read_object(request)
        if body is None:
            return error(BAD_REQUEST, 400)
        seen = {game.key for game in await self.seen_games(ctx)}
        group = self.hub.config.user(ctx.author)
        # Two devices that save at the same moment go one after the other
        async with group.get_lock():
            saved = await self.home(ctx)
            if body.get("was") != saved:
                return web.json_response({"saved": False, "home": saved})
            # Games that are off, or whose cog isn't loaded right now, are known from the last save. A game that hides
            # itself from this player isn't known, so nobody can find out that it exists by naming it
            try:
                home = check_home(body.get("home"), seen | home_games(saved))
            except SettingsError as e:
                log.debug("Refused a menu arrangement: %s", e)
                return error(str(e), 400)
            for part, value in home.items():
                await group.get_attr(part).set(value)
        return web.json_response({"saved": True, "home": home})

    async def save_defaults(self, ctx: ActivityContext, body: dict) -> None:
        """Save the owner's defaults tab. A missing look, disabled or economyLabels key keeps its saved value"""
        config = self.hub.config
        look, disabled, labels = await config.look(), await config.disabled(), await config.economy_labels()
        if "look" in body:
            look = apply_look_change(look, body["look"])
        if "disabled" in body:
            # Games hidden from the owner have no switch, so they count as uninstalled and keep the saved choice
            seen = [game.key for game in await self.seen_games(ctx)]
            disabled = merge_disabled(disabled, body["disabled"], seen)
        # The switch is only here when every server shares one balance
        if await self.hub.payouts.bank.is_global():
            labels = check_labels(body, labels)
        await config.look.set(look)
        await config.disabled.set(disabled)
        await config.economy_labels.set(labels)
        await self.server.rooms.close_games(disabled)

    async def save_server(self, ctx: ActivityContext, body: dict) -> None:
        """Save the server tab. A missing look, disabled or economyLabels key keeps its saved value"""
        guild = ctx.guild
        group = self.hub.config.guild(guild)
        look, disabled, labels = await group.look(), await group.disabled(), await group.economy_labels()
        # Check every part before saving any, so a bad part can't leave a half-saved change
        if "look" in body:
            look = apply_look_change(look, body["look"])
        if "disabled" in body:
            # Games the owner turned off, or that are hidden from this admin, have no switch, so they count as
            # uninstalled and keep this server's choice
            blocked = await self.hub.config.disabled()
            allowed = [game.key for game in await self.seen_games(ctx) if game.key not in blocked]
            disabled = merge_disabled(disabled, body["disabled"], allowed)
        # With a global bank the switch is the owner's, in the defaults tab
        if not await self.hub.payouts.bank.is_global():
            labels = check_labels(body, labels)
        await group.look.set(look)
        await group.disabled.set(disabled)
        await group.economy_labels.set(labels)
        await self.server.rooms.close_off(guild.id, disabled)

    async def stats(self, request: web.Request) -> web.Response:
        """The Stats tab's numbers. Checked on every request, like settings saves"""
        ctx = self.server.request_context(request)
        if ctx is None:
            return error(SESSION_EXPIRED, 401)
        asked = read_query(request.query)
        if asked is None:
            return error(BAD_REQUEST, 400)
        is_owner = await self.bot.is_owner(ctx.author)
        scope = scope_for(asked.server, ctx.guild_id, is_owner, await ctx.is_admin())
        if scope is None:
            return error(NOT_YOUR_STATS, 403)
        if not self.hub.playlog.ready.is_set():
            return error(LOG_UNAVAILABLE, 503)
        period = Period.make(asked.days, asked.offset, time.time())
        names = {key: game.name for key, game in self.hub.registry.games.items()}
        return web.json_response(await stats_json(scope, period, names, self.guild_name, is_owner))

    def guild_name(self, guild_id: int) -> str | None:
        guild = self.bot.get_guild(guild_id)
        return guild.name if guild else None
