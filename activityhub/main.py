import asyncio
import logging

from redbot.core import Config, commands
from redbot.core.bot import Red

from .abc import CompositeMetaClass
from .bundled.games import bundled_games
from .bundled.scores import ScoreBoard
from .commands import Commands
from .common.discord_api import drop_entry_point_hook, keep_entry_point
from .common.games import GameRegistry
from .common.payouts import Payouts
from .common.playlog import PlayLog
from .common.server import DEFAULT_HOST, DEFAULT_PORT, HubServer
from .common.sessions import LaunchMemory, SessionStore
from .db.tables import TABLES, Play
from .engine import engine
from .views.launch import LaunchButton

log = logging.getLogger("red.vrt.activityhub")

# Seconds a freed game key waits for its cog to come back from a reload before a refused cog gets it
HANDOVER_DELAY = 10
# How long a data deletion request waits for the play log's database to open
DELETE_WAIT = 60


class ActivityHub(Commands, commands.Cog, metaclass=CompositeMetaClass):
    """
    One Discord Activity, a menu of games.

    Game cogs plug into the menu by themselves. The hub runs the web server, the Discord login and launching.
    """

    __author__ = "Vertyco"
    __version__ = "0.22.0"

    def __init__(self, bot: Red):
        super().__init__()
        self.bot: Red = bot
        self.config = Config.get_conf(self, identifier=117, force_registration=True)
        # browser_url is the hub's own address while players may log in from a normal web browser, and empty otherwise
        self.config.register_global(
            host=DEFAULT_HOST, port=DEFAULT_PORT, look={}, disabled=[], payouts={}, economy_labels=True, browser_url=""
        )
        self.config.register_guild(look={}, disabled=[], payouts={}, economy_labels=True)
        self.config.register_user(look={}, order=[], folders=[], hidden=[], cashed={})
        self.config.register_member(best={}, cashed={})
        self.registry = GameRegistry(self.__version__)
        self.sessions = SessionStore()
        self.launches = LaunchMemory()
        self.scores = ScoreBoard(self.config)
        self.payouts = Payouts(self.config, bot)
        self.playlog = PlayLog()
        # Opens the play log's database once Red is ready. See cog_load
        self.opening: asyncio.Task | None = None
        self.server = HubServer(self)
        # The game cogs cog_load found already loaded, each describing itself in its own task
        self.scans: list[asyncio.Task] = []

    def format_help_for_context(self, ctx: commands.Context):
        helpcmd = super().format_help_for_context(ctx)
        txt = "Version: {}\nAuthor: {}".format(self.__version__, self.__author__)
        return f"{helpcmd}\n\n{txt}"

    async def red_delete_data_for_user(self, *, requester: str, user_id: int):
        await self.config.user_from_id(user_id).clear()
        for guild_id, members in (await self.config.all_members()).items():
            if user_id in members:
                await self.config.member_from_ids(guild_id, user_id).clear()
        await self.server.browser.forget_user(user_id)
        self.sessions.forget_user(user_id)
        self.launches.forget_user(user_id)
        self.playlog.forget_user(user_id)
        if self.playlog.broken:
            # It failed to open, so it never will this load: waiting would only hold up the request
            log.error("The play log's database couldn't open, so user %s's plays couldn't be deleted", user_id)
            return
        try:
            await asyncio.wait_for(self.playlog.ready.wait(), DELETE_WAIT)
        except asyncio.TimeoutError as e:
            log.error("The play log's database isn't open, so user %s's plays couldn't be deleted: %r", user_id, e)
            return
        # A batch already being written may hold their plays, and would land after the delete
        await self.playlog.settle()
        await Play.delete().where(Play.user_id == user_id)

    async def cog_load(self) -> None:
        self.entry_point_hook = keep_entry_point(self.bot)
        self.bot.add_dynamic_items(LaunchButton)
        # In its own task: it waits for Red to be ready, which happens only after every cog has loaded, and the web
        # server must come up whether or not the database opens
        self.opening = asyncio.create_task(self.open_playlog())
        try:
            await self.start_server()
            for game in bundled_games(self.scores, self.payouts):
                await self.registry.add(game, included=True)
            # Last, so a cog added during the server start isn't missed. This cog isn't in bot.cogs yet while it
            # loads, so this sees every other cog that is already loaded. Each game cog describes itself in its own
            # task. Its activityhub_game() may wait on something (even the bot being ready, which happens only after
            # every cog has loaded), and that must never hold up loading this cog or the other games
            self.scans = [
                asyncio.create_task(self.add_game(cog))
                for cog in list(self.bot.cogs.values())
                if hasattr(cog, "activityhub_game")
            ]
        except BaseException:
            # discord.py never calls cog_unload when cog_load fails or is cancelled (at startup Red cancels a load
            # that takes over 30 seconds), so without this the port would stay taken until the bot restarts, and
            # slash syncs would keep going through this copy's hook
            self.opening.cancel()
            drop_entry_point_hook(self.bot, self.entry_point_hook)
            self.bot.remove_dynamic_items(LaunchButton)
            await self.server.stop()
            await self.playlog.close()
            raise

    async def cog_unload(self) -> None:
        for task in self.scans:
            task.cancel()
        self.opening.cancel()
        drop_entry_point_hook(self.bot, self.entry_point_hook)
        self.bot.remove_dynamic_items(LaunchButton)
        # The server first: stopping it ends every open play, which close then writes
        await self.server.stop()
        await self.playlog.close()

    async def open_playlog(self) -> None:
        await self.bot.wait_until_red_ready()
        logging.getLogger("aiosqlite").setLevel(logging.INFO)
        try:
            await engine.register_cog(self, TABLES, trace=True)
            # A migration that fails is only logged, so the table is asked for before anything counts on it
            await Play.count()
        except Exception as e:
            log.error("The play log's database couldn't open, so plays aren't logged", exc_info=e)
            self.playlog.failed()
            return
        self.playlog.opened()

    async def start_server(self) -> None:
        await self.server.stop()
        host, port = await self.config.host(), await self.config.port()
        try:
            await self.server.start(host, port)
        except Exception as e:
            # A saved address that can't be used must never stop the cog from loading, since the command that
            # fixes the address lives in this cog
            log.error("ActivityHub web server could not listen on %s:%s", host, port, exc_info=e)

    async def add_game(self, cog: commands.Cog) -> None:
        # The cog may unload, or be replaced by a reloaded copy, while its activityhub_game() runs
        await self.registry.add(cog, still_loaded=lambda: self.bot.get_cog(cog.qualified_name) is cog)
        if self.bot.get_cog(cog.qualified_name) is not cog:
            # Also drops a refusal recorded for a copy that is gone
            self.registry.remove(cog)

    @commands.Cog.listener()
    async def on_cog_add(self, cog: commands.Cog):
        await self.add_game(cog)
        await self.server.rooms.close_stale(self.registry.games)

    @commands.Cog.listener()
    async def on_cog_remove(self, cog: commands.Cog):
        freed = [game.key for game in self.registry.games.values() if game.cog is cog]
        self.registry.remove(cog)
        # First, so this game's players aren't kept waiting on another cog's activityhub_game() below
        await self.server.rooms.close_stale(self.registry.games)
        if not freed:
            return
        # Red's reload unloads a cog and then loads it again, so the holder gets a moment to come back and keep
        # its key. After that, a loaded cog refused because this one held its key gets the key, without a reload
        await asyncio.sleep(HANDOVER_DELAY)
        for label, key in list(self.registry.clashes.items()):
            # Adding a cog again replaces its refusals, so one this loop already handled is gone by now
            refused = self.registry.failed.get(label)
            if refused is None or key not in freed or key in self.registry.games:
                continue
            if self.bot.get_cog(refused[0].qualified_name) is refused[0]:
                await self.add_game(refused[0])
