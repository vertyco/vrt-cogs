import re
import typing as t

THEMES = ("standard", "orb")
LAYOUTS = ("grid", "list", "compact")
BACKGROUNDS = ("dark", "darker", "gradient")
MOTIONS = ("device", "less")
TEXT_SIZES = ("normal", "large", "larger")
CHOICES = {"theme": THEMES, "layout": LAYOUTS, "background": BACKGROUNDS, "motion": MOTIONS, "text": TEXT_SIZES}
# The orb theme brings its own background and layout, colors everything from its glow color instead of the
# accent, and is the only theme with menu sounds
BUILTIN_LOOK = {
    "theme": "orb",
    "layout": "grid",
    "accent": "#5865F2",
    "glow": "#8FDC26",
    "background": "dark",
    "details": True,
    "sounds": True,
    # The frame rate counter in the corner, over the menu and every game
    "fps": True,
    # How loud the menu sounds are, 0 to 100
    "volume": 100,
    # The menu's background tracks, which play only while the menu sounds are on
    "music": True,
    # How loud every game is, 0 to 100, on top of the game's own volume
    "gameVolume": 100,
    # "device" follows the device's own reduced motion setting, "less" asks for it in the menu and in every game
    "motion": "device",
    # The size of the menu's text
    "text": "normal",
}
# Fields only a player's own level holds: what one player hears, sees and reads best follows them to every device,
# and no server or bot-wide default sets it for them
PLAYER_ONLY = ("volume", "music", "gameVolume", "motion", "text")
COLOR = re.compile(r"#[0-9A-Fa-f]{6}")


class SettingsError(ValueError):
    """A settings change the hub refuses, worded for the player"""


def value_ok(field: str, value: t.Any) -> bool:
    if field in CHOICES:
        return isinstance(value, str) and value in CHOICES[field]
    if field in ("accent", "glow"):
        return isinstance(value, str) and COLOR.fullmatch(value) is not None
    if field in ("details", "sounds", "fps", "music"):
        return isinstance(value, bool)
    if field in ("volume", "gameVolume"):
        # True and False are ints in Python, but not volumes
        return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 100
    return False


def apply_look_change(saved: dict, change: t.Any, player: bool = False) -> dict:
    """
    A level's stored look after a change: set fields replace, null clears a field so it falls back. Only a player's
    own level (player) takes the PLAYER_ONLY fields
    """
    if not isinstance(change, dict):
        raise SettingsError("A look must be an object.")
    unknown = sorted(str(name) for name in change if name not in BUILTIN_LOOK)
    if unknown:
        raise SettingsError(f"Unknown look fields: {', '.join(unknown)}")
    if not player:
        for name in PLAYER_ONLY:
            if name in change:
                raise SettingsError(f"{name} is saved for each player, in My look.")
    look = {name: value for name, value in saved.items() if name in BUILTIN_LOOK}
    for name, value in change.items():
        if value is None:
            look.pop(name, None)
        elif value_ok(name, value):
            look[name] = value
        else:
            raise SettingsError(f"{name} can't have that value.")
    return look


def effective_look(*levels: dict) -> dict:
    """The built-in look overlaid with each level in turn, most general first"""
    look = dict(BUILTIN_LOOK)
    for level in levels:
        look.update({name: value for name, value in level.items() if value_ok(name, value)})
    return look
