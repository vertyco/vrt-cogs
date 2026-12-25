from pathlib import Path
from types import SimpleNamespace

import pytest

from activityhub.common.games import Game
from activityhub.common.looks import SettingsError
from activityhub.common.menu import (
    FOLDER_NAME_MAX,
    allowed_tabs,
    check_home,
    game_json,
    home_games,
    merge_disabled,
    ordered_games,
    player_json,
    read_home,
)


def game(key, name, icon=None, thumbnail=None):
    return Game(
        key=key, name=name, web_dir=Path("."), cog=None, description=f"{name} desc", icon=icon, thumbnail=thumbnail
    )


GAMES = [game("zeta", "Zeta"), game("alpha", "alpha"), game("mid", "Middle")]


def keys(games):
    return [g.key for g in games]


def folder(folder_id, *games, name="Folder"):
    return {"id": folder_id, "name": name, "games": list(games)}


def home(order=(), folders=(), hidden=()):
    return {"order": list(order), "folders": list(folders), "hidden": list(hidden)}


def test_games_are_alphabetical_by_name():
    assert keys(ordered_games(GAMES)) == ["alpha", "mid", "zeta"]


def test_an_order_saved_before_there_were_folders_is_an_arrangement():
    assert read_home(home(["zeta", "gone", "alpha"])) == home(["zeta", "gone", "alpha"])


@pytest.mark.parametrize(
    "broken",
    [
        {"order": None},
        {"order": "zeta"},
        {"order": ["zeta", 3]},
        {"hidden": {"zeta": True}},
        {"folders": {"a": ["zeta"]}},
        {"folders": ["zeta"]},
        {"folders": [{"id": "a", "name": "A"}]},
        {"folders": [{"id": "a", "name": None, "games": ["zeta"]}]},
        {"folders": [folder("A!", "zeta")]},
        {"folders": [folder("a", "zeta"), folder("a", "mid")]},
    ],
)
def test_a_broken_part_of_an_arrangement_counts_as_empty(broken, caplog):
    saved = home(["mid"], [folder("fun", "alpha")], ["zeta"])
    part = next(iter(broken))
    assert read_home({**saved, **broken}) == {**saved, part: []}
    assert f"broken {part}" in caplog.text


def test_an_arrangement_keeps_known_games_only_and_each_in_one_folder():
    known = {"alpha", "mid", "zeta"}
    sent = home(
        ["mid", "nope", "mid", "zeta"],
        [folder("a", "zeta", "nope", "zeta"), folder("b", "zeta", "alpha"), folder("c", "nope"), folder("d")],
        ["nope", "alpha"],
    )
    assert check_home(sent, known) == home(["mid", "zeta"], [folder("a", "zeta"), folder("b", "alpha")], ["alpha"])
    assert home_games(check_home(sent, known)) == known


@pytest.mark.parametrize("value", [None, [], "home", {"order": []}, home(order=[1]), {**home(), "folders": None}])
def test_an_arrangement_that_isnt_one_is_refused(value):
    with pytest.raises(SettingsError):
        check_home(value, {"mid"})


@pytest.mark.parametrize("folder_id", ["", "UP", "a:b", "a" * 17, 7, None])
def test_a_folder_needs_a_short_plain_id(folder_id):
    with pytest.raises(SettingsError):
        check_home(home(folders=[folder(folder_id, "mid")]), {"mid"})


@pytest.mark.parametrize(
    "name, saved",
    [
        ("  War   games\n", "War games"),
        ("x" * 500, "x" * FOLDER_NAME_MAX),
        ("a" * 29 + " b", "a" * 29),
        (" \t ", "Folder"),
        ("cut \ud83d emoji\x00", "cut emoji"),
        ("Spiele \U0001f3ae \u00fc", "Spiele \U0001f3ae \u00fc"),
    ],
)
def test_folder_names_are_short_and_on_one_line(name, saved):
    assert check_home(home(folders=[folder("a", "mid", name=name)]), {"mid"})["folders"][0]["name"] == saved


def test_nobody_can_save_more_than_there_are_games():
    many = [f"made-up-{i}" for i in range(20_000)]
    sent = home(many + ["mid"], [folder(f"f{i}", many[i]) for i in range(20_000)], many)
    assert check_home(sent, {"mid"}) == home(["mid"])


def test_merge_disabled_keeps_uninstalled_games_off():
    saved = ["gone", "alpha"]
    assert merge_disabled(saved, ["mid"], {"alpha", "mid", "zeta"}) == ["gone", "mid"]


def test_merge_disabled_ignores_unknown_sent_keys():
    assert merge_disabled([], ["mid", "nope", "mid"], {"mid"}) == ["mid"]


def test_merge_disabled_refuses_bad_input():
    with pytest.raises(SettingsError):
        merge_disabled([], "mid", {"mid"})


def test_tabs_for_each_kind_of_player():
    assert allowed_tabs(server_admin=False, is_owner=False) == ["look"]
    assert allowed_tabs(server_admin=True, is_owner=False) == ["look", "server", "stats"]
    assert allowed_tabs(server_admin=True, is_owner=True) == ["look", "server", "defaults", "stats"]
    # The bot owner in a DM
    assert allowed_tabs(server_admin=False, is_owner=True) == ["look", "defaults", "stats"]


def test_game_json():
    assert game_json(game("mid", "Middle", icon="art/icon one.png", thumbnail="art/wide.png"), "abc123") == {
        "key": "mid",
        "name": "Middle",
        "description": "Middle desc",
        "icon": "/games/mid/abc123/art/icon%20one.png",
        "thumbnail": "/games/mid/abc123/art/wide.png",
        "economy": None,
        "platforms": ["desktop", "mobile"],
        "opensIn": "everywhere",
        "hubButtons": [],
    }
    plain = game_json(game("mid", "Middle"), "abc123", "Bet credits")
    assert plain["icon"] is None and plain["thumbnail"] is None and plain["economy"] == "Bet credits"


def test_player_json_in_a_server_and_in_a_dm():
    user = SimpleNamespace(
        id=7, name="vert", display_name="Vert", display_avatar=SimpleNamespace(url="https://cdn/a.png")
    )
    guild = SimpleNamespace(id=9, name="Vertyco", icon=SimpleNamespace(url="https://cdn/g.png"))
    assert player_json(SimpleNamespace(author=user, guild=guild)) == {
        "id": "7",
        "username": "vert",
        "displayName": "Vert",
        "avatar": "https://cdn/a.png",
        "guildId": "9",
        "guildName": "Vertyco",
        "guildIcon": "https://cdn/g.png",
    }
    dm = player_json(SimpleNamespace(author=user, guild=None))
    assert dm["guildId"] is None and dm["guildName"] is None and dm["guildIcon"] is None


def test_the_menu_data_carries_each_games_platforms(tmp_path):
    desk = Game(key="desk", name="Desk", web_dir=tmp_path, cog=None, platforms=["desktop"])
    assert game_json(desk, "b")["platforms"] == ["desktop"]
    assert game_json(Game(key="any", name="Any", web_dir=tmp_path, cog=None), "b")["platforms"] == ["desktop", "mobile"]


def test_the_menu_data_says_where_each_game_opens(tmp_path):
    local = Game(key="local", name="Local", web_dir=tmp_path, cog=None, opens_in="server")
    assert game_json(local, "b")["opensIn"] == "server"
    assert game_json(Game(key="any", name="Any", web_dir=tmp_path, cog=None), "b")["opensIn"] == "everywhere"


def test_the_menu_data_says_which_hub_buttons_each_game_asked_for(tmp_path):
    asked = Game(key="asked", name="Asked", web_dir=tmp_path, cog=None, hub_buttons=["back", "people"])
    assert game_json(asked, "b")["hubButtons"] == ["back", "people"]
