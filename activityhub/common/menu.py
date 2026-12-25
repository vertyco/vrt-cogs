import logging
import re
import typing as t
from urllib.parse import quote

from .files import build_id
from .games import Game
from .looks import SettingsError

log = logging.getLogger("red.vrt.activityhub.menu")

# The longest name a folder can have. web/home.js keeps the same limit
FOLDER_NAME_MAX = 30
FOLDER_ID = re.compile(r"[a-z0-9]{1,16}")
# Control characters and halves of a cut emoji, which not every database takes
UNSAVABLE = re.compile("[\x00-\x1f\x7f-\x9f\ud800-\udfff]")


def ordered_games(games: t.Iterable[Game]) -> list[Game]:
    """Games in the order every menu has until its player arranges it: alphabetically by name"""
    return sorted(games, key=lambda game: game.name.casefold())


def check_keys(value: t.Any) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(key, str) for key in value):
        raise SettingsError("Expected a list of activity keys.")
    return list(dict.fromkeys(value))


def check_folders(value: t.Any) -> list[dict]:
    """A player's folders, each game in one of them at most and none empty, so there are never more folders than games"""
    if not isinstance(value, list) or not all(isinstance(folder, dict) for folder in value):
        raise SettingsError("Expected a list of folders.")
    folders: dict[str, dict] = {}
    placed: set[str] = set()
    for folder in value:
        folder_id, name = folder.get("id"), folder.get("name")
        if not isinstance(folder_id, str) or not FOLDER_ID.fullmatch(folder_id) or folder_id in folders:
            raise SettingsError("Every folder needs an id of its own.")
        if not isinstance(name, str):
            raise SettingsError("A folder's name must be text.")
        games = [key for key in check_keys(folder.get("games")) if key not in placed]
        if games:
            placed.update(games)
            name = " ".join(UNSAVABLE.sub(" ", name).split())[:FOLDER_NAME_MAX].rstrip()
            folders[folder_id] = {"id": folder_id, "name": name or "Folder", "games": games}
    return list(folders.values())


# How a player arranged their menu: every game they placed, in reading order, the folders some of them are in, and the
# games they took out of it. web/home.js reads the three together
HOME = {"order": check_keys, "folders": check_folders, "hidden": check_keys}


def read_home(saved: dict) -> dict:
    """An arrangement as saved. A broken part counts as nothing arranged, so it can never keep the menu from opening"""
    home = {}
    for part, check in HOME.items():
        try:
            home[part] = check(saved[part])
        except SettingsError as e:
            log.warning("Ignored the broken %s in a player's menu: %s", part, e)
            home[part] = []
    return home


def home_games(home: dict) -> set[str]:
    """Every game an arrangement names"""
    return {*home["order"], *home["hidden"], *(key for folder in home["folders"] for key in folder["games"])}


def check_home(value: t.Any, known: t.Collection[str]) -> dict:
    """An arrangement a page sent, ready to save, with only known games in it"""
    if not isinstance(value, dict):
        raise SettingsError("Expected an arrangement of the menu.")
    home = {part: check(value.get(part)) for part, check in HOME.items()}
    for folder in home["folders"]:
        folder["games"] = [key for key in folder["games"] if key in known]
    return {
        "order": [key for key in home["order"] if key in known],
        "folders": [folder for folder in home["folders"] if folder["games"]],
        "hidden": [key for key in home["hidden"] if key in known],
    }


def merge_disabled(saved: list[str], value: t.Any, installed: t.Collection[str]) -> list[str]:
    """
    A server's off list to save: the sent keys of installed games, plus the saved keys of uninstalled ones.

    Keeping uninstalled games in the list means reinstalling one doesn't silently turn it back on.
    """
    sent = [key for key in check_keys(value) if key in installed]
    kept = [key for key in saved if key not in installed]
    return list(dict.fromkeys(kept + sent))


def check_labels(body: dict, saved: bool) -> bool:
    """The currency labels switch to save: the sent value, or the saved one when the body leaves it out"""
    if "economyLabels" not in body:
        return saved
    if not isinstance(body["economyLabels"], bool):
        raise SettingsError("Currency labels must be on or off.")
    return body["economyLabels"]


def allowed_tabs(server_admin: bool, is_owner: bool) -> list[str]:
    """Settings panel tabs a player may see. Stats is read-only"""
    tabs = ["look"]
    if server_admin:
        tabs.append("server")
    if is_owner:
        tabs.append("defaults")
    if server_admin or is_owner:
        tabs.append("stats")
    return tabs


def picture_url(game: Game, build: str, picture: str | None) -> str | None:
    return f"/games/{game.key}/{build}/{quote(picture)}" if picture else None


def game_json(game: Game, build: str, line: str | None = None) -> dict:
    return {
        "key": game.key,
        "name": game.name,
        "description": game.description,
        "icon": picture_url(game, build, game.icon),
        "thumbnail": picture_url(game, build, game.thumbnail),
        # The game's currency line for its badge, or None for no badge
        "economy": line,
        # Where the game works, so the menu can mark it on the other platform
        "platforms": game.platforms,
        # "server" when it only opens in the bot's servers, so the menu can mark it everywhere else
        "opensIn": game.opens_in,
        # The hub's own buttons the game asked to have drawn over it
        "hubButtons": game.hub_buttons,
    }


def games_json(games: t.Iterable[Game], lines: dict[str, str | None] | None = None) -> list[dict]:
    lines = lines or {}
    return [game_json(game, build_id(game.web_dir), lines.get(game.key)) for game in games]


def player_json(ctx: t.Any) -> dict:
    guild = ctx.guild
    return {
        "id": str(ctx.author.id),
        "username": ctx.author.name,
        # The name Discord shows for the player: their server nickname, else their display name, else username
        "displayName": ctx.author.display_name,
        "avatar": ctx.author.display_avatar.url,
        "guildId": str(guild.id) if guild else None,
        "guildName": guild.name if guild else None,
        "guildIcon": guild.icon.url if guild and guild.icon else None,
    }
