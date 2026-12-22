"""Bets, payouts and cooldowns, the same for every game: the original's GameEngine, with its fixes"""

import asyncio
import logging
import math
import time
import typing as t
from dataclasses import dataclass

from redbot.core import bank
from redbot.core.errors import BalanceTooHigh
from redbot.core.i18n import Translator
from redbot.core.utils.chat_formatting import humanize_number

from ..db.tables import Ledger, Player
from .catalog import FREE_SPIN, GAME_NAMES, HOLDEM, NO_BET_RANGE, NO_MULTIPLIER
from .freespin import CARD, day_of, draw, prizes
from .ledger import (
    BANK_FULL,
    BET,
    BUY_IN,
    CASH_OUT,
    EXTRA,
    GOLD_SPIN,
    HELD,
    PAYOUT_LIMIT,
    RELEASED,
    RETURNED,
    WAR_BET,
    WIN,
    WIPED,
)
from .memberships import perks_for
from .store import Store

_ = Translator("Vegas", __file__)

log = logging.getLogger("red.vrt.vegas.money")


class RedBank:
    """Red's bank, behind the few calls the casino makes, so tests can use a stand-in"""

    async def balance(self, who) -> int:
        return await bank.get_balance(who)

    async def can_spend(self, who, amount: int) -> bool:
        return await bank.can_spend(who, amount)

    async def withdraw(self, who, amount: int) -> None:
        await bank.withdraw_credits(who, amount)

    async def deposit(self, who, amount: int) -> int:
        """Adds the amount and returns the new balance. Over the bank's maximum, the balance becomes the maximum"""
        try:
            return await bank.deposit_credits(who, amount)
        except BalanceTooHigh as e:
            log.debug("Deposit hit the bank's maximum balance of %s", e.max_balance)
            return await bank.set_balance(who, e.max_balance)

    async def room(self, who) -> int:
        """How much more the bank can hold for this account"""
        guild = getattr(who, "guild", None)
        limit = await bank.get_max_balance(guild) if guild is not None else await bank.get_max_balance()
        return max(0, limit - await bank.get_balance(who))

    async def can_receive(self, who, amount: int) -> bool:
        return amount <= await self.room(who)

    async def is_global(self) -> bool:
        return await bank.is_global()

    async def currency(self, guild) -> str:
        return await bank.get_currency_name(guild)


# How long a player who left a Hold'em table must come back with at least what they left with
RATHOLE_SECONDS = 1800


@dataclass
class CashOut:
    paid: int  # what went into the bank
    held: int  # what the bank had no room for, now pending credits
    balance: int


@dataclass
class Payout:
    total: int  # what the win paid, bonus included, or what was held
    bonus: int  # the part of total that came from the membership bonus
    held: bool  # the payout limit held total as pending credits
    returned: int  # a stake given back as it was, never multiplied (War's war bet)
    balance: int


@dataclass
class FreeSpin:
    size: int  # the size of slice the wheel stopped on, 0 to 4
    won: int
    gold: bool
    held: bool  # the payout limit held won as pending credits
    card: int  # spins on the card with this one, 7 for the gold spin
    again: bool  # the day's spin was taken before, and this is that same one
    prizes: list[int]  # what each size of slice shows, smallest first


@dataclass(frozen=True)
class Terms:
    """What a bet's payout follows, read when the stake is taken: settings changed mid-round wait for the next bet"""

    scope: int  # where the win is counted and a held win waits, even if the mode switches mid-round
    multiplier: float
    bonus: float  # the membership's bonus multiplier
    limit_on: bool
    limit_amount: int


def fmt_seconds(seconds: int) -> str:
    """12 hours, 1 minute and 5 seconds"""
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    parts = []
    if hours:
        parts.append(_("1 hour") if hours == 1 else _("{count} hours").format(count=hours))
    if minutes:
        parts.append(_("1 minute") if minutes == 1 else _("{count} minutes").format(count=minutes))
    if seconds:
        parts.append(_("1 second") if seconds == 1 else _("{count} seconds").format(count=seconds))
    if not parts:
        return _("0 seconds")
    if len(parts) == 1:
        return parts[0]
    return _("{rest} and {last}").format(rest=", ".join(parts[:-1]), last=parts[-1])


def raised_max(min_bet: int | None, max_bet: int | None, boost: float) -> int | None:
    """A player's max bet after their membership's max bet multiplier. A game with one fixed bet stays fixed"""
    if min_bet is None or max_bet is None or min_bet == max_bet:
        return max_bet
    return round(max_bet * boost)


def range_problem(key: str, min_bet: int | None, max_bet: int | None, amount: int, currency: str) -> str | None:
    if key in NO_BET_RANGE:
        return _("You need some {currency} to go all in.").format(currency=currency) if amount <= 0 else None
    if min_bet is None or max_bet is None or min_bet <= amount <= max_bet:
        return None
    if min_bet == max_bet:
        return _("Bets here are exactly {amount}.").format(amount=humanize_number(min_bet))
    return _("Bets here are {low} to {high}.").format(low=humanize_number(min_bet), high=humanize_number(max_bet))


class Money:
    def __init__(self, store: Store, bank_: t.Any, clock: t.Callable[[], float] = time.time):
        self.store = store
        self.bank = bank_
        self.clock = clock
        # One lock per player: Red's bank may be global while the casino runs per server, so the same account can
        # play in two servers at once
        self.locks: dict[int, asyncio.Lock] = {}
        # What players last left a Hold'em table with, and when
        self.left: dict[tuple[int, int], tuple[int, float]] = {}

    def lock(self, scope: int, user_id: int) -> asyncio.Lock:
        return self.locks.setdefault(user_id, asyncio.Lock())

    async def ready_in(self, scope: int, user_id: int, key: str) -> int:
        """Whole seconds until the player may play the game again, after their membership's reduction. Uses the
        game's cooldown as set now, so a changed cooldown reaches players already waiting"""
        row = await self.store.player_game(scope, user_id, key)
        game = await self.store.game(scope, key)
        perks = await perks_for(self.store, scope, user_id)
        return max(0, math.ceil(row.played_at + game.cooldown - perks.reduction - self.clock()))

    async def access_problem(self, scope: int, member, key: str) -> str | None:
        """Why the player can't use the game at all: the casino or game is closed, or their access is too low"""
        name = GAME_NAMES[key]
        casino = await self.store.casino(scope)
        game = await self.store.game(scope, key)
        perks = await perks_for(self.store, scope, member.id)
        if not casino.is_open:
            return _("The casino is closed.")
        if not game.is_open:
            return _("{game} is closed.").format(game=name)
        if game.access > perks.access:
            return _("{game} needs access level {needed}. Yours is {level}. A higher membership unlocks it.").format(
                game=name, needed=game.access, level=perks.access
            )
        return None

    async def problem(self, scope: int, member, key: str, amount: int, choice_problem: str | None = None) -> str | None:
        """Why the bet can't be placed, checked in the original's order, or None when it can"""
        name = GAME_NAMES[key]
        if closed := await self.access_problem(scope, member, key):
            return closed
        game = await self.store.game(scope, key)
        perks = await perks_for(self.store, scope, member.id)
        if choice_problem:
            return choice_problem
        top = raised_max(game.min_bet, game.max_bet, perks.bet_boost)
        currency = await self.bank.currency(getattr(member, "guild", None))
        if out_of_range := range_problem(key, game.min_bet, top, amount, currency):
            return out_of_range
        if not await self.bank.can_spend(member, amount):
            return _("You don't have enough {currency} for that bet.").format(currency=currency)
        wait = await self.ready_in(scope, member.id, key)
        if wait > 0:
            return _("{game} is ready again in {time}.").format(game=name, time=fmt_seconds(wait))
        return None

    async def terms(self, scope: int, user_id: int, key: str) -> Terms:
        """The payout terms in force now, for a bet about to be placed"""
        game = await self.store.game(scope, key)
        casino = await self.store.casino(scope)
        perks = await perks_for(self.store, scope, user_id)
        return Terms(scope, game.multiplier or 0, perks.bonus, casino.limit_on, casino.limit_amount)

    async def record(
        self,
        scope: int,
        member,
        game: str,
        action: str,
        amount: int,
        before: int | None,
        after: int | None,
        note: str = "",
    ) -> None:
        """Writes one money log row. Callers hold the player's lock, so row ids follow the order of their bank changes.
        A failed write is logged and never stops the move it records"""
        try:
            guild = getattr(member, "guild", None)
            row = Ledger(
                at=self.clock(),
                scope=scope,
                # A plain user (a global bank's crash refund) has no server; a server's own casino scope is its id
                guild_id=guild.id if guild is not None else scope,
                user_id=member.id,
                game=game,
                action=action,
                amount=amount,
                bank_before=before,
                bank_after=after,
                note=note,
            )
            await self.store.add_ledger(row)
        except Exception as e:
            log.exception(
                "Couldn't log player %s's %s %s of %s (scope %s, bank %s -> %s, note %r)",
                member.id,
                game,
                action,
                amount,
                scope,
                before,
                after,
                note,
                exc_info=e,
            )

    async def stake(self, scope: int, member, key: str, amount: int, choice_problem: str | None = None) -> str | None:
        """Takes the bet when every check passes, counts the game as played and starts its cooldown.
        Returns the problem instead when one fails"""
        async with self.lock(scope, member.id):
            problem = await self.problem(scope, member, key, amount, choice_problem)
            if problem:
                return problem
            before = await self.bank.balance(member)
            await self.bank.withdraw(member, amount)
            await self.record(scope, member, key, BET, amount, before, await self.bank.balance(member))
            row = await self.store.player_game(scope, member.id, key)
            row.played += 1
            row.played_at = self.clock()
            await row.save()
        return None

    async def buy_in(
        self, scope: int, member, key: str, amount: int, low: int, high: int, action: str = BUY_IN
    ) -> str | None:
        """Takes a poker buy-in or top-up (action says which) out of the bank. No cooldown and no max bet boost.
        Returns the problem instead when one fails"""
        async with self.lock(scope, member.id):
            if problem := await self.access_problem(scope, member, key):
                return problem
            if not low <= amount <= high:
                return _("Buy-ins here are {low} to {high}.").format(
                    low=humanize_number(low), high=humanize_number(high)
                )
            if not await self.bank.can_spend(member, amount):
                currency = await self.bank.currency(getattr(member, "guild", None))
                return _("You don't have enough {currency} for that buy-in.").format(currency=currency)
            before = await self.bank.balance(member)
            await self.bank.withdraw(member, amount)
            await self.record(scope, member, key, action, amount, before, await self.bank.balance(member))
        return None

    async def cash_out(self, scope: int, member, amount: int, note: str = "") -> CashOut:
        """Returns a poker stack to the bank. What a full bank can't hold becomes pending credits. note says why the
        player left, for the money log"""
        async with self.lock(scope, member.id):
            before = await self.bank.balance(member)
            paid = min(amount, await self.bank.room(member))
            held = amount - paid
            balance = await self.bank.deposit(member, paid) if paid else before
            # Logged even when a full bank takes nothing, so the row still says why the player left
            await self.record(scope, member, HOLDEM, CASH_OUT, paid, before, balance, note)
            if held:
                await self.store.add_pending(scope, member.id, held)
                await self.record(scope, member, HOLDEM, HELD, held, balance, balance, BANK_FULL)
        return CashOut(paid=paid, held=held, balance=balance)

    async def count_hand(self, scope: int, user_id: int, key: str, won: bool) -> None:
        """A hand dealt to the player counts as played, and as won when they took a pot"""
        row = await self.store.player_game(scope, user_id, key)
        row.played += 1
        if won:
            row.won += 1
        await row.save()

    def note_left(self, scope: int, user_id: int, amount: int) -> None:
        """Remembers what a player left a Hold'em table with, so sitting back down can't be for less (for a while)"""
        self.left[(scope, user_id)] = (amount, self.clock())

    def left_with(self, scope: int, user_id: int) -> int:
        amount, when = self.left.get((scope, user_id), (0, 0.0))
        return amount if self.clock() - when < RATHOLE_SECONDS else 0

    async def extra(self, scope: int, member, amount: int, game: str = "") -> bool:
        """A second stake mid-round (Blackjack's double, War's war bet). False when the player can't cover it"""
        async with self.lock(scope, member.id):
            if not await self.bank.can_spend(member, amount):
                return False
            before = await self.bank.balance(member)
            await self.bank.withdraw(member, amount)
            await self.record(scope, member, game, EXTRA, amount, before, await self.bank.balance(member))
        return True

    async def give_back(self, scope: int, member, amount: int, game: str = "", note: str = "") -> int:
        """Returns a stake as it was: a push, a surrender's half, or a refund. Not a win. note says which, for the
        money log; nothing is logged when nothing comes back"""
        async with self.lock(scope, member.id):
            before = await self.bank.balance(member)
            if amount <= 0:
                return before
            after = await self.bank.deposit(member, amount)
            await self.record(scope, member, game, RETURNED, amount, before, after, note)
            return after

    async def win(self, member, key: str, amount: int, terms: Terms, returned: int = 0) -> Payout:
        """Pays a win under the terms its bet was placed with. amount is what the original multiplied: the stake, or
        the stake times a game's factor"""
        async with self.lock(terms.scope, member.id):
            if key in NO_MULTIPLIER:
                total, bonus = amount, 0
            else:
                base = round(amount * terms.multiplier)
                total = round(base * terms.bonus)
                bonus = total - base
            row = await self.store.player_game(terms.scope, member.id, key)
            row.won += 1
            await row.save()
            held = terms.limit_on and total > terms.limit_amount
            before = await self.bank.balance(member)
            if held:
                await self.store.add_pending(terms.scope, member.id, total)
                balance = before
                await self.record(terms.scope, member, key, HELD, total, before, balance, PAYOUT_LIMIT)
            else:
                balance = await self.bank.deposit(member, total)
                await self.record(terms.scope, member, key, WIN, total, before, balance)
            if returned:
                after = await self.bank.deposit(member, returned)
                await self.record(terms.scope, member, key, RETURNED, returned, balance, after, WAR_BET)
                balance = after
        return Payout(total=total, bonus=bonus, held=held, returned=returned, balance=balance)

    async def spin_scope(self, scope: int) -> int:
        """Where the free spin's settings and cards are kept. Servers that share one bank share one spin a day, so a
        player can't collect the same credits in each of them"""
        return 0 if await self.bank.is_global() else scope

    async def free_spin(self, scope: int, member, rng) -> tuple[FreeSpin | None, str | None]:
        """Takes the player's free spin of the day and pays it, or says why not. Asking again the same day gives the
        same spin back and pays nothing, so a page that lost the answer can ask again"""
        async with self.lock(scope, member.id):
            casino = await self.store.casino(scope)
            home = await self.spin_scope(scope)
            settings = await self.store.casino(home)
            if not casino.is_open:
                return None, _("The casino is closed.")
            if not settings.spin_on:
                return None, _("The free spin is turned off.")
            player = await self.store.player(home, member.id)
            today = day_of(self.clock())
            if player.spin_day >= today:
                return self.spin_taken(player, settings.spin_average), None
            if await self.bank.room(member) <= 0:
                return None, _("Your balance is already at the maximum. Spend some first, then spin.")
            card = player.spin_card % CARD + 1
            wheel = prizes(settings.spin_average, card == CARD)
            size = draw(rng)
            held = casino.limit_on and wheel[size] > casino.limit_amount
            await self.take_spin(
                scope,
                member,
                player,
                {"spin_day": today, "spin_card": card, "spin_size": size, "spin_won": wheel[size], "spin_held": held},
            )
        return FreeSpin(size, wheel[size], card == CARD, held, card, again=False, prizes=wheel), None

    def spin_taken(self, player: Player, average: int) -> FreeSpin:
        """The spin the player already took today. The average may have changed since, so its own slice shows what it
        really won"""
        gold = player.spin_card == CARD
        wheel = prizes(average, gold)
        wheel[player.spin_size] = player.spin_won
        return FreeSpin(
            player.spin_size, player.spin_won, gold, player.spin_held, player.spin_card, again=True, prizes=wheel
        )

    async def take_spin(self, scope: int, member, player: Player, spin: dict) -> None:
        """Marks the spin as used, then pays it. The caller holds the player's lock"""
        before = {name: getattr(player, name) for name in spin}
        # Used before paid: a crash between the two loses that day's spin, where the other order could pay it twice
        await self.store.save_spin(player.id, **spin)
        try:
            await self.pay_spin(scope, member, spin["spin_won"], spin["spin_card"] == CARD, spin["spin_held"])
        except Exception as e:
            log.error("Couldn't pay player %s's free spin of %s, so it's theirs again", member.id, spin, exc_info=e)
            await self.store.save_spin(player.id, **before)
            raise

    async def pay_spin(self, scope: int, member, won: int, gold: bool, held: bool) -> None:
        before = await self.bank.balance(member)
        if held:
            await self.store.add_pending(scope, member.id, won)
            await self.record(scope, member, FREE_SPIN, HELD, won, before, before, PAYOUT_LIMIT)
            return
        after = await self.bank.deposit(member, won)
        await self.record(scope, member, FREE_SPIN, WIN, won, before, after, GOLD_SPIN if gold else "")

    async def reset(self, scope: int, member, what: str, admin: str) -> None:
        """Resets a player's cooldowns, stats, or everything. Everything deletes their row, held winnings included, so
        the money log says where those went and which admin did it"""
        async with self.lock(scope, member.id):
            pending = (await self.store.player(scope, member.id)).pending if what == "all" else 0
            await self.store.reset_player(scope, member.id, what)
            if pending > 0:
                await self.record(scope, member, "", WIPED, pending, None, None, f"reset by {admin}")

    async def release(self, scope: int, member) -> tuple[int, str | None]:
        """Pays out a player's pending credits. Returns the amount, or a problem and leaves them pending"""
        async with self.lock(scope, member.id):
            player = await self.store.player(scope, member.id)
            amount = player.pending
            if amount <= 0:
                currency = await self.bank.currency(getattr(member, "guild", None))
                return 0, _("They don't have any {currency} pending.").format(currency=currency)
            if not await self.bank.can_receive(member, amount):
                return amount, _("That would put them over the bank's maximum balance, so it stays pending.")
            before = await self.bank.balance(member)
            after = await self.bank.deposit(member, amount)
            await Player.update({Player.pending: Player.pending - amount}).where(Player.id == player.id)
            await self.record(scope, member, "", RELEASED, amount, before, after)
        return amount, None
