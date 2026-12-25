import json
import math
import re

import pytest

from activityhub.bundled.games import bundled_games
from activityhub.common.files import build_id
from activityhub.common.replies import NOT_FOR_YOU, SERVER_ONLY, SESSION_EXPIRED, TURNED_OFF
from activityhub.tests.fakes import (
    GUILD_ID,
    MANAGER_ID,
    MEMBER_ID,
    OWNER_ID,
    DemoCog,
    add_hiding_game,
    session_headers,
    write_demo_web,
)


async def turn_off(hub, key="demo"):
    await hub.config.guild_from_id(GUILD_ID).disabled.set([key])


async def servers_only(hub, folder):
    """A game that only opens in the bot's servers"""
    cog = DemoCog(write_demo_web(folder), key="local", name="Local", cog_name="Local", opens_in="server")
    assert await hub.registry.add(cog)
    return cog


def page_imports(text):
    """The import map the hub wrote into a page"""
    found = re.search(r'<script type="importmap">(.*?)</script>', text)
    assert found is not None, "the page has no import map"
    return json.loads(found[1])["imports"]


@pytest.mark.asyncio
async def test_game_page_gets_base_and_import_map(client, server, demo):
    resp = await client.get("/games/demo/")
    text = await resp.text()
    assert resp.status == 200 and resp.headers["Cache-Control"] == "no-cache"
    assert f'<base href="/games/demo/{build_id(demo.web_dir)}/" />' in text
    hub_root = f"/hub/{server.hub_build()}/"
    # Only the helper: the menu's other files aren't part of the API
    assert page_imports(text) == {"activityhub": f"{hub_root}sdk.js"}
    assert text.index("<base") < text.index('<meta charset="utf-8" />')
    assert '<script type="module" src="game.js"></script>' in text


@pytest.mark.asyncio
async def test_unknown_games_are_404(client, demo):
    assert (await client.get("/games/nope/b/game.js")).status == 404
    assert (await client.post("/games/nope/api/echo", json={})).status == 404
    assert (await client.post("/games/nope/")).status == 404


@pytest.mark.asyncio
async def test_page_of_an_unloaded_game_leads_back_to_the_menu(client, server, demo):
    # The menu may still list a game whose cog unloaded a moment ago, so its frame needs a way out
    resp = await client.get("/games/nope/?frame_id=f")
    text = await resp.text()
    assert resp.status == 404 and "isn&#x27;t installed" in text
    assert page_imports(text) == {"activityhub": f"/hub/{server.hub_build()}/sdk.js"}
    assert 'id="back"' in text
    # A frame that reloads on another address under the game, like a router path, gets the same way out
    resp = await client.get("/games/nope/b/play", headers={"Sec-Fetch-Dest": "iframe"})
    text = await resp.text()
    assert resp.status == 404 and "isn&#x27;t installed" in text and 'id="back"' in text
    resp = await client.get("/games/nope/b/game.js", headers={"Sec-Fetch-Dest": "script"})
    assert resp.status == 404 and "installed" not in await resp.text()


@pytest.mark.asyncio
async def test_page_of_a_turned_off_game_says_so(client, hub, demo):
    await turn_off(hub)
    resp = await client.get(f"/games/demo/?frame_id=f&guild_id={GUILD_ID}")
    text = await resp.text()
    assert resp.status == 403 and "turned off" in text
    assert 'id="back"' in text
    assert 'import { backToMenu } from "activityhub"' in text
    assert '"activityhub": "/hub/' in text
    assert (await client.get("/games/demo/?guild_id=999")).status == 200
    assert (await client.get("/games/demo/?guild_id=abc")).status == 200


@pytest.mark.asyncio
async def test_page_of_a_game_off_everywhere_says_so_without_a_server(client, hub, demo):
    await hub.config.disabled.set(["demo"])
    for address in ("/games/demo/", "/games/demo/?guild_id=abc", "/games/demo/?guild_id=999"):
        resp = await client.get(address)
        assert resp.status == 403 and "turned off" in await resp.text()


@pytest.mark.asyncio
async def test_page_and_files_are_read_only(client, demo):
    assert (await client.post("/games/demo/")).status == 405
    assert (await client.post("/games/demo/b/game.js")).status == 405


@pytest.mark.asyncio
async def test_game_files_are_served_under_any_build(client, demo):
    js = await client.get("/games/demo/anything/game.js")
    assert js.status == 200 and js.headers["Content-Type"].startswith("text/javascript")
    svg = await client.get("/games/demo/x/icon.svg")
    assert svg.headers["Content-Type"].startswith("image/svg+xml")


@pytest.mark.asyncio
async def test_a_file_under_the_newest_build_may_be_kept_for_good_and_an_older_one_may_not(client, demo):
    # The page's addresses carry the newest build, and a file never changes at one of those
    build = build_id(demo.web_dir)
    fresh = await client.get(f"/games/demo/{build}/game.js")
    assert fresh.status == 200 and fresh.headers["Cache-Control"] == "public, max-age=31536000, immutable"
    # A page opened before an update still asks under its old build, for a file that may have changed since
    stale = await client.get("/games/demo/anything/game.js")
    assert stale.status == 200 and "immutable" not in stale.headers.get("Cache-Control", "")


@pytest.mark.asyncio
@pytest.mark.parametrize("guild_id", ["²", "9" * 5000, "-5", "5.0", ""])
async def test_a_page_address_with_an_odd_server_id_still_opens(client, demo, guild_id):
    # isdigit() takes "²" and int() doesn't, and int() refuses thousands of digits
    resp = await client.get("/games/demo/", params={"guild_id": guild_id})
    assert resp.status == 200


@pytest.mark.asyncio
async def test_a_link_to_index_html_gets_the_page_with_the_helper(client, demo):
    # A "Play again" link to index.html, or a reload of it, would otherwise load the page without "activityhub"
    resp = await client.get("/games/demo/anything/index.html")
    text = await resp.text()
    assert resp.status == 200 and resp.headers["Cache-Control"] == "no-cache"
    assert '<base href="/games/demo/' in text and '<script type="importmap">' in text


@pytest.mark.asyncio
async def test_the_menu_dresses_a_game_before_its_own_scripts(client, demo):
    text = await (await client.get("/games/demo/")).text()
    assert "activityhubHost?.dress(window)" in text
    assert text.index("activityhubHost?.dress(window)") < text.index('src="game.js"')


@pytest.mark.asyncio
async def test_game_files_cannot_escape_web_dir(client, demo):
    for path in ("/games/demo/b/..%2Fsecret.txt", "/games/demo/b/..%5Csecret.txt", "/games/demo/b/", "/games/demo/b/x"):
        resp = await client.get(path)
        assert resp.status == 404
        assert "SECRET" not in await resp.text()


@pytest.mark.asyncio
async def test_hidden_files_are_never_served(client, demo):
    (demo.web_dir / ".env").write_text("TOKEN=SECRET", encoding="utf-8")
    (demo.web_dir / ".git").mkdir()
    (demo.web_dir / ".git" / "config").write_text("SECRET", encoding="utf-8")
    for path in ("/games/demo/b/.env", "/games/demo/b/.git/config", "/games/demo/b/x/..%2F.env"):
        resp = await client.get(path)
        assert resp.status == 404
        assert "SECRET" not in await resp.text()
    assert (await client.get("/games/demo/b/game.js")).status == 200


@pytest.mark.asyncio
async def test_a_page_that_cant_be_read_leads_back_to_the_menu(client, demo, caplog):
    # A bundler rebuilding the page can leave index.html missing or half written for a moment
    index = demo.web_dir / "index.html"
    index.unlink()
    resp = await client.get("/games/demo/")
    text = await resp.text()
    assert resp.status == 500 and "Something went wrong." in text and 'id="back"' in text
    assert "Couldn't read index.html of demo" in caplog.text
    index.write_bytes("<!doctype html><p>caf\u00e9</p>".encode("cp1252"))
    resp = await client.get("/games/demo/")
    assert resp.status == 500 and 'id="back"' in await resp.text()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "headers",
    [{"Sec-Fetch-Dest": "iframe"}, {"Sec-Fetch-Dest": "document"}, {"Accept": "text/html,application/xhtml+xml"}],
)
async def test_the_frame_going_to_a_missing_page_leads_back_to_the_menu(client, demo, caplog, headers):
    # A router path, a reload after pushState, or an href="#" link (which leads to the build folder itself)
    for path in ("/games/demo/b/play", "/games/demo/b/"):
        resp = await client.get(path, headers=headers)
        text = await resp.text()
        assert resp.status == 404 and "This page isn&#x27;t part of the game." in text
        assert 'id="back"' in text and '"activityhub": "/hub/' in text
        assert f"demo: the game frame went to {path!r}, which isn't a file in web_dir" in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("headers", [{}, {"Sec-Fetch-Dest": "script"}, {"Sec-Fetch-Dest": "empty", "Accept": "*/*"}])
async def test_a_missing_file_for_the_page_is_a_plain_404(client, demo, caplog, headers):
    resp = await client.get("/games/demo/b/missing.js", headers=headers)
    assert resp.status == 404 and "Back to the menu" not in await resp.text()
    assert "game frame" not in caplog.text


@pytest.mark.asyncio
async def test_action_needs_a_session(client, demo):
    resp = await client.post("/games/demo/api/echo", json={})
    assert resp.status == 401


@pytest.mark.asyncio
async def test_action_gets_the_proven_player(client, hub, demo):
    resp = await client.post("/games/demo/api/echo", json={"n": 1}, headers=session_headers(hub))
    assert resp.status == 200
    assert await resp.json() == {
        "user": MEMBER_ID,
        "guild": GUILD_ID,
        "instance": "i-1",
        "room": "i-1",
        "data": {"n": 1},
    }


@pytest.mark.asyncio
async def test_handlers_get_the_room_the_game_asked_for(client, hub, tmp_path):
    assert await hub.registry.add(
        DemoCog(write_demo_web(tmp_path / "wide"), key="wide", cog_name="Wide", room="server")
    )
    headers = session_headers(hub)
    action = await (await client.post("/games/wide/api/echo", json={}, headers=headers)).json()
    assert action["instance"] == "i-1" and action["room"] == f"server-{GUILD_ID}"
    raw = await (await client.get("/games/wide/raw/hello", headers=headers)).json()
    assert raw == {"user": MEMBER_ID, "room": f"server-{GUILD_ID}"}


@pytest.mark.asyncio
async def test_a_room_function_picks_the_room_for_each_action(client, hub, tmp_path):
    public = set()

    async def pick(ctx):
        return "everywhere" if ctx.author.id in public else "window"

    assert await hub.registry.add(DemoCog(write_demo_web(tmp_path / "picky"), key="picky", cog_name="Picky", room=pick))
    headers = session_headers(hub)
    assert (await (await client.post("/games/picky/api/echo", json={}, headers=headers)).json())["room"] == "i-1"
    public.add(MEMBER_ID)
    assert (await (await client.post("/games/picky/api/echo", json={}, headers=headers)).json())["room"] == "everywhere"


@pytest.mark.asyncio
async def test_turned_off_is_checked_before_the_action_name(client, hub, demo):
    await turn_off(hub)
    headers = session_headers(hub)
    assert (await client.post("/games/demo/api/echo", json={}, headers=headers)).status == 403
    assert (await client.post("/games/demo/api/nope", json={}, headers=headers)).status == 403


@pytest.mark.asyncio
async def test_dm_players_ignore_server_switches(client, hub, demo):
    await turn_off(hub)
    resp = await client.post("/games/demo/api/echo", json={}, headers=session_headers(hub, guild_id=None))
    assert resp.status == 200 and (await resp.json())["guild"] is None


@pytest.mark.asyncio
async def test_unknown_action_and_bad_bodies(client, hub, demo):
    headers = session_headers(hub)
    nope = await client.post("/games/demo/api/nodata", json={}, headers=headers)
    assert nope.status == 404 and await nope.json() == {"error": "That action doesn't exist: nodata."}
    assert (await client.post("/games/demo/api/echo", json=[1], headers=headers)).status == 400
    assert (await client.post("/games/demo/api/echo", data="x", headers=headers)).status == 400
    assert (await client.get("/games/demo/api/echo", headers=headers)).status == 405


@pytest.mark.asyncio
async def test_action_results(client, hub, demo, caplog):
    headers = session_headers(hub)

    async def call(name):
        resp = await client.post(f"/games/demo/api/{name}", json={}, headers=headers)
        return resp.status, await resp.json()

    assert await call("none") == (200, {})
    assert await call("refuse") == (400, {"error": "Not today."})
    assert await call("crash") == (500, {"error": "Something went wrong."})
    assert await call("list") == (500, {"error": "Something went wrong."})
    assert await call("weird") == (500, {"error": "Something went wrong."})
    assert "action broke" in caplog.text


@pytest.mark.asyncio
async def test_an_error_must_be_words(client, hub, demo, caplog):
    headers = session_headers(hub)

    async def give(result):
        demo.result = result
        resp = await client.post("/games/demo/api/give", json={}, headers=headers)
        return resp.status, await resp.json()

    # A reply built as {"error": problem_or_none} is a normal reply when there is no problem
    assert await give({"error": None, "x": 1}) == (200, {"error": None, "x": 1})
    # Anything else would show the player a Python repr, or an error with no words
    assert await give({"error": ""}) == (500, {"error": "Something went wrong."})
    assert await give({"error": "  "}) == (500, {"error": "Something went wrong."})
    assert "Action demo.give returned an empty error: '  '" in caplog.text
    assert await give({"error": {"code": 1}}) == (500, {"error": "Something went wrong."})
    assert await give({"error": 0}) == (500, {"error": "Something went wrong."})
    assert "Action demo.give returned an error that isn't text: {'code': 1}" in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("number", [math.nan, math.inf, -math.inf])
async def test_replies_with_numbers_json_cant_hold_are_refused(client, hub, demo, caplog, number):
    # Python would write NaN or Infinity, and the page couldn't read the reply
    demo.result = {"ratio": number}
    resp = await client.post("/games/demo/api/give", json={}, headers=session_headers(hub))
    assert resp.status == 500 and await resp.json() == {"error": "Something went wrong."}
    assert "Action demo.give returned something that isn't JSON" in caplog.text


@pytest.mark.asyncio
async def test_the_bot_owner_sees_why_something_went_wrong(client, hub, demo):
    owner, member = session_headers(hub, user_id=OWNER_ID), session_headers(hub)

    async def call(name, headers, result=None):
        demo.result = result
        resp = await client.post(f"/games/demo/api/{name}", json={}, headers=headers)
        assert resp.status == 500
        return (await resp.json())["error"]

    def owner_sees(reason):
        return (
            f"Something went wrong. (Only you see this, as the bot owner: {reason}. The bot's log has the full error.)"
        )

    assert await call("crash", owner) == owner_sees("RuntimeError: action broke")
    assert await call("list", owner) == owner_sees("returned list instead of a dict")
    assert await call("weird", owner) == owner_sees(
        "returned something that isn't JSON: Type is not JSON serializable: object"
    )
    assert await call("give", owner, {"error": {"code": 1}}) == owner_sees(
        "returned an error that isn't text: {'code': 1}"
    )
    # Every other player sees only the plain message
    for name in ("crash", "list", "weird"):
        assert await call(name, member) == "Something went wrong."
    assert await call("give", member, {"error": {"code": 1}}) == "Something went wrong."


@pytest.mark.asyncio
async def test_the_bot_owner_sees_why_a_raw_route_went_wrong(client, hub, demo):
    owner, member = session_headers(hub, user_id=OWNER_ID), session_headers(hub)
    note = "Only you see this, as the bot owner: {}. The bot's log has the full error."

    async def get(path, headers):
        resp = await client.get(f"/games/demo/raw/{path}", headers=headers)
        assert resp.status == 500
        return (await resp.json())["error"]

    assert await get("crash", owner) == f"Something went wrong. ({note.format('RuntimeError: raw broke')})"
    not_a_response = note.format("returned dict, not a response")
    assert await get("notaresponse", owner) == f"Something went wrong. ({not_a_response})"
    for path in ("crash", "notaresponse"):
        assert await get(path, member) == "Something went wrong."
        assert await get(path, {}) == "Something went wrong."


@pytest.mark.asyncio
async def test_bodies_over_one_megabyte_are_refused(client, hub, demo):
    headers = {**session_headers(hub), "Content-Type": "application/json"}
    resp = await client.post("/games/demo/api/echo", data=b"x" * (1024 * 1024 + 1), headers=headers)
    assert resp.status == 413


@pytest.mark.asyncio
async def test_raw_routes_get_the_player_or_none(client, hub, demo):
    with_session = await client.get("/games/demo/raw/hello", headers=session_headers(hub))
    assert await with_session.json() == {"user": MEMBER_ID, "room": "i-1"}
    without = await client.get("/games/demo/raw/hello")
    assert await without.json() == {"user": None}


@pytest.mark.asyncio
async def test_raw_routes_answer_an_expired_login_themselves(client, demo):
    # The hub forgot this login (a restart, a reload, or 12 hours). The header tells hub.fetch to log in again
    resp = await client.get("/games/demo/raw/hello", headers={"Authorization": "Bearer unknown"})
    assert resp.status == 401 and resp.headers["X-ActivityHub"] == "session-expired"
    assert await resp.json() == {"error": SESSION_EXPIRED}
    assert demo.events == []
    # Only a request with no login of the hub's reaches the handler with ctx None
    for headers in ({}, {"Authorization": "Basic dXNlcjpwYXNz"}):
        resp = await client.get("/games/demo/raw/hello", headers=headers)
        assert resp.status == 200 and await resp.json() == {"user": None}
        assert "X-ActivityHub" not in resp.headers
    assert demo.events == [("hello", None), ("hello", None)]


@pytest.mark.asyncio
async def test_raw_routes_match_method_and_path(client, demo):
    assert (await client.get("/games/demo/raw/nope")).status == 404
    assert (await client.post("/games/demo/raw/hello")).status == 404


@pytest.mark.asyncio
async def test_raw_routes_refuse_turned_off_sessions(client, hub, demo):
    await turn_off(hub)
    assert (await client.get("/games/demo/raw/hello", headers=session_headers(hub))).status == 403
    assert (await client.get("/games/demo/raw/hello")).status == 200


@pytest.mark.asyncio
async def test_raw_routes_refuse_everyone_when_off_everywhere(client, hub, demo):
    await hub.config.disabled.set(["demo"])
    for headers in (session_headers(hub), {}):
        resp = await client.get("/games/demo/raw/hello", headers=headers)
        assert resp.status == 403 and (await resp.json())["error"] == TURNED_OFF
    assert demo.events == []


@pytest.mark.asyncio
async def test_raw_route_errors(client, demo, caplog):
    teapot = await client.post("/games/demo/raw/teapot")
    assert teapot.status == 403 and await teapot.text() == "no tea"
    assert (await client.get("/games/demo/raw/crash")).status == 500
    assert (await client.get("/games/demo/raw/notaresponse")).status == 500
    assert "raw broke" in caplog.text


@pytest.mark.asyncio
async def test_unloaded_games_disappear(client, hub, demo):
    hub.registry.remove(demo)
    assert (await client.get("/games/demo/")).status == 404
    assert (await client.post("/games/demo/api/echo", json={}, headers=session_headers(hub))).status == 404


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "result", [{"activityhub": 1}, {"activityhub": None, "score": 3}, {"error": "No.", "activityhub": {}}]
)
async def test_the_activityhub_field_is_kept_for_the_hub(client, hub, demo, caplog, result):
    demo.result = result
    resp = await client.post("/games/demo/api/give", json={}, headers=session_headers(hub))
    assert resp.status == 500 and await resp.json() == {"error": "Something went wrong."}
    assert "Action demo.give returned the reserved field 'activityhub'" in caplog.text
    owner = await client.post("/games/demo/api/give", json={}, headers=session_headers(hub, user_id=OWNER_ID))
    assert "returned the reserved field 'activityhub'" in (await owner.json())["error"]


@pytest.mark.asyncio
async def test_an_activityhub_field_deeper_in_a_reply_is_fine(client, hub, demo):
    demo.result = {"data": {"activityhub": 1}}
    resp = await client.post("/games/demo/api/give", json={}, headers=session_headers(hub))
    assert resp.status == 200 and await resp.json() == {"data": {"activityhub": 1}}


@pytest.mark.asyncio
async def test_an_included_games_page_also_gets_the_shared_frame(client, server, hub):
    for game in bundled_games(hub.scores, hub.payouts):
        await hub.registry.add(game, included=True)
    text = await (await client.get("/games/snake/")).text()
    hub_root = f"/hub/{server.hub_build()}/"
    assert page_imports(text) == {"activityhub": f"{hub_root}sdk.js", "activityhub/arcade.js": f"{hub_root}arcade.js"}
    # A link to index.html itself gets the same page
    assert page_imports(await (await client.get("/games/snake/b/index.html")).text()) == page_imports(text)


@pytest.mark.asyncio
async def test_a_servers_only_game_refuses_players_outside_the_bots_servers(client, hub, tmp_path):
    await servers_only(hub, tmp_path / "local")
    outside = session_headers(hub, guild_id=None)
    resp = await client.post("/games/local/api/echo", json={}, headers=outside)
    assert resp.status == 403 and (await resp.json())["error"] == SERVER_ONLY
    assert (await client.get("/games/local/raw/hello", headers=outside)).status == 403
    assert (await client.post("/games/local/api/echo", json={}, headers=session_headers(hub))).status == 200
    assert (await client.get("/games/local/raw/hello", headers=session_headers(hub))).status == 200


@pytest.mark.asyncio
async def test_a_hidden_game_refuses_actions_and_raw_routes(client, hub, tmp_path):
    cog = await add_hiding_game(hub, tmp_path / "secret", MANAGER_ID)
    hidden, allowed = session_headers(hub), session_headers(hub, user_id=MANAGER_ID)
    resp = await client.post("/games/secret/api/echo", json={}, headers=hidden)
    assert resp.status == 403 and await resp.json() == {"error": NOT_FOR_YOU}
    assert (await client.get("/games/secret/raw/hello", headers=hidden)).status == 403
    # A request with no login has no player to ask about, so it is refused too
    assert (await client.get("/games/secret/raw/hello")).status == 403
    assert cog.events == []
    assert (await client.post("/games/secret/api/echo", json={}, headers=allowed)).status == 200
    assert (await client.get("/games/secret/raw/hello", headers=allowed)).status == 200


@pytest.mark.asyncio
async def test_the_page_of_a_hidden_game_loads_for_anyone(client, hub, tmp_path):
    # A page load carries no login, so there is nobody to ask about
    await add_hiding_game(hub, tmp_path / "secret", MANAGER_ID)
    assert (await client.get("/games/secret/")).status == 200
