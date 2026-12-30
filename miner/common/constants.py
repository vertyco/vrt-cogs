from __future__ import annotations

import typing as t
from dataclasses import dataclass
from pathlib import Path

# Type aliases
Resource = t.Literal["stone", "iron", "gems"]
ToolName = t.Literal["wood", "stone", "iron", "steel", "carbide", "diamond"]
RockTierName = t.Literal["small", "medium", "large", "meteor", "volatile geode"]

RESOURCES: tuple[Resource, ...] = ("stone", "iron", "gems")
TOOL_ORDER: tuple[ToolName, ...] = ("wood", "stone", "iron", "steel", "carbide", "diamond")
ROCK_ORDER: tuple[RockTierName, ...] = ("small", "medium", "large", "meteor", "volatile geode")

# Tool tier values for rock scaling (higher = better)
TOOL_TIER_VALUES: dict[ToolName, int] = {
    "wood": 1,
    "stone": 2,
    "iron": 3,
    "steel": 4,
    "carbide": 5,
    "diamond": 6,
}

# Pacing
SWINGS_PER_THRESHOLD: int = 3
OVERSWING_THRESHOLD_SECONDS: float = 4  # seconds between swings to count as overswing
# Fraction of max durability at or below which catastrophic overswing shatters are allowed
OVERSWING_SHATTER_DURA_THRESHOLD: float = 0.30
# Durability percentage thresholds where we start warning players about tool condition
DURABILITY_WARNING_THRESHOLDS: tuple[float, ...] = (0.30, 0.10)

# Rock spawning (command-based)
DEFAULT_SPAWN_COOLDOWN_SECONDS: int = 5 * 60  # 5 minutes between /rock commands
SpawnScope = t.Literal["guild", "channel", "user"]  # What a /rock cooldown is counted for
RECENT_CHATTER_CACHE_SIZE: int = 20  # Number of recent active users to track per channel
RECENT_CHATTER_WINDOW_SECONDS: int = 5 * 60  # Time window for tracking recent chatters

# Rock quality scaling factors
TOOL_TIER_WEIGHT: float = 0.85  # How much tool tier influences rock quality (0-1)
PLAYER_COUNT_WEIGHT: float = 0.15  # How much player count influences rock quality (0-1)
EXPECTED_ACTIVE_PLAYERS: int = 3  # Baseline for player count scaling (channels with this many players get full bonus)

# UI / visuals
HP_BAR_SEGMENTS: int = 10
HP_BAR_FILLED: str = "▰"
HP_BAR_EMPTY: str = "▱"

# Rock message layout
RECENT_ACTIONS_SHOWN: int = 5  # Recent actions listed on a live rock
RESULT_ROWS_MAX: int = 8  # Miners shown as full rows on the results; the rest go in "Also mined"
LAYOUT_TEXT_BUDGET: int = 3800  # Discord allows 4000 characters of text per message; keep headroom
REDRAW_MIN_SECONDS: float = 1.5  # Shortest gap between two redraws of a live rock
REDRAW_SECONDS_PER_MINER: float = 0.5  # Extra gap per miner after the first

# Weak spots and gem veins
WEAK_SPOT_OPEN_SECONDS: float = 5  # How long a spot stays clickable once it is on screen
WEAK_SPOT_DAMAGE_PCT: float = 0.15  # Share of the rock's full HP a weak spot deals
WEAK_SPOT_HP_RANGE: tuple[float, float] = (0.15, 0.85)  # HP band, as shares of full HP, where spots open
GEM_VEIN_CHANCE: float = 0.5  # Chance a spot is a gem vein, on rocks that have veins

# Tool repair cost percentages by tier (e.g., 0.5 = 50% of upgrade cost)
TOOL_REPAIR_COST_PCTS: dict[ToolName, float] = {
    "wood": 0.0,
    "stone": 0.5,
    "iron": 0.5,
    "steel": 0.55,
    "carbide": 0.6,
    "diamond": 0.65,
}
HITS_PER_DURA_LOST: int = 2  # 1 durability lost per 2 hits

# Loot performance bonus tuning
PERFORMANCE_DAMAGE_SCORE_MAX: int = 40
PERFORMANCE_CONTROL_SCORE_MAX: int = 40
PERFORMANCE_ACTIVITY_SCORE_MAX: int = 20
PERFORMANCE_HIT_TARGET: int = 10
# Score thresholds mapped to payout bonus percentages.
# Ordered from highest threshold to lowest.
PERFORMANCE_BONUS_TIERS: tuple[tuple[int, float], ...] = (
    (90, 0.08),
    (80, 0.05),
    (70, 0.03),
)
PERFORMANCE_GEM_BONUS_CAP: float = 0.08

# Party synergy bonus tuning
PARTY_SYNERGY_MIN_HITS: int = 2
PARTY_SYNERGY_MIN_DAMAGE_SHARE: float = 0.10
PARTY_BREAKER_MIN_DAMAGE_SHARE: float = 0.35
PARTY_STABILIZER_MAX_OVERSWING_RATE: float = 0.20
PARTY_FINISHER_HP_THRESHOLD: float = 0.25
PARTY_FINISHER_MIN_DAMAGE_SHARE: float = 0.35
PARTY_SYNERGY_TWO_ROLE_LOOT_BONUS: float = 0.02
PARTY_SYNERGY_THREE_ROLE_LOOT_BONUS: float = 0.04
PARTY_SYNERGY_DURABILITY_DISCOUNT: int = 1

# Emojis (adjust to your server assets if needed)
PICKAXE_EMOJI: str = "\N{PICK}\N{VARIATION SELECTOR-16}"
ROCK_EMOJI: str = "\N{ROCK}"
GEM_EMOJI: str = "\N{GEM STONE}"
INSPECT_EMOJI: str = "\N{LEFT-POINTING MAGNIFYING GLASS}"
IRON_EMOJI: str = "\N{CHAINS}\N{VARIATION SELECTOR-16}"
TROPHY_EMOJI: str = "\N{TROPHY}"
CLOCK_EMOJI: str = "\N{ALARM CLOCK}"
WEAK_SPOT_EMOJI: str = "\N{COLLISION SYMBOL}"


def resource_emoji(resource: str) -> str:
    match resource:
        case "stone":
            return ROCK_EMOJI
        case "iron":
            return IRON_EMOJI
        case "gems":
            return GEM_EMOJI
        case _:
            return ""


# Rock message pictures. Each is uploaded with the message under its own file name and shown from there.
ROCK_IMAGE_DIR = Path(__file__).parent.parent / "data" / "rocks"
COLLAPSED_MINESHAFT_FILE = "collapsed.webp"
# Modifier effects: one picture per MODIFIERS key, named "<key>.webp", glowing light on pure black
EFFECT_IMAGE_DIR = Path(__file__).parent.parent / "data" / "effects"
# Where each live rock picture's modifier effects sit, so they wrap the rock:
# (center x, center y, effect size), all as fractions of the picture's width
EFFECT_PLACEMENTS: dict[str, tuple[float, float, float]] = {
    "small_1.webp": (0.52, 0.74, 0.42),
    "small_2.webp": (0.51, 0.74, 0.40),
    "small_3.webp": (0.555, 0.77, 0.60),
    "medium_1.webp": (0.55, 0.68, 0.68),
    "medium_2.webp": (0.56, 0.70, 0.70),
    "medium_3.webp": (0.555, 0.70, 0.68),
    "large_1.webp": (0.51, 0.56, 0.95),
    "large_2.webp": (0.525, 0.53, 1.0),
    "meteor.webp": (0.545, 0.55, 0.42),
    "volatile_geode.webp": (0.55, 0.68, 0.72),
}


@dataclass(frozen=True, slots=True)
class ToolTier:
    key: ToolName
    display_name: str
    power: int
    crit_chance: float
    crit_multiplier: float
    # None for base tier; dict for upgrade cost in resources
    upgrade_cost: dict[Resource, int] | None
    max_durability: int | None
    shatter_resistance: float = 0.0  # Chance to resist shattering on overswing
    perk_slots: int = 0  # How many perks this pickaxe can hold


TOOLS: dict[ToolName, ToolTier] = {
    "wood": ToolTier(
        key="wood",
        display_name="Wood Pickaxe",
        power=4,
        crit_chance=0.05,
        crit_multiplier=1.25,
        upgrade_cost=None,
        max_durability=None,
    ),
    "stone": ToolTier(
        key="stone",
        display_name="Stone Pickaxe",
        power=7,
        crit_chance=0.07,
        crit_multiplier=1.4,
        upgrade_cost={"stone": 90},
        max_durability=98,
        shatter_resistance=0.02,
    ),
    "iron": ToolTier(
        key="iron",
        display_name="Iron Pickaxe",
        power=11,
        crit_chance=0.09,
        crit_multiplier=1.4,
        upgrade_cost={"stone": 260, "iron": 80},
        max_durability=242,
        shatter_resistance=0.06,
        perk_slots=1,
    ),
    "steel": ToolTier(
        key="steel",
        display_name="Steel Pickaxe",
        power=16,
        crit_chance=0.11,
        crit_multiplier=1.5,
        upgrade_cost={"stone": 440, "iron": 500, "gems": 10},
        max_durability=512,
        shatter_resistance=0.12,
        perk_slots=1,
    ),
    "carbide": ToolTier(
        key="carbide",
        display_name="Carbide Pickaxe",
        power=22,
        crit_chance=0.15,
        crit_multiplier=1.6,
        upgrade_cost={"stone": 3400, "iron": 1750, "gems": 30},
        max_durability=968,
        shatter_resistance=0.24,
        perk_slots=2,
    ),
    "diamond": ToolTier(
        key="diamond",
        display_name="Diamond Pickaxe",
        power=29,
        crit_chance=0.2,
        crit_multiplier=1.8,
        upgrade_cost={"stone": 6750, "iron": 2220, "gems": 115},
        max_durability=1682,
        shatter_resistance=0.50,
        perk_slots=3,
    ),
}


@dataclass(frozen=True, slots=True)
class RockType:
    key: RockTierName
    display_name: str
    hp: int
    image_files: tuple[str, ...]  # Pictures in ROCK_IMAGE_DIR; each rock shows one at random
    mined_out_file: str  # Picture in ROCK_IMAGE_DIR shown on the results when players break this rock in time
    # Rarity: higher means rarer (e.g. 1=common, 2=uncommon, 3=rare, 4=epic, 5=legendary, 6=mythic, 7=divine)
    rarity: int
    # Total loot generated by this rock when depleted (distributed across contributors)
    total_loot: dict[Resource, int]
    # Minimum guaranteed loot per participant with >=1 hit
    floor_loot: dict[Resource, int]
    # Chance for players tool to break on overswing
    overswing_break_chance: float
    overswing_damage_chance: float
    # If tool doesnt shatter, how much damage to deal to tool durability
    overswing_damage: int
    # How long this rock stays active before collapsing, in seconds
    ttl_seconds: int
    # Chance of each weak spot or gem vein this rock can show, one entry per spot
    spot_chances: tuple[float, ...] = ()
    # Bonus gems a gem vein pays; 0 means this rock only shows weak spots
    vein_gems: int = 0


ROCK_TYPES: dict[RockTierName, RockType] = {
    "small": RockType(
        key="small",
        display_name="Small Rock",
        hp=120,
        image_files=("small_1.webp", "small_2.webp", "small_3.webp"),
        mined_out_file="small_mined_out.webp",
        rarity=1,
        total_loot={"stone": 45},
        floor_loot={"stone": 5},
        overswing_break_chance=0.0,
        overswing_damage_chance=0.1,
        overswing_damage=5,
        ttl_seconds=90,
    ),
    "medium": RockType(
        key="medium",
        display_name="Medium Rock",
        hp=360,
        image_files=("medium_1.webp", "medium_2.webp", "medium_3.webp"),
        mined_out_file="medium_mined_out.webp",
        rarity=2,
        total_loot={"stone": 170, "iron": 30},
        floor_loot={"stone": 30},
        overswing_break_chance=0.02,
        overswing_damage_chance=0.1,
        overswing_damage=15,
        ttl_seconds=120,
        spot_chances=(0.5,),
    ),
    "large": RockType(
        key="large",
        display_name="Large Rock",
        hp=1000,
        image_files=("large_1.webp", "large_2.webp"),
        mined_out_file="large_mined_out.webp",
        rarity=3,
        total_loot={"stone": 360, "iron": 180, "gems": 2},
        floor_loot={"stone": 65, "iron": 20},
        overswing_break_chance=0.03,
        overswing_damage_chance=0.1,
        overswing_damage=25,
        ttl_seconds=150,
        spot_chances=(1.0,),
        vein_gems=2,
    ),
    "meteor": RockType(
        key="meteor",
        display_name="Meteor",
        hp=2000,
        image_files=("meteor.webp",),
        mined_out_file="meteor_mined_out.webp",
        rarity=10,
        total_loot={"stone": 75, "iron": 360, "gems": 10},
        floor_loot={"stone": 10, "iron": 42, "gems": 1},
        overswing_break_chance=0.1,
        overswing_damage_chance=0.35,
        overswing_damage=50,
        ttl_seconds=180,
        spot_chances=(1.0, 0.5),
        vein_gems=3,
    ),
    "volatile geode": RockType(
        key="volatile geode",
        display_name="Volatile Geode",
        hp=1500,
        image_files=("volatile_geode.webp",),
        mined_out_file="volatile_geode_mined_out.webp",
        rarity=20,
        total_loot={"iron": 240, "gems": 65},
        floor_loot={"iron": 65, "gems": 7},
        overswing_break_chance=0.5,
        overswing_damage_chance=0.05,
        overswing_damage=80,
        ttl_seconds=210,
        spot_chances=(1.0, 1.0),
        vein_gems=5,
    ),
}

MAX_ROCK_TTL_SECONDS: int = max(rock.ttl_seconds for rock in ROCK_TYPES.values())


@dataclass(frozen=True, slots=True)
class Modifier:
    """Rock modifier that alters gameplay stats"""

    key: str
    emoji: str
    display_name: str
    description: str
    # Stat multipliers (1.0 = no change)
    hp_multiplier: float = 1.0
    loot_multiplier: float = 1.0
    volatility_multiplier: float = 1.0
    # How likely this modifier is to appear (higher = rarer)
    rarity: int = 1


# Rock modifiers - appear based on rock tier and chance
MODIFIERS: dict[str, Modifier] = {
    "electrified": Modifier(
        key="electrified",
        emoji="⚡",
        display_name="Electrified",
        description="Crackles with energy. +20% loot, but +50% volatility.",
        hp_multiplier=1.0,
        loot_multiplier=1.2,
        volatility_multiplier=1.5,
        rarity=3,
    ),
    "crystalline": Modifier(
        key="crystalline",
        emoji="💎",
        display_name="Crystalline",
        description="Glimmers with crystal formations. +30% loot, +15% HP.",
        hp_multiplier=1.15,
        loot_multiplier=1.3,
        volatility_multiplier=1.0,
        rarity=5,
    ),
    "volatile": Modifier(
        key="volatile",
        emoji="🔥",
        display_name="Volatile",
        description="Unstable and dangerous. +30% volatility, unpredictable outcomes.",
        hp_multiplier=1.0,
        loot_multiplier=1.0,
        volatility_multiplier=1.3,
        rarity=4,
    ),
    "enchanted": Modifier(
        key="enchanted",
        emoji="🌙",
        display_name="Enchanted",
        description="Shimmers with magic. +15% loot, -20% volatility, good fortune.",
        hp_multiplier=1.1,
        loot_multiplier=1.15,
        volatility_multiplier=0.8,
        rarity=6,
    ),
    "fortified": Modifier(
        key="fortified",
        emoji="🛡️",
        display_name="Fortified",
        description="Hardened exterior. +40% HP, but -10% loot.",
        hp_multiplier=1.4,
        loot_multiplier=0.9,
        volatility_multiplier=1.0,
        rarity=4,
    ),
    "blessed": Modifier(
        key="blessed",
        emoji="✨",
        display_name="Blessed",
        description="Divine favor. +25% loot, -50% volatility. Rare blessing.",
        hp_multiplier=1.0,
        loot_multiplier=1.25,
        volatility_multiplier=0.5,
        rarity=8,
    ),
}


# Pickaxe perk tuning
FORCEFUL_POWER_MULTIPLIER: float = 1.15
LUCKY_CRIT_CHANCE_BONUS: float = 0.05
STEADY_SWINGS_PER_THRESHOLD: int = 4  # Replaces SWINGS_PER_THRESHOLD for Steady holders
CLOSER_DAMAGE_MULTIPLIER: float = 1.4  # Applies at or under PARTY_FINISHER_HP_THRESHOLD of the rock's HP
STURDY_WEAR_MULTIPLIER: float = 0.5  # Rounded up, never below 1
PROSPECTOR_GEM_BONUS: float = 0.20  # Rounded up, so any gem share gets at least +1

# Price of a pickaxe's 1st, 2nd and 3rd perk
PERK_COSTS: tuple[dict[Resource, int], ...] = (
    {"stone": 1000, "iron": 400, "gems": 10},
    {"stone": 2500, "iron": 1000, "gems": 25},
    {"stone": 5000, "iron": 2000, "gems": 50},
)


@dataclass(frozen=True, slots=True)
class Perk:
    """Permanent pickaxe upgrade bought with resources"""

    key: str
    emoji: str
    display_name: str
    description: str


PERKS: dict[str, Perk] = {
    "forceful": Perk(
        key="forceful",
        emoji="💪",
        display_name="Forceful",
        description=f"+{FORCEFUL_POWER_MULTIPLIER - 1:.0%} pickaxe power",
    ),
    "lucky": Perk(
        key="lucky",
        emoji="🍀",
        display_name="Lucky",
        description=f"+{LUCKY_CRIT_CHANCE_BONUS:.0%} crit chance",
    ),
    "steady": Perk(
        key="steady",
        emoji="🧘",
        display_name="Steady",
        description=(
            f"{STEADY_SWINGS_PER_THRESHOLD} swings per {OVERSWING_THRESHOLD_SECONDS:g} seconds before you overswing, "
            f"instead of {SWINGS_PER_THRESHOLD}"
        ),
    ),
    "closer": Perk(
        key="closer",
        emoji="🎯",
        display_name="Closer",
        description=(
            f"+{CLOSER_DAMAGE_MULTIPLIER - 1:.0%} damage while the rock is at "
            f"{PARTY_FINISHER_HP_THRESHOLD:.0%} HP or less"
        ),
    ),
    "sturdy": Perk(
        key="sturdy",
        emoji="🧱",
        display_name="Sturdy",
        description="Half the durability loss",
    ),
    "prospector": Perk(
        key="prospector",
        emoji="🔦",
        display_name="Prospector",
        description=f"+{PROSPECTOR_GEM_BONUS:.0%} gems from every rock",
    ),
}
