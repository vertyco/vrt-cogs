import asyncio
import logging
import typing as t

import discord
from redbot.core import Config, commands
from redbot.core.bot import Red
from redbot.core.i18n import Translator, cog_i18n

from .commands import BaseCommands
from .common import get_bot_percentage
from .common.abc import CompositeMetaClass
from .common.listener import Listener
from .common.models import DB

log = logging.getLogger("red.vrt.guildlock")
_ = Translator("GuildLock", __file__)
RequestType = t.Literal["discord_deleted_user", "owner", "user", "user_strict"]


# redgettext -D main.py common/views.py commands/base.py --command-docstring


@cog_i18n(_)
class GuildLock(BaseCommands, Listener, commands.Cog, metaclass=CompositeMetaClass):
    """
    Tools for managing guild joins and leaves.
    """

    __author__ = "[vertyco](https://github.com/vertyco/vrt-cogs)"
    __version__ = "0.3.0"

    def __init__(self, bot: Red):
        super().__init__()
        self.bot = bot
        self.config = Config.get_conf(self, 117, force_registration=True)
        self.config.register_global(db={})

        self.db: DB = DB()

    async def cog_load(self) -> None:
        asyncio.create_task(self.initialize())

    async def initialize(self) -> None:
        await self.bot.wait_until_red_ready()
        data = await self.config.db()
        self.db = DB.model_validate(data)
        log.info("Config loaded")

    async def save(self) -> None:
        dump = self.db.model_dump(mode="json")
        await self.config.db.set(dump)

    def format_help_for_context(self, ctx: commands.Context):
        helpcmd = super().format_help_for_context(ctx)
        txt = _("Version: {}\nAuthor: {}").format(self.__version__, self.__author__)
        return f"{helpcmd}\n\n{txt}"

    async def red_delete_data_for_user(self, *, requester: RequestType, user_id: int):
        """No data to delete"""

    def notify_reason(self, log_type: str, guild: discord.Guild) -> str:
        mapping = {
            "blacklist": _("I have left this server because it is blacklisted"),
            "whitelist": _("I have left this server because it is not whitelisted"),
            "limit": _("I have left this server because I am already at maximum capacity"),
            "minmembers": _("I have left this server because it has less than {} members").format(self.db.min_members),
            "botfarms": _("I have left this server because {}% of its members are bots").format(
                get_bot_percentage(guild)
            ),
        }
        return mapping[log_type]

    def log_reason(self, log_type: str, guild: discord.Guild) -> str:
        mapping = {
            "blacklist": _("Guild is in the blacklist"),
            "whitelist": _("Guild is not in the whitelist"),
            "limit": _("Cannot surpass guild limit of {}").format(f"**{self.db.limit}**"),
            "minmembers": _("Guild has less than {} members").format(f"**{self.db.min_members}**"),
            "botfarms": _("Guild exceeds bot threshold of {}% ({}%)").format(
                f"**{self.db.bot_ratio}**", get_bot_percentage(guild)
            ),
        }
        return mapping[log_type]

    async def get_owner(self, guild: discord.Guild) -> discord.Member | discord.User | None:
        """Without the members intent the owner is usually not cached, so guild.owner is None"""
        try:
            return guild.owner or await self.bot.get_or_fetch_user(guild.owner_id)
        except Exception as e:
            log.warning(f"Failed to look up the owner of {guild.name} ({guild.id})", exc_info=e)
            return None

    async def notify_guild(self, log_type: str, guild: discord.Guild):
        """Failed sends are logged instead of raised so that the bot still leaves"""
        message = self.db.leave_messages.get(log_type) or self.notify_reason(log_type, guild)
        channels = [guild.system_channel, *guild.text_channels]
        channel = next((c for c in channels if c and c.permissions_for(guild.me).send_messages), None)
        if channel:
            try:
                await channel.send(message)
                return
            except Exception as e:
                log.warning(f"Failed to send leave message in {guild.name} ({guild.id})", exc_info=e)

        owner = await self.get_owner(guild)
        if not owner:
            return
        try:
            await owner.send(f"**{guild.name}**: {message}")
        except Exception as e:
            log.warning(f"Failed to DM leave message to the owner of {guild.name} ({guild.id})", exc_info=e)

    async def log_leave(self, reason: str, guild: discord.Guild):
        if not self.db.log_channel:
            return
        log_guild = self.bot.get_guild(self.db.log_guild)
        if not log_guild:
            log.warning("Bot is no longer in main guild")
            return

        log_channel = log_guild.get_channel(self.db.log_channel)
        if not log_channel:
            return
        can_send = [
            log_channel.permissions_for(log_guild.me).send_messages,
            log_channel.permissions_for(log_guild.me).embed_links,
        ]
        if not all(can_send):
            log.warning(f"Missing permission to send log to {log_channel.name}\nMessage: {reason}")
            return

        embed = discord.Embed(description=_("Reason: {}").format(reason))
        embed.set_author(name=_("Left {}").format(guild.name), icon_url=guild.icon)

        owner = await self.get_owner(guild)
        footer = _("Owner: {}").format(f"{owner.name if owner else _('Unknown')} ({guild.owner_id})")
        embed.set_footer(text=footer, icon_url=owner.display_avatar if owner else None)

        try:
            await log_channel.send(embed=embed)
        except Exception as e:
            log.warning(f"Failed to send log to {log_channel.name}\nMessage: {reason}", exc_info=e)
