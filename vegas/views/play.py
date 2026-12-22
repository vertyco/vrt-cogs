import discord
from redbot.core.i18n import Translator

_ = Translator("Vegas", __file__)


class PlayView(discord.ui.View):
    """A Play button that opens the casino, and keeps working after 3 minutes and after the bot restarts"""

    def __init__(self, cog):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label=_("Play"), style=discord.ButtonStyle.success, custom_id="vegas:play")
    async def play(self, interaction: discord.Interaction, button: discord.ui.Button):
        hub = self.cog.bot.get_cog("ActivityHub")
        if hub is None:
            await interaction.response.send_message(_("The casino needs the ActivityHub cog."), ephemeral=True)
            return
        # launch must be the first reply to the interaction, and handles its own problems
        await hub.launch(interaction, "vegas")


class SpinView(discord.ui.View):
    """A Free spin button that opens the casino at the wheel. The one view main.py registers answers every press, on
    messages from before a reload or a restart too"""

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label=_("Free spin"), style=discord.ButtonStyle.success, custom_id="vegas:spin")
    async def spin(self, interaction: discord.Interaction, button: discord.ui.Button):
        casino = interaction.client.get_cog("Vegas")
        hub = interaction.client.get_cog("ActivityHub")
        if casino is None:
            await interaction.response.send_message(_("The casino isn't loaded right now."), ephemeral=True)
        elif hub is None:
            await interaction.response.send_message(_("The casino needs the ActivityHub cog."), ephemeral=True)
        else:
            await casino.press_spin(interaction, hub)
