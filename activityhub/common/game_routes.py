import asyncio
import json
import logging
import typing as t

from aiohttp import WSMsgType, web

from .files import build_id, file_response, inject_head, is_current, resolve_inside
from .games import Game
from .replies import (
    dumps,
    loads,
    BAD_REQUEST,
    MAX_BODY,
    NO_CACHE,
    NO_SUCH_ACTION,
    NOT_FOR_YOU,
    NOT_INSTALLED,
    PAGE_MISSING,
    SESSION_EXPIRED,
    SOMETHING_WRONG,
    TURNED_OFF,
    discord_id,
    error,
    notice_page,
    read_object,
)
from .sessions import ActivityContext
from .sockets import (
    CLOSE_GOING_AWAY,
    CLOSE_HANDLER_FAILED,
    CLOSE_NO_SOCKET,
    CLOSE_SESSION,
    CLOSE_TOO_MANY,
    CLOSE_TURNED_OFF,
    LIMIT_SECONDS,
    PING,
    PONG,
    READY,
    RESERVED_FIELD,
    Connection,
    echo_reply,
)

if t.TYPE_CHECKING:
    from .server import HubServer

log = logging.getLogger("red.vrt.activityhub.game_routes")

READ_METHODS = ("GET", "HEAD")
AUTH_SECONDS = 5
# Cloudflare drops a WebSocket after 100 seconds of silence
HEARTBEAT_SECONDS = 30
CLOSED_TYPES = (WSMsgType.CLOSE, WSMsgType.CLOSING, WSMsgType.CLOSED, WSMsgType.ERROR)
# Sec-Fetch-Dest of a request that loads a whole page, which for a game means its frame went to that address
PAGE_DESTINATIONS = ("iframe", "document")
# Runs before any of the game's own scripts and lets the menu around the game apply what its player set for every game
# (comfort.js). A game opened on its own has no menu, and a page of another site around it can't be read
DRESS_TAG = "<script>try { parent.activityhubHost?.dress(window); } catch (e) { console.debug(e); }</script>"
# Tells hub.fetch that the hub refused the login, not the game's raw route, so logging in again can fix it
EXPIRED_HEADER = {"X-ActivityHub": "session-expired"}


def is_page_load(request: web.Request) -> bool:
    """Whether the browser is loading this address as a page, not fetching a file for one"""
    destination = request.headers.get("Sec-Fetch-Dest")
    if destination is not None:
        return destination in PAGE_DESTINATIONS
    # Browsers that don't send Sec-Fetch-Dest still ask for HTML first when they load a page
    return request.headers.get("Accept", "").startswith("text/html")


def describe(e: Exception) -> str:
    """An exception in one line, like the last line of its traceback"""
    text = str(e)
    return f"{type(e).__name__}: {text}" if text else type(e).__name__


async def first_message(ws: web.WebSocketResponse) -> dict:
    """The page's first message on a live connection, which carries its session pass. {} when it isn't an object"""
    try:
        msg = await ws.receive(timeout=AUTH_SECONDS)
    except asyncio.TimeoutError as e:
        log.debug("A live connection sent no session in time: %r", e)
        return {}
    if msg.type != WSMsgType.TEXT:
        return {}
    try:
        data = loads(msg.data)
    except (ValueError, RecursionError) as e:
        log.debug("A live connection's first message isn't JSON: %s", e)
        return {}
    return data if isinstance(data, dict) else {}


def session_pass(first: dict) -> str | None:
    session = first.get("session")
    return session if isinstance(session, str) else None


async def pump(conn: Connection, handle: t.Callable[[Connection, t.Any], t.Awaitable[None]]) -> None:
    """
    Hand each message to `handle` until the connection closes. A quiet connection gets a heartbeat, and one that
    doesn't answer it is treated as closed
    """
    pinged = False
    while True:
        try:
            msg = await conn.ws.receive(timeout=HEARTBEAT_SECONDS)
        except asyncio.TimeoutError as e:
            if pinged:
                # Neither the browser's automatic answer to the last ping nor the page's came back: the player
                # is gone (a phone that lost its network), so leave runs
                log.debug("No answer to a heartbeat on %s, closing: %r", conn.label, e)
                conn.closing = CLOSE_GOING_AWAY
                return
            # The receive timeout is the heartbeat timer: nothing arrived, so send something. Browsers answer
            # protocol pings by themselves, and sdk.js answers the JSON ping, which also keeps proxies happy
            log.debug("No message in %s seconds, sending a heartbeat: %r", HEARTBEAT_SECONDS, e)
            pinged = True
            await conn.write(conn.ws.ping())
            await conn.send(PING)
            continue
        pinged = False
        if msg.type in CLOSED_TYPES:
            return
        if not conn.inbox.take(len(msg.data or "")):
            log.warning(
                "Closed a live connection to %s: player %s sent more than the hub allows over %s seconds",
                conn.label,
                conn.ctx.author.id,
                LIMIT_SECONDS,
            )
            await conn.end(CLOSE_TOO_MANY)
            return
        if msg.type == WSMsgType.PING:
            await conn.write(conn.ws.pong(msg.data))
        elif msg.type == WSMsgType.TEXT:
            await deliver(conn, msg.data, handle)


async def deliver(conn: Connection, text: str, handle: t.Callable[[Connection, t.Any], t.Awaitable[None]]) -> None:
    """Answer the hub's own messages here, and hand everything else to `handle`"""
    try:
        data = loads(text)
    except (ValueError, RecursionError) as e:
        log.debug("Ignored a message that isn't JSON on %s: %s", conn.label, e)
        return
    if data == PONG:
        # The page's answer to a heartbeat. Arriving at all was its whole job
        return
    reply = echo_reply(data)
    if reply is not None:
        # Behind the messages already queued to this player, so the time it measures is the time they feel
        conn.queue_text(reply)
        return
    await handle(conn, data)


class GameRoutes:
    """Everything under /games/<key>/: the page, its files, actions, raw routes and the live connection"""

    def __init__(self, server: "HubServer"):
        self.server = server
        self.hub = server.hub

    def register(self, app: web.Application) -> None:
        # Games come and go while the server runs, and aiohttp freezes its route list once it starts,
        # so one catch-all route hands each request to whichever game owns the key
        app.router.add_route("*", "/games/{key}/{tail:.*}", self.dispatch)

    async def dispatch(self, request: web.Request) -> web.StreamResponse:
        game = self.hub.registry.games.get(request.match_info["key"])
        tail = request.match_info["tail"]
        if game is None:
            # The menu can still list a game whose cog was just unloaded, so its frame gets a way back.
            # So does a frame that reloads after the cog unloads, on any address under the game
            if request.method in READ_METHODS and (not tail or is_page_load(request)):
                return self.notice(NOT_INSTALLED, 404)
            raise web.HTTPNotFound()
        head, rest = tail.split("/", 1) if "/" in tail else (tail, "")
        if not head:
            return await self.page(request, game)
        if head == "api":
            return await self.action(request, game, rest)
        if head == "ws":
            return await self.socket(request, game)
        if head == "raw":
            return await self.raw(request, game, rest)
        # Anything else is a build code in front of a file's path
        return await self.file(request, game, rest, head)

    def importmap_tag(self, game: Game | None) -> str:
        """
        The names a page can import: the helper, and for the included games the shared frame they use, which isn't
        part of the API yet. No page reaches the menu's other files
        """
        hub_root = f"/hub/{self.server.hub_build()}/"
        imports = {"activityhub": f"{hub_root}sdk.js"}
        if game is not None and game.included:
            imports["activityhub/arcade.js"] = f"{hub_root}arcade.js"
        return f'<script type="importmap">{json.dumps({"imports": imports})}</script>'

    def notice(self, message: str, status: int) -> web.Response:
        text = inject_head(notice_page(message), self.importmap_tag(None))
        return web.Response(text=text, content_type="text/html", status=status, headers=NO_CACHE)

    async def something_wrong(self, ctx: ActivityContext | None, reason: str) -> web.Response:
        """The "Something went wrong." reply, plus the reason for the bot owner, who is usually the one testing"""
        if ctx is None or not await self.hub.bot.is_owner(ctx.author):
            return error(SOMETHING_WRONG, 500)
        note = f"Only you see this, as the bot owner: {reason.rstrip('.')}. The bot's log has the full error."
        return error(f"{SOMETHING_WRONG} ({note})", 500)

    async def page(self, request: web.Request, game: Game) -> web.Response:
        if request.method not in READ_METHODS:
            raise web.HTTPMethodNotAllowed(request.method, READ_METHODS)
        reason = await self.turned_off_here(request, game)
        if reason:
            return self.notice(reason, 403)
        if await self.belongs_in_menu(request):
            raise web.HTTPFound(f"/?game={game.key}", headers=NO_CACHE)
        try:
            html = (game.web_dir / "index.html").read_text(encoding="utf-8")
            # A big game folder takes a while to fingerprint, so it runs off the bot's worker
            build = await asyncio.to_thread(build_id, game.web_dir)
        except (OSError, UnicodeDecodeError) as e:
            # A bundler rebuilding the page can leave index.html missing or half written for a moment.
            # The notice page keeps the frame's button back to the menu, which aiohttp's own 500 page wouldn't
            log.error("Couldn't read index.html of %s", game.key, exc_info=e)
            return self.notice(SOMETHING_WRONG, 500)
        tags = f'<base href="/games/{game.key}/{build}/" />{self.importmap_tag(game)}{DRESS_TAG}'
        return web.Response(text=inject_head(html, tags), content_type="text/html", headers=NO_CACHE)

    async def turned_off_here(self, request: web.Request, game: Game) -> str | None:
        # A page load carries no session, so this can only trust the address's guild_id. It is a courtesy:
        # the real locks are on actions, raw routes and the live connection, which use the proven server. With no
        # player to ask a game's "visible" about, the page and its files load for anyone who has the address
        guild_id = discord_id(request.query.get("guild_id"))
        if guild_id is not None:
            return await self.server.why_off(guild_id, game.key)
        return TURNED_OFF if await self.server.off_everywhere(game.key) else None

    async def belongs_in_menu(self, request: web.Request) -> bool:
        """
        Whether a game's own address was opened in a normal web browser that could log in. The menu page has the
        login, and opens the game in its frame. Discord's phone apps open pages the same way, but with a frame_id
        """
        alone = request.headers.get("Sec-Fetch-Dest") == "document" and "frame_id" not in request.query
        return alone and bool(await self.hub.config.browser_url())

    async def file(self, request: web.Request, game: Game, path: str, build: str) -> web.StreamResponse:
        if request.method not in READ_METHODS:
            raise web.HTTPMethodNotAllowed(request.method, READ_METHODS)
        target = resolve_inside(game.web_dir, path)
        if target is not None and target == (game.web_dir / "index.html").resolve():
            # A link or reload to index.html itself gets the page with the hub's tags, so the helper still loads
            return await self.page(request, game)
        if target is not None:
            return file_response(target, lasting=is_current(game.web_dir, build))
        if not is_page_load(request):
            raise web.HTTPNotFound()
        # The game frame itself went to an address that isn't there. A bare 404 would leave the player stuck in it
        log.warning(
            "%s: the game frame went to %r, which isn't a file in web_dir. "
            'Is it an href="#" link, a single-page app router path, or a typo?',
            game.key,
            request.path,
        )
        return self.notice(PAGE_MISSING, 404)

    async def action(self, request: web.Request, game: Game, name: str) -> web.Response:
        if request.method != "POST":
            raise web.HTTPMethodNotAllowed(request.method, ["POST"])
        ctx = self.server.request_context(request)
        if ctx is None:
            return error(SESSION_EXPIRED, 401)
        reason = await self.server.why_closed(ctx, game.key)
        if reason:
            return error(reason, 403)
        ctx = await game.context(ctx)
        handler = game.actions.get(name)
        if handler is None:
            return error(NO_SUCH_ACTION.format(name=name), 404)
        data = await read_object(request)
        if data is None:
            return error(BAD_REQUEST, 400)
        try:
            result = await handler(ctx, data)
        except Exception as e:
            log.error("Action %s.%s failed", game.key, name, exc_info=e)
            return await self.something_wrong(ctx, describe(e))
        return await self.reply(ctx, game, name, result)

    async def reply(self, ctx: ActivityContext, game: Game, name: str, result: t.Any) -> web.Response:
        """Turn what an action handler returned into the page's reply"""
        if result is None:
            result = {}
        if not isinstance(result, dict):
            kind = type(result).__name__
            log.error("Action %s.%s returned %s instead of a dict", game.key, name, kind)
            return await self.something_wrong(ctx, f"returned {kind} instead of a dict")
        if RESERVED_FIELD in result:
            # Kept for the hub's own fields in replies, like the live messages' field of the same name, so a later
            # version can add them without clashing with a game's
            log.error("Action %s.%s returned the reserved field %r", game.key, name, RESERVED_FIELD)
            return await self.something_wrong(ctx, f"returned the reserved field {RESERVED_FIELD!r}")
        message = result.get("error")
        if isinstance(message, str) and message.strip():
            return error(message, 400)
        if message is not None:
            # The player would see a Python repr, or an error with no words. {"error": None} is no error
            problem = "an empty error" if isinstance(message, str) else "an error that isn't text"
            log.error("Action %s.%s returned %s: %r", game.key, name, problem, message)
            return await self.something_wrong(ctx, f"returned {problem}: {message!r}")
        try:
            return web.json_response(result, dumps=dumps)
        except (TypeError, ValueError) as e:
            log.error("Action %s.%s returned something that isn't JSON", game.key, name, exc_info=e)
            return await self.something_wrong(ctx, f"returned something that isn't JSON: {e}")

    async def raw(self, request: web.Request, game: Game, path: str) -> web.StreamResponse:
        handler = game.routes.get((request.method, path.strip("/")))
        if handler is None:
            raise web.HTTPNotFound()
        ctx = self.server.request_context(request)
        if ctx is None and request.headers.get("Authorization", "").startswith("Bearer "):
            # The page sent a login the hub no longer knows: a bot restart, an ActivityHub reload, or 12 hours
            # passed. hub.fetch logs in again and retries, so a handler only sees ctx=None for requests with no
            # login at all
            return web.json_response({"error": SESSION_EXPIRED}, status=401, headers=EXPIRED_HEADER)
        if ctx is not None:
            reason = await self.server.why_closed(ctx, game.key)
        elif game.visible is not None:
            # Nobody to ask the game's "visible" about, so a game that hides itself takes no request without a login
            reason = NOT_FOR_YOU
        else:
            # No login means no proven server, so only the bot owner's switch for every server applies
            reason = TURNED_OFF if await self.server.off_everywhere(game.key) else None
        if reason:
            return error(reason, 403)
        if ctx is not None:
            ctx = await game.context(ctx)
        try:
            response = await handler(ctx, request)
        except web.HTTPException:
            # aiohttp handlers send ready-made responses (redirects, 403s) by raising them
            raise
        except Exception as e:
            log.error("Raw route %s %s of %s failed", request.method, path, game.key, exc_info=e)
            return await self.something_wrong(ctx, describe(e))
        if not isinstance(response, web.StreamResponse):
            log.error("Raw route %s %s of %s returned %r, not a response", request.method, path, game.key, response)
            return await self.something_wrong(ctx, f"returned {type(response).__name__}, not a response")
        return response

    async def socket(self, request: web.Request, game: Game) -> web.StreamResponse:
        if not game.socket:
            return await self.refuse_socket(request, game)
        # Pings are answered in pump, which also needs to see the browser's pongs to notice a player who vanished
        ws = web.WebSocketResponse(max_msg_size=MAX_BODY, autoping=False)
        await ws.prepare(request)
        first = await first_message(ws)
        ctx = self.server.context_for(session_pass(first), request)
        if ctx is None:
            await ws.close(code=CLOSE_SESSION, message=b"Session missing or expired")
            return ws
        reason = await self.server.why_closed(ctx, game.key)
        if reason:
            await ws.close(code=CLOSE_TURNED_OFF, message=reason.encode())
            return ws
        conn = Connection(ws, await game.context(ctx), game)
        conn.follow = self.server.presence.follow_target(ctx, first.get("follow"))
        # Ready goes out before join, so nothing join sends can reach the page ahead of it
        await conn.send(READY)
        self.server.rooms.add(conn)
        try:
            late_code = await self.late_close_code(conn)
            if late_code is not None:
                await conn.close_after_sends(late_code)
            elif await self.run_handler(conn, "join"):
                await pump(conn, self.game_message)
                # Out of the room before leave runs, so a leave that finds no peers knows it was the last one
                self.server.rooms.discard(conn)
                await self.run_handler(conn, "leave")
        finally:
            self.server.rooms.discard(conn)
            if not ws.closed:
                await conn.end(conn.closing or 1000)
        return ws

    async def refuse_socket(self, request: web.Request, game: Game) -> web.WebSocketResponse:
        """
        Answer a live connection to a game that has no "socket" with close code 4004.
        Refusing the upgrade would reach the page only as 1006, which looks like a network problem
        """
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        # Only after the upgrade, so a plain request to this address isn't reported as a live connection
        log.warning('%s: the page opened a live connection, but activityhub_game() has no "socket"', game.key)
        await ws.close(code=CLOSE_NO_SOCKET, message=b"This game has no live connection")
        return ws

    async def late_close_code(self, conn: Connection) -> int | None:
        """
        Why a connection that just joined its room must close: the game was unloaded, turned off or hidden from the
        player while it waited. Closing sweeps only reach connections already in a room, so the room is checked again
        after joining it
        """
        if self.hub.registry.games.get(conn.game.key) is not conn.game:
            return CLOSE_GOING_AWAY
        if await self.server.why_closed(conn.ctx, conn.game.key):
            return CLOSE_TURNED_OFF
        return None

    async def run_handler(self, conn: Connection, event: str) -> bool:
        """Call the game's join or leave handler. A raising join closes the connection with 1011"""
        handler = conn.game.socket.get(event)
        if handler is None:
            return True
        try:
            await handler(conn.ctx, conn)
        except Exception as e:
            log.error("Live connection %s handler of %s failed", event, conn.game.key, exc_info=e)
            if event == "join":
                # After what join sent before it raised, like the reason it refused the player
                await conn.close_after_sends(CLOSE_HANDLER_FAILED)
            return False
        return True

    async def game_message(self, conn: Connection, data: t.Any) -> None:
        handler = conn.game.socket.get("message")
        if handler is None:
            return
        try:
            await handler(conn.ctx, conn, data)
        except Exception as e:
            log.error("Live connection message handler of %s failed", conn.game.key, exc_info=e)
