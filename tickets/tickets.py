import asyncio
import datetime
import logging
import typing as t
from time import perf_counter

import discord
import orjson
from discord.ext import tasks
from redbot.core import Config, commands
from redbot.core.bot import Red
from redbot.core.data_manager import cog_data_path
from redbot.core.i18n import Translator, cog_i18n

from .abc import CompositeMetaClass
from .commands import TicketCommands
from .common.analytics import (
    record_staff_message,
    record_ticket_claimed,
    record_user_message,
)
from .common.functions import Functions
from .common.models import DB, GuildSettings, migrate_from_old_config, prune_old_events, run_migrations
from .common.utils import (
    close_ticket,
    find_members,
    get_ticket_owner,
    prune_invalid_tickets,
    record_response_time,
    ticket_owner_hastyped,
    update_active_overview,
    write_file_atomic,
)
from .common.views import CloseView, LogView, PanelView

log = logging.getLogger("red.vrt.tickets")
_ = Translator("Tickets", __file__)


# redgettext -D tickets.py commands/base.py commands/admin.py common/views.py common/menu.py common/utils.py
@cog_i18n(_)
class Tickets(TicketCommands, Functions, commands.Cog, metaclass=CompositeMetaClass):
    """
    Support ticket system with multi-panel functionality
    """

    __author__ = "[vertyco](https://github.com/vertyco/vrt-cogs)"
    __version__ = "3.9.5"

    def format_help_for_context(self, ctx):
        helpcmd = super().format_help_for_context(ctx)
        info = f"{helpcmd}\nCog Version: {self.__version__}\nAuthor: {self.__author__}\n"
        return info

    async def red_delete_data_for_user(self, *, requester, user_id: int):
        """Remove the user from new-ticket ping opt-ins"""
        changed = False
        for conf in self.db.configs.values():
            if user_id in conf.ping_optins:
                conf.ping_optins.remove(user_id)
                changed = True
        if changed:
            await self.save()

    def __init__(self, bot: Red):
        self.bot: Red = bot
        self.config = Config.get_conf(self, 117117, force_registration=True)
        self.config.register_global(db={})

        # Pydantic DB, saved to its own file instead of Red Config so a save skips Config's deep copy
        self.db: DB = DB()
        self.db_file = cog_data_path(self) / "db.json"
        self.last_prune: float | None = None
        self.db_loaded: bool = False  # Never write before load, or an empty DB would replace the saved one
        self.saving: bool = False
        self.initialized: bool = False

        # Debounced save state
        self.save_dirty: bool = False
        self.save_task: asyncio.Task | None = None
        self.save_debounce_seconds: float = 5.0

        # Cache
        self.valid = []  # Valid ticket channels
        self.views = []  # Saved views to end on reload
        self.view_cache: t.Dict[int, t.List[discord.ui.View]] = {}  # Saved views to end on reload
        self.initializing = False
        self.closing_channels: set[int] = set()  # Channels currently being closed (to avoid race conditions)

        self.auto_close.start()

    async def save(self) -> None:
        """Mark the DB dirty; flush is debounced via a background task.

        Callers can keep `await self.save()` semantics; the awaited coroutine
        only schedules a flush. The actual file write happens at most once
        per `save_debounce_seconds`, on a background task.
        """
        self.save_dirty = True
        if self.save_task is None or self.save_task.done():
            self.save_task = asyncio.create_task(self._debounced_flush())

    async def _debounced_flush(self) -> None:
        try:
            await asyncio.sleep(self.save_debounce_seconds)
            await self._flush_save()
        except asyncio.CancelledError:
            raise

    async def _flush_save(self) -> None:
        if not self.save_dirty or self.saving or not self.db_loaded:
            return
        try:
            self.saving = True
            self.save_dirty = False
            await self.write_db()
        finally:
            self.saving = False

    async def write_db(self) -> None:
        # Serialize on the loop so nothing mutates the models mid-dump; only the disk write goes to a thread
        dump = self.db.model_dump_json()
        await asyncio.to_thread(write_file_atomic, self.db_file, dump)

    async def load_db(self) -> tuple[DB, bool]:
        """Load the DB from db.json, or from Red Config on the first load after the move to file storage.

        Returns the DB and whether it needs writing to db.json right away.
        """
        if self.db_file.exists():
            raw = await asyncio.to_thread(self.db_file.read_bytes)
            return run_migrations(orjson.loads(raw))
        data = await self.config.db()
        if data:
            db = run_migrations(data)[0]
        else:
            log.info("No data or first load, checking for old config to migrate from")
            db = (await migrate_from_old_config(self.config))[0]
        return db, True

    async def rpc_close_ticket(
        self,
        guild_id: int,
        channel_id: int,
        reason: str | None = None,
        closedby: int | None = None,
    ) -> dict:
        """Close a ticket by channel id over RPC (ops automation only).

        Reached via VrtUtils' VRTUTILS__RPC_MASTER bridge from discord-ops
        (mesh-handler closes stale no-coords tickets here). Resolves the owner
        from config and runs the exact same close path as the `[p]close`
        command: transcript, log embed, channel delete, config cleanup. The
        bridge is localhost-bound, so this is not reachable by guild users.

        Returns {"ok": True, "closed": "<cid>", "owner": "<uid>"} on success,
        else {"ok": False, "error": "..."} -- never raises into the bridge.
        """
        guild = self.bot.get_guild(int(guild_id))
        if guild is None:
            return {"ok": False, "error": f"guild not loaded: {guild_id}"}
        channel = guild.get_channel_or_thread(int(channel_id))
        if channel is None:
            return {"ok": False, "error": f"channel not found: {channel_id}"}
        conf = self.db.get_conf(guild)
        owner_id = get_ticket_owner(conf.opened, int(channel_id))
        if not owner_id:
            return {"ok": False, "error": "not a tracked ticket channel (no owner in config)"}
        if int(channel_id) in self.closing_channels:
            return {"ok": False, "error": "ticket already closing"}
        owner = guild.get_member(int(owner_id))
        if owner is None:
            owner = await self.bot.fetch_user(int(owner_id))
        closer = int(closedby) if closedby else self.bot.user.id

        self.closing_channels.add(int(channel_id))
        try:
            await close_ticket(
                bot=self.bot,
                member=owner,
                guild=guild,
                channel=channel,
                conf=conf,
                reason=reason,
                closedby=closer,
                cog=self,
            )
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}
        finally:
            self.closing_channels.discard(int(channel_id))
        await self.save()
        return {"ok": True, "closed": str(channel_id), "owner": str(owner_id)}

    async def cog_load(self) -> None:
        asyncio.create_task(self._startup())

    async def cog_unload(self) -> None:
        for view in self.views:
            view.stop()
        self.auto_close.cancel()
        if self.save_task is not None and not self.save_task.done():
            self.save_task.cancel()
        if self.save_dirty:
            await self._flush_save()

    async def _startup(self) -> None:
        await self.bot.wait_until_red_ready()
        await asyncio.sleep(6)
        await self.initialize()

    async def initialize(self, target_guild: discord.Guild | None = None) -> None:
        if target_guild:
            conf = self.db.get_conf(target_guild)
            return await self._init_guild(target_guild, conf)

        t1 = perf_counter()

        moving_from_config = not self.db_file.exists()
        self.db, needs_write = await self.load_db()
        self.db_loaded = True
        if needs_write:
            await self.write_db()
        if moving_from_config:
            # db.json now holds everything, so drop Red Config's copy (Red keeps it parsed in memory otherwise)
            await self.config.db.clear()
            log.info(f"Moved ticket data from Red Config to {self.db_file}")

        for gid, guild_conf in self.db.configs.items():
            guild = self.bot.get_guild(gid)
            if not guild:
                continue
            try:
                await self._init_guild(guild, guild_conf)
            except Exception as e:
                log.error(f"Failed to initialize tickets for {guild.name}", exc_info=e)

        self.initialized = True
        td = (perf_counter() - t1) * 1000
        log.info(f"Tickets initialized in {round(td, 1)}ms")

        for gid, guild_conf in self.db.configs.items():
            if guild := self.bot.get_guild(gid):
                await self.close_orphaned_tickets(guild, guild_conf)

    async def close_orphaned_tickets(self, guild: discord.Guild, conf: GuildSettings) -> None:
        """Close tickets whose owner is no longer in the server."""
        reason = _("(Auto-Close) The ticket owner is no longer in the server")
        for uid, tickets in list(conf.opened.items()):
            # Closing deletes the channel, so only do it when Discord confirms the owner is gone
            try:
                await self.bot.get_or_fetch_member(guild, uid)
                continue
            except discord.NotFound:
                pass
            except discord.HTTPException as e:
                log.warning(f"Can't check if ticket owner {uid} is still in {guild.name}", exc_info=e)
                continue
            try:
                owner = await self.bot.get_or_fetch_user(uid)
            except discord.HTTPException as e:
                log.warning(f"Can't look up ticket owner {uid} in {guild.name} to close their tickets", exc_info=e)
                continue
            for channel_id in list(tickets):
                channel = guild.get_channel_or_thread(channel_id)
                if not channel or channel_id in self.closing_channels:
                    continue
                try:
                    await close_ticket(
                        bot=self.bot,
                        member=owner,
                        guild=guild,
                        channel=channel,
                        conf=conf,
                        reason=reason,
                        closedby=self.bot.user.id,
                        cog=self,
                    )
                    log.info(f"Auto-closed ticket {channel_id} in {guild.name}, owner {uid} not found")
                except Exception as e:
                    log.error(f"Failed to auto-close ticket {channel_id} for missing owner {uid}", exc_info=e)

    async def _init_guild(self, guild: discord.Guild, conf: GuildSettings) -> None:
        """Initialize a guild's ticket system.

        Args:
            guild: The Discord guild
            conf: GuildSettings model (from self.db.get_conf(guild))
        """
        # Stop and clear guild views from cache
        views = self.view_cache.setdefault(guild.id, [])
        for view in views:
            view.stop()
        self.view_cache[guild.id].clear()

        # Prune invalid tickets
        await prune_invalid_tickets(guild, conf)
        await self.save()

        # Refresh overview panel
        new_id = await update_active_overview(guild, conf)
        if new_id:
            conf.overview_msg = new_id
            await self.save()

        # Refresh buttons for all panels
        prefetched = []
        to_deploy = {}  # Message ID keys for multi-button support
        for panel_name, panel in conf.panels.items():
            category_id = panel.category_id
            channel_id = panel.channel_id
            message_id = panel.message_id
            if any([not category_id, not channel_id, not message_id]):
                # Panel does not have all channels set
                continue

            category = guild.get_channel(category_id)
            channel_obj = guild.get_channel(channel_id)
            if isinstance(channel_obj, discord.ForumChannel) or isinstance(channel_obj, discord.CategoryChannel):
                log.error(f"Invalid channel type for panel {panel_name} in {guild.name}")
                continue
            if any([not category, not channel_obj]):
                if not category:
                    log.warning(f"Invalid category for panel {panel_name} in {guild.name}, clearing from config")
                    panel.category_id = 0
                if not channel_obj:
                    log.warning(f"Invalid channel for panel {panel_name} in {guild.name}, clearing from config")
                    panel.channel_id = 0
                    panel.message_id = 0
                await self.save()
                continue

            if message_id not in prefetched:
                try:
                    await channel_obj.fetch_message(message_id)
                    prefetched.append(message_id)
                except discord.NotFound:
                    continue
                except discord.Forbidden:
                    log.error(f"I can no longer see the {panel_name} panel's channel in {guild.name}")
                    continue

            key = f"{channel_id}-{message_id}"
            if key in to_deploy:
                to_deploy[key].append((panel_name, panel))
            else:
                to_deploy[key] = [(panel_name, panel)]

        if not to_deploy:
            return

        try:
            for panels in to_deploy.values():
                sorted_panels = sorted(panels, key=lambda x: x[1].priority)
                panelview = PanelView(self.bot, guild, self, sorted_panels)
                # Panels can change so we want to edit every time
                await panelview.start()
                self.view_cache[guild.id].append(panelview)
        except discord.NotFound:
            log.warning(f"Failed to refresh panels in {guild.name}")

        # Refresh view for logs of opened tickets
        for uid, opened_tickets in conf.opened.items():
            for ticket_channel_id, ticket_info in opened_tickets.items():
                ticket_channel = guild.get_channel_or_thread(ticket_channel_id)
                if not ticket_channel:
                    continue

                # v2.0.0 stores message id for close button to re-init views on reload
                if message_id := ticket_info.message_id:
                    view = CloseView(self.bot, self, uid, ticket_channel)
                    self.bot.add_view(view, message_id=message_id)
                    self.view_cache[guild.id].append(view)

                if not ticket_info.logmsg:
                    continue

                panel_name = ticket_info.panel
                if panel_name not in conf.panels:
                    continue
                panel = conf.panels[panel_name]
                if not panel.log_channel:
                    continue
                log_channel = guild.get_channel(panel.log_channel)
                if not log_channel:
                    log.warning(f"Log channel no longer exits for user {uid}'s ticket in {guild.name}")
                    continue

                max_claims = ticket_info.max_claims
                logview = LogView(guild, ticket_channel, max_claims, cog=self, joined_by=ticket_info.joined_by)
                self.bot.add_view(logview, message_id=ticket_info.logmsg)
                self.view_cache[guild.id].append(logview)

    @tasks.loop(minutes=20)
    async def auto_close(self):
        if not self.initialized:
            return
        if self.last_prune is None or perf_counter() - self.last_prune > 86400:
            # Enforce each server's stats retention setting once a day
            self.last_prune = perf_counter()
            removed = sum(prune_old_events(conf) for conf in self.db.configs.values())
            if removed:
                log.info(f"Pruned {removed} analytics events past their retention period")
                await self.save()
        actasks = []
        for gid, conf in list(self.db.configs.items()):
            guild = self.bot.get_guild(gid)
            if not guild:
                continue
            inactive = conf.inactive
            if not inactive:
                continue
            opened = conf.opened
            if not opened:
                continue
            members = await find_members(guild, opened)
            # Closing a ticket removes it from these dicts, so loop over copies
            for uid, tickets in list(opened.items()):
                member = members.get(uid)
                if not member:
                    continue
                for channel_id, ticket in list(tickets.items()):
                    has_response = ticket.has_response
                    if has_response and channel_id not in self.valid:
                        self.valid.append(channel_id)
                        continue
                    if channel_id in self.valid:
                        continue
                    channel = guild.get_channel_or_thread(channel_id)
                    if not channel:
                        continue
                    now = datetime.datetime.now().astimezone()
                    opened_on = ticket.opened
                    try:
                        hastyped = await ticket_owner_hastyped(channel, member)
                        if hastyped and channel_id not in self.valid:
                            self.valid.append(channel_id)
                            continue
                        td = (now - opened_on).total_seconds() / 3600
                        next_td = td + 0.33
                        if td < inactive <= next_td:
                            # Ticket hasn't expired yet but will in the next loop
                            warning = _(
                                "If you do not respond to this ticket "
                                "within the next 20 minutes it will be closed automatically."
                            )
                            await channel.send(f"{member.mention}\n{warning}")
                            continue
                        elif td < inactive:
                            continue

                        time = "hours" if inactive != 1 else "hour"
                        await close_ticket(
                            bot=self.bot,
                            member=member,
                            guild=guild,
                            channel=channel,
                            conf=conf,
                            reason=_("(Auto-Close) Opened ticket with no response for ") + f"{inactive} {time}",
                            closedby=self.bot.user.id,
                            cog=self,
                        )
                        log.info(
                            f"Ticket opened by {member.name} has been auto-closed.\n"
                            f"Has typed: {hastyped}\n"
                            f"Hours elapsed: {td}"
                        )
                    except Exception as e:
                        log.error(f"Failed to check ticket {channel_id} for auto-close in {guild.name}\nException: {e}")

        if actasks:
            await asyncio.gather(*actasks)

    @auto_close.before_loop
    async def before_auto_close(self):
        await self.bot.wait_until_red_ready()
        await asyncio.sleep(300)

    # Will automatically close/cleanup any tickets if a member leaves that has an open ticket
    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        if not member:
            return
        if not self.initialized:
            return
        guild = member.guild
        if not guild:
            return
        conf = self.db.get_conf(guild)
        opened = conf.opened
        member_id = member.id
        if member_id not in opened:
            return
        tickets = opened[member_id]
        if not tickets:
            return

        for channel_id in list(tickets):
            chan = guild.get_channel_or_thread(channel_id)
            if not chan:
                continue
            try:
                await close_ticket(
                    bot=self.bot,
                    member=member,
                    guild=guild,
                    channel=chan,
                    conf=conf,
                    reason=_("User left guild(Auto-Close)"),
                    closedby=self.bot.user.id,
                    cog=self,
                )
            except Exception as e:
                log.error(f"Failed to auto-close ticket for {member} leaving {member.guild}\nException: {e}")

    @commands.Cog.listener()
    async def on_thread_delete(self, thread: discord.Thread):
        if not thread:
            return
        if not self.initialized:
            return
        # Skip if this thread is being closed by close_ticket()
        if thread.id in self.closing_channels:
            return
        guild = thread.guild
        conf = self.db.get_conf(guild)
        pruned = await prune_invalid_tickets(guild, conf)
        if pruned:
            await self.save()
            log.info("Pruned old ticket threads")

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel):
        if not channel:
            return
        if not self.initialized:
            return
        # Skip if this channel is being closed by close_ticket()
        if channel.id in self.closing_channels:
            return
        guild = channel.guild
        conf = self.db.get_conf(guild)
        pruned = await prune_invalid_tickets(guild, conf)
        if pruned:
            await self.save()
            log.info("Pruned old ticket channels")

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        """Track staff first response time and message counts in tickets."""
        if not message.guild:
            return
        if message.author.bot:
            return
        if not self.initialized:
            return
        if not isinstance(message.channel, (discord.TextChannel, discord.Thread)):
            return

        guild = message.guild
        conf = self.db.get_conf(guild)
        opened = conf.opened
        if not opened:
            return

        # Check if this channel is a ticket
        channel_id = message.channel.id
        owner_id = get_ticket_owner(opened, channel_id)
        if not owner_id:
            return

        ticket = opened[owner_id].get(channel_id)
        if not ticket:
            return

        # Track user messages (ticket owner)
        if message.author.id == owner_id:
            record_user_message(conf, owner_id, ticket.panel)
            await self.save()
            return

        # Check if author is a support staff member or has admin perms
        panel_name = ticket.panel
        if not panel_name or panel_name not in conf.panels:
            log.debug(f"Message tracking: Skipping - panel not found: {panel_name}")
            return

        panel = conf.panels[panel_name]
        support_role_ids = {r[0] for r in conf.support_roles}
        panel_role_ids = {r[0] for r in panel.roles}
        all_support_roles = support_role_ids | panel_role_ids

        author_role_ids = {r.id for r in message.author.roles}
        is_staff = bool(author_role_ids & all_support_roles)

        # Also count as staff if they have admin permissions or are guild owner
        if not is_staff:
            member = message.author
            if isinstance(member, discord.Member):
                is_staff = member.guild_permissions.administrator or member.id == guild.owner_id

        if not is_staff:
            # Non-staff, non-owner message (maybe someone added to ticket)
            return

        # Record staff message for analytics (tracks messages_sent, tickets_messaged_in)
        record_staff_message(conf, message.author.id, channel_id, panel_name)

        # Record the first response time (only if no first response yet)
        if ticket.first_response is None:
            log.info(f"Response time: Recording first response for ticket {channel_id}")
            # Auto-claim: first staff to respond becomes the ticket claimer
            if ticket.claimed_by is None:
                ticket.claimed_by = message.author.id
                record_ticket_claimed(conf, message.author.id, channel_id, panel_name)
            await record_response_time(
                cog=self,
                guild=guild,
                channel_id=channel_id,
                ticket=ticket,
                staff_id=message.author.id,
            )
        else:
            # Just save for the message tracking
            await self.save()
