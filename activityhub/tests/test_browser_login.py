"""Browser play in real Chrome: the login through a fake Discord on another site, the menu, and games in it"""

import asyncio
import time

import aiohttp
import pytest
from aiohttp import web
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.select import Select

from activityhub.bundled.games import bundled_games
from activityhub.common.browser import CALLBACK_PATH, PROBLEMS
from activityhub.common.sockets import CLOSE_GOING_AWAY
from activityhub.tests.browser import LiveHub, console_lines, free_port, hub_web_copy, start_chrome, wait_for
from activityhub.tests.fakes import (
    GUILD_ID,
    MEMBER_ID,
    DemoCog,
    FakeDiscord,
    FakeGuild,
    fake_member,
    make_hub,
    register,
    write_demo_web,
)
from activityhub.tests.test_browser_bundled import OFFLINE_AVATAR, SCREEN_TEXT, click_screen_button, press, saved_best

PORTS = range(8830, 8840)
SECOND_ID = 700  # another server the member shares with the bot
NAME = "document.getElementById('who-name').textContent"
NOTICE = "(document.getElementById('notice').hidden ? '' : document.getElementById('notice').textContent)"
PILLS = "[...document.querySelectorAll('#people-row:not([hidden]) button')].map((b) => b.title || b.textContent)"
PLAYING = "document.body.classList.contains('playing')"
SHOWN = "[...document.querySelectorAll('#games > .card, #orb-list > .card')].map((card) => card.dataset.key)"
ARRANGING = "document.body.classList.contains('arranging')"
SETTINGS = "getComputedStyle(document.getElementById('panel')).transform === 'none'"
WAYS_IN = "['arrange', 'gear'].map((id) => document.getElementById(id).getClientRects().length > 0)"


class OnlineHub(LiveHub):
    """The hub at http://localhost, with browser play on, and a Discord to log in to at another address"""

    def __init__(self, hub, web_dir):
        super().__init__(hub, web_dir)
        self.port = free_port(PORTS)
        self.discord_port = free_port(port for port in PORTS if port != self.port)
        self.discord = FakeDiscord(f"{self.url}{CALLBACK_PATH}")
        self.discord_runner: web.AppRunner | None = None
        hub.config.globals["browser_url"] = self.url
        # The bot's real requests to Discord, which other tests skip
        del self.server.exchange_code

    @property
    def url(self) -> str:
        return f"http://localhost:{self.port}"

    @property
    def discord_url(self) -> str:
        return f"http://127.0.0.1:{self.discord_port}"

    async def serve(self) -> None:
        await super().serve()
        self.server.http = aiohttp.ClientSession()
        self.discord_runner = web.AppRunner(self.discord.make_app())
        await self.discord_runner.setup()
        await web.TCPSite(self.discord_runner, "127.0.0.1", self.discord_port).start()

    async def shut_down(self) -> None:
        await self.server.http.close()
        await self.discord_runner.cleanup()
        await super().shut_down()

    def run(self, work):
        """Run something on the hub's own thread"""
        return asyncio.run_coroutine_threadsafe(work, self.loop).result(10)


@pytest.fixture(scope="module")
def driver():
    chrome = start_chrome()
    if chrome is None:
        pytest.skip("Chrome can't start on this machine")
    yield chrome
    chrome.quit()


@pytest.fixture
def live(tmp_path, driver, monkeypatch):
    hub = make_hub()
    for user in hub.bot.users.values():
        user.display_avatar.url = OFFLINE_AVATAR
    for game in bundled_games(hub.scores, hub.payouts):
        register(hub, game, included=True)
    register(hub, DemoCog(write_demo_web(tmp_path / "demo")))
    server = OnlineHub(hub, hub_web_copy(tmp_path))
    server.discord.answer_for(monkeypatch, server.discord_url)
    server.start()
    driver.set_window_size(1000, 800)
    # A browser nobody used before
    driver.get(f"{server.url}/hub/api/ping")
    driver.delete_all_cookies()
    driver.execute_script("localStorage.clear()")
    console_lines(driver)
    yield server
    server.stop()


def press_button(driver, label: str) -> None:
    """A button of the notice or the header. A phone's header has its words in the title"""
    buttons = "[...document.querySelectorAll('#notice button, #people-row button')]"
    found = driver.execute_script(f"return {buttons}.find((b) => (b.title || b.textContent) === arguments[0])", label)
    found.click()


def log_in(driver) -> None:
    """From the menu through Discord's page and back"""
    wait_for(driver, f"{NOTICE}.includes('Log in with Discord')")
    press_button(driver, "Log in with Discord")
    wait_for(driver, "document.title === 'Discord login'")
    driver.find_element(By.ID, "yes").click()
    wait_for(driver, f"{PILLS}.length")


def add_second_server(hub) -> None:
    guild = FakeGuild(SECOND_ID, "Another Server")
    guild.members[MEMBER_ID] = fake_member(hub.bot.users[MEMBER_ID], guild)
    hub.bot.guilds[SECOND_ID] = guild


def enter_game(driver) -> None:
    wait_for(driver, PLAYING)
    driver.switch_to.frame(driver.find_element(By.ID, "game-frame"))


def test_the_menu_logs_a_player_in_and_out(driver, live):
    driver.get(live.url)
    wait_for(driver, f"{NOTICE}.startsWith('Preview: log in to play online and to save settings.')")
    assert driver.execute_script(f"return [{NAME}, {PILLS}]") == ["Activities", []]
    log_in(driver)
    assert driver.execute_script(f"return [{NAME}, {NOTICE}, {PILLS}]") == ["Test Server", "", ["Log out"]]
    # Nothing of the login is left in the address, or anywhere a script could read it
    assert driver.current_url == f"{live.url}/"
    assert driver.execute_script("return document.cookie + JSON.stringify(localStorage)").count("activityhub-") == 0
    # The bot knows this player is in the menu, the same way it does inside Discord
    person = wait_for(driver, "window.activityhubHost.presence.people[0]")
    assert person["id"] == str(MEMBER_ID)
    assert live.server.presence.windows[f"browser-{GUILD_ID}-{MEMBER_ID}"].people[MEMBER_ID].platform == "desktop"
    # A reload, or another tab, is still logged in
    driver.get(live.url)
    wait_for(driver, f"{NAME} === 'Test Server'")
    press_button(driver, "Log out")
    wait_for(driver, f"{NAME} === 'Activities' && {NOTICE}.includes('Log in with Discord')")
    assert not live.server.browser.logins and not live.hub.sessions.sessions
    assert not [line for line in console_lines(driver) if "Uncaught" in line]


def test_a_game_opened_on_its_own_saves_and_pays_after_the_login(driver, live):
    live.hub.config.guild_from_id(GUILD_ID).data["payouts"] = {"2048": {"on": True, "rate": 1, "cap": 50, "plays": 3}}
    driver.get(f"{live.url}/games/2048/")
    log_in(driver)
    enter_game(driver)
    wait_for(driver, f"{SCREEN_TEXT}.includes('No score here yet')")
    click_screen_button(driver, "Play")
    wait_for(driver, "document.querySelectorAll('.tile').length === 2")
    press(driver, *[Keys.ARROW_LEFT, Keys.ARROW_UP, Keys.ARROW_RIGHT, Keys.ARROW_DOWN] * 6)
    press(driver, Keys.ESCAPE)
    click_screen_button(driver, "End round")
    wait_for(driver, f"{SCREEN_TEXT}.includes('3 of 3 cash-ins left today')")
    score = int(driver.execute_script("return document.querySelector('.arcade-final').dataset.value"))
    assert saved_best(live, "2048")["score"] == score > 0
    click_screen_button(driver, f"Cash in {min(score, 50)}")
    wait_for(driver, "document.querySelector('.arcade-paid')")
    assert live.hub.payouts.bank.balances[MEMBER_ID] == min(score, 50)


def test_a_live_game_plays_in_two_tabs_until_the_player_is_banned(driver, live):
    driver.get(f"{live.url}/games/demo/")
    log_in(driver)
    first = driver.current_window_handle
    enter_game(driver)
    wait_for(driver, "window.demo.messages.length === 2")
    demo = driver.execute_script("return window.demo")
    assert demo["offline"] is False and demo["player"]["id"] == str(MEMBER_ID) and "error" not in demo
    assert demo["messages"] == [{"joined": MEMBER_ID, "peers": 0}, {"echo": {"ping": 1}}]
    # What needs Discord around the page isn't there
    parts = "const done = arguments[0]; import('activityhub').then((sdk) => sdk.connect()).then((hub) => "
    parts += "done([hub.discord, hub.peopleButton().hidden]))"
    assert driver.execute_async_script(parts) == [None, True]
    driver.switch_to.new_window("tab")
    try:
        # Logged in already, so the game opens by itself
        driver.get(f"{live.url}/games/demo/")
        enter_game(driver)
        assert wait_for(driver, "window.demo.messages[0]") == {"joined": MEMBER_ID, "peers": 1}
    finally:
        driver.close()
        driver.switch_to.window(first)
    # Banned mid-game: the page leaves the game by itself, and logging in again says why
    del live.hub.bot.guilds[GUILD_ID].members[MEMBER_ID]
    live.run(live.server.browser.check_logins())
    wait_for(driver, f"{NOTICE}.startsWith({PROBLEMS['ended']!r})")
    press_button(driver, "Log in with Discord")
    wait_for(driver, f"{NOTICE}.startsWith({PROBLEMS['no-server']!r})")
    assert driver.execute_script(f"return [{PLAYING}, {NAME}]") == [False, "Activities"]


# Runs on another website's page: a request that needs no permission from the hub first, so it always goes out
ASK_HUB = """
const [url, done] = arguments;
fetch(url, { method: 'POST', credentials: 'include', headers: { 'Content-Type': 'text/plain' }, body: '{}' })
  .then((resp) => done(`read ${resp.status}`), () => done('nothing'));
"""
# Opens a live connection with a session pass. Answers how it closed, and what came in before that
OPEN_LINK = """
const [url, session, done] = arguments, seen = [];
const ws = new WebSocket(url);
ws.onopen = () => ws.send(JSON.stringify({ session }));
ws.onmessage = (event) => { seen.push(event.data); ws.close(); };
ws.onclose = (event) => done([event.code, seen.length]);
"""


def test_another_website_gets_nothing_out_of_a_players_login(driver, live):
    driver.get(live.url)
    log_in(driver)
    (session,) = live.hub.sessions.sessions
    # The hardest kind: to a browser this page is on the same site as the hub, so its requests carry the hub's cookies
    driver.get(f"http://localhost:{live.discord_port}/")
    for path in ("/hub/api/browser", "/hub/api/logout"):
        assert driver.execute_async_script(ASK_HUB, f"{live.url}{path}") == "nothing"
    link = f"{live.url.replace('http', 'ws')}/games/demo/ws"
    assert driver.execute_async_script(OPEN_LINK, link, session) == [4001, 0]
    # Shown in the other website's own page, the hub stays a preview, so there is nothing to trick a player into
    driver.execute_script(
        "document.body.append(document.createElement('iframe')); frames[0].location = arguments[0]", live.url
    )
    driver.switch_to.frame(0)
    wait_for(driver, f"{NAME} === 'Activities' && {NOTICE}.includes('Log in with Discord')")
    # None of it cost the player their login, and the hub's own page may do all of it
    driver.get(live.url)
    wait_for(driver, f"{NAME} === 'Test Server'")
    assert driver.execute_async_script(OPEN_LINK, link, session)[1] == 1
    assert driver.execute_async_script(ASK_HUB, f"{live.url}/hub/api/logout") == "read 200"


def test_pressing_cancel_at_discord_leads_back_to_the_menu(driver, live):
    driver.get(f"{live.url}/games/demo/")
    wait_for(driver, f"{NOTICE}.includes('Log in with Discord')")
    press_button(driver, "Log in with Discord")
    wait_for(driver, "document.title === 'Discord login'")
    driver.find_element(By.ID, "no").click()
    wait_for(driver, f"{NOTICE}.startsWith({PROBLEMS['cancelled']!r})")
    # The next try still opens the game they came for
    log_in(driver)
    wait_for(driver, PLAYING)


def test_a_player_in_two_servers_picks_and_switches(driver, live):
    add_second_server(live.hub)
    driver.get(f"{live.url}/games/demo/")
    log_in(driver)
    wait_for(driver, f"{NOTICE}.startsWith('Pick a server to play in.')")
    # Nothing is played for a server before one is picked, but they can already log out again
    assert not live.hub.sessions.sessions and driver.execute_script(f"return {PILLS}") == ["Log out"]
    Select(driver.find_element(By.CSS_SELECTOR, "#notice select")).select_by_visible_text("Test Server")
    press_button(driver, "Play here")
    enter_game(driver)
    assert wait_for(driver, "window.demo.player")["guildId"] == str(GUILD_ID)
    driver.switch_to.default_content()
    driver.get(live.url)
    wait_for(driver, f"{NAME} === 'Test Server'")
    assert driver.execute_script(f"return {PILLS}") == ["Switch server", "Log out"]
    press_button(driver, "Switch server")
    Select(driver.find_element(By.CSS_SELECTOR, "#notice select")).select_by_visible_text("Another Server")
    press_button(driver, "Play here")
    wait_for(driver, f"{NAME} === 'Another Server' && !{NOTICE}")


def saved(live) -> dict:
    return live.hub.config.user_from_id(MEMBER_ID).data


def test_a_player_arranges_and_sets_up_their_menu(driver, live):
    live.hub.config.globals["look"] = {"theme": "standard"}
    driver.get(live.url)
    wait_for(driver, f"{NOTICE}.includes('Log in with Discord')")
    # Without a login there is nobody to save it for
    assert driver.execute_script(f"return {WAYS_IN}") == [False, False]
    log_in(driver)
    wait_for(driver, f"{WAYS_IN}.every(Boolean)")
    assert driver.execute_script(f"return {SHOWN}") == ["2048", "brickbreaker", "demo", "snake"]
    driver.find_element(By.ID, "arrange").click()
    driver.find_element(By.CSS_SELECTOR, '.card[data-key="snake"]').click()
    Select(driver.find_element(By.ID, "folder-pick")).select_by_value("new")
    driver.find_element(By.ID, "arrange-done").click()
    wait_for(driver, f"!{ARRANGING}")
    driver.find_element(By.ID, "gear").click()
    wait_for(driver, SETTINGS)
    Select(driver.find_element(By.ID, "field-text")).select_by_value("larger")
    driver.find_element(By.ID, "save").click()
    wait_for(driver, "document.getElementById('panel-status').textContent === 'Saved.'")
    (folder,) = saved(live)["folders"]
    assert folder["games"] == ["snake"] and saved(live)["look"] == {"text": "larger"}
    # Both are there on the next visit, and a folder opens, and its game too
    driver.get(live.url)
    wait_for(driver, f"{SHOWN}.join() === '2048,brickbreaker,demo,folder:{folder['id']}'")
    assert driver.execute_script("return getComputedStyle(document.documentElement).fontSize") == "20.8px"
    driver.find_element(By.CSS_SELECTOR, f'.card[data-key="folder:{folder["id"]}"]').click()
    wait_for(driver, "document.querySelector('.folder-games .card[data-key=snake]')").click()
    wait_for(driver, PLAYING)
    assert not [line for line in console_lines(driver) if "Uncaught" in line]


@pytest.mark.parametrize("change", ["arranging", "settings"])
def test_a_change_after_the_login_ended_leads_to_a_new_login(driver, live, change):
    live.hub.config.globals["look"] = {"theme": "standard"}
    saved(live)["order"] = ["snake", "demo"]
    driver.get(live.url)
    log_in(driver)
    wait_for(driver, f"{SHOWN}[0] === 'snake'")
    live.server.browser.logins.clear()
    live.hub.sessions.sessions.clear()
    if change == "arranging":
        driver.find_element(By.ID, "arrange").click()
        driver.find_element(By.CSS_SELECTOR, '.card[data-key="demo"]').click()
        driver.find_element(By.ID, "move-earlier").click()
    else:
        driver.find_element(By.ID, "gear").click()
        wait_for(driver, SETTINGS)
        Select(driver.find_element(By.ID, "field-details")).select_by_value("false")
        driver.find_element(By.ID, "save").click()
    wait_for(driver, f"{NOTICE}.startsWith({PROBLEMS['ended']!r})")
    # The page is a guest's again: the plain menu, with nothing to save
    wait_for(driver, f"{SHOWN}.join() === '2048,brickbreaker,demo,snake'")
    assert driver.execute_script(f"return [{ARRANGING}, ...{WAYS_IN}]") == [False, False, False]
    assert saved(live)["order"] == ["snake", "demo"] and saved(live)["look"] == {}
    press_button(driver, "Log in with Discord")
    wait_for(driver, f"{SHOWN}[0] === 'snake'")
    assert not [line for line in console_lines(driver) if "Uncaught" in line]


@pytest.mark.parametrize("theme", ["standard", "orb"])
def test_the_question_about_the_server_leaves_the_room_to_arranging(driver, live, theme):
    add_second_server(live.hub)
    live.hub.config.globals["look"] = {"theme": theme}
    driver.get(live.url)
    log_in(driver)
    press_button(driver, "Play here")
    wait_for(driver, f"{NAME} === 'Another Server'")
    asked = "document.getElementById('notice').getClientRects().length > 0"
    press_button(driver, "Switch server")
    assert driver.execute_script(f"return {asked}")
    driver.find_element(By.ID, "arrange").click()
    assert driver.execute_script(f"return {ARRANGING} && !({asked})")
    driver.find_element(By.ID, "arrange-done").click()
    assert driver.execute_script(f"return !{ARRANGING} && {asked}")


@pytest.mark.parametrize("noticed_by", ["the menu link", "a request"])
def test_a_bot_restart_ends_the_login_and_the_page_offers_a_new_one(driver, live, noticed_by):
    driver.get(f"{live.url}/games/demo/")
    log_in(driver)
    enter_game(driver)
    wait_for(driver, "window.demo.done")
    # Everything a restart forgets
    live.server.browser.logins.clear()
    live.hub.sessions.sessions.clear()
    if noticed_by == "a request":
        driver.execute_script("import('activityhub').then((sdk) => sdk.connect()).then((hub) => hub.api('echo'))")
    else:
        for link in live.server.presence.links():
            live.run(link.end(CLOSE_GOING_AWAY))
    driver.switch_to.default_content()
    wait_for(driver, f"{NOTICE}.startsWith({PROBLEMS['ended']!r})")
    # Discord doesn't ask again who already said yes, so this one goes straight through
    press_button(driver, "Log in with Discord")
    wait_for(driver, f"{NAME} === 'Test Server'")


def test_a_pass_that_never_works_doesnt_send_the_page_in_circles(driver, live, monkeypatch):
    driver.get(live.url)
    log_in(driver)
    # Like a proxy in front of the hub that drops the header with the pass
    monkeypatch.setattr(live.server, "request_context", lambda request: None)
    driver.get(live.url)
    wait_for(driver, f"{NOTICE}.startsWith({PROBLEMS['ended']!r})")
    # A page that loads itself again would lose this mark
    driver.execute_script("window.stayed = true")
    time.sleep(2)
    assert driver.execute_script("return window.stayed")


def test_while_browser_play_is_off_the_preview_is_as_it_was(driver, live):
    live.hub.config.globals["browser_url"] = ""
    driver.get(live.url)
    wait_for(driver, "document.querySelector('#games .card')")
    text = "Preview: open this from Discord to play online and to save settings."
    assert driver.execute_script(f"return [{NOTICE}, {PILLS}]") == [text, []]
    asked = "performance.getEntriesByType('resource').map((entry) => new URL(entry.name).pathname)"
    assert "/hub/api/browser" not in driver.execute_script(f"return {asked}")
    driver.get(f"{live.url}/games/demo/")
    wait_for(driver, "window.demo.done")
    assert driver.execute_script("return [window.demo.offline, location.pathname]") == [True, "/games/demo/"]
