"""The live connection: ActivityHub's join, message and leave handlers, and the Free spin button that opens the page at
the wheel. Only exact message shapes count"""

import logging

import discord
from redbot.core.i18n import Translator

from ..abc import MixinMeta
from ..views.play import SpinView
from .catalog import GAMES
from .holdem_table import MESSAGES as HOLDEM_MESSAGES, HoldemTable
from .info import casino_info, me, my_spin
from .perms import can_manage
from .rounds import AllInTable, BlackjackTable
from .table import Closed, Floor

_ = Translator("Vegas", __file__)

log = logging.getLogger("red.vrt.vegas.sockets")

NOT_IN_A_SERVER = 4100
NOT_READY = 4101
# Seconds a press of the Free spin button waits for its page to open, as long as the hub remembers the game it is for
PRESS_WAIT = 120


class Sockets(MixinMeta):
    def floor_for(self, conn) -> Floor:
        """The window's floor, made when its first player arrives"""
        floor = self.floors.get(conn.ctx.instance_id)
        if floor is None:
            floor = Floor(self, conn.room, conn.ctx.guild)
            self.floors[conn.ctx.instance_id] = floor
        elif floor.room is not conn.room:
            # Reloading ActivityHub gives the window a new room, while the floor keeps its running rounds
            floor.room = conn.room
        return floor

    async def hello(self, ctx) -> dict:
        scope = await self.store.scope_for(ctx.guild.id)
        global_mode = await self.store.global_mode()
        return {
            "t": "hello",
            "me": await me(self.store, self.money, scope, ctx.author),
            "casino": await casino_info(self.store, scope),
            "currency": await self.bank.currency(ctx.guild),
            "can_manage": await can_manage(self.bot, ctx.author, global_mode),
            "owner": await self.bot.is_owner(ctx.author),
            "open_spin": self.take_press(ctx.guild.id, ctx.author.id),
        }

    async def join(self, ctx, conn) -> None:
        if ctx.guild is None:
            await conn.send({"t": "notice", "text": _("Open the casino in a server.")})
            await conn.close(NOT_IN_A_SERVER)
            return
        if not self.ready.is_set():
            await conn.send({"t": "notice", "text": _("The casino is still opening. Try again in a moment.")})
            await conn.close(NOT_READY)
            return
        greeting = await self.hello(ctx)
        # No await between this check and the floor's creation, so a floor can't appear once unloading began
        if not self.ready.is_set():
            await conn.send({"t": "notice", "text": _("The casino is still opening. Try again in a moment.")})
            await conn.close(NOT_READY)
            return
        floor = self.floor_for(conn)
        await conn.send(greeting)
        await floor.arrive(conn)

    async def message(self, ctx, conn, data) -> None:
        floor = self.floors.get(ctx.instance_id)
        if not self.ready.is_set() or not isinstance(data, dict) or floor is None or conn not in floor.where:
            return
        try:
            await self.dispatch(floor, conn, data)
        except Closed as e:
            log.debug("Ignored a message to a closing floor: %r", e)

    async def dispatch(self, floor: Floor, conn, data: dict) -> None:
        kind = data.get("t")
        if kind == "enter" and data.get("game") in GAMES:
            await floor.enter(conn, data["game"])
            return
        if kind == "lobby":
            await floor.to_lobby(conn)
            return
        game = floor.where.get(conn)
        if game is None:
            return
        table = floor.table(game)
        if isinstance(table, HoldemTable) and kind in HOLDEM_MESSAGES:
            await table.handle(conn, kind, data)
            return
        solo = isinstance(table, AllInTable)
        if kind == ("pull" if solo else "bet"):
            await table.bet(conn, data)
        elif kind == "go":
            await table.press_go(conn)
        elif kind == "move":
            await table.move(conn, data)
        elif isinstance(table, BlackjackTable) and kind in ("sit", "stand"):
            await (table.sit(conn, data.get("seat")) if kind == "sit" else table.stand(conn))

    async def leave(self, ctx, conn) -> None:
        floor = self.floors.get(ctx.instance_id)
        if floor is None:
            return
        await floor.depart(conn)
        self.floor_done(floor)

    # ---------- The Free spin button ----------

    async def free_spin_view(self, member) -> discord.ui.View | None:
        """A button that opens the free spin's wheel, for other cogs to put on their replies. None unless this member
        has a spin waiting and can open the casino"""
        guild = getattr(member, "guild", None)
        hub = self.bot.get_cog("ActivityHub")
        if guild is None or hub is None or not self.ready.is_set() or await hub.server.game_off(guild.id, "vegas"):
            return None
        spin = await my_spin(self.store, self.money, await self.store.scope_for(guild.id), member)
        if spin is None or not spin["ready"]:
            return None
        view = SpinView()
        # discord.py keeps every view it sends until a restart, but not a stopped one. Presses go to main.py's spin_view
        view.stop()
        return view

    async def press_spin(self, interaction: discord.Interaction, hub) -> None:
        """Opens the casino at the wheel for whoever pressed a Free spin button"""
        now = self.money.clock()
        who = (interaction.guild_id, interaction.user.id)
        self.presses = {key: at for key, at in self.presses.items() if now - at <= PRESS_WAIT}
        # Kept before the launch, since the page can say hello before Discord answers it
        self.presses[who] = now
        # launch must be the first reply to the interaction, and handles its own problems
        if not await hub.launch(interaction, "vegas"):
            self.presses.pop(who, None)
            return
        # A page already in the casino says no new hello, so it is told
        for floor in list(self.floors.values()):
            if floor.guild.id == interaction.guild_id:
                for conn in floor.conns_of(interaction.user.id):
                    await conn.send({"t": "open_spin"})

    def take_press(self, guild_id: int, user_id: int) -> bool:
        """Whether the player opened this page with the Free spin button. Only the first page to ask is told so"""
        at = self.presses.pop((guild_id, user_id), None)
        return at is not None and self.money.clock() - at <= PRESS_WAIT
