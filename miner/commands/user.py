import logging
import math
import typing as t

import discord
from redbot.core import bank, commands
from redbot.core.errors import BalanceTooHigh
from redbot.core.utils.chat_formatting import humanize_number

from ..abc import MixinMeta
from ..common import achievement_progress, achievements, constants, perks, spawn_pings
from ..db.tables import GlobalSettings, GuildSettings, Player, ensure_db_connection
from ..views import achievement_menu
from ..views.achievement_menu import AchievementMenu, CategoryCard
from ..views.leaderboard_menu import LeaderboardView
from ..views.mining_view import RockView
from ..views.notify_picker import NotifyPicker
from ..views.perk_panel import PerkPanel
from ..views.trade_panel import TradePanel
from ..views.upgrade_view import UpgradeConfirmView

log = logging.getLogger("red.vrt.miner.commands.user")


class User(MixinMeta):
    @commands.hybrid_group(name="miner", invoke_without_command=True)
    @commands.guild_only()
    async def miner_group(self, ctx: commands.Context):
        """User commands"""
        await ctx.send_help()

    @miner_group.command(name="inventory", aliases=["inv"], description="View your stats.")
    @ensure_db_connection()
    async def miner_inventory(self, ctx: commands.Context, user: t.Optional[discord.User | discord.Member] = None):
        """View your stats."""
        if not user:
            user = ctx.author
        await self.sync_player_achievements(user)
        player = await self.db_utils.get_create_player(user)
        achievement_rows = await self.get_player_achievements(user)
        tool = constants.TOOLS[player.tool]
        # Show current/max durability with percentage (non-wood tools)
        if player.tool != "wood" and isinstance(tool.max_durability, int) and tool.max_durability > 0:
            pct = (player.durability / tool.max_durability) * 100
            dura_str = f"Durability: `{player.durability}` / `{tool.max_durability}` ({pct:.1f}%)"
        else:
            dura_str = ""

        embed = discord.Embed(
            title=f"{user.display_name}'s Inventory",
            color=discord.Color.blurple(),
            description=(
                f"**Current Tool:**\n{tool.display_name} {constants.PICKAXE_EMOJI}\n"
                f"Power: `{tool.power}`\n"
                f"Crit Chance: `{tool.crit_chance * 100:.1f}%`\n"
                f"Crit Multiplier: `x{tool.crit_multiplier:.2f}`\n"
                f"Shatter Resistance: `{tool.shatter_resistance * 100:.1f}%`\n"
                f"{dura_str}"
            ),
        )
        perk_line = perks.inventory_line(tool, perks.owned_perks(player.perks))
        if perk_line:
            embed.description += f"\n{perk_line}\nUse `{ctx.clean_prefix}miner perks` to manage them."
        # Inventory
        inv_lines = []
        for resource in constants.RESOURCES:
            amount = getattr(player, resource, 0) or 0
            inv_lines.append(f"{constants.resource_emoji(resource)} {resource.title()}: `{humanize_number(amount)}`")
        embed.add_field(
            name="Inventory", value="\n".join(inv_lines) if inv_lines else "No resources yet.", inline=False
        )

        unlocked_count = len(achievement_rows)
        completion_pct = (
            (unlocked_count / achievements.TOTAL_ACHIEVEMENTS) * 100 if achievements.TOTAL_ACHIEVEMENTS else 0.0
        )
        achievement_lines = [
            f"Unlocked: `{unlocked_count}` / `{achievements.TOTAL_ACHIEVEMENTS}` ({completion_pct:.0f}%)",
        ]
        recent_unlocks = [row for row in achievement_rows if row.key in achievements.ACHIEVEMENTS_BY_KEY][:3]
        if recent_unlocks:
            achievement_lines.append("Recent unlocks:")
            achievement_lines.extend(f"• {achievements.ACHIEVEMENTS_BY_KEY[row.key].name}" for row in recent_unlocks)
        else:
            achievement_lines.append("No achievements unlocked yet.")
        achievement_lines.append(f"Use `{ctx.clean_prefix}miner achievements` to browse the full list.")
        embed.add_field(name="Achievements", value="\n".join(achievement_lines), inline=False)

        # Next upgrade info
        next_idx = constants.TOOL_ORDER.index(player.tool) + 1
        if len(constants.TOOL_ORDER) == next_idx:
            embed.add_field(
                name="Next Upgrade", value=f"You have the best tool! {constants.TROPHY_EMOJI}", inline=False
            )
        else:
            next_tool = constants.TOOLS[constants.TOOL_ORDER[next_idx]]
            txt = (
                f"Power: `{next_tool.power}`\n"
                f"Crit Chance: `{next_tool.crit_chance * 100:.1f}%`\n"
                f"Crit Multiplier: `x{next_tool.crit_multiplier:.2f}`\n"
                f"Shatter Resistance: `{next_tool.shatter_resistance * 100:.1f}%`\n"
                f"Durability: `{next_tool.max_durability}`"
            )
            if next_tool.upgrade_cost:
                txt += "\n**Cost:**\n"
                for resource, amount in next_tool.upgrade_cost.items():
                    txt += f"{constants.resource_emoji(resource)} {resource.title()}: `{amount}`\n"
            embed.add_field(name=f"Next Upgrade: {next_tool.display_name}", value=txt, inline=False)

        settings = await self.db_utils.get_create_guild_settings(ctx.guild.id)
        stats = await self.get_player_achievement_stats(user)
        summary = spawn_pings.ping_summary(
            player.id in settings.notify_players, player.notify_rock_types, spawn_pings.mined_rock_types(stats)
        )
        status = f"`Enabled` ({summary})" if summary else "`Disabled`"
        embed.add_field(
            name="Notifications",
            value=f"Rock Spawn Notifications: {status}\nUse `{ctx.clean_prefix}miner notify` to change.",
            inline=False,
        )

        embed.set_thumbnail(url=user.display_avatar)
        await ctx.send(embed=embed)

    @miner_group.command(name="achievements", aliases=["achievement", "achs"], description="Browse Miner achievements.")
    @ensure_db_connection()
    async def miner_achievements(self, ctx: commands.Context, user: t.Optional[discord.User | discord.Member] = None):
        """Browse unlocked and locked achievements."""
        if not user:
            user = ctx.author

        await self.sync_player_achievements(user)
        unlocked_rows = await self.get_player_achievements(user)
        menu = AchievementMenu(
            ctx.author.id,
            user.display_name,
            user.display_avatar.url,
            achievement_menu.recent_text(unlocked_rows),
            await self.build_achievement_cards(user, unlocked_rows),
            await self.bot.get_embed_color(ctx.channel),
        )
        await menu.start(ctx)

    @miner_group.command(name="notify", description="Pick which rock types ping you when they spawn.")
    @ensure_db_connection()
    async def miner_notify(self, ctx: commands.Context):
        """Pick which rock types ping you when they spawn.

        You can only pick rock types you have mined.
        """
        player = await self.db_utils.get_create_player(ctx.author)
        settings = await self.db_utils.get_create_guild_settings(ctx.guild.id)
        stats = await self.get_player_achievement_stats(player.id)
        view = NotifyPicker(
            self,
            player.id,
            ctx.guild.id,
            spawn_pings.mined_rock_types(stats),
            player.id in settings.notify_players,
            player.notify_rock_types,
            await self.bot.get_embed_color(ctx.channel),
        )
        # A Components V2 message carries only the view: no message text, no embed
        view.message = await ctx.send(view=view, ephemeral=True)

    @miner_group.command(name="perks", description="Add or remove perks on your pickaxe.")
    @ensure_db_connection()
    async def miner_perks(self, ctx: commands.Context):
        """Spend stone, iron and gems on permanent pickaxe perks.

        Iron and Steel pickaxes hold one perk, Carbide two, Diamond three.
        A pickaxe that shatters or wears out loses its perks.
        """
        player = await self.db_utils.get_create_player(ctx.author)
        view = PerkPanel(self, player, await self.bot.get_embed_color(ctx.channel))
        # A Components V2 message carries only the view: no message text, no embed
        view.message = await ctx.send(view=view, ephemeral=True)

    @miner_group.command(name="repair", description="Repair your mining tool for a resource cost.")
    @ensure_db_connection()
    async def miner_repair(self, ctx: commands.Context, confirm: bool = False):
        """Repair your pickaxe."""
        player = await self.db_utils.get_create_player(ctx.author)
        tool = constants.TOOLS[player.tool]
        # Wood tool cannot be repaired
        if player.tool == "wood":
            await ctx.send("The Wooden Pickaxe does not require or support repairs.")
            return
        max_dura = tool.max_durability
        # Guard against None for static type checking and safety
        if not isinstance(max_dura, int):
            await ctx.send("This tool cannot be repaired.")
            return
        if player.durability >= max_dura:
            await ctx.send(f"Your {tool.display_name} is already at full durability! ({max_dura})")
            return

        critical_repair = max_dura > 0 and player.durability > 0 and (player.durability / max_dura) <= 0.10

        # Calculate repair cost dynamically based on missing durability percentage.
        # Base cost scales by tool tier, then by the missing durability ratio.
        missing_ratio = (max_dura - player.durability) / max_dura
        repair_cost = {}
        if tool.upgrade_cost:
            repair_pct = constants.TOOL_REPAIR_COST_PCTS[player.tool]
            for resource, amount in tool.upgrade_cost.items():
                base = amount * repair_pct
                scaled = base * missing_ratio
                cost = int(math.ceil(scaled))
                if cost > 0:
                    repair_cost[resource] = cost
        else:
            await ctx.send("This tool cannot be repaired.")
            return

        cost_str = "\n".join(f"{constants.resource_emoji(k)} {k.title()}: `{v}`" for k, v in repair_cost.items())

        if not confirm:
            embed = discord.Embed(
                title="Repair Tool?",
                description=f"Repairing your {tool.display_name} will restore durability to `{max_dura}`.\n\n**Cost:**\n{cost_str}\n\nTo confirm, run the command again with `true` as the argument.",
                color=discord.Color.orange(),
            )
            await ctx.send(embed=embed)
            return

        # Check if player has enough resources
        missing = []
        for resource, cost in repair_cost.items():
            have = getattr(player, resource, 0) or 0
            if have < cost:
                missing.append(f"`{cost - have}` **{resource.title()}**")
        if missing:
            embed = discord.Embed(
                title="Cannot Repair",
                description=f"You are missing resources to repair your {tool.display_name}.\n\n**Cost:**\n{cost_str}",
                color=discord.Color.red(),
            )
            embed.add_field(name=":warning: Missing Resources", value="\n".join(missing), inline=False)
            await ctx.send(embed=embed)
            return

        # Deduct resources and repair
        update_kwargs = {
            getattr(Player, resource): getattr(Player, resource) - cost for resource, cost in repair_cost.items()
        }
        update_kwargs[Player.durability] = max_dura
        await player.update_self(update_kwargs)
        self.reset_durability_warnings(player.id)

        embed = discord.Embed(
            title="Tool Repaired!",
            description=f"Your {tool.display_name} has been fully repaired!\nDurability: `{max_dura}`\n\n**Cost:**\n{cost_str}",
            color=discord.Color.green(),
        )
        await ctx.send(embed=embed)
        unlocked = await self.sync_player_achievements(ctx.author)
        if critical_repair:
            unlocked.extend(
                await self.unlock_player_achievements(
                    ctx.author,
                    ["tool_repaired_from_critical"],
                )
            )
        if unlocked:
            await self.announce_achievement_unlocks(ctx.channel, ctx.author, unlocked)

    @miner_group.command(name="trade", description="Trade with another miner")
    @ensure_db_connection()
    async def miner_trade(self, ctx: commands.Context, user: discord.User | discord.Member):
        """Trade resources with another miner."""
        if user.bot:
            return await ctx.send("You cannot trade with a bot!", ephemeral=True)

        player = await self.db_utils.get_create_player(ctx.author)
        target = await self.db_utils.get_create_player(user)
        if player.id == target.id:
            return await ctx.send("You cannot trade with yourself!", ephemeral=True)
        mention = user.name if ctx.message.mentions else user.mention
        await ctx.send(f"{mention}, {ctx.author.name} would like to trade with you.")
        view = TradePanel(self.bot, player, target)
        await view.start(ctx.channel)

    @miner_group.command(name="transfer", description="Transfer resources to another miner")
    @ensure_db_connection()
    async def miner_transfer(
        self,
        ctx: commands.Context,
        user: discord.User | discord.Member,
        resource: constants.Resource,
        amount: commands.positive_int,
    ):
        """Transfer resources to another miner."""
        if user.bot:
            return await ctx.send("You cannot transfer resources to a bot!", ephemeral=True)

        player = await self.db_utils.get_create_player(ctx.author)
        target = await self.db_utils.get_create_player(user)

        if player.id == target.id:
            return await ctx.send("You cannot transfer resources to yourself!", ephemeral=True)

        balance = getattr(player, resource, 0) or 0
        if balance < amount:
            return await ctx.send(f"You do not have enough {resource.title()} to transfer.", ephemeral=True)

        # Re-fetch player to prevent race conditions and use atomic update
        await player.refresh()
        current_balance = getattr(player, resource, 0) or 0
        if current_balance < amount:
            return await ctx.send(f"You no longer have enough {resource.title()} to transfer.", ephemeral=True)

        await player.update_self({getattr(Player, resource): getattr(Player, resource) - amount})
        await target.update_self({getattr(Player, resource): getattr(Player, resource) + amount})
        await ctx.send(f"Successfully transferred `{humanize_number(amount)}` {resource.title()} to {user.mention}.")

    @miner_group.command(
        name="upgrade", description="Upgrade your mining tool if you have enough resources (with confirmation)."
    )
    @ensure_db_connection()
    async def miner_upgrade(self, ctx: commands.Context):
        """Upgrade your mining tool if you have enough resources (with confirmation)."""
        player = await self.db_utils.get_create_player(ctx.author)
        current_tool = player.tool
        try:
            idx = constants.TOOL_ORDER.index(current_tool)
        except ValueError:
            embed = discord.Embed(
                title="Tool Error",
                description="Your tool is invalid. Please contact an admin.",
                color=discord.Color.red(),
            )
            await ctx.send(embed=embed)
            return
        if idx >= len(constants.TOOL_ORDER) - 1:
            embed = discord.Embed(
                title="Max Upgrade",
                description=f"You already have the best tool! {constants.TROPHY_EMOJI}",
                color=discord.Color.gold(),
            )
            await ctx.send(embed=embed)
            return

        next_tool_name = constants.TOOL_ORDER[idx + 1]
        next_tool = constants.TOOLS[next_tool_name]
        missing: list[str] = []
        for resource, cost in (next_tool.upgrade_cost or {}).items():
            have = getattr(player, resource, 0) or 0
            if have < cost:
                missing.append(f"`{cost - have}` **{resource.title()}**")

        cost_str = "\n".join(
            f"{constants.resource_emoji(k)} {k.title()}: `{v}`" for k, v in (next_tool.upgrade_cost or {}).items()
        )
        stats_str = (
            f"Power: `{next_tool.power}`\n"
            f"Crit Chance: `{next_tool.crit_chance * 100:.1f}%`\n"
            f"Crit Multiplier: `x{next_tool.crit_multiplier:.2f}`\n"
            f"Shatter Resistance: `{next_tool.shatter_resistance * 100:.1f}%`\n"
            f"Durability: `{next_tool.max_durability}`"
        )
        embed = discord.Embed(
            title=f"Upgrade to {next_tool.display_name}?",
            description=f"{stats_str}\n\n**Cost:**\n{cost_str}",
            color=discord.Color.orange(),
        )
        notes = perks.upgrade_notes(constants.TOOLS[current_tool], next_tool, perks.owned_perks(player.perks))
        if notes:
            embed.description += "\n\n" + "\n".join(notes)
        if missing:
            embed.add_field(name=":warning: Missing Resources", value="\n".join(missing), inline=False)
            await ctx.send(embed=embed)
            return

        view = UpgradeConfirmView(player)
        msg = await ctx.send(embed=embed, view=view)

        await view.wait()
        if not view.value:
            cancel_embed = discord.Embed(
                title="Upgrade Cancelled", description="You cancelled the upgrade.", color=discord.Color.red()
            )
            await msg.edit(content=None, embed=cancel_embed, view=None)
            return

        # Re-fetch player to validate resources haven't changed (Suggestion #2)
        await player.refresh()
        missing_after: list[str] = []
        for resource, cost in (next_tool.upgrade_cost or {}).items():
            have = getattr(player, resource, 0) or 0
            if have < cost:
                missing_after.append(f"`{cost - have}` **{resource.title()}**")
        if missing_after:
            fail_embed = discord.Embed(
                title="Upgrade Failed",
                description="You no longer have enough resources to complete this upgrade.",
                color=discord.Color.red(),
            )
            fail_embed.add_field(name=":warning: Missing Resources", value="\n".join(missing_after), inline=False)
            await msg.edit(content=None, embed=fail_embed, view=None)
            return

        # Deduct resources
        update_kwargs = {
            getattr(Player, resource): getattr(Player, resource) - cost
            for resource, cost in (next_tool.upgrade_cost or {}).items()
        }
        update_kwargs[Player.tool] = next_tool_name
        update_kwargs[Player.durability] = next_tool.max_durability
        await Player.update(update_kwargs).where(Player.id == ctx.author.id)
        self.reset_durability_warnings(player.id)
        done_embed = discord.Embed(
            title="Upgrade Successful!",
            description=f"{ctx.author.mention}, you have upgraded to the **{next_tool.display_name}**! {constants.PICKAXE_EMOJI}\nDurability restored to `{next_tool.max_durability}`.",
            color=discord.Color.green(),
        )
        await msg.edit(content=None, embed=done_embed, view=None)
        await self.db_utils.clear_cached_loadout(player.id)
        unlocked = await self.sync_player_achievements(ctx.author)
        if unlocked:
            await self.announce_achievement_unlocks(ctx.channel, ctx.author, unlocked)

    @miner_group.command(name="leaderboard", aliases=["lb"], description="View the leaderboard.")
    @ensure_db_connection()
    async def miner_leaderboard_from_group(self, ctx: commands.Context, local: bool = True):
        """View the leaderboard."""
        await LeaderboardView(self.bot, ctx, local=local).start()

    @commands.hybrid_command(name="minerlb", description="View the leaderboard.")
    @commands.guild_only()
    @ensure_db_connection()
    async def miner_leaderboard(self, ctx: commands.Context, local: bool = True):
        """View the leaderboard."""
        await LeaderboardView(self.bot, ctx, local=local).start()

    @miner_group.command(name="convert", description="Convert resources to economy credits (if enabled).")
    @ensure_db_connection()
    async def miner_convert_group(
        self,
        ctx: commands.Context,
        resource: constants.Resource,
        amount: commands.positive_int,
    ):
        """Convert resources to economy credits (if enabled).

        **Arguments:**
        `resource`: The type of resource to convert (stone, iron, gems).
        `amount`: The amount of the resource to convert.
        """
        if await bank.is_global():
            settings = await self.db_utils.get_create_global_settings()
        else:
            settings = await self.db_utils.get_create_guild_settings(ctx.guild)
        if not settings.conversion_enabled:
            return await ctx.send("Resource conversion is not enabled.", ephemeral=True)
        conversion_ratio: float = getattr(settings, f"{resource}_convert_rate")
        if not conversion_ratio or conversion_ratio <= 0:
            return await ctx.send("No conversion rate set for that resource.", ephemeral=True)

        player = await self.db_utils.get_create_player(ctx.author)
        resource_balance: int = getattr(player, resource, 0) or 0
        creditsname = await bank.get_currency_name(ctx.guild)
        if amount > resource_balance:
            grammar = "that many" if resource == "gems" else "that much"
            return await ctx.send(f"You do not have {grammar} {resource.title()}!", ephemeral=True)
        if conversion_ratio > amount:
            return await ctx.send(
                f"You need to convert at least `{conversion_ratio}` {resource.title()} to receive {creditsname}.",
                ephemeral=True,
            )
        # Conversion ratio can be a float between 0 and infinity
        credits_to_give = math.floor(amount / conversion_ratio)
        amount_to_deduct = round(credits_to_give * conversion_ratio)

        if credits_to_give == 0:
            return await ctx.send(
                f"You need to convert at least `{conversion_ratio}` {resource.title()} to receive 1 {creditsname}.",
                ephemeral=True,
            )

        try:
            await bank.deposit_credits(ctx.author, credits_to_give)
        except BalanceTooHigh as e:
            await bank.set_balance(ctx.author, e.max_balance)
        await player.update_self({getattr(Player, resource): max(0, getattr(player, resource) - amount_to_deduct)})

        return await ctx.send(
            f"{ctx.author.mention}, you have converted `{humanize_number(amount_to_deduct)}` {resource.title()} into `{humanize_number(credits_to_give)}` {creditsname}."
        )

    @miner_group.command(name="guide", description="Overview of how Miner works and core commands.")
    @ensure_db_connection()
    async def miner_guide(self, ctx: commands.Context):
        """Send an in-game guide covering the core loop, spawns, overswing, and repairs."""

        description = (
            "Chat in mining-enabled channels to track your recent activity, "
            "then use `/rock` to spawn a rock based on your group's average tool tier. Mine rocks to earn resources!"
        )
        embed = discord.Embed(
            title="Miner Guide",
            description=description,
            color=discord.Color.gold(),
        )

        spawn_text = (
            "• Use `/rock` to attempt to spawn a rock in a mining-enabled channel.\n"
            "• There is a cooldown (default 5 minutes) between rocks, shared by the whole server "
            "or counted per channel if the server turned that on.\n"
            "• You also have your own cooldown of the same length across all channels and servers.\n"
            "• Rock quality is determined by the average tool tier and number of recent active miners.\n"
            "• Chat in mining channels to be counted as an active miner for quality scaling."
        )
        embed.add_field(name="Spawning Rocks", value=spawn_text, inline=False)

        modifiers_text = (
            "Rocks can spawn with **modifiers** - special affixes that alter their stats:\n"
            f"• {constants.MODIFIERS['electrified'].emoji} **Electrified**: +20% loot, +50% volatility\n"
            f"• {constants.MODIFIERS['crystalline'].emoji} **Crystalline**: +30% loot, +15% HP\n"
            f"• {constants.MODIFIERS['volatile'].emoji} **Volatile**: +30% volatility, unpredictable\n"
            f"• {constants.MODIFIERS['enchanted'].emoji} **Enchanted**: +15% loot, -20% volatility, lucky\n"
            f"• {constants.MODIFIERS['fortified'].emoji} **Fortified**: +40% HP, -10% loot\n"
            f"• {constants.MODIFIERS['blessed'].emoji} **Blessed**: +25% loot, -50% volatility. Rare blessing!\n"
            "Use the **Inspect** button to see a rock's modifiers before mining!"
        )
        embed.add_field(name="Rock Modifiers", value=modifiers_text, inline=False)

        overswing_text = (
            "• Swinging faster than the cooldown causes slips (overswing).\n"
            "• Overswing can damage your tool and may shatter it if durability is low.\n"
            "• Use steady timing to avoid overswing penalties and protect durability."
        )
        embed.add_field(name="Mining & Overswing", value=overswing_text, inline=False)

        spots_text = (
            "• Bigger rocks sometimes show an extra button for a few seconds.\n"
            "• **Weak spot**: the first miner to click it lands a big hit.\n"
            "• **Gem vein**: the first miner to click it grabs bonus gems.\n"
            "• You have to hit the rock first, and the click never counts toward overswing."
        )
        embed.add_field(name="Weak Spots & Gem Veins", value=spots_text, inline=False)

        performance_text = (
            "Your payout now includes a **performance bonus** based on how well you mine each rock:\n"
            "• Score combines damage share, swing control (fewer overswings), and active hit count\n"
            "• Score 70+ = +3% loot bonus\n"
            "• Score 80+ = +5% loot bonus\n"
            "• Score 90+ = +8% loot bonus\n"
            "• Gem bonus is capped at +8% for economy safety"
        )
        embed.add_field(name="Loot Performance Bonuses", value=performance_text, inline=False)

        synergy_text = (
            "Mining with a balanced crew can activate **party synergy** bonuses:\n"
            "• **Breaker** brings strong damage share\n"
            "• **Stabilizer** keeps overswings low\n"
            "• **Finisher** dominates the last chunk of rock HP\n"
            "• 2 roles = +2% stone/iron for the crew\n"
            "• 3 roles = +4% stone/iron for the crew\n"
            "• Active role holders save 1 durability when wear is applied"
        )
        embed.add_field(name="Party Synergy", value=synergy_text, inline=False)

        durability_text = (
            "• Every hit reduces durability; breaking a tool downgrades it.\n"
            "• Repairs cost a fraction of the upgrade resources via `[p]miner repair true`.\n"
            "• Higher-tier pickaxes cost more to repair, so upkeep matters more later on.\n"
            "• Upgrade tools with `[p]miner upgrade` to increase power and max durability."
        )
        embed.add_field(name="Durability & Repairs", value=durability_text, inline=False)
        perks_text = (
            f"• Spend stone, iron and gems on permanent perks with `{ctx.clean_prefix}miner perks`.\n"
            f"• Perk slots: {perks.slots_text()}.\n"
            "• Perks stay through upgrades and repairs.\n"
            "• A pickaxe that shatters or wears out loses its perks."
        )
        embed.add_field(name="Pickaxe Perks", value=perks_text, inline=False)

        p = ctx.clean_prefix
        commands_text = (
            f"`{p}miner inventory` - view your tool, durability, and resources.\n"
            f"`{p}miner trade @user` - trade resources with others.\n"
            f"`{p}rock` - attempt to spawn a rock in this mining channel.\n"
            f"`{p}minerset view` - (admins) list enabled channels and cooldown settings."
        )
        embed.add_field(name="Helpful Commands", value=commands_text, inline=False)

        embed.set_footer(
            text="Need more help? Ask your admins to review `[p]minerset view` for server-specific settings."
        )

        await ctx.send(embed=embed)

    def spawn_wait_text(
        self, ctx: commands.Context, settings: GuildSettings, global_settings: GlobalSettings
    ) -> str | None:
        """Tell the player when they can use `/rock` here, or return None if they can now."""
        seconds = global_settings.spawn_cooldown_seconds
        if settings.channel_cooldowns and global_settings.allow_channel_cooldowns:
            place_wait = self.get_spawn_wait("channel", ctx.channel.id, seconds)
        else:
            place_wait = self.get_spawn_wait("guild", ctx.guild.id, seconds)
        player_wait = self.get_spawn_wait("user", ctx.author.id, seconds)

        wait = max(place_wait, player_wait)
        if wait <= 0:
            return None
        ready_timestamp = int(discord.utils.utcnow().timestamp() + math.ceil(wait))
        # Both timers start together, so a longer player wait means their last rock was somewhere else
        if player_wait > place_wait:
            reason = "You recently summoned a rock in another channel or server."
        else:
            reason = "Rock spawn cooldown is active."
        return f"{reason} You can summon more rocks <t:{ready_timestamp}:R>."

    @commands.hybrid_command(name="rock", description="Attempt to spawn a rock in this mining channel.")
    @commands.guild_only()
    @ensure_db_connection()
    async def spawn_rock(self, ctx: commands.Context):
        """Attempt to spawn a rock in this mining channel.

        Has a cooldown (default 5 minutes) for the server or channel, and one for you.
        Rock quality scales with the average tool tier and player count of recent chatters.
        """
        if isinstance(ctx.channel, discord.Thread):
            return await ctx.send("Rocks can't be mined in threads.", ephemeral=True)

        # Check if this is an active mining channel
        if ctx.channel.id not in self.active_channels:
            return await ctx.send(
                "Rocks cannot spawn in this channel. Ask an admin to enable it with `/minerset toggle`.",
                ephemeral=True,
            )

        settings = await self.db_utils.get_create_guild_settings(ctx.guild.id)
        global_settings = await self.db_utils.get_create_global_settings()
        view = None

        try:
            async with self.get_spawn_lock("guild", ctx.guild.id), self.get_spawn_lock("user", ctx.author.id):
                wait_text = self.spawn_wait_text(ctx, settings, global_settings)
                if wait_text:
                    return await ctx.send(wait_text, ephemeral=True)

                rock_type_result = self.choose_rock_type(ctx.channel.id)
                modifiers = self.choose_modifiers(rock_type_result)

                ping = await self.notify_spawn_subscribers(ctx.guild, settings, rock_type_result)

                rock: constants.RockType = constants.ROCK_TYPES[rock_type_result]
                view = RockView(self, rock, modifiers, ping=ping)
                # Sending through ctx also answers /rock when it is used as a slash command
                await view.start(ctx)
                # Consume cooldown only after the rock message is successfully posted.
                self.record_spawn(ctx.guild.id, ctx.channel.id, ctx.author.id)

            if view is not None:
                await view.wait()
        except Exception as e:
            log.error(f"Error spawning rock in {ctx.channel.id}: {e}")
            await ctx.send("An error occurred while spawning the rock.", ephemeral=True)

    async def build_achievement_cards(
        self,
        user: discord.User | discord.Member,
        unlocked_rows: list,
    ) -> list[CategoryCard]:
        stats = await self.get_player_achievement_stats(user)
        resource_lower_bounds = await self.db_utils.get_player_resource_lower_bounds(user)
        unlocked_lookup = {row.key: row for row in unlocked_rows}
        cards: list[CategoryCard] = []
        for category, items in achievements.iter_achievements_by_category():
            lines: list[str] = []
            for item in items:
                unlocked = unlocked_lookup.get(item.key)
                progress = None
                if unlocked is None:
                    progress = achievement_progress.progress_line(
                        item, stats, resource_lower_bounds, set(unlocked_lookup)
                    )
                lines.append(achievement_progress.achievement_line(item, unlocked, progress))
            unlocked_count = sum(1 for item in items if item.key in unlocked_lookup)
            cards.append(CategoryCard(category, lines, unlocked_count, len(items)))
        return cards
