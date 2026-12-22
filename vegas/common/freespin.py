"""The free daily spin's rules: what the wheel pays, the card of 7, and when the next spin comes"""

import math

from .store import DAY

# A card holds this many spins. The last one is gold and pays double
CARD = 7
# The wheel has 20 slices, all the same width: how many of them pay each size of prize, smallest first, and each size's
# share of the average, in tenths. The top size has no share of its own. It takes what the others leave, so the slices
# always add up to exactly 20 averages. vegas/web/freespin.js draws the wheel from the same numbers
COUNTS = (7, 6, 4, 2, 1)
TENTHS = (2, 4, 8, 15)
SLICES = sum(COUNTS)
# The average an admin may set. Under 5 the smallest prizes would all be 1
LOWEST = 5
HIGHEST = 1_000_000_000


def prizes(average: int, gold: bool = False) -> list[int]:
    """What each size of slice pays, smallest first"""
    small = [max(1, (tenths * average + 5) // 10) for tenths in TENTHS]
    top = SLICES * average - sum(count * size for count, size in zip(COUNTS, small))
    return [size * 2 if gold else size for size in (*small, top)]


def draw(rng) -> int:
    """The size of the slice the wheel stops on, 0 to 4. Every slice is equally likely"""
    return rng.choice([size for size, count in enumerate(COUNTS) for slice_ in range(count)])


def day_of(now: float) -> int:
    """The day a Unix time falls on, counted from 1970. It changes at midnight UTC"""
    return int(now // DAY)


def next_in(now: float) -> int:
    """Whole seconds until the next day's spin"""
    return math.ceil((day_of(now) + 1) * DAY - now)
