import calendar
import logging
import typing as t
from datetime import datetime, timedelta, timezone

import discord
from redbot.core import bank, commands, errors
from redbot.core.bot import Red
from redbot.core.i18n import Translator
from redbot.core.utils.chat_formatting import humanize_number

from ..abc import MixinMeta
from ..common.models import GuildSettings, PaydayClaimInformation

log = logging.getLogger("red.vrt.extendedeconomy.overrides.payday")
_ = Translator("ExtendedEconomy", __file__)


async def spin_view(bot: Red, member: discord.Member) -> t.Optional[discord.ui.View]:
    """The Vegas cog's Free spin button while this member has a spin waiting. A problem there never stops a payday"""
    free_spin_view = getattr(bot.get_cog("Vegas"), "free_spin_view", None)
    if free_spin_view is None:
        return None
    try:
        return await free_spin_view(member)
    except Exception as e:
        log.exception("Couldn't get the free spin button from Vegas", exc_info=e)
        return None


async def spin_offer(bot: Red, ctx: commands.Context) -> t.Tuple[str, t.Optional[discord.ui.View]]:
    """
    What a payday reply says about the member's waiting free spin: a line to add to it, and the button. Both are empty
    when no spin is waiting. Discord never opens games in a private thread, so the reply gets the line there, and the
    button everywhere else
    """
    view = await spin_view(bot, ctx.author)
    if view is None or ctx.channel.type is not discord.ChannelType.private_thread:
        return "", view
    line = _("You also have a free spin. Games can't open in this thread, so open Vegas in a normal text channel.")
    return f"\n\n{line}", None


class PaydayOverride(MixinMeta):
    def take_payday(self) -> None:
        """Has the payday command run our version, and keeps the one it replaces to put back when we unload"""
        payday: commands.Command = self.bot.get_command("payday")
        ours = self._extendedeconomy_payday_override.callback
        if payday and payday.callback is not ours:
            self.payday_callback = payday.callback
            payday.callback = ours

    # As the payday command's callback this runs with the Economy cog as self, not this cog
    @commands.command(hidden=True)
    @commands.guild_only()
    async def _extendedeconomy_payday_override(self, ctx: commands.Context):
        cog = self.bot.get_cog("Economy")
        if cog is None:
            raise commands.ExtensionError("Economy cog is not loaded.", name="Economy")

        author = ctx.author
        guild = ctx.guild

        cur_time = calendar.timegm(ctx.message.created_at.utctimetuple())
        credits_name = await bank.get_currency_name(guild)
        old_balance = await bank.get_balance(author)
        if await bank.is_global():
            next_payday = await cog.config.user(author).next_payday() + await cog.config.PAYDAY_TIME()
            if cur_time >= next_payday:
                credit_amount = await cog.config.PAYDAY_CREDITS()
                try:
                    new_balance = await bank.deposit_credits(author, credit_amount)
                except errors.BalanceTooHigh as exc:
                    new_balance = await bank.set_balance(author, exc.max_balance)
                    await ctx.send(
                        _(
                            "You've reached the maximum amount of {currency}! "
                            "Please spend some more \N{GRIMACING FACE}\n\n"
                            "You currently have {new_balance} {currency}."
                        ).format(currency=credits_name, new_balance=humanize_number(exc.max_balance))
                    )
                    payload = PaydayClaimInformation(
                        author, ctx.channel, ctx.message, exc.max_balance - credit_amount, old_balance, new_balance
                    )
                    self.bot.dispatch("red_economy_payday_claim", payload)
                    return

                await cog.config.user(author).next_payday.set(cur_time)

                pos = await bank.get_leaderboard_position(author)
                spin_line, view = await spin_offer(self.bot, ctx)
                await ctx.send(
                    _(
                        "{author.mention} Here, take some {currency}. "
                        "Enjoy! (+{amount} {currency}!)\n\n"
                        "You currently have {new_balance} {currency}.\n\n"
                        "You are currently #{pos} on the global leaderboard!"
                    ).format(
                        author=author,
                        currency=credits_name,
                        amount=humanize_number(credit_amount),
                        new_balance=humanize_number(await bank.get_balance(author)),
                        pos=humanize_number(pos) if pos else pos,
                    )
                    + spin_line,
                    view=view,
                )
                payload = PaydayClaimInformation(
                    author, ctx.channel, ctx.message, credit_amount, new_balance, old_balance
                )
                self.bot.dispatch("red_economy_payday_claim", payload)
            else:
                relative_time = discord.utils.format_dt(
                    datetime.now(timezone.utc) + timedelta(seconds=next_payday - cur_time), "R"
                )
                await ctx.send(
                    _("{author.mention} Too soon. Your next payday is {relative_time}.").format(
                        author=author, relative_time=relative_time
                    )
                )
        else:
            # Gets the users latest successfully payday and adds the guilds payday time
            next_payday = await cog.config.member(author).next_payday() + await cog.config.guild(guild).PAYDAY_TIME()
            if cur_time >= next_payday:
                credit_amount = await cog.config.guild(guild).PAYDAY_CREDITS()
                conf: GuildSettings = self.bot.get_cog("ExtendedEconomy").db.get_conf(guild)
                for role in author.roles:
                    role_credits = await cog.config.role(role).PAYDAY_CREDITS()
                    if conf.stack_paydays:
                        credit_amount += role_credits
                    elif role_credits > credit_amount:
                        credit_amount = role_credits

                if conf.role_bonuses and any(role.id in conf.role_bonuses for role in author.roles):
                    # Get the highest bonus multiplier that the user has
                    highest_bonus = max(conf.role_bonuses.get(role.id, 0) for role in author.roles)
                    credit_amount += round(credit_amount * highest_bonus)

                if conf.role_static_bonuses and any(role.id in conf.role_static_bonuses for role in author.roles):
                    highest_static = max(conf.role_static_bonuses.get(role.id, 0) for role in author.roles)
                    credit_amount += highest_static

                try:
                    new_balance = await bank.deposit_credits(author, credit_amount)
                except errors.BalanceTooHigh as exc:
                    new_balance = await bank.set_balance(author, exc.max_balance)
                    await ctx.send(
                        _(
                            "You've reached the maximum amount of {currency}! "
                            "Please spend some more \N{GRIMACING FACE}\n\n"
                            "You currently have {new_balance} {currency}."
                        ).format(currency=credits_name, new_balance=humanize_number(exc.max_balance))
                    )
                    payload = PaydayClaimInformation(
                        author, ctx.channel, ctx.message, exc.max_balance - credit_amount, new_balance, old_balance
                    )
                    self.bot.dispatch("red_economy_payday_claim", payload)
                    return

                # Sets the latest payday time to the current time
                next_payday = cur_time

                await cog.config.member(author).next_payday.set(next_payday)
                pos = await bank.get_leaderboard_position(author)
                spin_line, view = await spin_offer(self.bot, ctx)
                await ctx.send(
                    _(
                        "{author.mention} Here, take some {currency}. "
                        "Enjoy! (+{amount} {currency}!)\n\n"
                        "You currently have {new_balance} {currency}.\n\n"
                        "You are currently #{pos} on the global leaderboard!"
                    ).format(
                        author=author,
                        currency=credits_name,
                        amount=humanize_number(credit_amount),
                        new_balance=humanize_number(await bank.get_balance(author)),
                        pos=humanize_number(pos) if pos else pos,
                    )
                    + spin_line,
                    view=view,
                )
                payload = PaydayClaimInformation(
                    author, ctx.channel, ctx.message, credit_amount, new_balance, old_balance
                )
                self.bot.dispatch("red_economy_payday_claim", payload)
            else:
                relative_time = discord.utils.format_dt(
                    datetime.now(timezone.utc) + timedelta(seconds=next_payday - cur_time), "R"
                )
                await ctx.send(
                    _("{author.mention} Too soon. Your next payday is {relative_time}.").format(
                        author=author, relative_time=relative_time
                    )
                )
