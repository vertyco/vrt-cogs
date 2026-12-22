import inspect
import json
import logging
import uuid
from abc import ABC
from datetime import datetime, timedelta, timezone

import discord
from redbot.core import Config, bank, modlog

from .abc import MixinMeta
from .common.ask_views import AskOperatorView

log = logging.getLogger("red.vrt.vrtutils.rpc")

# Discord's hard ceiling on a single timeout.
MAX_TIMEOUT_SECONDS = 28 * 24 * 60 * 60


class RPCMethods(MixinMeta, ABC):
    """Localhost JSON-RPC surface for ops automation.

    Red only serves these when started with --rpc, and the socket is bound to
    localhost, which is the access control: reaching it at all means shell on the
    box. Nothing here is exposed to guild users.

    The moderation methods deliberately reimplement what the stock Warnings/Mod
    command callbacks do rather than invoking the commands. Those callbacks need a
    discord Context built from a real Message, which an RPC caller does not have.
    The underlying work (config write, modlog case, DM) needs no ctx, so calling it
    directly is the honest path; the resulting cases are indistinguishable from
    ones a human moderator made and `[p]unwarn` / `[p]listcases` operate on them
    normally.

    Every mutating method takes an explicit `moderator_id`. Cases attribute to
    whoever the caller names, so the caller is responsible for naming itself and
    not borrowing a human's identity.
    """

    @property
    def _rpc_handlers(self) -> tuple:
        # Single source of truth so cog_load registers and cog_unload unregisters
        # the same set. register_rpc_handler raises on a duplicate name, so without
        # the matching unregister a reload (the old instance never cleans up) aborts
        # and the handler keeps serving stale code until a full restart. Unregister-
        # first on load lets a plain reload swap the handlers live, no reboot.
        return (
            self.rpc_quickpull,
            self.rpc_master,
            self.rpc_setattr,
            self.rpc_config_get,
            self.rpc_config_set,
            self.rpc_config_clear,
            self.rpc_casino_set_raw,
            self.rpc_voice_members,
            self.rpc_get_balance,
            self.rpc_deposit_credits,
            self.rpc_withdraw_credits,
            self.rpc_warn,
            self.rpc_unwarn,
            self.rpc_get_warnings,
            self.rpc_get_cases,
            self.rpc_timeout,
            self.rpc_untimeout,
            self.rpc_modnote,
            self.rpc_edit_case,
            self.rpc_delete_case,
            self.rpc_ask_operator,
            self.rpc_get_ask_answer,
        )

    # ------------------------------------------------------------------ helpers

    def _resolve(self, guild_id: int, user_id: int) -> tuple:
        """-> (guild, member, error_dict). Exactly one of member/error is None."""
        guild = self.bot.get_guild(int(guild_id))
        if guild is None:
            return None, None, {"ok": False, "error": f"guild not found: {guild_id}"}
        member = guild.get_member(int(user_id))
        if member is None:
            return guild, None, {"ok": False, "error": f"member not in guild: {user_id}"}
        return guild, member, None

    def _guard(self, guild: discord.Guild, member: discord.Member) -> dict:
        """Shared refusals. Mirrors the stock command checks minus the ctx ones."""
        if member.bot:
            return {"ok": False, "error": "target is a bot"}
        if member == guild.owner:
            return {"ok": False, "error": "target is the guild owner"}
        return None

    @staticmethod
    def _case_out(case) -> dict:
        return {
            "case_number": getattr(case, "case_number", None),
            "action_type": getattr(case, "action_type", None),
            "reason": getattr(case, "reason", None),
            "user_id": getattr(getattr(case, "user", None), "id", None),
            "moderator_id": getattr(getattr(case, "moderator", None), "id", None),
            "created_at": getattr(case, "created_at", None),
            "until": getattr(case, "until", None),
        }

    async def _mod_object(self, moderator_id: int):
        """A user object for the moderator, or a bare Object if we can't see them."""
        if moderator_id is None:
            return None
        moderator_id = int(moderator_id)
        return self.bot.get_user(moderator_id) or discord.Object(id=moderator_id)

    # -------------------------------------------------------------- moderation

    async def rpc_warn(
        self,
        guild_id: int,
        user_id: int,
        moderator_id: int,
        reason: str,
        points: int = 1,
    ) -> dict:
        """Warn a member. RPC equivalent of [p]warn, same records, no ctx.

        Writes the Warnings member config entry, DMs the member if the guild has
        DMs enabled, posts to the warn channel if that is enabled, and files a
        `warning` modlog case. The config key is a generated snowflake so that
        `[p]unwarn <user> <key>` works exactly as it does for a real warning.

        Registered guild reasons win over the free-text reason when the string
        matches one (same precedence as the command). Automated warn actions are
        NOT executed - those are command macros needing a ctx to invoke - but if
        the new point total crosses a configured threshold it is reported back in
        `action_pending` so the caller can run it by hand.
        """
        warnings_cog = self.bot.get_cog("Warnings")
        if warnings_cog is None:
            return {"ok": False, "error": "Warnings cog not loaded"}
        guild, member, err = self._resolve(guild_id, user_id)
        if err:
            return err
        if err := self._guard(guild, member):
            return err
        if int(moderator_id) == member.id:
            return {"ok": False, "error": "moderator and target are the same user"}
        points = int(points)

        config = warnings_cog.config
        guild_settings = await config.guild(guild).all()
        async with config.guild(guild).reasons() as registered:
            reason_type = registered.get(str(reason).lower())
        if reason_type is None:
            if not guild_settings["allow_custom_reasons"]:
                return {
                    "ok": False,
                    "error": "custom reasons are disabled and this is not a registered reason",
                    "registered": sorted(registered),
                }
            if points < 0:
                return {"ok": False, "error": "cannot apply negative points"}
            reason_type = {"description": str(reason), "points": points}

        now = datetime.now(timezone.utc)
        # Stock warn keys off ctx.message.id; a time-based snowflake keeps the key
        # shape (and therefore unwarn) identical without a message to key off.
        warn_key = str(discord.utils.time_snowflake(now))
        moderator = await self._mod_object(moderator_id)

        dm_failed = False
        if guild_settings["toggle_dm"]:
            title = "Warning"
            if guild_settings["show_mod"]:
                title = f"Warning from {moderator}"
            em = discord.Embed(
                title=title,
                description=reason_type["description"],
                color=await self.bot.get_embed_color(member),
            )
            em.add_field(name="Points", value=str(reason_type["points"]))
            try:
                await member.send(f"You have received a warning in {guild.name}.", embed=em)
            except discord.HTTPException:
                dm_failed = True

        member_settings = config.member(member)
        async with member_settings.warnings() as user_warnings:
            user_warnings[warn_key] = {
                "points": reason_type["points"],
                "description": reason_type["description"],
                "mod": int(moderator_id),
            }
        total = await member_settings.total_points() + reason_type["points"]
        await member_settings.total_points.set(total)

        # Actions are command macros (they need a ctx to invoke); surface instead.
        action_pending = None
        for action in guild_settings["actions"]:
            if total >= action["points"]:
                action_pending = action
                break

        if guild_settings["toggle_channel"]:
            channel = self.bot.get_channel(guild_settings["warn_channel"])
            if channel and channel.permissions_for(guild.me).send_messages:
                em = discord.Embed(
                    title="Warning from {}".format(moderator) if guild_settings["show_mod"] else "Warning",
                    description=reason_type["description"],
                    color=await self.bot.get_embed_color(channel),
                )
                em.add_field(name="Points", value=str(reason_type["points"]))
                try:
                    await channel.send(f"{member.mention} has been warned.", embed=em)
                except discord.HTTPException:
                    pass

        reason_msg = (
            f"{reason_type['description']}\nPoints: {reason_type['points']}"
            f"\n\nUse `[p]unwarn {member.id} {warn_key}` to remove this warning."
        )
        case = await modlog.create_case(
            self.bot,
            guild,
            now,
            "warning",
            member,
            moderator,
            reason_msg,
            until=None,
            channel=None,
        )
        return {
            "ok": True,
            "warning_id": warn_key,
            "user_id": member.id,
            "points": reason_type["points"],
            "total_points": total,
            "dm_sent": guild_settings["toggle_dm"] and not dm_failed,
            "dm_failed": dm_failed,
            "action_pending": action_pending,
            "case": self._case_out(case) if case else None,
        }

    async def rpc_unwarn(
        self,
        guild_id: int,
        user_id: int,
        warning_id: str,
        moderator_id: int,
        reason: str = None,
    ) -> dict:
        """Remove a warning by its id. RPC equivalent of [p]unwarn."""
        warnings_cog = self.bot.get_cog("Warnings")
        if warnings_cog is None:
            return {"ok": False, "error": "Warnings cog not loaded"}
        guild, member, err = self._resolve(guild_id, user_id)
        if err:
            return err
        config = warnings_cog.config
        member_settings = config.member(member)
        async with member_settings.warnings() as user_warnings:
            if str(warning_id) not in user_warnings:
                return {
                    "ok": False,
                    "error": f"no warning {warning_id} for this member",
                    "warning_ids": sorted(user_warnings),
                }
            removed = user_warnings.pop(str(warning_id))
        total = max(0, await member_settings.total_points() - removed["points"])
        await member_settings.total_points.set(total)
        case = await modlog.create_case(
            self.bot,
            guild,
            datetime.now(timezone.utc),
            "unwarned",
            member,
            await self._mod_object(moderator_id),
            reason or f"Warning {warning_id} removed",
            until=None,
            channel=None,
        )
        return {
            "ok": True,
            "removed": removed,
            "total_points": total,
            "case": self._case_out(case) if case else None,
        }

    async def rpc_get_warnings(self, guild_id: int, user_id: int) -> dict:
        """List a member's active warnings and point total. [p]warnings, as data."""
        warnings_cog = self.bot.get_cog("Warnings")
        if warnings_cog is None:
            return {"ok": False, "error": "Warnings cog not loaded"}
        guild = self.bot.get_guild(int(guild_id))
        if guild is None:
            return {"ok": False, "error": f"guild not found: {guild_id}"}
        # Works for members who have left: config.member_from_ids needs no member object.
        member_settings = warnings_cog.config.member_from_ids(int(guild_id), int(user_id))
        user_warnings = await member_settings.warnings()
        return {
            "ok": True,
            "user_id": int(user_id),
            "total_points": await member_settings.total_points(),
            "warnings": [
                {
                    "id": key,
                    "points": data.get("points"),
                    "description": data.get("description"),
                    "moderator_id": data.get("mod"),
                }
                for key, data in user_warnings.items()
            ],
        }

    async def rpc_get_cases(self, guild_id: int, user_id: int, limit: int = 0) -> dict:
        """Every modlog case filed against a member, oldest first. [p]listcases, as data.

        Reads through Red's own modlog API rather than the JSON store on disk, so
        it stays correct if the backend ever changes and never sees a half-written
        file.
        """
        guild = self.bot.get_guild(int(guild_id))
        if guild is None:
            return {"ok": False, "error": f"guild not found: {guild_id}"}
        try:
            cases = await modlog.get_cases_for_member(guild=guild, bot=self.bot, member_id=int(user_id))
        except discord.HTTPException as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}
        out = [self._case_out(c) for c in cases]
        out.sort(key=lambda c: c["case_number"] or 0)
        if limit:
            out = out[-int(limit) :]
        return {"ok": True, "user_id": int(user_id), "count": len(out), "cases": out}

    async def rpc_timeout(
        self,
        guild_id: int,
        user_id: int,
        moderator_id: int,
        duration_seconds: int,
        reason: str = None,
    ) -> dict:
        """Apply a native Discord timeout and file a modlog case.

        Discord caps a timeout at 28 days; anything longer is refused rather than
        silently clamped. Files a `timeout` case (registered by this cog on load).
        """
        guild, member, err = self._resolve(guild_id, user_id)
        if err:
            return err
        if err := self._guard(guild, member):
            return err
        duration_seconds = int(duration_seconds)
        if duration_seconds <= 0:
            return {"ok": False, "error": "duration must be positive"}
        if duration_seconds > MAX_TIMEOUT_SECONDS:
            return {
                "ok": False,
                "error": f"duration exceeds Discord's 28 day ceiling ({MAX_TIMEOUT_SECONDS}s)",
            }
        if not guild.me.guild_permissions.moderate_members:
            return {"ok": False, "error": "bot lacks moderate_members"}
        if member.top_role >= guild.me.top_role:
            return {"ok": False, "error": "target is equal or above the bot in the role hierarchy"}

        now = datetime.now(timezone.utc)
        until = now + timedelta(seconds=duration_seconds)
        try:
            await member.timeout(until, reason=reason)
        except discord.HTTPException as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}
        case = await modlog.create_case(
            self.bot,
            guild,
            now,
            "timeout",
            member,
            await self._mod_object(moderator_id),
            reason,
            until=until,
            channel=None,
        )
        return {
            "ok": True,
            "user_id": member.id,
            "until": until.isoformat(),
            "duration_seconds": duration_seconds,
            "case": self._case_out(case) if case else None,
        }

    async def rpc_untimeout(self, guild_id: int, user_id: int, moderator_id: int, reason: str = None) -> dict:
        """Lift a timeout early and file the matching case."""
        guild, member, err = self._resolve(guild_id, user_id)
        if err:
            return err
        if member.timed_out_until is None:
            return {"ok": False, "error": "member is not timed out"}
        try:
            await member.timeout(None, reason=reason)
        except discord.HTTPException as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}
        case = await modlog.create_case(
            self.bot,
            guild,
            datetime.now(timezone.utc),
            "untimeout",
            member,
            await self._mod_object(moderator_id),
            reason,
            until=None,
            channel=None,
        )
        return {"ok": True, "user_id": member.id, "case": self._case_out(case) if case else None}

    async def rpc_modnote(self, guild_id: int, user_id: int, moderator_id: int, note: str) -> dict:
        """File a `Mod Note` case against a user. No DM, no punishment, just the record."""
        guild = self.bot.get_guild(int(guild_id))
        if guild is None:
            return {"ok": False, "error": f"guild not found: {guild_id}"}
        target = guild.get_member(int(user_id)) or self.bot.get_user(int(user_id)) or discord.Object(id=int(user_id))
        case = await modlog.create_case(
            self.bot,
            guild,
            datetime.now(timezone.utc),
            "Mod Note",
            target,
            await self._mod_object(moderator_id),
            str(note),
            until=None,
            channel=None,
        )
        return {"ok": True, "user_id": int(user_id), "case": self._case_out(case) if case else None}


    async def rpc_edit_case(self, guild_id: int, case_number: int, reason: str) -> dict:
        """Rewrite the reason on an existing modlog case (edits the modlog message too)."""
        guild = self.bot.get_guild(int(guild_id))
        if guild is None:
            return {"ok": False, "error": f"guild not found: {guild_id}"}
        try:
            case = await modlog.get_case(int(case_number), guild, self.bot)
        except RuntimeError as e:
            return {"ok": False, "error": str(e)}
        await case.edit({"reason": str(reason)})
        return {"ok": True, "case": self._case_out(case)}

    async def rpc_delete_case(self, guild_id: int, case_number: int) -> dict:
        """Remove a modlog case outright (config entry + its modlog message)."""
        guild = self.bot.get_guild(int(guild_id))
        if guild is None:
            return {"ok": False, "error": f"guild not found: {guild_id}"}
        try:
            case = await modlog.get_case(int(case_number), guild, self.bot)
        except RuntimeError as e:
            return {"ok": False, "error": str(e)}
        msg_deleted = False
        if case.message:
            try:
                await case.message.delete()
                msg_deleted = True
            except Exception:
                pass
        await modlog._config.custom(modlog._CASES, str(guild.id), str(int(case_number))).clear()
        return {"ok": True, "case_number": int(case_number), "message_deleted": msg_deleted}

    # ---------------------------------------------------------- operator asks

    async def rpc_ask_operator(
        self,
        guild_id: int,
        channel_id: int,
        question: str,
        options: list,
        target_user_id: int = None,
        timeout_seconds: int = 3600,
        secret: bool = False,
    ) -> dict:
        """Post an interactive question to a channel and return an ask_id to poll.

        secret=True: a typed answer is never shown in the channel, and
        rpc_get_ask_answer hands it out once, then forgets it. options may be empty
        for a pure "Enter..." box.

        One button per option plus an 'Other...' free-text button. Answers land
        in self.pending_asks; poll with rpc_get_ask_answer. If target_user_id is
        set the message pings that user and only they may answer.
        """
        guild = self.bot.get_guild(int(guild_id))
        if guild is None:
            return {"ok": False, "error": f"guild not found: {guild_id}"}
        channel = self.bot.get_channel(int(channel_id))
        if channel is None:
            return {"ok": False, "error": f"channel not found: {channel_id}"}
        options = [str(o) for o in (options or [])]
        # 25 component ceiling minus headroom for the Other button; refuse, never truncate.
        if len(options) > 20:
            return {"ok": False, "error": "too many options"}

        ask_id = uuid.uuid4().hex
        description = str(question)
        if options:
            description += "\n\n" + "\n".join(f"{i}. {o}" for i, o in enumerate(options, start=1))
        embed = discord.Embed(
            title="NoA asks",
            description=description,
            color=await self.bot.get_embed_color(channel),
        )
        view = AskOperatorView(
            pending_asks=self.pending_asks,
            ask_id=ask_id,
            options=options,
            target_user_id=target_user_id,
            timeout_seconds=int(timeout_seconds),
            secret=bool(secret),
        )
        # The ping goes in the content: a mention inside an embed notifies nobody.
        target = discord.Object(id=int(target_user_id)) if target_user_id else None
        try:
            message = await channel.send(
                content=f"<@{target.id}>" if target else None,
                embed=embed,
                view=view,
                allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=[target] if target else False),
            )
        except discord.HTTPException as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}
        view.message = message
        self.pending_asks[ask_id] = {
            "message_id": message.id,
            "channel_id": channel.id,
            "guild_id": guild.id,
            "question": str(question),
            "options": options,
            "target_user_id": int(target_user_id) if target_user_id else None,
            "answered": False,
            "answer": None,
            "custom": False,
            "by_user_id": None,
            "ts": None,
            "timed_out": False,
            "secret": bool(secret),
        }
        return {"ok": True, "ask_id": ask_id, "message_id": message.id, "channel_id": channel.id}

    async def rpc_get_ask_answer(self, ask_id: str) -> dict:
        """Read the state of a question posted by rpc_ask_operator."""
        record = self.pending_asks.get(str(ask_id))
        if record is None:
            return {"ok": False, "error": "unknown ask_id"}
        if record.get("secret") and record["answered"]:
            # Hand a secret out once, then drop it from memory.
            self.pending_asks.pop(str(ask_id), None)
        return {
            "ok": True,
            "answered": record["answered"],
            "timed_out": record["timed_out"],
            "answer": record["answer"],
            "custom": record["custom"],
            "by_user_id": record["by_user_id"],
            "ts": record["ts"],
        }

    # ------------------------------------------------------------------ economy

    async def _vc_member(self, guild_id, user_id) -> tuple:
        """-> (guild, member, error_dict). Fetches from the API if not cached."""
        try:
            gid, uid = int(guild_id), int(user_id)
        except (TypeError, ValueError):
            return None, None, {"ok": False, "error": "guild_id and user_id must be integers"}
        guild = self.bot.get_guild(gid)
        if guild is None:
            return None, None, {"ok": False, "error": f"guild not found: {gid}"}
        member = guild.get_member(uid)
        if member is None:
            try:
                member = await guild.fetch_member(uid)
            except discord.NotFound:
                return guild, None, {"ok": False, "error": f"user {uid} is not a member of guild {gid}"}
            except discord.HTTPException as e:
                return guild, None, {"ok": False, "error": f"member fetch failed: {e}"}
        return guild, member, None

    async def rpc_get_balance(self, guild_id: int, user_id: int) -> dict:
        """Red bank balance for a guild member (bank is per-guild here). Read-only."""
        guild, member, err = await self._vc_member(guild_id, user_id)
        if err:
            return err
        return {
            "ok": True,
            "user_id": member.id,
            "balance": await bank.get_balance(member),
            "currency_name": await bank.get_currency_name(guild),
        }

    async def rpc_deposit_credits(
        self,
        guild_id: int,
        user_id: int,
        amount: int,
        reason: str,
        force: bool = False,
        audit_channel_id: int = 1226006586816729108,
    ) -> dict:
        """Deposit bank credits into a member's account and post an audit embed.

        Red's own set_balance event still fires (BankEvents), so the ledger gets its
        usual "Set Balance" line; the audit embed adds who sent it and why. Amounts
        over 1,000,000 need force=True. The audit post failing does not undo the deposit.
        """
        if isinstance(amount, bool) or not isinstance(amount, (int, str)):
            return {"ok": False, "error": "amount must be an integer"}
        try:
            amount = int(amount)
        except ValueError:
            return {"ok": False, "error": "amount must be an integer"}
        if amount <= 0:
            return {"ok": False, "error": "amount must be > 0"}
        if amount > 1_000_000 and not force:
            return {"ok": False, "error": "amount over 1,000,000 requires force=true"}
        reason = str(reason or "").strip()
        if not reason:
            return {"ok": False, "error": "reason is required"}
        guild, member, err = await self._vc_member(guild_id, user_id)
        if err:
            return err
        old_balance = await bank.get_balance(member)
        try:
            new_balance = await bank.deposit_credits(member, amount)
        except (ValueError, TypeError) as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}
        except bank.errors.BalanceTooHigh as e:
            return {"ok": False, "error": f"BalanceTooHigh: {e}"}
        currency = await bank.get_currency_name(guild)
        out = {"ok": True, "user_id": member.id, "amount": amount, "old_balance": old_balance, "new_balance": new_balance}
        channel = self.bot.get_channel(int(audit_channel_id))
        if channel is None:
            out["warning"] = f"audit channel not found: {audit_channel_id}"
            return out
        embed = discord.Embed(
            title="Bank Event: NoA Deposit",
            color=await self.bot.get_embed_color(channel),
            timestamp=datetime.now(timezone.utc),
        )
        embed.add_field(name="Recipient", value=f"{member.mention}\n`{member.id}`")
        embed.add_field(name="Amount", value=f"{amount:,} {currency}")
        embed.add_field(name="Old Balance", value=f"{old_balance:,}")
        embed.add_field(name="New Balance", value=f"{new_balance:,}")
        embed.add_field(name="Reason", value=reason[:1024], inline=False)
        try:
            msg = await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
            out["audit_message_id"] = msg.id
        except Exception as e:
            out["warning"] = f"audit post failed: {type(e).__name__}: {e}"
        return out

    async def rpc_withdraw_credits(
        self,
        guild_id: int,
        user_id: int,
        amount: int,
        reason: str,
        audit_channel_id: int = 1226006586816729108,
    ) -> dict:
        """Withdraw bank credits from a member's account and post an audit embed.

        Counterpart to rpc_deposit_credits (e.g. reversing a mistaken transfer). Refuses
        to take more than the member holds, so a balance never goes negative. Red's own
        set_balance event still fires (BankEvents). The audit post failing does not undo
        the withdrawal.
        """
        if isinstance(amount, bool) or not isinstance(amount, (int, str)):
            return {"ok": False, "error": "amount must be an integer"}
        try:
            amount = int(amount)
        except ValueError:
            return {"ok": False, "error": "amount must be an integer"}
        if amount <= 0:
            return {"ok": False, "error": "amount must be > 0"}
        reason = str(reason or "").strip()
        if not reason:
            return {"ok": False, "error": "reason is required"}
        guild, member, err = await self._vc_member(guild_id, user_id)
        if err:
            return err
        old_balance = await bank.get_balance(member)
        if amount > old_balance:
            return {"ok": False, "error": f"insufficient funds: balance {old_balance:,}, asked {amount:,}"}
        try:
            new_balance = await bank.withdraw_credits(member, amount)
        except (ValueError, TypeError) as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}
        currency = await bank.get_currency_name(guild)
        out = {"ok": True, "user_id": member.id, "amount": amount, "old_balance": old_balance, "new_balance": new_balance}
        channel = self.bot.get_channel(int(audit_channel_id))
        if channel is None:
            out["warning"] = f"audit channel not found: {audit_channel_id}"
            return out
        embed = discord.Embed(
            title="Bank Event: NoA Withdrawal",
            color=await self.bot.get_embed_color(channel),
            timestamp=datetime.now(timezone.utc),
        )
        embed.add_field(name="Member", value=f"{member.mention}\n`{member.id}`")
        embed.add_field(name="Amount", value=f"{amount:,} {currency}")
        embed.add_field(name="Old Balance", value=f"{old_balance:,}")
        embed.add_field(name="New Balance", value=f"{new_balance:,}")
        embed.add_field(name="Reason", value=reason[:1024], inline=False)
        try:
            msg = await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
            out["audit_message_id"] = msg.id
        except Exception as e:
            out["warning"] = f"audit post failed: {type(e).__name__}: {e}"
        return out

    # -------------------------------------------------------------- bot control

    async def rpc_voice_members(self, guild_id: int, channel_id: int, include_bots: bool = False) -> dict:
        """Members currently connected to a voice/stage channel, from the gateway cache.

        Discord's REST API does not expose channel occupants; that lives only in the
        gateway voice-state cache the bot already holds. Read-only. Returns id +
        display name + bot flag per member (bots dropped unless include_bots).
        """
        guild = self.bot.get_guild(int(guild_id))
        if guild is None:
            return {"ok": False, "error": f"guild not found: {guild_id}"}
        channel = guild.get_channel(int(channel_id))
        if channel is None:
            return {"ok": False, "error": f"channel not found: {channel_id}"}
        members = getattr(channel, "members", None)
        if members is None:
            return {"ok": False, "error": f"channel is not a voice/stage channel: {channel_id}"}
        out = [
            {"id": m.id, "name": m.display_name, "bot": m.bot}
            for m in members
            if include_bots or not m.bot
        ]
        return {
            "ok": True,
            "guild_id": int(guild_id),
            "channel_id": int(channel_id),
            "count": len(out),
            "members": out,
        }

    async def rpc_master(self, cog: str, method: str, args: list = None, kwargs: dict = None) -> dict:
        """Generic bot-control bridge: read or call any attribute on a loaded cog (or the bot).

        One RPC endpoint instead of one handler per feature. Pass cog="bot" to
        target the Red bot object; the cog name match is case-insensitive. `method`
        may be a dotted path to walk nested attributes (e.g. "db.get_conf"); the
        leaf is called with args/kwargs when callable, otherwise its value is
        returned (so the bridge reads attributes, not just calls methods). On a miss
        it reports the loaded cogs / available members. Args/kwargs must be JSON
        values; the result comes back as-is when JSON-serializable, else as repr().
        Localhost binding is the access control, same as quickpull. Ops automation
        only, nothing here is reachable by guild users.
        """
        args = args or []
        kwargs = kwargs or {}
        # Resolve the target cog (case-insensitive) or the bot object.
        if cog.lower() == "bot":
            target = self.bot
        else:
            target = self.bot.get_cog(cog)
            if target is None:
                match = next((c for c in self.bot.cogs if c.lower() == cog.lower()), None)
                target = self.bot.get_cog(match) if match else None
        if target is None:
            return {"ok": False, "error": f"cog not loaded: {cog}", "loaded_cogs": sorted(self.bot.cogs)}
        # Walk a (possibly dotted) attribute path; the leaf is read or called.
        obj = target
        path = method.split(".")
        for i, seg in enumerate(path):
            if not hasattr(obj, seg):
                where = ".".join([cog, *path[:i]])
                members = sorted(m for m in dir(obj) if not m.startswith("_"))
                return {"ok": False, "error": f"no attribute '{seg}' on {where}", "available": members}
            obj = getattr(obj, seg)
        # Leaf: call if callable, else return the value as-is.
        try:
            if callable(obj):
                result = obj(*args, **kwargs)
                if inspect.isawaitable(result):
                    result = await result
            else:
                result = obj
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}
        try:
            json.dumps(result)
            return {"ok": True, "result": result}
        except (TypeError, ValueError):
            return {"ok": True, "result": repr(result)}

    async def rpc_setattr(self, cog: str, path: list, value, call_after: list = None) -> dict:
        """Assign a nested attr/item on a loaded cog, then await no-arg methods.

        path: [["attr", name] | ["item", key], ...] walked from the cog root; the
        leaf is set to value. Dict keys arrive as strings (JS mangles big ints)
        and are coerced to the container's existing key type. NoA write bridge.
        """
        call_after = call_after or []
        target = self.bot if cog == "bot" else self.bot.get_cog(cog)
        if target is None:
            return {"ok": False, "error": f"cog not loaded: {cog}", "loaded_cogs": sorted(self.bot.cogs)}
        if not path:
            return {"ok": False, "error": "empty path"}

        def coerce(container, key):
            if isinstance(container, dict) and key not in container and container:
                kt = type(next(iter(container)))
                try:
                    return kt(key)
                except Exception:
                    return key
            if isinstance(container, (list, tuple)):
                return int(key)
            return key

        try:
            obj = target
            for kind, key in path[:-1]:
                obj = getattr(obj, key) if kind == "attr" else obj[coerce(obj, key)]
            kind, key = path[-1]
            if kind == "attr":
                setattr(obj, key, value)
            else:
                obj[coerce(obj, key)] = value
            ran = []
            for name in call_after:
                fn = getattr(target, name)
                res = fn()
                if inspect.isawaitable(res):
                    await res
                ran.append(name)
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}
        return {"ok": True, "set": path, "call_after": ran}

    # ----------------------------------------------------------- config bridge

    def config_group(self, cog: str, scope: str, ids: list, attr: str) -> tuple:
        """-> (cog_obj, group, error_dict). Exactly one of group/error is None.

        ids arrive as strings (JS mangles snowflakes past 2**53). The built-in
        scopes go through Config's public accessors, which want ints and need
        every primary key, so a partial key (all members of a guild) is refused
        rather than handed to the unsafe _get_base_group. Any other scope is a
        custom group, whose accessor takes the ids as strings.
        """
        target = self.bot.get_cog(cog)
        if target is None:
            match = next((c for c in self.bot.cogs if c.lower() == cog.lower()), None)
            target = self.bot.get_cog(match) if match else None
        if target is None:
            return None, None, {"ok": False, "error": f"cog not loaded: {cog}", "loaded_cogs": sorted(self.bot.cogs)}
        config = getattr(target, attr, None)
        if not isinstance(config, Config):
            configs = sorted(name for name, value in vars(target).items() if isinstance(value, Config))
            return target, None, {"ok": False, "error": f"{cog}.{attr} is not a Config", "config_attrs": configs}
        ids = [str(i) for i in (ids or [])]
        accessors = {
            "GLOBAL": (0, lambda: config),
            "GUILD": (1, lambda: config.guild_from_id(int(ids[0]))),
            "USER": (1, lambda: config.user_from_id(int(ids[0]))),
            "CHANNEL": (1, lambda: config.channel_from_id(int(ids[0]))),
            "ROLE": (1, lambda: config.role_from_id(int(ids[0]))),
            "MEMBER": (2, lambda: config.member_from_ids(int(ids[0]), int(ids[1]))),
        }
        scope_key = scope.upper()
        if scope_key in accessors:
            needed, accessor = accessors[scope_key]
            if len(ids) != needed:
                return target, None, {"ok": False, "error": f"scope {scope_key} takes {needed} id(s), got {len(ids)}"}
            try:
                return target, accessor(), None
            except ValueError:
                return target, None, {"ok": False, "error": f"ids must be whole numbers: {ids}"}
        if scope not in config.custom_groups:
            scopes = [*accessors, *sorted(config.custom_groups)]
            return target, None, {"ok": False, "error": f"unknown scope: {scope}", "scopes": scopes}
        needed = config.custom_groups[scope]
        if len(ids) != needed:
            return target, None, {"ok": False, "error": f"custom group {scope} takes {needed} id(s), got {len(ids)}"}
        return target, config.custom(scope, *ids), None

    @staticmethod
    async def config_read(group, path: list) -> tuple:
        """-> (found, value). A missing key is (False, None), never a raise."""
        try:
            return True, await group.get_raw(*path) if path else await group.all()
        except KeyError:
            return False, None

    async def rpc_config_get(
        self, cog: str, scope: str, ids: list = None, path: list = None, attr: str = "config"
    ) -> dict:
        """Read any Red Config value of a loaded cog. NoA config bridge, read side.

        scope: GLOBAL, GUILD, MEMBER, USER, CHANNEL, ROLE, or a custom group name.
        ids: that scope's primary keys as strings. path: keys below the group,
        read with get_raw (registered defaults included); empty returns the
        whole group.
        """
        path = [str(p) for p in (path or [])]
        _, group, err = self.config_group(cog, scope, ids, attr)
        if err:
            return err
        found, value = await self.config_read(group, path)
        if not found:
            return {"ok": False, "error": f"no key at path {path}"}
        return {"ok": True, "value": value}

    async def rpc_config_set(
        self,
        cog: str,
        scope: str,
        ids: list = None,
        path: list = None,
        value=None,
        attr: str = "config",
        call_after: list = None,
    ) -> dict:
        """Write one Red Config value with set_raw, then await no-arg cog methods.

        Refuses an empty path, so a whole group is never overwritten. Writes go
        straight to Config and skip the cog's own validation, so the caller must
        send a value the cog accepts. Returns the old value (null when the key
        was missing) and the value read back after the write. NoA write bridge.
        """
        path = [str(p) for p in (path or [])]
        if not path:
            return {"ok": False, "error": "empty path: refusing to overwrite a whole group"}
        target, group, err = self.config_group(cog, scope, ids, attr)
        if err:
            return err
        try:
            _, before = await self.config_read(group, path)
            await group.set_raw(*path, value=value)
            _, after = await self.config_read(group, path)
            ran = []
            for name in call_after or []:
                res = getattr(target, name)()
                if inspect.isawaitable(res):
                    await res
                ran.append(name)
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}
        log.info("config set %s %s %s %s: %r -> %r", cog, scope, ids, path, before, after)
        return {"ok": True, "before": before, "after": after, "call_after": ran}

    async def rpc_config_clear(
        self, cog: str, scope: str, ids: list = None, path: list = None, attr: str = "config"
    ) -> dict:
        """Clear one Red Config value with clear_raw, so it falls back to its default.

        Refuses an empty path. Returns the old value and the value read back
        afterwards (the registered default, or null when there is none).
        """
        path = [str(p) for p in (path or [])]
        if not path:
            return {"ok": False, "error": "empty path: refusing to clear a whole group"}
        _, group, err = self.config_group(cog, scope, ids, attr)
        if err:
            return err
        found, before = await self.config_read(group, path)
        if not found:
            return {"ok": False, "error": f"no key at path {path}"}
        try:
            await group.clear_raw(*path)
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}
        _, after = await self.config_read(group, path)
        log.info("config clear %s %s %s %s: %r -> %r", cog, scope, ids, path, before, after)
        return {"ok": True, "before": before, "after": after}

    async def rpc_casino_set_raw(self, guild_id: int, game: str, key: str, value) -> dict:
        """Set one Games.<game>.<key> value in the Casino (Redjumpman) cog's config.

        Casino's config is a Red `Config` Group (async I/O), not a plain attribute
        Tickets-style rpc_setattr can walk, so this mirrors the body of the
        `casinoset <min|max|cooldown|multiplier|access|open>` command callbacks
        (which need a ctx this bridge doesn't have) without touching any other
        game or key. Respects casino_is_global; NoA graft 2026-09-23, Luke msg
        1552356374363635723 (scheduled Double max -> 250).
        """
        cog = self.bot.get_cog("Casino")
        if cog is None:
            return {"ok": False, "error": "Casino not loaded"}
        try:
            is_global = await cog.casino_is_global()
            settings = cog.config if is_global else cog.config.guild_from_id(int(guild_id))
            before_all = await settings.Games.all()
            game_key = game.title()
            if game_key not in before_all:
                return {"ok": False, "error": f"unknown game: {game}", "games": sorted(before_all)}
            before = before_all[game_key]
            await settings.Games.set_raw(game_key, key, value=value)
            after_all = await settings.Games.all()
            after = after_all[game_key]
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}
        return {
            "ok": True,
            "guild_id": int(guild_id),
            "is_global": is_global,
            "game": game_key,
            "key": key,
            "before": before,
            "after": after,
        }

    async def rpc_quickpull(self, cogs: list, repo_name: str = "vrt-cogs") -> dict:
        """Update a downloader repo and reinstall + reload the given cogs.

        RPC equivalent of [p]quickpull (no dependency installs). Localhost
        binding is the access control. If 'vrtutils' itself is in the list,
        reload it via a separate call last; reloading the cog that owns this
        handler may drop the response.
        """
        downloader = self.bot.get_cog("Downloader")
        if downloader is None:
            return {"ok": False, "stage": "downloader", "output": "Downloader cog not loaded"}
        core = self.bot.get_cog("Core")
        if core is None:
            return {"ok": False, "stage": "reload", "output": "Core cog not loaded"}

        # Red 3.5.25 moved the install helpers off the Downloader cog into the
        # redbot.core._downloader module; older Red keeps them on the cog.
        try:
            from redbot.core import _downloader as dl  # type: ignore
        except ImportError:
            dl = None
        if dl is None or not hasattr(dl, "_install_cogs"):
            dl = downloader
        missing = [n for n in ("_repo_manager", "_install_cogs", "_save_to_installed") if not hasattr(dl, n)]
        if missing:
            return {"ok": False, "stage": "downloader", "output": f"Downloader API missing: {missing}"}

        repo, (old_commit, new_commit) = await dl._repo_manager.update_repo(repo_name)
        wanted = {str(c) for c in cogs}
        available = {cog.name: cog for cog in repo.available_cogs}
        missing = sorted(wanted - set(available))
        if missing:
            return {"ok": False, "stage": "lookup", "output": f"not in repo '{repo_name}': {missing}"}

        targets = [available[name] for name in sorted(wanted)]
        installed, failed = await dl._install_cogs(targets)
        if installed:
            await dl._save_to_installed(installed)
        reload_results = await core._reload([m.name for m in installed])
        return {
            "ok": not failed,
            "repo": repo_name,
            "old_commit": old_commit,
            "new_commit": new_commit,
            "installed": [m.name for m in installed],
            "failed": [c.name for c in failed],
            "reload": reload_results,
        }
