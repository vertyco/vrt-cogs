import asyncio
import logging

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands as dpy_commands
from redbot.core import commands
from redbot.core.i18n import Translator

from ..abc import MixinMeta
from ..common.discord_api import (
    CANT_OPEN_HERE,
    LAUNCH_COMMAND,
    WRONG_CHANNEL,
    activities_enabled,
    launch_activity,
)
from ..common.games import Game
from ..common.sessions import NOTE_TTL, ActivityContext
from ..views.launch import (
    STYLES,
    LaunchButton,
    add_button,
    custom_id_for,
    editable_view,
    has_button,
    launch_view,
    remove_button,
    restyle_button,
)
from .owner import OwnerCommands

log = logging.getLogger("red.vrt.activityhub.commands")
_ = Translator("ActivityHub", __file__)


# What sending a message can raise when Discord refuses it or can't be reached
SEND_ERRORS = (discord.DiscordException, aiohttp.ClientError, asyncio.TimeoutError)
# Phones type curly quotes
QUOTES = {'"': '"', "'": "'", "“": "”", "‘": "’"}


def unquote(text: str) -> str:
    """Text without the quotes around it, since people quote names with spaces out of habit"""
    text = text.strip()
    if len(text) > 1 and QUOTES.get(text[0]) == text[-1]:
        return text[1:-1].strip()
    return text


class PinOptions(commands.FlagConverter, case_insensitive=True):
    label: str | None = commands.flag(default=None, positional=True, converter=unquote)
    game: str | None = commands.flag(default=None, converter=unquote)
    emoji: str | None = None
    color: str | None = None


def read_look(look: PinOptions) -> tuple[str | None, discord.PartialEmoji | None, discord.ButtonStyle | None]:
    """The parts of the look that were given. Raises ValueError with a message for the user when one is wrong"""
    if look.label is not None and len(look.label) > 80:
        raise ValueError(_("A button's label can be at most 80 characters."))
    emoji = None
    if look.emoji is not None:
        emoji = discord.PartialEmoji.from_str(look.emoji.strip())
        # Every emoji is outside plain ASCII, so plain text like "smile" is a typo, not an emoji
        if emoji.id is None and emoji.name.isascii():
            raise ValueError(_("`{}` isn't an emoji.").format(look.emoji))
    style = None
    if look.color is not None:
        style = STYLES.get(look.color.strip().lower())
        if style is None:
            raise ValueError(_("The color can be blurple, grey, green or red."))
    return look.label, emoji, style


class UserCommands(MixinMeta):
    async def launch(self, interaction: discord.Interaction | dpy_commands.Context, key: str | None = None) -> bool:
        """
        Open the Activity for whoever ran the command or pressed the button.

        With a game key, the Activity opens that game instead of the menu. Game cogs call this.
        Takes the discord.Interaction, or a hybrid command's ctx when it ran as a slash command.
        Returns True when the Activity opened, and False when it was refused or Discord failed. The hub tells the
        player why itself, so callers have nothing to add.
        """
        if isinstance(interaction, dpy_commands.Context):
            if interaction.interaction is None:
                raise TypeError(
                    "hub.launch() needs the discord.Interaction from a button press or slash command. "
                    "A text command has none: post a button that calls launch instead "
                    "(DEVELOPERS.md, 'Opening your game from a command or button')."
                )
            interaction = interaction.interaction
        # Opening the Activity is a reply to the interaction, and an interaction gets only one first reply
        if interaction.response.is_done():
            raise RuntimeError(
                "hub.launch() must be the first reply to this interaction. "
                "Remove the defer() or send_message() before it."
            )
        # A refused launch can leave the interaction void, so everything the hub can check comes first
        if not await activities_enabled(self.bot):
            await interaction.response.send_message(
                _("Activities can't open yet. The bot owner needs to turn them on for this bot."), ephemeral=True
            )
            return False
        if key is not None and not await self.launch_allowed(interaction, key):
            return False
        try:
            instance_id = await launch_activity(self.bot, interaction)
        except discord.HTTPException as e:
            kind = interaction.channel.type if interaction.channel is not None else "unknown"
            where = f"{interaction.guild_id}, channel {interaction.channel_id} (type: {kind})"
            if e.code == CANT_OPEN_HERE:
                # The player's device, not a fault of the bot
                log.info("Activity launch refused in %s: the player's Discord app can't open it", where)
            else:
                log.error("Activity launch failed in %s", where, exc_info=e)
            if key is not None:
                # Otherwise the game would open by itself the next time this player opens the menu
                self.launches.forget_user(interaction.user.id)
            await self.explain_refusal(interaction, e.code)
            return False
        # A presser the game hides from keeps the launch without a window, so their page shows the menu during the login
        game = self.registry.games.get(key) if key is not None else None
        if game is not None and await game.visible_to(self.launch_context(interaction, instance_id)):
            self.launches.opened(interaction.user.id, instance_id)
        return True

    async def explain_refusal(self, interaction: discord.Interaction, code: int) -> None:
        """
        Tell the player in one short line why the Activity didn't open. Never raises.

        Discord doesn't document whether an interaction can still be answered after a refused launch, so a private
        reply is tried first. When that fails too, the line goes in the channel, mentioning only the player. Either
        one deletes itself, and a player gets no second line in a channel while the first still stands.
        """
        if not self.launches.start_note(interaction.channel_id, interaction.user.id):
            return
        if code == CANT_OPEN_HERE:
            text = _(
                "Your Discord app can't open this. Try it in Discord on a PC, or on a phone with the newest Discord app."
            )
        elif code == WRONG_CHANNEL:
            text = _("Games can't open in this kind of channel. Open it in a normal text channel instead.")
        else:
            text = _("That didn't open. Please try again in a moment.")
        if await self.send_refusal(interaction, text):
            # Counted again from now, since sending can take a while
            self.launches.note_sent(interaction.channel_id, interaction.user.id)
        else:
            self.launches.drop_note(interaction.channel_id, interaction.user.id)

    async def send_refusal(self, interaction: discord.Interaction, text: str) -> bool:
        """Whether the line reached the player, as a private reply or else in the channel"""
        try:
            await interaction.response.send_message(text, ephemeral=True, delete_after=NOTE_TTL)
            return True
        except SEND_ERRORS as e:
            log.debug("The interaction can't be answered after its refused launch: %r", e)
        channel = interaction.channel
        if interaction.guild_id is None or not isinstance(channel, discord.abc.Messageable):
            return False
        try:
            await channel.send(
                f"{interaction.user.mention} {text}",
                allowed_mentions=discord.AllowedMentions(
                    everyone=False, roles=False, users=[interaction.user], replied_user=False
                ),
                delete_after=NOTE_TTL,
            )
            return True
        except SEND_ERRORS as e:
            log.debug("Couldn't post in %s why a launch was refused: %r", interaction.channel_id, e)
        return False

    def launch_context(self, interaction: discord.Interaction, instance_id: str | None) -> ActivityContext:
        """
        The presser as a game's "visible" sees them. A server the bot isn't in counts as no server, like the login's
        HubServer.make_context
        """
        return ActivityContext(
            author=interaction.user,
            guild=self.bot.get_guild(interaction.guild_id) if interaction.guild_id else None,
            channel_id=interaction.channel_id,
            instance_id=instance_id or "",
            bot=self.bot,
        )

    async def launch_allowed(self, interaction: discord.Interaction, key: str) -> bool:
        if key not in self.registry.games:
            await interaction.response.send_message(_("That activity isn't installed on this bot."), ephemeral=True)
            return False
        if key in await self.config.disabled():
            await interaction.response.send_message(_("This activity is turned off on this bot."), ephemeral=True)
            return False
        if interaction.guild is not None and key in await self.config.guild(interaction.guild).disabled():
            await interaction.response.send_message(_("This activity is turned off in this server."), ephemeral=True)
            return False
        in_server = interaction.guild_id is not None and self.bot.get_guild(interaction.guild_id) is not None
        if not in_server and self.registry.games[key].opens_in == "server":
            await interaction.response.send_message(
                _("This activity only opens in a server this bot is in."), ephemeral=True
            )
            return False
        self.launches.remember(interaction.user.id, key)
        return True

    @app_commands.command(name=LAUNCH_COMMAND, description="Open the activities menu")
    # The slash sync opens it in DMs and group DMs too when the app has User Install on (discord_api.prepare_sync)
    @app_commands.guild_only()
    async def activities_slash(self, interaction: discord.Interaction):
        """Open the activities menu"""
        await self.launch(interaction)

    @commands.command(name="activities")
    @commands.guild_only()
    async def activities_text(self, ctx: commands.Context):
        """
        Post a button that opens the activities menu

        Server admins can add the button to a message the bot already sent with `[p]activityhub pin`.
        """
        await ctx.send(_("Click to open the Activity Hub"), view=launch_view())

    @OwnerCommands.activityhub_group.command(name="pin")
    @commands.guild_only()
    @commands.admin_or_permissions(manage_guild=True)
    async def pin_button(self, ctx: commands.Context, message: discord.Message, *, options: PinOptions = None):
        """
        Add an activities button to a message the bot sent, or change how it looks

        `message` is a message link, or the message's ID when it is in this channel.
        The message keeps its text, embeds and other buttons.

        The button opens the activities menu. Add `game:` with a game's name to make a button that opens that game
        instead. A message can have the menu button and a button for each game.

        After the message, you can also give the button its own label, an `emoji:` and a `color:` (blurple, grey,
        green or red). Pin again with new ones to change a button that's already there.

        **Examples:**
        - `[p]activityhub pin <message link>`
        - `[p]activityhub pin <message link> Play games emoji: 🎮 color: blurple`
        - `[p]activityhub pin <message link> game: Snake`
        - `[p]activityhub pin <message link> Snake time! game: Snake color: red`
        """
        if not await self.check_editable(ctx, message):
            return
        try:
            game = self.find_game(options.game) if options and options.game else None
            look = read_look(options) if options else (None, None, None)
        except ValueError as e:
            await ctx.send(str(e))
            return
        name = game.name if game else _("Open Activity Hub")
        custom_id = custom_id_for(game.key if game else None)
        view = editable_view(message)
        if has_button(view, custom_id):
            await self.restyle_pinned(ctx, message, view, custom_id, name, look)
            return
        label, emoji, style = look
        if game is not None and label is None:
            label = _("Play {}").format(game.name)[:80]
        try:
            add_button(view, LaunchButton(game.key if game else None, label, emoji, style))
        except ValueError as e:
            log.debug("No room for another button on message %s: %s", message.id, e)
            await ctx.send(_("That message has no room for another button."))
            return
        if await self.edit_buttons(ctx, message, view):
            await ctx.send(_("Added the {} button to that message.").format(name))

    async def restyle_pinned(
        self,
        ctx: commands.Context,
        message: discord.Message,
        view: discord.ui.View | discord.ui.LayoutView,
        custom_id: str,
        name: str,
        look: tuple[str | None, discord.PartialEmoji | None, discord.ButtonStyle | None],
    ) -> None:
        if look == (None, None, None):
            await ctx.send(_("That message already has the {} button.").format(name))
            return
        restyle_button(view, custom_id, *look)
        if await self.edit_buttons(ctx, message, view):
            await ctx.send(_("Changed the {} button on that message.").format(name))

    def find_game(self, text: str) -> Game:
        """A game by its key or name. Raises ValueError with a message for the user when none matches"""
        wanted = text.strip().casefold()
        for game in self.registry.games.values():
            if wanted in (game.key, game.name.casefold()):
                return game
        names = ", ".join(sorted(game.name for game in self.registry.games.values()))
        raise ValueError(_("No game called `{}` is installed. The games are: {}").format(text.strip(), names))

    @OwnerCommands.activityhub_group.command(name="unpin")
    @commands.guild_only()
    @commands.admin_or_permissions(manage_guild=True)
    async def unpin_button(self, ctx: commands.Context, message: discord.Message, *, game: str = None):
        """
        Take an activities button off a message the bot sent

        `message` is a message link, or the message's ID when it is in this channel.
        Add a game's name to take off that game's button instead of the menu button.

        **Examples:**
        - `[p]activityhub unpin <message link>`
        - `[p]activityhub unpin <message link> Snake`
        """
        if not await self.check_editable(ctx, message):
            return
        if game is not None:
            game = unquote(game)
        if not game:
            key, name = None, _("Open Activity Hub")
        else:
            try:
                found = self.find_game(game)
                key, name = found.key, found.name
            except ValueError as e:
                # The game's cog may be gone, and its button can still come off by the game's key
                log.debug("No installed game matches %r, so its button is looked up by key: %s", game, e)
                key, name = game.strip().casefold(), game.strip()
        custom_id = custom_id_for(key)
        view = editable_view(message)
        if not has_button(view, custom_id):
            await ctx.send(_("That message doesn't have the {} button.").format(name))
            return
        remove_button(view, custom_id)
        if await self.edit_buttons(ctx, message, view):
            await ctx.send(_("Took the {} button off that message.").format(name))

    async def check_editable(self, ctx: commands.Context, message: discord.Message) -> bool:
        if message.author.id != self.bot.user.id:
            await ctx.send(_("I can only change messages I sent."))
            return False
        # A message link can point into any server the bot is in
        if message.guild is None or message.guild.id != ctx.guild.id:
            await ctx.send(_("That message isn't in this server."))
            return False
        return True

    async def edit_buttons(
        self, ctx: commands.Context, message: discord.Message, view: discord.ui.View | discord.ui.LayoutView
    ) -> bool:
        try:
            await message.edit(view=view)
        except discord.HTTPException as e:
            log.error("Couldn't change the buttons on message %s in %s", message.id, message.channel.id, exc_info=e)
            await ctx.send(_("Discord wouldn't let me change that message's buttons."))
            return False
        return True
