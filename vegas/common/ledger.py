"""The money log: the words its rows use, how long rows are kept, and a player's history as lines to read"""

import typing as t

from redbot.core.i18n import Translator
from redbot.core.utils.chat_formatting import humanize_number

from ..db.tables import Ledger
from .catalog import FREE_SPIN, GAME_NAMES

_ = Translator("Vegas", __file__)

# What happened, stored as plain words so the database reads without a key
BET = "bet"
EXTRA = "extra bet"
WIN = "win"
RETURNED = "returned"
HELD = "held"
RELEASED = "released"
BUY_IN = "buy-in"
TOP_UP = "top-up"
CASH_OUT = "cash-out"
HAND = "hand"
WIPED = "wiped"

# Why, when the action alone doesn't say
PAYOUT_LIMIT = "payout limit"
BANK_FULL = "bank full"
STOOD_UP = "stood up"
DISCONNECTED = "disconnected"
TABLE_CLOSED = "table closed"
CRASH_REFUND = "crash refund"
REFUND = "refund"
WAR_BET = "war bet"
WON_POT = "won"
GOLD_SPIN = "gold spin"

KEEP_SECONDS = 90 * 86400
PRUNE_EVERY = 86400
# The most rows one history lookup reads, newest first
HISTORY_ROWS = 1000


def when(at: float) -> str:
    """Discord time markup, so each reader sees their own time zone"""
    return f"<t:{int(at)}:d> <t:{int(at)}:T>"


def signed(amount: int) -> str:
    return ("+" if amount >= 0 else "-") + humanize_number(abs(amount))


def game_name(game: str) -> str:
    if game == FREE_SPIN:
        return _("Free spin")
    return GAME_NAMES.get(game, game) if game else _("Pending credits")


def row_line(row: Ledger) -> str:
    if row.action == HAND:
        text = _("{time} **{game}** hand {change}: chips {before} → {after}").format(
            time=when(row.at),
            game=game_name(row.game),
            change=signed(row.amount),
            before=humanize_number(row.stack_before),
            after=humanize_number(row.stack_after),
        )
    elif row.bank_before is None:
        # Held winnings wiped by a reset: no bank or chips moved
        text = _("{time} **{game}** {action} {amount}").format(
            time=when(row.at), game=game_name(row.game), action=row.action, amount=humanize_number(row.amount)
        )
    else:
        text = _("{time} **{game}** {action} {amount}: {before} → {after}").format(
            time=when(row.at),
            game=game_name(row.game),
            action=row.action,
            amount=humanize_number(row.amount),
            before=humanize_number(row.bank_before),
            after=humanize_number(row.bank_after),
        )
    return f"{text} ({row.note})" if row.note else text


def hidden_line(rows: list[Ledger]) -> str:
    """A run of moves from another server's casino, as one line: the bank they share is all that matters here"""
    net = sum(row.bank_after - row.bank_before for row in rows)
    if len(rows) == 1:
        text = _("{time} Vegas, another server: {change} over 1 move")
    else:
        text = _("{time} Vegas, another server: {change} over {count} moves")
    return text.format(time=when(rows[-1].at), change=signed(net), count=len(rows))


def gap_line(prev: Ledger, row: Ledger) -> str:
    return _("⚠️ **Outside Vegas: {change}** between {start} and {end}").format(
        change=signed(row.bank_before - prev.bank_after), start=when(prev.at), end=when(row.at)
    )


def history_lines(rows: list[Ledger], shown: t.Callable[[Ledger], bool]) -> list[str]:
    """A player's rows (oldest first) as lines to read, newest first. Where one bank row ends on a balance the next
    doesn't start from, the difference moved outside Vegas, and a warning line says how much and when. Rows shown()
    rejects are folded into one line per run"""
    lines: list[str] = []
    hidden: list[Ledger] = []
    prev = None

    def flush() -> None:
        if hidden:
            lines.append(hidden_line(hidden))
            hidden.clear()

    for row in rows:
        if row.bank_before is not None and prev is not None and prev.bank_after != row.bank_before:
            flush()
            lines.append(gap_line(prev, row))
        if shown(row):
            flush()
            lines.append(row_line(row))
        elif row.bank_before is not None:
            # Another server's Hold'em hands never touch the shared bank, so they aren't counted as moves
            hidden.append(row)
        if row.bank_after is not None:
            prev = row
    flush()
    return lines[::-1]
