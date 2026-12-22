"""What the page and the commands show: the casino's settings, a player's stats, the membership list, the free spin"""

from ..db.tables import Player
from .catalog import FREE_SPIN, GAME_NAMES, GAMES, HOLDEM, SLOTS
from .freespin import CARD, day_of, next_in, prizes
from .games.holdem import blinds
from .games.slots import CENTS
from .memberships import perks_for
from .money import Money, raised_max
from .store import DAY, Store

# The days the earnings view averages over
WEEK = 7
MONTH = 30


async def casino_info(store: Store, scope: int) -> dict:
    """The original's [p]vegas info: the casino and every game's settings"""
    casino = await store.casino(scope)
    games = await store.games(scope)
    return {
        "name": casino.name,
        "open": casino.is_open,
        "global": await store.global_mode(),
        "limit_on": casino.limit_on,
        "limit_amount": casino.limit_amount,
        "games": {
            key: {
                "name": GAME_NAMES[key],
                "open": row.is_open,
                "access": row.access,
                "cooldown": row.cooldown,
                "min": row.min_bet,
                "max": row.max_bet,
                "multiplier": row.multiplier,
                "cut": row.cut,
                "blinds": list(blinds(row.max_bet)) if key == HOLDEM else None,
                # The pot in whole credits
                "jackpot": await store.jackpot(scope, row.max_bet) // CENTS if key == SLOTS else None,
            }
            for key, row in games.items()
        },
    }


async def player_stats(store: Store, money: Money, scope: int, who) -> dict:
    """The original's [p]vegas stats: membership, perks, and per game played, won and time until ready"""
    perks = await perks_for(store, scope, who.id)
    rows = await store.player_games(scope, who.id)
    player = await store.player(scope, who.id)
    return {
        "id": str(who.id),
        "name": who.display_name,
        "avatar": who.display_avatar.url,
        "membership": {"name": perks.name, "color": perks.color},
        "access": perks.access,
        "reduction": perks.reduction,
        "bonus": perks.bonus,
        "bet_boost": perks.bet_boost,
        "pending": player.pending,
        "by_hand": player.by_hand,
        "membership_id": player.membership,
        "games": [
            {
                "key": key,
                "name": GAME_NAMES[key],
                "played": rows[key].played,
                "won": rows[key].won,
                "ready_in": await money.ready_in(scope, who.id, key),
            }
            for key in GAMES
        ],
    }


async def earnings(store: Store, scope: int, now: float) -> dict:
    """What players made from the casino, below zero when they lost: in the last 24 hours, and a day on average over the
    last 7 and 30 days, or since the money log began when that is less. days is how many days the longer one covers, and
    each what one player makes on a day they bet: free spins are left out, and it is None when nobody bet. Games come
    best for players first, and releases of held winnings, which belong to no game, last. total is None when nothing
    happened in those 30 days"""
    rows = await store.earnings(scope, now, MONTH)
    if not rows:
        return {"days": 0, "each": 0, "total": None, "games": []}
    logged = max(1.0, (now - await store.logged_since(scope)) / DAY)
    spans = {"day": 1, "week": min(WEEK, logged), "month": min(MONTH, logged)}
    lengths = {"day": 1, "week": WEEK, "month": MONTH}
    sums: dict[str, dict[str, float]] = {}
    for row in rows:
        for key in (row["game"], "total"):
            made = sums.setdefault(key, dict.fromkeys(spans, 0.0))
            for span, days in lengths.items():
                if row["ago"] < days:
                    made[span] += row["made"]
    total = sums.pop("total")
    played = await store.days_played(scope, now, MONTH)
    spins = sums[FREE_SPIN]["month"] if FREE_SPIN in sums else 0

    def averages(made: dict[str, float]) -> dict[str, int]:
        return {span: round(amount / spans[span]) for span, amount in made.items()}

    ranked = sorted(sums, key=lambda key: (not key, -sums[key]["month"]))
    return {
        "days": round(spans["month"]),
        "each": round((total["month"] - spins) / played) if played else None,
        "total": averages(total),
        "games": [{"key": key, **averages(sums[key])} for key in ranked],
    }


async def spin_info(store: Store, money: Money, scope: int) -> dict:
    """The free spin's settings. shared is True when every server has the same ones, which only the bot owner sets"""
    home = await money.spin_scope(scope)
    settings = await store.casino(home)
    return {
        "on": settings.spin_on,
        "average": settings.spin_average,
        "prizes": prizes(settings.spin_average),
        "shared": home == 0,
    }


async def my_spin(store: Store, money: Money, scope: int, who) -> dict | None:
    """The player's free spin of the day, or None while the casino gives none. card is how many of the card's marks are
    filled, a spin already taken today included. prizes are a normal spin's, smallest first, and next_in is the seconds
    until the next day's spin"""
    settings = await spin_info(store, money, scope)
    if not settings["on"] or not (await store.casino(scope)).is_open:
        return None
    # Other cogs ask this about people who never opened the casino, and nothing is kept about them
    player = await store.known_player(await money.spin_scope(scope), who.id) or Player()
    now = money.clock()
    ready = player.spin_day < day_of(now)
    return {
        "ready": ready,
        "card": player.spin_card % CARD if ready else player.spin_card,
        "won": 0 if ready else player.spin_won,
        "held": player.spin_held and not ready,
        "prizes": settings["prizes"],
        "next_in": next_in(now),
    }


async def me(store: Store, money: Money, scope: int, who) -> dict:
    """The top bar's facts about the player, how long until each game is ready for them, their max bet in each game
    after their membership's max bet multiplier, and their free spin"""
    perks = await perks_for(store, scope, who.id)
    player = await store.player(scope, who.id)
    games = await store.games(scope)
    return {
        "t": "me",
        "id": str(who.id),
        "name": who.display_name,
        "balance": await money.bank.balance(who),
        "membership": {"name": perks.name, "color": perks.color},
        "access": perks.access,
        "pending": player.pending,
        "ready": {key: await money.ready_in(scope, who.id, key) for key in GAMES},
        "max_bets": {
            key: row.max_bet if key == HOLDEM else raised_max(row.min_bet, row.max_bet, perks.bet_boost)
            for key, row in games.items()
        },
        "holdem_floor": money.left_with(scope, who.id),
        "spin": await my_spin(store, money, scope, who),
    }


async def tiers(store: Store, scope: int, guild) -> list[dict]:
    """The original's [p]vegas memberships: each tier's perks, requirements and the games it unlocks"""
    games = await store.games(scope)
    shown = []
    for tier in await store.memberships(scope):
        role = guild.get_role(tier.req_role_id) if guild is not None and tier.req_role_id else None
        shown.append(
            {
                "id": tier.id,
                "name": tier.name,
                "color": tier.color,
                "access": tier.access,
                "reduction": tier.reduction,
                "bonus": tier.bonus,
                "bet_boost": tier.bet_boost,
                "req_credits": tier.req_credits,
                "req_role_id": str(tier.req_role_id) if tier.req_role_id else None,
                "req_role": role.name if role else None,
                "req_days": tier.req_days,
                "games": [GAME_NAMES[key] for key, row in games.items() if row.access <= tier.access],
            }
        )
    return shown
