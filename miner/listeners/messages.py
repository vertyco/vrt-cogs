import logging

import discord
from redbot.core import commands

from ..abc import MixinMeta

log = logging.getLogger("red.vrt.miner.listeners.messages")


class MessageListener(MixinMeta):
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return
        if not message.guild:
            return
        # Rocks can't be mined in threads
        if isinstance(
            message.channel, (discord.DMChannel, discord.ForumChannel, discord.CategoryChannel, discord.Thread)
        ):
            return
        if not self.db_active():
            return

        channel = message.channel

        if channel.id not in self.active_channels:
            return

        # Track the user in the channel's chat cache for rock quality scaling
        # Get or create the user's player data to know their tool tier
        player = await self.db_utils.get_create_player(message.author)
        self.chat_cache.add_user(channel.id, message.author.id, player.tool)
