from piccolo.columns import BigInt, Boolean, ForeignKey, Integer, Real, Serial, Varchar
from piccolo.columns.base import OnDelete
from piccolo.table import Table, sort_table_classes

# "scope" is whose data a row belongs to: a server's id in server mode, 0 in global mode


class BotState(Table):
    id = Integer(primary_key=True, help_text="Always 1: there is one row")
    global_mode = Boolean(default=False)


class CasinoSettings(Table):
    id = BigInt(primary_key=True, help_text="Scope")
    # Empty default: an apostrophe in a column default breaks Piccolo's table SQL, and every new row gets CASINO_DEFAULTS
    name = Varchar(length=30, default="")
    is_open = Boolean(default=True)
    limit_on = Boolean(default=False)
    limit_amount = BigInt(default=10000)
    spin_on = Boolean(default=False, help_text="Every player gets a free spin a day")
    spin_average = BigInt(default=100, help_text="What a normal free spin pays on average")


class GameSettings(Table):
    id: Serial
    scope = BigInt(index=True)
    game = Varchar(length=16)
    is_open = Boolean(default=True)
    access = Integer(default=0)
    cooldown = Integer(default=5, help_text="Seconds")
    min_bet = BigInt(null=True, default=None)
    max_bet = BigInt(null=True, default=None)
    multiplier = Real(null=True, default=None)
    cut = Real(null=True, default=None, help_text="Hold'em: the casino's cut of each pot, in percent")
    jackpot = BigInt(null=True, default=None, help_text="Slots: the progressive jackpot, in hundredths of a credit")


class Membership(Table):
    id: Serial
    scope = BigInt(index=True)
    name = Varchar(length=32)
    color = Varchar(length=16, default="blue")
    access = Integer(default=0)
    reduction = Integer(default=0, help_text="Cooldown reduction in seconds")
    bonus = Real(default=1.0)
    bet_boost = Real(default=1.0, help_text="Max bet multiplier; fixed bet games stay fixed")
    req_credits = BigInt(null=True, default=None)
    req_role_id = BigInt(null=True, default=None)
    req_days = Integer(null=True, default=None)


class Player(Table):
    id: Serial
    scope = BigInt(index=True)
    user_id = BigInt(index=True)
    membership = ForeignKey(references=Membership, null=True, on_delete=OnDelete.set_null)
    by_hand = Boolean(default=False, help_text="The membership was given by an admin, so the updater skips them")
    pending = BigInt(default=0, help_text="Winnings held by the payout limit")
    spin_day = Integer(default=0, help_text="The day of the last free spin, counted from 1970 in UTC")
    spin_card = Integer(default=0, help_text="Spins on the card since the last gold one, 7 when that was the last spin")
    spin_size = Integer(default=0, help_text="The size of slice the last free spin stopped on, 0 to 4")
    spin_won = BigInt(default=0, help_text="What the last free spin won")
    spin_held = Boolean(default=False, help_text="The payout limit held what the last free spin won")


class PlayerGame(Table):
    id: Serial
    scope = BigInt(index=True)
    user_id = BigInt(index=True)
    game = Varchar(length=16)
    played = Integer(default=0)
    won = Integer(default=0)
    played_at = Real(default=0.0, help_text="Unix time of the last bet; the game's current cooldown counts from here")


class HoldemStack(Table):
    id: Serial
    scope = BigInt(index=True)
    guild_id = BigInt()
    user_id = BigInt(index=True)
    amount = BigInt(default=0, help_text="Credits at a Hold'em table: the stack when the last hand started or ended")


class Ledger(Table):
    """Every credit the casino moved, and every real Hold'em hand, one row each. Row ids follow the order of the bank
    changes. A Hold'em hand row has stack columns and no bank columns"""

    id: Serial
    at = Real(index=True, help_text="Unix time")
    scope = BigInt(index=True)
    guild_id = BigInt(help_text="The server it happened in, 0 when unknown")
    user_id = BigInt(index=True)
    game = Varchar(length=16, help_text="Empty for a release of pending credits")
    action = Varchar(length=16)
    amount = BigInt(help_text="Credits moved; for a hand, the stack's change, negative for a loss")
    bank_before = BigInt(null=True, default=None)
    bank_after = BigInt(null=True, default=None)
    stack_before = BigInt(null=True, default=None)
    stack_after = BigInt(null=True, default=None)
    note = Varchar(length=64, default="")


TABLES: list[type[Table]] = sort_table_classes(
    [BotState, CasinoSettings, GameSettings, Membership, Player, PlayerGame, HoldemStack, Ledger]
)
