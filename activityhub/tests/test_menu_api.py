import asyncio
import logging

import pytest

from activityhub.main import ActivityHub
from activityhub.tests.fakes import (
    ADMIN_ID,
    GUILD_ID,
    GUILD_OWNER_ID,
    MANAGER_ID,
    MEMBER_ID,
    OWNER_ID,
    DemoCog,
    FakeValue,
    add_hiding_game,
    session_headers,
    write_demo_web,
)

LOOK_LIST = {"layout": "list", "accent": None, "background": None, "details": None}


async def menu(client, headers=None):
    resp = await client.get("/hub/api/menu", headers=headers or {})
    return resp.status, await resp.json()


async def save(client, headers, body):
    resp = await client.post("/hub/api/settings", json=body, headers=headers)
    return resp.status, await resp.json()


async def arrange(client, headers, was, home):
    resp = await client.post("/hub/api/home", json={"was": was, "home": home}, headers=headers)
    return resp.status, await resp.json()


def home(order=(), folders=(), hidden=()):
    return {"order": list(order), "folders": list(folders), "hidden": list(hidden)}


def keys(state):
    return [game["key"] for game in state["games"]]


@pytest.mark.asyncio
async def test_preview_without_a_session(client, hub, demo, second):
    await hub.config.look.set({"layout": "list"})
    status, state = await menu(client)
    assert status == 200
    assert state["player"] is None and state["tabs"] == [] and state["switches"] == [] and state["launch"] is None
    assert "payouts" not in state
    assert keys(state) == ["second", "demo"]
    assert state["games"][1]["icon"].startswith("/games/demo/") and state["games"][1]["icon"].endswith("/icon.svg")
    assert state["look"]["layout"] == "list"
    assert state["version"] == ActivityHub.__version__


@pytest.mark.asyncio
async def test_bad_session_is_refused(client, demo):
    status, state = await menu(client, {"Authorization": "Bearer nope"})
    assert status == 401 and "expired" in state["error"]


@pytest.mark.asyncio
async def test_member_state(client, hub, demo, second):
    await hub.config.look.set({"accent": "#111111"})
    await hub.config.guild_from_id(GUILD_ID).look.set({"layout": "list"})
    await hub.config.user_from_id(MEMBER_ID).look.set({"layout": "compact"})
    status, state = await menu(client, session_headers(hub))
    assert status == 200
    assert state["player"]["id"] == str(MEMBER_ID)
    assert state["version"] == ActivityHub.__version__
    assert state["look"] == {
        "theme": "orb",
        "layout": "compact",
        "accent": "#111111",
        "glow": "#8FDC26",
        "background": "dark",
        "details": True,
        "sounds": True,
        "fps": True,
        "volume": 100,
        "music": True,
        "gameVolume": 100,
        "motion": "device",
        "text": "normal",
    }
    assert state["home"] == home()
    assert state["looks"]["guild"] == {"layout": "list"} and state["looks"]["user"] == {"layout": "compact"}
    assert state["tabs"] == ["look"] and state["switches"] == []


@pytest.mark.asyncio
async def test_turned_off_games_are_left_out(client, hub, demo, second):
    await hub.config.guild_from_id(GUILD_ID).disabled.set(["second"])
    status, state = await menu(client, session_headers(hub))
    assert keys(state) == ["demo"]


@pytest.mark.asyncio
async def test_games_off_everywhere_have_no_card_or_switch(client, hub, demo, second):
    await hub.config.disabled.set(["second"])
    status, state = await menu(client, session_headers(hub, guild_id=None))
    assert keys(state) == ["demo"]
    status, state = await menu(client)
    assert keys(state) == ["demo"]
    status, state = await menu(client, session_headers(hub, user_id=MANAGER_ID))
    assert keys(state) == ["demo"] and [s["key"] for s in state["switches"]] == ["demo"]


@pytest.mark.asyncio
async def test_server_save_keeps_its_choice_for_games_off_everywhere(client, hub, demo, second):
    await hub.config.disabled.set(["second"])
    await hub.config.guild_from_id(GUILD_ID).disabled.set(["second"])
    await save(client, session_headers(hub, user_id=MANAGER_ID), {"tab": "server", "disabled": ["demo"]})
    assert hub.config.guilds[GUILD_ID]["disabled"] == ["second", "demo"]


@pytest.mark.asyncio
async def test_the_games_come_a_to_z_with_the_players_arrangement_beside_them(client, hub, demo, second):
    # An order saved before there were folders, with a game whose cog isn't loaded now
    await hub.config.user_from_id(MEMBER_ID).order.set(["demo", "gone"])
    status, state = await menu(client, session_headers(hub))
    assert keys(state) == ["second", "demo"] and state["home"] == home(["demo", "gone"])


@pytest.mark.asyncio
async def test_dm_player_sees_every_game_and_no_server_tab(client, hub, demo, second):
    await hub.config.guild_from_id(GUILD_ID).disabled.set(["second"])
    status, state = await menu(client, session_headers(hub, guild_id=None))
    assert keys(state) == ["second", "demo"]
    assert state["tabs"] == ["look"] and state["looks"]["guild"] == {}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "user_id, tabs",
    [
        (MANAGER_ID, ["look", "server", "stats"]),
        (ADMIN_ID, ["look", "server", "stats"]),
        (GUILD_OWNER_ID, ["look", "server", "stats"]),
        (OWNER_ID, ["look", "server", "defaults", "stats"]),
    ],
)
async def test_tabs_and_switches_by_permission(client, hub, demo, second, user_id, tabs):
    await hub.config.guild_from_id(GUILD_ID).disabled.set(["demo"])
    status, state = await menu(client, session_headers(hub, user_id=user_id))
    assert state["tabs"] == tabs and "payouts" not in state
    assert state["switches"] == [
        {"key": "second", "name": "Alpha Game", "on": True},
        {"key": "demo", "name": "Demo", "on": False},
    ]


@pytest.mark.asyncio
async def test_remembered_launch_is_handed_out_once(client, hub, demo):
    hub.launches.remember(MEMBER_ID, "demo")
    headers = session_headers(hub)
    assert (await menu(client, headers))[1]["launch"] == "demo"
    assert (await menu(client, headers))[1]["launch"] is None


@pytest.mark.asyncio
async def test_remembered_launch_skips_off_and_missing_games(client, hub, demo):
    await hub.config.guild_from_id(GUILD_ID).disabled.set(["demo"])
    hub.launches.remember(MEMBER_ID, "demo")
    assert (await menu(client, session_headers(hub)))[1]["launch"] is None
    hub.launches.remember(MEMBER_ID, "gone")
    assert (await menu(client, session_headers(hub)))[1]["launch"] is None


@pytest.mark.asyncio
async def test_settings_need_a_session_and_an_object(client, hub):
    assert (await client.post("/hub/api/settings", json={"tab": "look", "look": {}})).status == 401
    assert (await client.post("/hub/api/settings", json=["look"], headers=session_headers(hub))).status == 400


@pytest.mark.asyncio
async def test_save_my_look(client, hub, demo):
    status, state = await save(client, session_headers(hub), {"tab": "look", "look": LOOK_LIST})
    assert status == 200 and state["look"]["layout"] == "list" and state["launch"] is None
    assert hub.config.users[MEMBER_ID]["look"] == {"layout": "list"}


@pytest.mark.asyncio
async def test_my_volume_saves_on_its_own_and_keeps_the_rest_of_my_look(client, hub, demo):
    await hub.config.user_from_id(MEMBER_ID).look.set({"layout": "list"})
    status, state = await save(client, session_headers(hub), {"tab": "look", "look": {"volume": 40}})
    assert status == 200 and state["look"]["volume"] == 40
    assert state["looks"]["user"] == {"layout": "list", "volume": 40}
    assert hub.config.users[MEMBER_ID]["look"] == {"layout": "list", "volume": 40}


@pytest.mark.asyncio
@pytest.mark.parametrize("tab, user_id", [("server", MANAGER_ID), ("defaults", OWNER_ID)])
@pytest.mark.parametrize("volume", [40, None])
async def test_server_and_defaults_tabs_refuse_a_volume(client, hub, demo, tab, user_id, volume):
    # The volume is each player's own, so a server or bot-wide default can't set it
    status, body = await save(client, session_headers(hub, user_id=user_id), {"tab": tab, "look": {"volume": volume}})
    assert status == 400 and "volume" in body["error"]
    assert hub.config.guild_from_id(GUILD_ID).data["look"] == {} and hub.config.globals["look"] == {}


@pytest.mark.asyncio
async def test_bad_look_is_refused_and_nothing_is_saved(client, hub):
    await hub.config.user_from_id(MEMBER_ID).look.set({"layout": "list"})
    status, body = await save(client, session_headers(hub), {"tab": "look", "look": {"layout": "tiles"}})
    assert status == 400 and "layout" in body["error"]
    assert hub.config.users[MEMBER_ID]["look"] == {"layout": "list"}


FUN = {"id": "fun", "name": "Fun", "games": ["demo"]}


@pytest.mark.asyncio
async def test_a_player_arranges_their_own_menu(client, hub, demo, second):
    headers = session_headers(hub)
    mine = home(["demo", "second"], [FUN], ["second"])
    assert await arrange(client, headers, home(), mine) == (200, {"saved": True, "home": mine})
    # Hidden games and games in folders stay in the list, so people lists can name them and Join opens them
    status, state = await menu(client, headers)
    assert state["home"] == mine and keys(state) == ["second", "demo"]
    # It follows the player everywhere, and is nobody else's
    assert (await menu(client, session_headers(hub, guild_id=None)))[1]["home"] == mine
    assert (await menu(client, session_headers(hub, user_id=MANAGER_ID)))[1]["home"] == home()
    # Reset
    assert await arrange(client, headers, mine, home()) == (200, {"saved": True, "home": home()})
    assert (await menu(client, headers))[1]["home"] == home()


@pytest.mark.asyncio
async def test_an_arrangement_made_from_an_older_one_is_not_saved(client, hub, demo, second):
    headers = session_headers(hub)
    newest = home(["second", "demo"], [FUN])
    await arrange(client, headers, home(), newest)
    # The player's other device still has the menu from before, or says nothing about what it has
    for was in (home(), home(["second", "demo"]), None):
        assert await arrange(client, headers, was, home(hidden=["demo"])) == (200, {"saved": False, "home": newest})
    assert (await menu(client, headers))[1]["home"] == newest


@pytest.mark.asyncio
async def test_two_devices_that_save_at_once_dont_mix(client, hub, demo, second, monkeypatch):
    set_now = FakeValue.set

    async def set_slowly(value, new):
        await asyncio.sleep(0.01)
        await set_now(value, new)

    monkeypatch.setattr(FakeValue, "set", set_slowly)
    headers = session_headers(hub)
    phone, computer = home(["demo", "second"], [FUN]), home(["second", "demo"], hidden=["demo"])
    replies = await asyncio.gather(*(arrange(client, headers, home(), mine) for mine in (phone, computer)))
    kept = (await menu(client, headers))[1]["home"]
    assert kept in (phone, computer)
    assert sorted(reply["saved"] for _, reply in replies) == [False, True]
    assert [reply["home"] for _, reply in replies] == [kept, kept]


@pytest.mark.asyncio
async def test_games_that_are_off_or_not_loaded_keep_their_places(client, hub, demo, second):
    await hub.config.guild_from_id(GUILD_ID).disabled.set(["second"])
    folder = {"id": "fun", "name": "Fun", "games": ["second", "gone"]}
    await hub.config.user_from_id(MEMBER_ID).order.set(["second", "gone"])
    await hub.config.user_from_id(MEMBER_ID).folders.set([folder])
    was = home(["second", "gone"], [folder])
    mine = home(["demo", "second", "gone"], [folder], ["second"])
    assert await arrange(client, session_headers(hub), was, mine) == (200, {"saved": True, "home": mine})


@pytest.mark.asyncio
async def test_a_game_nobody_told_the_player_about_is_not_saved(client, hub, demo, tmp_path):
    await add_hiding_game(hub, tmp_path / "secret", MANAGER_ID)
    sent = home(["secret", "demo", "made-up"], [{"id": "x", "name": "X", "games": ["secret"]}], ["secret"])
    # Answering with it would say that it is installed
    assert await arrange(client, session_headers(hub), home(), sent) == (200, {"saved": True, "home": home(["demo"])})
    status, reply = await arrange(client, session_headers(hub, user_id=MANAGER_ID), home(), sent)
    assert reply["home"]["order"] == ["secret", "demo"] and reply["home"]["hidden"] == ["secret"]


@pytest.mark.asyncio
async def test_nobody_can_arrange_another_players_menu(client, hub, demo, second):
    theirs = home(["demo"], [FUN])
    await arrange(client, session_headers(hub, user_id=MANAGER_ID), home(), theirs)
    body = {"was": theirs, "home": home(["second"]), "user": str(MANAGER_ID), "player": {"id": str(MANAGER_ID)}}
    for headers in ({}, {"Authorization": "Bearer nope"}):
        assert (await client.post("/hub/api/home", json=body, headers=headers)).status == 401
    resp = await client.post(f"/hub/api/home?user={MANAGER_ID}", json=body, headers=session_headers(hub))
    assert await resp.json() == {"saved": False, "home": home()}
    assert hub.config.users[MANAGER_ID]["order"] == ["demo"] and hub.config.users[MANAGER_ID]["folders"] == [FUN]


@pytest.mark.asyncio
async def test_a_bad_arrangement_is_refused_and_nothing_is_saved(client, hub, demo, second):
    headers = session_headers(hub)
    mine = home(["demo"], [FUN], ["second"])
    await arrange(client, headers, home(), mine)
    bad = [
        None,
        [],
        home(order=[3]),
        {**mine, "hidden": "demo"},
        home(["second"], [{**FUN, "id": "../x"}]),
        {"order": []},
    ]
    for sent in bad:
        status, reply = await arrange(client, headers, mine, sent)
        assert status == 400 and reply["error"]
    for text in ("{", "[]", "7"):
        assert (await client.post("/hub/api/home", data=text, headers=headers)).status == 400
    assert (await menu(client, headers))[1]["home"] == mine


@pytest.mark.asyncio
async def test_a_broken_saved_arrangement_opens_the_menu_and_can_be_saved_over(client, hub, demo, second):
    saved = hub.config.user_from_id(MEMBER_ID)
    await saved.order.set({"demo": 1})
    await saved.folders.set(["demo", {"id": 3}])
    await saved.hidden.set(["demo"])
    headers = session_headers(hub)
    status, state = await menu(client, headers)
    assert status == 200 and keys(state) == ["second", "demo"] and state["home"] == home(hidden=["demo"])
    mine = home(["demo", "second"], [FUN])
    assert (await arrange(client, headers, state["home"], mine))[1] == {"saved": True, "home": mine}
    assert hub.config.users[MEMBER_ID]["order"] == ["demo", "second"]


@pytest.mark.asyncio
async def test_the_order_is_no_settings_tab(client, hub, demo):
    assert (await save(client, session_headers(hub), {"tab": "order", "order": ["demo"]}))[0] == 403


@pytest.mark.asyncio
async def test_a_manager_who_left_the_server_loses_the_server_tab(client, hub, demo):
    headers = session_headers(hub, user_id=MANAGER_ID)
    assert (await menu(client, headers))[1]["tabs"] == ["look", "server", "stats"]
    del hub.bot.guilds[GUILD_ID].members[MANAGER_ID]
    assert (await menu(client, headers))[1]["tabs"] == ["look"]
    assert (await save(client, headers, {"tab": "server", "disabled": ["demo"]}))[0] == 403


@pytest.mark.asyncio
async def test_the_server_owner_always_gets_the_server_tab(client, hub, demo):
    # Even when the member cache doesn't have them, like a bot without the members intent
    del hub.bot.guilds[GUILD_ID].members[GUILD_OWNER_ID]
    headers = session_headers(hub, user_id=GUILD_OWNER_ID)
    assert (await menu(client, headers))[1]["tabs"] == ["look", "server", "stats"]
    assert (await save(client, headers, {"tab": "server", "look": {"theme": "standard"}}))[0] == 200
    assert hub.config.guilds[GUILD_ID]["look"] == {"theme": "standard"}


@pytest.mark.asyncio
async def test_the_server_theme_applies_to_members_who_kept_the_default(client, hub, demo):
    await hub.config.look.set({"theme": "orb"})
    await save(client, session_headers(hub, user_id=MANAGER_ID), {"tab": "server", "look": {"theme": "standard"}})
    # A member who changed another field still gets the server's theme
    await hub.config.user_from_id(MEMBER_ID).look.set({"fps": False})
    assert (await menu(client, session_headers(hub)))[1]["look"]["theme"] == "standard"
    # A member's own pick wins over the server's
    await hub.config.user_from_id(MEMBER_ID).look.set({"theme": "orb"})
    assert (await menu(client, session_headers(hub)))[1]["look"]["theme"] == "orb"
    # Back on Default, the server's theme applies again
    await save(client, session_headers(hub), {"tab": "look", "look": {"theme": None}})
    assert (await menu(client, session_headers(hub)))[1]["look"]["theme"] == "standard"


@pytest.mark.asyncio
async def test_refused_settings_are_logged(client, hub, caplog):
    with caplog.at_level(logging.DEBUG, logger="red.vrt.activityhub.hub_routes"):
        await save(client, session_headers(hub), {"tab": "look", "look": {"layout": "tiles"}})
    assert "Refused a look settings save" in caplog.text


@pytest.mark.asyncio
async def test_members_cannot_save_server_or_defaults(client, hub, demo):
    headers = session_headers(hub)
    assert (await save(client, headers, {"tab": "server", "disabled": ["demo"]}))[0] == 403
    assert (await save(client, headers, {"tab": "defaults", "look": LOOK_LIST}))[0] == 403
    assert (await save(client, headers, {"tab": "nonsense"}))[0] == 403
    assert hub.config.guild_from_id(GUILD_ID).data["disabled"] == []


@pytest.mark.asyncio
async def test_there_is_no_payouts_tab_to_save(client, hub, demo):
    for user_id in (MANAGER_ID, OWNER_ID):
        body = {"tab": "payouts", "payouts": {"snake": {"on": True, "rate": 1, "cap": 10, "plays": 1}}}
        assert (await save(client, session_headers(hub, user_id=user_id), body))[0] == 403
    assert hub.config.guild_from_id(GUILD_ID).data["payouts"] == {} and hub.config.globals["payouts"] == {}


@pytest.mark.asyncio
async def test_server_tab_needs_a_server(client, hub, demo):
    headers = session_headers(hub, user_id=OWNER_ID, guild_id=None)
    assert (await save(client, headers, {"tab": "server", "disabled": ["demo"]}))[0] == 403


@pytest.mark.asyncio
async def test_manager_saves_server_look_and_switches(client, hub, demo, second):
    headers = session_headers(hub, user_id=MANAGER_ID)
    status, state = await save(client, headers, {"tab": "server", "look": LOOK_LIST, "disabled": ["demo"]})
    assert status == 200
    assert hub.config.guilds[GUILD_ID] == {
        "look": {"layout": "list"},
        "disabled": ["demo"],
        "payouts": {},
        "economy_labels": True,
    }
    assert keys(state) == ["second"]


@pytest.mark.asyncio
async def test_server_look_only_save_keeps_games_off(client, hub, demo, second):
    await hub.config.guild_from_id(GUILD_ID).disabled.set(["demo"])
    headers = session_headers(hub, user_id=MANAGER_ID)
    status, state = await save(client, headers, {"tab": "server", "look": LOOK_LIST})
    assert status == 200
    assert hub.config.guilds[GUILD_ID]["disabled"] == ["demo"]
    assert keys(state) == ["second"]


@pytest.mark.asyncio
async def test_server_switch_only_save_keeps_the_look(client, hub, demo):
    await hub.config.guild_from_id(GUILD_ID).look.set({"layout": "list"})
    headers = session_headers(hub, user_id=MANAGER_ID)
    await save(client, headers, {"tab": "server", "disabled": []})
    assert hub.config.guilds[GUILD_ID]["look"] == {"layout": "list"}


@pytest.mark.asyncio
async def test_server_save_keeps_uninstalled_games_off(client, hub, demo):
    await hub.config.guild_from_id(GUILD_ID).disabled.set(["gone"])
    headers = session_headers(hub, user_id=MANAGER_ID)
    await save(client, headers, {"tab": "server", "disabled": ["demo"]})
    assert hub.config.guilds[GUILD_ID]["disabled"] == ["gone", "demo"]


@pytest.mark.asyncio
async def test_bad_server_save_changes_nothing(client, hub, demo):
    headers = session_headers(hub, user_id=MANAGER_ID)
    status, body = await save(client, headers, {"tab": "server", "look": {"layout": "x"}, "disabled": ["demo"]})
    assert status == 400
    assert hub.config.guilds[GUILD_ID] == {"look": {}, "disabled": [], "payouts": {}, "economy_labels": True}


@pytest.mark.asyncio
async def test_owner_saves_defaults(client, hub, demo):
    headers = session_headers(hub, user_id=OWNER_ID)
    status, state = await save(client, headers, {"tab": "defaults", "look": {**LOOK_LIST, "background": "darker"}})
    assert status == 200
    assert hub.config.globals["look"] == {"layout": "list", "background": "darker"}
    assert (await save(client, session_headers(hub, user_id=MANAGER_ID), {"tab": "defaults", "look": {}}))[0] == 403


@pytest.mark.asyncio
async def test_owner_turns_a_game_off_everywhere(client, hub, demo, second):
    headers = session_headers(hub, user_id=OWNER_ID)
    status, state = await save(client, headers, {"tab": "defaults", "disabled": ["demo", "nope"]})
    assert status == 200 and hub.config.globals["disabled"] == ["demo"]
    assert keys(state) == ["second"]
    assert state["globalSwitches"] == [
        {"key": "second", "name": "Alpha Game", "on": True},
        {"key": "demo", "name": "Demo", "on": False},
    ]
    assert [s["key"] for s in state["switches"]] == ["second"]
    status, state = await save(client, headers, {"tab": "defaults", "look": {"layout": "list"}})
    assert hub.config.globals["disabled"] == ["demo"]
    status, state = await save(client, headers, {"tab": "defaults", "disabled": []})
    assert hub.config.globals["disabled"] == [] and keys(state) == ["second", "demo"]


@pytest.mark.asyncio
async def test_only_the_owner_gets_global_switches(client, hub, demo):
    headers = session_headers(hub, user_id=MANAGER_ID)
    status, state = await menu(client, headers)
    assert state["globalSwitches"] == []
    assert (await save(client, headers, {"tab": "defaults", "disabled": ["demo"]}))[0] == 403
    assert hub.config.globals["disabled"] == []


async def add_priced(hub, tmp_path, economy, key="priced"):
    cog = DemoCog(write_demo_web(tmp_path / key), key=key, name="Priced", cog_name=key.title(), economy=economy)
    assert await hub.registry.add(cog)
    return cog


def lines(state):
    return {game["key"]: game["economy"] for game in state["games"]}


@pytest.mark.asyncio
async def test_menu_cards_carry_each_games_line(client, hub, demo, tmp_path):
    seen = []

    async def answer(ctx):
        seen.append((ctx.author.id, ctx.guild.id))
        return "Cash in up to 500 credits"

    await add_priced(hub, tmp_path, "Bet credits", key="fixed")
    await add_priced(hub, tmp_path, answer, key="asked")
    status, state = await menu(client, session_headers(hub))
    assert lines(state) == {"asked": "Cash in up to 500 credits", "demo": None, "fixed": "Bet credits"}
    assert seen == [(MEMBER_ID, GUILD_ID)]


@pytest.mark.asyncio
async def test_no_lines_outside_a_server_or_in_the_preview(client, hub, tmp_path):
    asked = []

    # The docs promise a game's function a server in ctx.guild, so it is never called without one
    async def answer(ctx):
        asked.append(ctx)
        return "Cash in up to 500 credits"

    await add_priced(hub, tmp_path, "Bet credits")
    await add_priced(hub, tmp_path, answer, key="asked")
    status, state = await menu(client, session_headers(hub, guild_id=None))
    assert lines(state) == {"asked": None, "priced": None}
    status, state = await menu(client)
    assert lines(state) == {"asked": None, "priced": None}
    assert asked == []


@pytest.mark.asyncio
async def test_a_failing_line_still_loads_the_menu(client, hub, demo, tmp_path):
    async def broken(ctx):
        raise RuntimeError("no bank")

    await add_priced(hub, tmp_path, broken)
    status, state = await menu(client, session_headers(hub))
    assert status == 200 and lines(state) == {"demo": None, "priced": None}


@pytest.mark.asyncio
async def test_games_turned_off_here_are_not_asked(client, hub, tmp_path):
    asked = []

    async def answer(ctx):
        asked.append(ctx.guild.id)
        return "Earn credits"

    await add_priced(hub, tmp_path, answer)
    await hub.config.guild_from_id(GUILD_ID).disabled.set(["priced"])
    await menu(client, session_headers(hub))
    assert asked == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "user_id, switch",
    [
        (MEMBER_ID, None),
        (MANAGER_ID, {"tab": "server", "on": True}),
        (OWNER_ID, {"tab": "server", "on": True}),
    ],
)
async def test_the_labels_switch_sits_in_the_server_tab(client, hub, demo, user_id, switch):
    status, state = await menu(client, session_headers(hub, user_id=user_id))
    assert state["economyLabels"] == switch


@pytest.mark.asyncio
@pytest.mark.parametrize("user_id, switch", [(MANAGER_ID, None), (OWNER_ID, {"tab": "defaults", "on": True})])
async def test_with_a_global_bank_the_labels_switch_is_the_owners(client, hub, demo, user_id, switch):
    hub.payouts.bank.global_bank = True
    status, state = await menu(client, session_headers(hub, user_id=user_id))
    assert state["economyLabels"] == switch


@pytest.mark.asyncio
async def test_the_preview_has_no_labels_switch(client, demo):
    status, state = await menu(client)
    assert state["economyLabels"] is None


@pytest.mark.asyncio
async def test_a_server_turns_labels_off(client, hub, tmp_path):
    asked = []

    async def answer(ctx):
        asked.append(ctx.guild.id)
        return "Earn credits"

    await add_priced(hub, tmp_path, answer)
    headers = session_headers(hub, user_id=MANAGER_ID)
    status, state = await save(client, headers, {"tab": "server", "economyLabels": False})
    assert status == 200 and hub.config.guilds[GUILD_ID]["economy_labels"] is False
    assert state["economyLabels"] == {"tab": "server", "on": False}
    assert lines(state) == {"priced": None} and asked == []


@pytest.mark.asyncio
async def test_a_server_save_without_the_key_keeps_the_switch(client, hub, demo):
    await hub.config.guild_from_id(GUILD_ID).economy_labels.set(False)
    await save(client, session_headers(hub, user_id=MANAGER_ID), {"tab": "server", "disabled": []})
    assert hub.config.guilds[GUILD_ID]["economy_labels"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("value", ["no", 0, None, []])
async def test_the_switch_must_be_on_or_off(client, hub, demo, value):
    headers = session_headers(hub, user_id=MANAGER_ID)
    status, body = await save(client, headers, {"tab": "server", "economyLabels": value})
    assert status == 400 and body["error"] == "Currency labels must be on or off."
    assert hub.config.guilds[GUILD_ID]["economy_labels"] is True


@pytest.mark.asyncio
async def test_the_owner_turns_labels_off_everywhere_with_a_global_bank(client, hub, tmp_path):
    hub.payouts.bank.global_bank = True
    await add_priced(hub, tmp_path, "Earn credits")
    headers = session_headers(hub, user_id=OWNER_ID)
    status, state = await save(client, headers, {"tab": "defaults", "economyLabels": False})
    assert status == 200 and hub.config.globals["economy_labels"] is False
    assert lines(state) == {"priced": None}


@pytest.mark.asyncio
async def test_a_global_bank_reads_the_global_switch(client, hub, tmp_path):
    # A server turned labels off before the bank went global: the owner's switch rules now
    await add_priced(hub, tmp_path, "Earn credits")
    await hub.config.guild_from_id(GUILD_ID).economy_labels.set(False)
    hub.payouts.bank.global_bank = True
    status, state = await menu(client, session_headers(hub))
    assert lines(state) == {"priced": "Earn credits"}


@pytest.mark.asyncio
async def test_the_switch_key_in_the_wrong_mode_is_ignored(client, hub, demo):
    # A page opened before the bank changed mode may still send it from the old tab
    hub.payouts.bank.global_bank = True
    headers = session_headers(hub, user_id=OWNER_ID)
    status, state = await save(client, headers, {"tab": "server", "economyLabels": False})
    assert status == 200 and hub.config.guilds[GUILD_ID]["economy_labels"] is True
    assert hub.config.globals["economy_labels"] is True


@pytest.mark.asyncio
async def test_a_badge_refresh_leaves_a_remembered_launch_alone(client, hub, demo):
    hub.launches.remember(MEMBER_ID, "demo")
    headers = session_headers(hub)
    resp = await client.get("/hub/api/menu?launch=skip", headers=headers)
    assert (await resp.json())["launch"] is None
    assert (await menu(client, headers))[1]["launch"] == "demo"


@pytest.mark.asyncio
async def test_a_line_can_differ_per_player(client, hub, tmp_path):
    async def answer(ctx):
        return f"Player {ctx.author.id}"

    await add_priced(hub, tmp_path, answer)
    _, member = await menu(client, session_headers(hub))
    _, manager = await menu(client, session_headers(hub, user_id=MANAGER_ID))
    assert lines(member) == {"priced": f"Player {MEMBER_ID}"}
    assert lines(manager) == {"priced": f"Player {MANAGER_ID}"}


@pytest.mark.asyncio
async def test_a_game_hidden_from_a_player_has_no_card_or_switch(client, hub, demo, tmp_path):
    await add_hiding_game(hub, tmp_path / "secret", MANAGER_ID)
    status, state = await menu(client, session_headers(hub))
    assert keys(state) == ["demo"]
    status, state = await menu(client, session_headers(hub, user_id=ADMIN_ID))
    assert keys(state) == ["demo"] and [s["key"] for s in state["switches"]] == ["demo"]
    status, state = await menu(client, session_headers(hub, user_id=MANAGER_ID))
    assert keys(state) == ["demo", "secret"] and [s["key"] for s in state["switches"]] == ["demo", "secret"]


@pytest.mark.asyncio
async def test_the_preview_leaves_out_games_that_hide_themselves(client, hub, demo, tmp_path):
    await add_hiding_game(hub, tmp_path / "secret", MANAGER_ID)
    status, state = await menu(client)
    assert keys(state) == ["demo"]


@pytest.mark.asyncio
async def test_server_save_keeps_its_choice_for_games_hidden_from_the_admin(client, hub, demo, tmp_path):
    await add_hiding_game(hub, tmp_path / "secret", MANAGER_ID)
    admin = session_headers(hub, user_id=ADMIN_ID)
    await save(client, admin, {"tab": "server", "disabled": ["secret", "demo"]})
    assert hub.config.guilds[GUILD_ID]["disabled"] == ["demo"]
    await save(client, session_headers(hub, user_id=MANAGER_ID), {"tab": "server", "disabled": ["secret"]})
    assert hub.config.guilds[GUILD_ID]["disabled"] == ["secret"]
    await save(client, admin, {"tab": "server", "disabled": []})
    assert hub.config.guilds[GUILD_ID]["disabled"] == ["secret"]


@pytest.mark.asyncio
async def test_a_game_hidden_from_the_owner_has_no_switch_in_defaults(client, hub, demo, tmp_path):
    await add_hiding_game(hub, tmp_path / "secret", MANAGER_ID)
    await hub.config.disabled.set(["secret"])
    headers = session_headers(hub, user_id=OWNER_ID)
    status, state = await menu(client, headers)
    assert [s["key"] for s in state["globalSwitches"]] == ["demo"]
    await save(client, headers, {"tab": "defaults", "disabled": []})
    assert hub.config.globals["disabled"] == ["secret"]


@pytest.mark.asyncio
async def test_a_launch_of_a_hidden_game_only_opens_the_menu(client, hub, demo, tmp_path):
    await add_hiding_game(hub, tmp_path / "secret", MANAGER_ID)
    hub.launches.remember(MEMBER_ID, "secret")
    hub.launches.remember(MANAGER_ID, "secret")
    assert (await menu(client, session_headers(hub)))[1]["launch"] is None
    assert (await menu(client, session_headers(hub, user_id=MANAGER_ID)))[1]["launch"] == "secret"
