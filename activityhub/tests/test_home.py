"""How a player's menu is arranged (web/home.js), run through Node"""

import json
import shutil
import subprocess

import pytest

from activityhub.common.menu import FOLDER_NAME_MAX, check_home
from activityhub.common.server import HUB_WEB_DIR

# Games A to E are here. X is one the player arranged that isn't: off in this server, or not loaded. Each step makes one
# change and prints the arrangement to save, and what the menu then shows: folders as Name[games]
NODE_SCRIPT = """
const home = await import(process.argv[2]);
const games = ["a", "b", "c", "d", "e"].map((key) => ({ key, name: key.toUpperCase() }));
const { folderOf, hideGame, makeFolder, place, renameFolder, shownItems } = home;
const fun = { id: "fun", name: "Fun", games: ["x", "b", "c"] };
const mine = { order: ["d", "x", "b", "c", "a"], folders: [fun], hidden: ["a"] };
const none = { order: [], folders: [], hidden: [] };
const FUN = home.folderKey(fun);
const before = JSON.stringify([mine, none]);
const steps = {
  none,
  mine,
  first: place(games, mine, "e", "d"),
  last: place(games, mine, "d"),
  folderFirst: place(games, mine, FUN, "d"),
  beforeFolder: place(games, mine, "e", "c"),
  into: place(games, mine, "a", null, FUN),
  intoBefore: place(games, mine, "a", "c", FUN),
  within: place(games, mine, "c", "b", FUN),
  out: place(games, mine, "b", "a"),
  emptied: place(games, place(games, place(games, mine, "b"), "c"), "x"),
  folderInFolder: place(games, mine, FUN, null, FUN),
  made: makeFolder(games, mine, "new", "d", "a"),
  madeFromFolder: makeFolder(games, mine, "new", "d", "b"),
  madeAlone: makeFolder(games, mine, "new", "a"),
  madeOutOfFolder: makeFolder(games, mine, "new", "b"),
  madeFirst: makeFolder(games, none, "new", "c", "a"),
  madeAgain: makeFolder(games, makeFolder(games, mine, "new", "d", "a"), "new", "d", "a"),
  madeThree: ["a", "c", "e"].reduce((step, key) => makeFolder(games, step, `new${key}`, key), none),
  renamed: renameFolder(mine, FUN, "Best"),
  hidden: hideGame(mine, "d", true),
  shown: hideGame(mine, "a", false),
  hiddenOnly: hideGame(none, "c", true),
  stayed: place(games, none, "a", "b"),
  hidFolder: hideGame(hideGame(mine, "b", true), "c", true),
};
const text = (items) => items.map((item) => (item.games ? `${item.name}[${item.games.map((game) => game.key).join("")}]` : item.key)).join(" ");
const answers = Object.fromEntries(Object.entries(steps).map(([name, step]) =>
  [name, { home: step, shows: text(shownItems(games, step)), all: text(shownItems(games, step, true)) }]));
console.log(JSON.stringify({
  steps: answers,
  untouched: JSON.stringify([mine, none]) === before,
  folders: [folderOf(mine, "b") === FUN, folderOf(mine, "d")],
  ids: Array.from({ length: 200 }, home.newId),
  nameMax: home.FOLDER_NAME_MAX,
}));
"""


@pytest.fixture(scope="module")
def answers(tmp_path_factory):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js isn't installed, so home.js can't be run")
    script = tmp_path_factory.mktemp("node") / "home.mjs"
    script.write_text(NODE_SCRIPT, encoding="utf-8")
    args = [node, str(script), (HUB_WEB_DIR / "home.js").as_uri()]
    return json.loads(subprocess.run(args, capture_output=True, text=True, check=True, timeout=60).stdout)


@pytest.mark.parametrize(
    "step, shows",
    [
        # A to Z until the player arranges something, and then new games come last, never inside a folder
        ("none", "a b c d e"),
        ("mine", "d Fun[bc] e"),
        # In front of a game that another device put into a folder meanwhile
        ("beforeFolder", "d e Fun[bc]"),
        ("first", "e d Fun[bc]"),
        ("last", "Fun[bc] e d"),
        ("folderFirst", "Fun[bc] d e"),
        ("within", "d Fun[cb] e"),
        ("out", "d Fun[c] b e"),
        # A folder without games is gone, and no folder goes into a folder
        ("emptied", "d e b c"),
        ("folderInFolder", "d Fun[bc] e"),
        ("madeFromFolder", "New folder[db] Fun[c] e"),
        ("madeOutOfFolder", "d New folder[b] Fun[c] e"),
        ("madeFirst", "b New folder[ca] d e"),
        ("madeThree", "New folder[a] b New folder 2[c] d New folder 3[e]"),
        ("renamed", "d Best[bc] e"),
        ("hidden", "Fun[bc] e"),
        ("shown", "d Fun[bc] a e"),
        ("hiddenOnly", "a b d e"),
        # A folder with nothing to show isn't there
        ("hidFolder", "d e"),
    ],
)
def test_each_change_shows_where_the_player_put_it(answers, step, shows):
    assert answers["steps"][step]["shows"] == shows


@pytest.mark.parametrize(
    "step, shows",
    [
        ("mine", "d Fun[bc] a e"),
        ("into", "d Fun[bca] e"),
        ("intoBefore", "d Fun[bac] e"),
        ("made", "New folder[da] Fun[bc] e"),
        # Made again, because the bot's answer got lost
        ("madeAgain", "New folder[da] Fun[bc] e"),
        ("madeAlone", "d Fun[bc] New folder[a] e"),
        ("hidFolder", "d Fun[bc] a e"),
    ],
)
def test_hidden_games_show_while_arranging(answers, step, shows):
    assert answers["steps"][step]["all"] == shows


def test_games_that_arent_here_keep_their_places(answers):
    steps = answers["steps"]
    assert steps["out"]["home"]["order"] == ["d", "x", "c", "b", "a", "e"]
    assert steps["out"]["home"]["folders"] == [{"id": "fun", "name": "Fun", "games": ["x", "c"]}]
    assert steps["last"]["home"]["order"][0] == "x" and steps["emptied"]["home"]["folders"] == []


def test_a_change_that_moves_nothing_saves_no_order(answers):
    # An order that nobody chose would leave every game installed later at the end instead of A to Z
    assert answers["steps"]["stayed"]["home"] == answers["steps"]["none"]["home"]
    assert answers["steps"]["hiddenOnly"]["home"] == {"order": [], "folders": [], "hidden": ["c"]}
    assert answers["steps"]["renamed"]["home"]["order"] == answers["steps"]["mine"]["home"]["order"]


def test_every_arrangement_the_page_makes_is_one_the_bot_saves_as_it_is(answers):
    for step in answers["steps"].values():
        assert check_home(step["home"], {"a", "b", "c", "d", "e", "x"}) == step["home"]
    # An undo goes back to the arrangement from before, so no change may touch it
    assert answers["untouched"] and answers["nameMax"] == FOLDER_NAME_MAX


def test_the_page_knows_folders_apart(answers):
    assert answers["folders"] == [True, None]
    ids = answers["ids"]
    assert len(set(ids)) == len(ids)
    home = {"order": [], "folders": [{"id": key, "name": "F", "games": [key]} for key in ids], "hidden": []}
    assert check_home(home, set(ids)) == home
