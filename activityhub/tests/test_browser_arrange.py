"""
Players arranging their menu in a real browser (web/arrange.js, carry.js): by mouse, finger, keyboard and buttons, in both
themes and on every size of screen
"""

import time
from contextlib import contextmanager

import pytest
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.select import Select
from selenium.webdriver.support.ui import WebDriverWait

from activityhub.tests.browser import DISCORD_QUERY, LiveHub, fresh, hub_web_copy, start_chrome, wait_for
from activityhub.tests.fakes import GUILD_ID, MANAGER_ID, MEMBER_ID, DemoCog, make_hub, register, write_demo_web
from activityhub.tests.test_browser_menu import PHONE_QUERY, SETTLED, plain_device, touch, touch_device

# Every size the menu has a layout for: a computer, Discord's small window, and phones upright and sideways
SIZES = {
    "desktop": (1280, 800, False),
    "window": (480, 270, False),
    "phone": (390, 844, True),
    "small": (320, 568, True),
    "sideways": (844, 390, True),
}
NAMES = ["Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot"]
KEYS = [name.lower() for name in NAMES]
FUN = {"id": "fun", "name": "Fun", "games": ["bravo", "delta"]}
# What the menu shows, and what an open folder shows
SHOWN = "[...document.querySelectorAll('#games > .card, #orb-list > .card')].map((card) => card.dataset.key)"
INSIDE = "[...document.querySelectorAll('.folder-view:not(.closing) .card')].map((card) => card.dataset.key)"
ARRANGING = "document.body.classList.contains('arranging')"
SAY = "document.getElementById('tools-say').textContent"
NO_GAME = "!document.getElementById('game-frame') && !document.body.matches('.opening, .playing')"
# The middle of a card, or of a pod on the Orb's ring
MIDDLE = """
const card = document.querySelector(`#games .card[data-key="${arguments[0]}"], #games .pill[data-key="${arguments[0]}"]`);
const box = (card.querySelector('.pod') ?? card).getBoundingClientRect();
return [box.left + box.width / 2, box.top + box.height / 2, box.width, box.height];
"""
# Follows what is in hand from frame to frame, as [middle x, middle y, width], and says when it is the card itself again
FOLLOW = """
const key = arguments[0];
window.track = [];
const step = () => {
  const ghost = document.querySelector('.carried .card');
  const node = ghost ?? document.querySelector(`#games .card[data-key="${key}"]:not(.in-hand)`);
  if (node) {
    const box = node.getBoundingClientRect();
    window.track.push([box.left + box.width / 2, box.top + box.height / 2, box.width, !ghost]);
  }
  window.trackFrame = requestAnimationFrame(step);
};
step();
"""


@pytest.fixture(scope="module")
def driver():
    chrome = start_chrome()
    if chrome is None:
        pytest.skip("Chrome can't start on this machine")
    chrome.execute_cdp_cmd("Emulation.setFocusEmulationEnabled", {"enabled": True})
    yield chrome
    chrome.quit()


@pytest.fixture
def live(tmp_path, driver):
    hub = make_hub()
    web = write_demo_web(tmp_path / "demo")
    for key, name in zip(KEYS, NAMES, strict=True):
        register(hub, DemoCog(web, key=key, name=name, cog_name=name, thumbnail="thumb.svg"))
    server = LiveHub(hub, hub_web_copy(tmp_path))
    server.start()
    driver.set_window_size(1280, 800)
    fresh(driver, server)
    yield server
    server.stop()


class Pointer:
    """One finger or the mouse on the screen that is open"""

    def __init__(self, driver, finger):
        self.driver = driver
        self.finger = finger
        self.at = None

    def send(self, kind, x, y):
        if self.finger:
            touch(self.driver, {"down": "touchStart", "move": "touchMove"}[kind], x, y)
            return
        event = {"type": {"down": "mousePressed", "move": "mouseMoved", "up": "mouseReleased"}[kind], "x": x, "y": y}
        if kind != "move" or self.at:
            event.update(button="left", buttons=0 if kind == "up" else 1, clickCount=1)
        self.driver.execute_cdp_cmd("Input.dispatchMouseEvent", event)

    def down(self, x, y):
        if not self.finger:
            self.at = None
            self.send("move", x, y)
        self.send("down", x, y)
        self.at = (x, y)

    def move(self, x, y, steps=8):
        x0, y0 = self.at
        for i in range(1, steps + 1):
            time.sleep(0.016)
            self.send("move", x0 + (x - x0) * i / steps, y0 + (y - y0) * i / steps)
        self.at = (x, y)

    def up(self):
        if self.finger:
            touch(self.driver, "touchEnd")
        else:
            self.send("up", *self.at)
        self.at = None

    def lift(self, key):
        """Picks up a card or pod by its middle: a finger rests on it, the mouse pulls it"""
        x, y, _, _ = middle(self.driver, key)
        self.down(x, y)
        if not self.finger:
            self.move(x + 3, y + 6, 2)
        wait_for(self.driver, "document.querySelector('#games .in-hand')")

    def tap(self, x, y):
        self.down(x, y)
        self.up()


@contextmanager
def screen(driver, live, size, theme, look=None, **saved):
    """The menu open on a screen of this size, with what the player saved earlier"""
    width, height, finger = SIZES[size]
    pointer = None
    data = live.hub.config.user_from_id(MEMBER_ID).data
    data.update(look={"theme": theme, **(look or {})}, **saved)
    if finger:
        touch_device(driver, width, height)
    else:
        driver.execute_cdp_cmd(
            "Emulation.setDeviceMetricsOverride",
            {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False},
        )
    try:
        driver.get(f"{live.url}/{PHONE_QUERY if finger else DISCORD_QUERY}")
        wait_for(driver, "document.querySelectorAll('#games .card').length > 0")
        wait_for(driver, SETTLED)
        pointer = Pointer(driver, finger)
        yield pointer
        # Nothing done while arranging ever opened a game
        assert driver.execute_script(f"return {NO_GAME}")
    finally:
        # A finger still down after a failure would be the first of two in the next test
        if pointer and pointer.at:
            pointer.up()
        plain_device(driver)


def run(driver, script, *args):
    return driver.execute_script(f"return {script}", *args)


def middle(driver, key):
    return driver.execute_script(MIDDLE, key)


def arrange(driver):
    driver.find_element(By.ID, "arrange").click()
    wait_for(driver, ARRANGING)
    wait_for(driver, SETTLED)


def place(driver, key, side):
    """A point on a card's or a pod's place: its middle for 0, and before or after it for -1 and 1"""
    x, y, width, height = middle(driver, key)
    if run(driver, "document.body.dataset.theme") == "orb":
        return x, y + side * 0.4 * run(driver, RING_STEP)
    if run(driver, "document.getElementById('games').classList.contains('grid')"):
        return x + side * 0.38 * width, y
    return x, y + side * 0.38 * height


# How far apart the ring's places are. The pods past its ends wait one place further on, or all in the same one
RING_STEP = """(() => {
  const pods = [...document.querySelectorAll('#games .pill:not(.in-hand) .pod')];
  const boxes = pods.map((pod) => pod.getBoundingClientRect());
  const middles = boxes.map((box) => box.top + box.height / 2).sort((one, other) => one - other);
  return Math.min(...middles.slice(1).map((y, i) => y - middles[i]).filter((step) => step > 20));
})()"""


def saved(live):
    return live.hub.config.user_from_id(MEMBER_ID).data


def wait_saved(driver, live, check):
    WebDriverWait(driver, 5).until(lambda _: check(saved(live)), f"The bot has {saved(live)}")


THEMES = pytest.mark.parametrize("theme", ["standard", "orb"])
EVERY_SIZE = pytest.mark.parametrize("size", list(SIZES))


@THEMES
@EVERY_SIZE
def test_a_game_carried_past_others_lands_where_it_is_let_go(driver, live, theme, size):
    with screen(driver, live, size, theme) as pointer:
        arrange(driver)
        pointer.lift("alpha")
        pointer.move(*place(driver, "bravo", 1))
        # Still in hand: the others have made room, and nothing is saved
        wait_for(driver, f"{SHOWN}.join() === 'bravo,alpha,charlie,delta,echo,foxtrot'")
        assert saved(live)["order"] == []
        wait_for(driver, SETTLED)
        order = ["bravo", "alpha", "charlie", "delta", "echo", "foxtrot"]
        # The smallest rings show too few pods to carry one past two others without turning
        if not run(driver, "document.querySelector('.pill.off-ring[data-key=charlie]')"):
            pointer.move(*place(driver, "charlie", 1))
            order = ["bravo", "charlie", "alpha", "delta", "echo", "foxtrot"]
            wait_for(driver, f"{SHOWN}.join() === '{','.join(order)}'")
        pointer.up()
        wait_saved(driver, live, lambda data: data["order"] == order)
        wait_for(driver, "!document.querySelector('.in-hand, .carried')")
        assert saved(live)["folders"] == []
        driver.find_element(By.ID, "arrange-done").click()
        assert not run(driver, ARRANGING)
        assert run(driver, SHOWN) == order


@THEMES
@EVERY_SIZE
def test_a_game_held_over_another_makes_a_folder_and_can_be_taken_out_again(driver, live, theme, size):
    with screen(driver, live, size, theme) as pointer:
        arrange(driver)
        pointer.lift("bravo")
        pointer.move(*place(driver, "alpha", 0))
        wait_for(driver, "document.querySelector('.card.taking')?.dataset.key === 'alpha'")
        assert run(driver, SAY) == "Let go to make a folder with Alpha."
        pointer.up()
        wait_saved(driver, live, lambda data: [folder["games"] for folder in data["folders"]] == [["alpha", "bravo"]])
        folder = f"folder:{saved(live)['folders'][0]['id']}"
        wait_for(driver, f"{SHOWN}[0] === '{folder}' && !document.querySelector('.in-hand, .carried')")
        assert run(driver, f"{SHOWN}.slice(1)") == ["charlie", "delta", "echo", "foxtrot"]
        # A name of its own
        name = driver.find_element(By.ID, "folder-name")
        assert name.is_displayed() and name.get_attribute("value") == "New folder"
        name.clear()
        name.send_keys("War games", Keys.ENTER)
        wait_saved(driver, live, lambda data: data["folders"][0]["name"] == "War games")
        # A third game goes into it, and it opens
        wait_for(driver, SETTLED)
        pointer.lift("charlie")
        pointer.move(*place(driver, folder, 0))
        wait_for(driver, f"document.querySelector('.card.taking')?.dataset.key === '{folder}'")
        assert run(driver, SAY) == "Let go to put it in War games."
        pointer.up()
        wait_saved(driver, live, lambda data: data["folders"][0]["games"] == ["alpha", "bravo", "charlie"])
        wait_for(driver, "!document.querySelector('.in-hand, .carried')")
        time.sleep(0.45)
        pointer.tap(*middle(driver, folder)[:2])
        inside = INSIDE if theme == "standard" else SHOWN
        wait_for(driver, f"{inside}.join() === 'alpha,bravo,charlie'")
        wait_for(driver, SETTLED)
        # Out again, by carrying it away: over the way back on the Orb's ring, out of the box in the Standard theme
        pointer.lift("bravo")
        out = middle(driver, ":back")[:2] if theme == "orb" else (SIZES[size][0] / 2, SIZES[size][1] - 4)
        pointer.move(*out)
        wait_for(driver, f"!{inside}.length || {SHOWN}.includes('delta')")
        pointer.up()
        wait_saved(driver, live, lambda data: data["folders"][0]["games"] == ["alpha", "charlie"])
        assert run(driver, f"{SHOWN}.includes('bravo') && {SHOWN}.includes('{folder}')")


@THEMES
def test_a_folder_that_loses_its_last_game_is_gone(driver, live, theme):
    with screen(driver, live, "desktop", theme, order=KEYS, folders=[{**FUN, "games": ["bravo"]}]):
        arrange(driver)
        run(driver, "document.querySelector('[data-key=\"folder:fun\"]').click()")
        run(driver, "document.querySelector('[data-key=\"bravo\"]').click()")
        Select(driver.find_element(By.ID, "folder-pick")).select_by_visible_text("No folder")
        wait_saved(driver, live, lambda data: data["folders"] == [])
        wait_for(driver, f"{SHOWN}.join() === '{','.join(KEYS)}'")


@pytest.mark.parametrize("layout", ["grid", "list", "compact"])
@pytest.mark.parametrize("size", ["desktop", "phone"])
def test_the_card_in_hand_lands_without_a_jump(driver, live, size, layout):
    with screen(driver, live, size, "standard", {"layout": layout}) as pointer:
        arrange(driver)
        pointer.lift("alpha")
        pointer.move(*place(driver, "delta", 1))
        wait_for(driver, f"{SHOWN}[3] === 'alpha'")
        driver.execute_script(FOLLOW, "alpha")
        pointer.up()
        wait_for(driver, "!document.querySelector('.in-hand, .carried')")
        wait_for(driver, SETTLED)
        track = run(driver, "window.track")
        landed = next(i for i, frame in enumerate(track) if frame[3])
        assert landed > 0
        # The copy's last frame and the card's first one show it in the same place, at the same size
        for i in range(3):
            assert abs(track[landed][i] - track[landed - 1][i]) < 2.5, (track[landed - 1], track[landed])
        assert track[-1][:3] == pytest.approx(track[landed][:3], abs=0.6)


@THEMES
def test_a_hold_in_the_menu_lifts_the_game_and_a_tap_still_opens_it(driver, live, theme):
    with screen(driver, live, "phone", theme) as finger:
        x, y, _, _ = middle(driver, "charlie")
        finger.down(x, y)
        time.sleep(0.2)
        assert not run(driver, ARRANGING)
        wait_for(driver, f"{ARRANGING} && document.querySelector('.in-hand')?.dataset.key === 'charlie'")
        # The same finger goes on carrying it
        finger.move(*place(driver, "bravo", -1))
        wait_for(driver, f"{SHOWN}.join() === 'alpha,charlie,bravo,delta,echo,foxtrot'")
        finger.up()
        wait_saved(driver, live, lambda data: data["order"][:3] == ["alpha", "charlie", "bravo"])
        wait_for(driver, "!document.querySelector('.in-hand, .carried')")
        assert run(driver, f"{ARRANGING} && {NO_GAME}")
        time.sleep(0.45)
        # A tap chooses a game now, and opens it once the player is done
        finger.tap(*middle(driver, "charlie")[:2])
        time.sleep(0.1)
        assert run(driver, f"{ARRANGING} && {NO_GAME}")
        driver.find_element(By.ID, "arrange-done").click()
        wait_for(driver, SETTLED)
        finger.tap(*middle(driver, "charlie")[:2])
        assert "/games/charlie/" in wait_for(driver, "document.getElementById('game-frame')?.src")
        wait_for(driver, "document.body.classList.contains('playing')")
        driver.execute_script("window.activityhubHost.closeGame()")
        wait_for(driver, NO_GAME)


@pytest.mark.parametrize("theme", ["standard", "orb"])
def test_hidden_games_that_come_back_around_the_game_in_hand_dont_move_it(driver, live, theme):
    with screen(driver, live, "phone", theme, hidden=["alpha", "echo"]) as finger:
        x, y, _, _ = middle(driver, "charlie")
        finger.down(x, y)
        wait_for(driver, "document.querySelector('.in-hand')")
        # Longer than a game rests on another to make a folder
        time.sleep(0.6)
        assert run(driver, SHOWN) == KEYS
        if theme == "orb":
            assert middle(driver, "charlie")[1] == pytest.approx(y, abs=4)
            assert middle(driver, "bravo")[1] < y < middle(driver, "delta")[1]
        finger.up()
        wait_for(driver, "!document.querySelector('.in-hand, .carried')")
        time.sleep(0.3)
        assert run(driver, SHOWN) == KEYS and saved(live)["order"] == [] and saved(live)["folders"] == []


def more_games(live, tmp_path, count):
    web = write_demo_web(tmp_path / "more")
    for i in range(count):
        register(live.hub, DemoCog(web, key=f"more-{i}", name=f"More {i:02}", cog_name=f"More{i}"))


@pytest.mark.parametrize("arranging", [False, True])
def test_a_finger_that_slides_scrolls_the_list_and_lifts_nothing(driver, live, tmp_path, arranging):
    more_games(live, tmp_path, 14)
    with screen(driver, live, "phone", "standard") as finger:
        if arranging:
            arrange(driver)
        x, y, _, _ = middle(driver, "echo")
        finger.down(x, y)
        finger.move(x, y - 300, 12)
        time.sleep(0.6)
        assert not driver.find_elements(By.CSS_SELECTOR, ".in-hand, .carried")
        finger.up()
        assert run(driver, "window.scrollY") > 100 and run(driver, ARRANGING) is arranging
        assert saved(live)["order"] == []


def test_a_finger_that_slides_turns_the_ring_and_lifts_nothing(driver, live):
    with screen(driver, live, "phone", "orb") as finger:
        arrange(driver)
        x, y, _, _ = middle(driver, "alpha")
        finger.down(x, y)
        finger.move(x, y - 2 * run(driver, RING_STEP), 12)
        time.sleep(0.4)
        assert not driver.find_elements(By.CSS_SELECTOR, ".in-hand")
        finger.up()
        wait_for(driver, "document.querySelector('.pill.selected').dataset.key === 'charlie'")
        assert saved(live)["order"] == []


@pytest.mark.parametrize(
    "size, theme", [("phone", "standard"), ("desktop", "standard"), ("phone", "orb"), ("desktop", "orb")]
)
def test_the_edge_brings_on_the_games_that_dont_fit(driver, live, tmp_path, size, theme):
    more_games(live, tmp_path, 40)
    width, height, _ = SIZES[size]
    with screen(driver, live, size, theme) as pointer:
        arrange(driver)
        pointer.lift("alpha")
        pointer.move(pointer.at[0], height - (90 if theme == "standard" else 40))
        far = "more-14"
        wait_for(driver, f"{SHOWN}.indexOf('alpha') > {SHOWN}.indexOf('{far}')", 20)
        if theme == "standard":
            assert run(driver, "window.scrollY") > 300
        pointer.up()
        wait_saved(driver, live, lambda data: data["order"].index("alpha") > data["order"].index(far))
        wait_for(driver, "!document.querySelector('.in-hand, .carried')")
        # It is on the screen where it was let go
        wait_for(driver, SETTLED)
        assert 0 < middle(driver, "alpha")[1] < height


@THEMES
def test_letting_go_off_course_or_escape_puts_the_game_back(driver, live, theme):
    with screen(driver, live, "phone", theme) as finger:
        arrange(driver)
        finger.lift("alpha")
        finger.move(*place(driver, "bravo", 1))
        wait_for(driver, f"{SHOWN}[0] === 'bravo'")
        # Discord taking the screen mid-drag cancels the touch
        touch(driver, "touchCancel")
        finger.at = None
        wait_for(driver, f"{SHOWN}.join() === '{','.join(KEYS)}' && !document.querySelector('.in-hand, .carried')")
        wait_for(driver, SETTLED)
        finger.lift("alpha")
        finger.move(*place(driver, "bravo", 1))
        wait_for(driver, f"{SHOWN}[0] === 'bravo'")
        ActionChains(driver).send_keys(Keys.ESCAPE).perform()
        wait_for(driver, f"{SHOWN}.join() === '{','.join(KEYS)}' && !document.querySelector('.in-hand, .carried')")
        finger.up()
        assert run(driver, ARRANGING) and saved(live)["order"] == []


@THEMES
@pytest.mark.parametrize("size", ["desktop", "phone"])
def test_a_drag_cut_short_over_a_lit_game_makes_no_folder(driver, live, theme, size):
    with screen(driver, live, size, theme) as pointer:
        arrange(driver)
        pointer.lift("bravo")
        pointer.move(*place(driver, "alpha", 0))
        wait_for(driver, "document.querySelector('.card.taking')?.dataset.key === 'alpha'")
        if size == "phone":
            touch(driver, "touchCancel")
            pointer.at = None
        else:
            ActionChains(driver).send_keys(Keys.ESCAPE).perform()
        wait_for(driver, "!document.querySelector('.in-hand, .carried, .taking')")
        assert run(driver, SHOWN) == KEYS and run(driver, ARRANGING)
        time.sleep(0.3)
        assert saved(live)["folders"] == [] and saved(live)["order"] == []


@THEMES
def test_a_game_put_back_where_it_was_saves_no_order(driver, live, theme):
    with screen(driver, live, "desktop", theme) as pointer:
        arrange(driver)
        pointer.lift("alpha")
        pointer.move(*place(driver, "bravo", 1))
        wait_for(driver, f"{SHOWN}[0] === 'bravo'")
        wait_for(driver, SETTLED)
        pointer.move(*place(driver, "bravo", -1))
        wait_for(driver, f"{SHOWN}[0] === 'alpha'")
        pointer.up()
        wait_for(driver, "!document.querySelector('.in-hand, .carried')")
        time.sleep(0.3)
        assert run(driver, SHOWN) == KEYS and saved(live)["order"] == [] and is_off(driver, "arrange-undo")


@pytest.mark.parametrize("onto", ["charlie", "folder:fun"])
def test_a_game_carried_straight_down_finds_the_one_below_in_its_place(driver, live, onto):
    folders = [{"id": "fun", "name": "Fun", "games": ["charlie", "foxtrot"]}] if onto == "folder:fun" else []
    with screen(driver, live, "phone", "standard", order=KEYS, folders=folders) as finger:
        arrange(driver)
        finger.lift("alpha")
        # Slowly enough for the others to make room at every place on the way
        finger.move(*place(driver, onto, 0), 70)
        wait_for(driver, f"document.querySelector('.card.taking')?.dataset.key === '{onto}'")
        finger.up()
        games = ["charlie", "foxtrot", "alpha"] if folders else ["charlie", "alpha"]
        wait_saved(driver, live, lambda data: [folder["games"] for folder in data["folders"]] == [games])


def test_a_name_half_typed_stays_with_its_folder(driver, live):
    two = {"id": "two", "name": "Two", "games": ["charlie"]}
    with screen(driver, live, "phone", "orb", order=KEYS, folders=[FUN, two]) as finger:
        arrange(driver)
        # As on an iPhone, where the field keeps the focus when the ring turns to another pod
        driver.execute_script("HTMLButtonElement.prototype.focus = () => {}")

        def turn(to):
            x, y, _, _ = middle(driver, run(driver, "document.querySelector('.pill.selected').dataset.key"))
            finger.down(x, y)
            finger.move(x, y - run(driver, RING_STEP), 12)
            finger.up()
            wait_for(driver, f"document.querySelector('.pill.selected').dataset.key === '{to}'")
            wait_for(driver, SETTLED)

        turn("folder:fun")
        name = driver.find_element(By.ID, "folder-name")
        name.clear()
        name.send_keys("Best")
        turn("folder:two")
        wait_saved(driver, live, lambda data: [folder["name"] for folder in data["folders"]] == ["Best", "Two"])
        assert name.get_attribute("value") == "Two"


@pytest.mark.parametrize("theme, forward", [("standard", Keys.ARROW_RIGHT), ("orb", Keys.ARROW_DOWN)])
def test_the_keyboard_moves_games(driver, live, theme, forward):
    def press(*keys):
        for key in keys:
            ActionChains(driver).send_keys(key).perform()

    with screen(driver, live, "desktop", theme):
        run(driver, "document.getElementById('arrange').focus()")
        press(Keys.ENTER)
        wait_for(driver, ARRANGING)
        assert run(driver, "document.activeElement.dataset.key") == "alpha"
        press(forward, Keys.SPACE)
        assert run(driver, "document.querySelector('.held').dataset.key") == "bravo"
        assert run(driver, SAY).startswith("Holding Bravo.")
        press(forward, forward)
        assert run(driver, SAY) == "Place 4 of 6."
        assert run(driver, SHOWN)[:4] == ["alpha", "charlie", "delta", "bravo"] and saved(live)["order"] == []
        # Escape puts it back, and Space puts it down
        press(Keys.ESCAPE)
        assert run(driver, SHOWN) == KEYS and run(driver, "document.activeElement.dataset.key") == "bravo"
        press(Keys.SPACE, forward, Keys.SPACE)
        wait_saved(driver, live, lambda data: data["order"][:3] == ["alpha", "charlie", "bravo"])
        assert run(driver, "document.activeElement.dataset.key") == "bravo"
        # Enter opens no game here, and Escape leaves
        press(Keys.ENTER)
        assert run(driver, f"{ARRANGING} && {NO_GAME}")
        press(Keys.ESCAPE)
        assert not run(driver, ARRANGING)
        assert run(driver, "document.activeElement.id || document.activeElement.dataset.key") in ("arrange", "bravo")


@pytest.mark.parametrize("theme, forward", [("standard", Keys.ARROW_RIGHT), ("orb", Keys.ARROW_DOWN)])
def test_the_keyboard_reaches_the_buttons_of_the_chosen_game(driver, live, theme, forward):
    def press(*keys):
        for key in keys:
            ActionChains(driver).send_keys(key).perform()

    focused = "document.activeElement.id || document.activeElement.dataset.key"
    with screen(driver, live, "desktop", theme, order=KEYS, folders=[FUN]):
        run(driver, "document.getElementById('arrange').focus()")
        press(Keys.ENTER)
        assert "Space picks up a game" in run(driver, SAY)
        press(forward, forward)
        assert run(driver, focused) == "charlie"
        # One Tab leads to its buttons, however many games there are
        press(Keys.TAB)
        assert run(driver, focused) == "folder-pick"
        # The arrow keys only go through the choices, and leave the Orb's ring alone. Enter takes one
        press(Keys.ARROW_DOWN, Keys.ARROW_DOWN, Keys.ARROW_UP)
        assert run(driver, "document.getElementById('folder-pick').value") == "folder:fun"
        assert (
            saved(live)["folders"] == [FUN]
            and run(driver, "document.getElementById('tools-name').textContent") == "Charlie"
        )
        press(Keys.ENTER)
        wait_saved(driver, live, lambda data: data["folders"] == [{**FUN, "games": ["bravo", "delta", "charlie"]}])
        assert run(driver, focused) == "folder:fun"
        # Its name is the first field after it
        press(Keys.TAB)
        assert run(driver, focused) == "folder-name"
        press("Snacks", Keys.ENTER)
        wait_saved(driver, live, lambda data: data["folders"][0]["name"] == "Snacks")
        assert run(driver, focused) == "folder:fun" and run(driver, INSIDE) == []


def test_up_and_down_go_a_row_in_a_grid(driver, live):
    with screen(driver, live, "phone", "standard"):
        arrange(driver)
        run(driver, "document.querySelector('[data-key=alpha]').focus()")
        ActionChains(driver).send_keys(Keys.ARROW_DOWN).perform()
        assert run(driver, "document.activeElement.dataset.key") == "charlie"
        ActionChains(driver).send_keys(Keys.SPACE, Keys.ARROW_UP, Keys.SPACE).perform()
        wait_saved(driver, live, lambda data: data["order"][:3] == ["charlie", "alpha", "bravo"])


def is_off(driver, name):
    """A button with nothing left to do"""
    return driver.find_element(By.ID, name).get_attribute("aria-disabled") == "true"


def choose(driver, key):
    run(driver, f"document.querySelector('#games [data-key=\"{key}\"]').click()")


def click(driver, name):
    driver.find_element(By.ID, name).click()


@THEMES
@EVERY_SIZE
def test_the_buttons_do_everything_dragging_does(driver, live, theme, size):
    with screen(driver, live, size, theme):
        arrange(driver)
        choose(driver, "bravo")
        click(driver, "move-later")
        click(driver, "move-later")
        wait_saved(driver, live, lambda data: data["order"][:4] == ["alpha", "charlie", "delta", "bravo"])
        click(driver, "move-earlier")
        wait_saved(driver, live, lambda data: data["order"][:4] == ["alpha", "charlie", "bravo", "delta"])
        Select(driver.find_element(By.ID, "folder-pick")).select_by_visible_text("Make a new folder")
        wait_saved(driver, live, lambda data: [folder["games"] for folder in data["folders"]] == [["bravo"]])
        choose(driver, "echo")
        Select(driver.find_element(By.ID, "folder-pick")).select_by_visible_text("Make a new folder")
        wait_saved(driver, live, lambda data: len(data["folders"]) == 2)
        choose(driver, "foxtrot")
        click(driver, "hide-game")
        wait_saved(driver, live, lambda data: data["hidden"] == ["foxtrot"])
        # It stays on show until the player is done, to bring it back
        assert run(driver, "document.querySelector('[data-key=foxtrot]').matches('.tucked')")
        click(driver, "arrange-done")
        assert "foxtrot" not in run(driver, SHOWN)
        # Undo goes back through all of it, one at a time
        arrange(driver)
        assert is_off(driver, "arrange-undo")
        click(driver, "arrange-reset")
        wait_saved(driver, live, lambda data: (data["order"], data["folders"], data["hidden"]) == ([], [], []))
        wait_for(driver, f"{SHOWN}.join() === '{','.join(KEYS)}'")
        click(driver, "arrange-undo")
        wait_saved(driver, live, lambda data: len(data["folders"]) == 2 and data["hidden"] == ["foxtrot"])


def test_undo_takes_back_one_change_at_a_time(driver, live):
    with screen(driver, live, "desktop", "standard"):
        arrange(driver)
        choose(driver, "bravo")
        click(driver, "move-later")
        click(driver, "hide-game")
        wait_saved(driver, live, lambda data: data["hidden"] == ["bravo"] and data["order"][:2] == ["alpha", "charlie"])
        click(driver, "arrange-undo")
        wait_saved(driver, live, lambda data: data["hidden"] == [] and data["order"][:2] == ["alpha", "charlie"])
        # Back to nothing arranged, so games installed later sort A to Z again
        click(driver, "arrange-undo")
        wait_saved(driver, live, lambda data: data["order"] == [])
        assert is_off(driver, "arrange-undo")
        assert is_off(driver, "arrange-reset")


def test_hiding_a_game_saves_no_order(driver, live):
    # A saved order puts games installed later at its end, so only moving a game makes one
    with screen(driver, live, "desktop", "orb"):
        arrange(driver)
        choose(driver, "delta")
        click(driver, "hide-game")
        wait_saved(driver, live, lambda data: data["hidden"] == ["delta"] and data["order"] == [])
        click(driver, "arrange-done")
        assert run(driver, SHOWN) == ["alpha", "bravo", "charlie", "echo", "foxtrot"]
        # A friend's game still opens, and people lists still know its name
        assert run(driver, "window.activityhubHost.gameName('delta')") == "Delta"


def test_a_change_goes_on_top_of_what_the_players_other_device_saved_meanwhile(driver, live):
    with screen(driver, live, "desktop", "standard"):
        arrange(driver)
        time.sleep(0.4)
        # Their phone makes a folder and hides a game while this page is arranging too
        saved(live).update(order=["foxtrot", *KEYS[:5]], folders=[FUN], hidden=["echo"])
        choose(driver, "charlie")
        click(driver, "move-earlier")
        wait_saved(
            driver, live, lambda data: data["order"] == ["foxtrot", "alpha", "charlie", "bravo", "delta", "echo"]
        )
        assert saved(live)["folders"] == [FUN] and saved(live)["hidden"] == ["echo"]
        wait_for(driver, f"{SHOWN}.join() === 'foxtrot,alpha,charlie,folder:fun,echo'")
        assert "another device" in run(driver, SAY)
        # Undo can't take the phone's changes back
        assert is_off(driver, "arrange-undo")


def test_arranging_starts_from_what_another_device_saved_since_the_menu_opened(driver, live):
    with screen(driver, live, "desktop", "standard"):
        saved(live).update(order=["foxtrot", "alpha"])
        arrange(driver)
        wait_for(driver, f"{SHOWN}.join() === 'foxtrot,alpha,bravo,charlie,delta,echo'")


@pytest.fixture
def offline(driver):
    def set_offline(on):
        driver.execute_cdp_cmd("Network.enable", {})
        conditions = {"offline": on, "latency": 0, "downloadThroughput": -1, "uploadThroughput": -1}
        driver.execute_cdp_cmd("Network.emulateNetworkConditions", conditions)

    yield set_offline
    set_offline(False)


def test_a_change_that_couldnt_be_saved_stays_and_goes_through_later(driver, live, offline):
    with screen(driver, live, "phone", "standard"):
        arrange(driver)
        choose(driver, "bravo")
        offline(True)
        click(driver, "move-earlier")
        wait_for(driver, f'{SAY}.startsWith("Couldn\'t save")')
        assert run(driver, SHOWN)[0] == "bravo" and saved(live)["order"] == []
        offline(False)
        click(driver, "save-again")
        wait_saved(driver, live, lambda data: data["order"][:2] == ["bravo", "alpha"])
        wait_for(driver, "document.getElementById('save-again').hidden")
        # Done before it could be saved: the menu keeps it and says so, and the next time it gets through
        offline(True)
        click(driver, "move-later")
        click(driver, "arrange-done")
        wait_for(driver, "document.getElementById('notice').textContent.startsWith(\"Couldn't save\")")
        assert run(driver, SHOWN)[0] == "alpha"
        offline(False)
        arrange(driver)
        wait_saved(driver, live, lambda data: data["order"][:2] == ["alpha", "bravo"])
        wait_for(driver, "document.getElementById('notice').hidden")


# Holds back the answers from a path until release(), with lose(1) breaking off the next one, which the bot did get
SLOW = """
const [slow, real] = [arguments[0], window.fetch];
let [losing, waiting] = [0, []];
window.lose = (count) => { losing = count; };
window.waiting = () => waiting?.length ?? 0;
window.release = () => { waiting.forEach((go) => go()); waiting = null; };
window.fetch = async (path, options) => {
  const reply = await real(path, options);
  if (String(path).includes(slow) && losing) {
    losing -= 1;
    throw new TypeError("lost");
  }
  if (String(path).includes(slow) && waiting) {
    await new Promise((go) => waiting.push(go));
  }
  return reply;
};
"""


def test_a_folder_whose_answer_got_lost_is_saved_once(driver, live):
    with screen(driver, live, "desktop", "standard"):
        arrange(driver)
        time.sleep(0.3)
        driver.execute_script(SLOW + "window.lose(1); window.release();", "/hub/api/home")
        choose(driver, "bravo")
        Select(driver.find_element(By.ID, "folder-pick")).select_by_value("new")
        wait_for(driver, f'{SAY}.startsWith("Couldn\'t save")')
        assert [folder["games"] for folder in saved(live)["folders"]] == [["bravo"]]
        click(driver, "save-again")
        wait_for(driver, "document.getElementById('save-again').hidden")
        assert [folder["games"] for folder in saved(live)["folders"]] == [["bravo"]]
        assert "another device" not in run(driver, SAY) and not is_off(driver, "arrange-undo")
        # Lost again, and then one more change goes on top of what the bot already has
        driver.execute_script("window.lose(1)")
        choose(driver, "echo")
        Select(driver.find_element(By.ID, "folder-pick")).select_by_value("new")
        wait_for(driver, f'{SAY}.startsWith("Couldn\'t save")')
        choose(driver, "foxtrot")
        click(driver, "hide-game")
        wait_saved(driver, live, lambda data: data["hidden"] == ["foxtrot"])
        assert [folder["games"] for folder in saved(live)["folders"]] == [["bravo"], ["echo"]]


def test_a_late_answer_from_before_a_save_doesnt_undo_it_on_the_screen(driver, live):
    with screen(driver, live, "desktop", "standard"):
        driver.execute_script(SLOW, "/hub/api/menu")
        arrange(driver)
        wait_for(driver, "window.waiting() === 1")
        choose(driver, "bravo")
        click(driver, "move-earlier")
        wait_saved(driver, live, lambda data: data["order"][:2] == ["bravo", "alpha"])
        time.sleep(0.3)
        driver.execute_script("window.release()")
        time.sleep(0.3)
        assert run(driver, SHOWN)[0] == "bravo" and not is_off(driver, "arrange-undo")


@THEMES
def test_a_late_answer_from_settings_leaves_the_arrangement_and_the_game_in_hand_alone(driver, live, theme):
    with screen(driver, live, "desktop", theme) as pointer:
        driver.execute_script(SLOW, "/hub/api/settings")
        run(driver, "(document.querySelector('.settings-pill') ?? document.getElementById('gear')).click()")
        # A volume saves by itself as soon as the slider is let go of, and the player goes on to arrange right away
        driver.execute_script("""
            const slider = document.getElementById("field-gameVolume");
            slider.value = 50;
            ["input", "change"].forEach((type) => slider.dispatchEvent(new Event(type)));
        """)
        wait_for(driver, "window.waiting() === 1")
        run(driver, "document.querySelector('.arrange-games').click()")
        wait_for(driver, ARRANGING)
        choose(driver, "bravo")
        click(driver, "move-earlier")
        wait_saved(driver, live, lambda data: data["order"][:2] == ["bravo", "alpha"])
        wait_for(driver, SETTLED)
        pointer.lift("echo")
        driver.execute_script("window.release()")
        time.sleep(0.3)
        assert run(driver, SHOWN)[0] == "bravo"
        assert run(driver, "document.querySelector('.in-hand').dataset.key") == "echo"
        assert len(driver.find_elements(By.CLASS_NAME, "carried")) == (theme == "standard")
        pointer.up()
        wait_for(driver, "!document.querySelector('.in-hand, .carried')")
        # A click right after letting go is taken for the end of the drag
        time.sleep(0.5)
        # The next change saves on top of the last one, and Undo still knows it
        choose(driver, "bravo")
        click(driver, "hide-game")
        wait_saved(driver, live, lambda data: data["hidden"] == ["bravo"] and data["order"][0] == "bravo")
        assert "another device" not in run(driver, SAY) and not is_off(driver, "arrange-undo")
        assert saved(live)["look"]["gameVolume"] == 50


@pytest.mark.parametrize("theme, saved_theme", [("orb", "standard"), ("standard", "orb")])
def test_a_theme_that_arrives_while_a_game_is_in_hand_ends_arranging(driver, live, theme, saved_theme):
    with screen(driver, live, "desktop", theme) as pointer:
        driver.execute_script(SLOW, "/hub/api/settings")
        run(driver, "(document.querySelector('.settings-pill') ?? document.getElementById('gear')).click()")
        wait_for(driver, "getComputedStyle(document.getElementById('panel')).transform === 'none'")
        Select(driver.find_element(By.ID, "field-theme")).select_by_value(saved_theme)
        run(driver, "document.getElementById('save').click()")
        wait_for(driver, "window.waiting() === 1")
        run(driver, "document.querySelector('.arrange-games').click()")
        wait_for(driver, f"{ARRANGING} && document.body.dataset.theme === '{theme}'")
        wait_for(driver, SETTLED)
        pointer.lift("charlie")
        driver.execute_script("window.release()")
        wait_for(driver, f"document.body.dataset.theme === '{saved_theme}' && !({ARRANGING})")
        pointer.up()
        wait_for(driver, "!document.querySelector('.in-hand, .carried, .carrying')")
        # The new theme carries games as usual
        wait_for(driver, SETTLED)
        arrange(driver)
        pointer.lift("alpha")
        pointer.move(*place(driver, "bravo", 1))
        wait_for(driver, f"{SHOWN}[0] === 'bravo'")
        pointer.up()
        wait_saved(driver, live, lambda data: data["order"][:2] == ["bravo", "alpha"])


@THEMES
def test_a_game_in_hand_that_another_device_put_in_a_folder_is_let_go_of(driver, live, theme):
    with screen(driver, live, "desktop", theme) as pointer:
        arrange(driver)
        time.sleep(0.3)
        driver.execute_script(SLOW, "/hub/api/home")
        saved(live).update(order=list(KEYS), folders=[FUN])
        choose(driver, "foxtrot")
        click(driver, "move-earlier")
        wait_for(driver, "window.waiting() === 1")
        wait_for(driver, SETTLED)
        pointer.lift("bravo")
        driver.execute_script("window.release()")
        wait_for(driver, "!document.querySelector('.in-hand, .carried, .carrying')")
        pointer.up()
        assert saved(live)["folders"] == [FUN]
        # The next one can be carried
        wait_for(driver, SETTLED)
        pointer.lift("alpha")
        pointer.up()


def test_games_that_are_off_here_keep_their_places(driver, live):
    live.hub.config.guild_from_id(GUILD_ID).data["disabled"] = ["charlie", "delta"]
    order = ["foxtrot", "charlie", "bravo", "delta", "echo", "alpha"]
    with screen(driver, live, "desktop", "standard", order=order, folders=[FUN]):
        assert run(driver, SHOWN) == ["foxtrot", "folder:fun", "echo", "alpha"]
        arrange(driver)
        choose(driver, "alpha")
        click(driver, "move-earlier")
        wait_saved(
            driver, live, lambda data: data["order"] == ["foxtrot", "charlie", "bravo", "delta", "alpha", "echo"]
        )
        assert saved(live)["folders"] == [FUN]


@pytest.mark.parametrize("size", ["small", "sideways", "desktop"])
@THEMES
def test_a_menu_with_every_game_hidden_says_how_to_get_them_back(driver, live, theme, size):
    look = {"text": "larger", "details": False}
    width, height, finger = SIZES[size]
    saved(live).update(look={"theme": theme, **look}, hidden=KEYS)
    if finger:
        touch_device(driver, width, height)
    try:
        driver.get(f"{live.url}/{PHONE_QUERY if finger else DISCORD_QUERY}")
        words = wait_for(driver, "document.querySelector('.screen-desc, #games .empty p')")
        assert words.text == "You hid every game. Arrange to see them."
        # Whole, and with nothing else printed over it
        assert run(driver, "arguments[0].scrollHeight <= arguments[0].clientHeight", words)
        assert len(driver.find_elements(By.CSS_SELECTOR, "#games .empty")) == (theme == "standard")
        arrange(driver)
        choose(driver, "delta")
        click(driver, "hide-game")
        click(driver, "arrange-done")
        wait_for(driver, f"{SHOWN}.join() === 'delta'")
    finally:
        plain_device(driver)


# Every control of the mode a finger can't press at its middle, or that is smaller than a finger needs, and the names
# that don't show whole
CROWDED = """
const root = getComputedStyle(document.documentElement);
const safe = (side) => parseFloat(root.getPropertyValue(`--discord-safe-area-inset-${side}`)) || 0;
const crowded = [];
for (const control of document.querySelectorAll('.arrange-head button, .tools :is(button, select, input)')) {
  const box = control.getBoundingClientRect();
  if (!box.width) {
    continue;
  }
  const hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
  const inside = box.left >= safe('left') && box.right <= innerWidth - safe('right') && box.top >= safe('top')
    && box.bottom <= innerHeight - safe('bottom');
  if (!control.contains(hit) || !inside || (arguments[0] && Math.min(box.width, box.height) < 43.5)) {
    crowded.push(`${control.id} ${[box.left, box.top, box.width, box.height].map(Math.round)}`);
  }
}
const name = document.getElementById('tools-name');
if (name.scrollWidth > name.clientWidth) {
  crowded.push(`name cut: ${name.textContent}`);
}
if (document.documentElement.scrollWidth > innerWidth) {
  crowded.push('scrolls sideways');
}
return crowded;
"""


@pytest.mark.parametrize("text", ["normal", "larger"])
@THEMES
@EVERY_SIZE
def test_every_control_can_be_pressed_and_names_show_whole(driver, live, theme, size, text):
    web = live.hub.registry.games["alpha"].web_dir
    for year in ("1917", "1944"):
        register(live.hub, DemoCog(web, key=f"war-{year}", name=f"Warfare {year}", cog_name=f"War{year}"))
    finger = SIZES[size][2]
    # The room Discord's phone app keeps for its own buttons and the notch
    insets = {"phone": {"top": 54, "bottom": 34}, "sideways": {"left": 54, "right": 54, "bottom": 21}}.get(size, {})
    with screen(driver, live, size, theme, {"text": text}, order=KEYS, folders=[FUN]):
        for side, room in insets.items():
            run(driver, f"document.documentElement.style.setProperty('--discord-safe-area-inset-{side}', '{room}px')")
        assert driver.execute_script(CROWDED, finger) == []
        arrange(driver)
        for key in ("war-1917", "war-1944", "folder:fun"):
            if key.startswith("folder"):
                run(driver, f"document.querySelector('#games [data-key=\"{key}\"]').focus()")
            else:
                choose(driver, key)
            assert driver.execute_script(CROWDED, finger) == [], key


# The cards of the open folder that are too low for what is in them, by how many pixels
SQUASHED = """
const cards = [...document.querySelectorAll('.folder-view:not(.closing) .card')];
return cards.map((card) => card.scrollHeight - card.clientHeight).filter((cut) => cut > 0);
"""


@pytest.mark.parametrize("layout", ["grid", "list", "compact"])
@EVERY_SIZE
def test_a_folder_with_more_than_fits_scrolls_and_shows_its_cards_whole(driver, live, tmp_path, size, layout):
    more_games(live, tmp_path, 10)
    everything = [game.key for game in live.hub.registry.games.values()]
    full = {"id": "fun", "name": "Fun", "games": everything}
    with screen(driver, live, size, "standard", {"layout": layout}, order=everything, folders=[full]):
        open_folder = "document.querySelector('[data-key=\"folder:fun\"]').click()"
        run(driver, open_folder)
        wait_for(driver, f"{INSIDE}.length === {len(everything)}")
        assert driver.execute_script(SQUASHED) == []
        ActionChains(driver).send_keys(Keys.ESCAPE).perform()
        # The bar at the bottom leaves the box less height
        arrange(driver)
        run(driver, open_folder)
        wait_for(driver, f"{INSIDE}.length === {len(everything)}")
        assert driver.execute_script(SQUASHED) == []


def test_a_folder_shows_who_plays_in_it(driver, live):
    with screen(driver, live, "desktop", "standard", order=KEYS, folders=[FUN]):
        live.add_person(MANAGER_ID, where="delta", status="Level 3")
        bubble = "document.querySelector('[data-key=\"folder:fun\"] .bubble')"
        assert wait_for(driver, f"{bubble}?.getAttribute('aria-label')") == "1 playing Fun"
        folder = driver.find_element(By.CSS_SELECTOR, '[data-key="folder:fun"]')
        ActionChains(driver).move_to_element(folder).perform()
        wait_for(driver, "!document.getElementById('hover-people').hidden")
        assert driver.find_element(By.CSS_SELECTOR, "#hover-people .hub-person-status").text == "Delta: Level 3"
        # Arranging, the mouse on a card means to move it, so no list opens over the others
        ActionChains(driver).move_to_element(driver.find_element(By.ID, "who-name")).perform()
        wait_for(driver, "document.getElementById('hover-people').hidden")
        arrange(driver)
        ActionChains(driver).move_to_element(driver.find_element(By.CSS_SELECTOR, '[data-key="folder:fun"]')).perform()
        time.sleep(0.4)
        assert run(driver, f"document.getElementById('hover-people').hidden && {bubble} !== null")


@THEMES
def test_a_game_opened_from_a_folder_comes_back_to_the_folder(driver, live, theme):
    inside = INSIDE if theme == "standard" else SHOWN
    with screen(driver, live, "desktop", theme, order=KEYS, folders=[FUN]):
        run(driver, "document.querySelector('[data-key=\"folder:fun\"]').click()")
        wait_for(driver, f"{inside}.join() === 'bravo,delta'")
        run(driver, "document.querySelector('[data-key=delta]').click()")
        wait_for(driver, "document.body.classList.contains('playing')")
        driver.execute_script("window.activityhubHost.closeGame()")
        wait_for(driver, f"{NO_GAME} && {inside}.join() === 'bravo,delta'")
        ActionChains(driver).send_keys(Keys.ESCAPE).perform()
        wait_for(driver, f"{SHOWN}.join() === 'alpha,folder:fun,charlie,echo,foxtrot'")
        assert run(driver, "document.activeElement.dataset.key") == "folder:fun"


def test_a_friends_join_ends_arranging_and_opens_the_game(driver, live):
    with screen(driver, live, "desktop", "orb"):
        arrange(driver)
        live.add_person(MANAGER_ID, where="delta")
        wait_for(driver, "window.activityhubHost.presence.people.length === 2")
        run(driver, "window.activityhubHost.join(window.activityhubHost.presence.view(null).find((one) => !one.you))")
        assert "/games/delta/" in wait_for(driver, "document.getElementById('game-frame')?.src")
        assert not run(driver, ARRANGING)
        driver.execute_script("window.activityhubHost.closeGame()")
        wait_for(driver, NO_GAME)


def test_the_list_waits_for_the_script_only_while_arranging(driver, live):
    def blocking():
        handle = driver.execute_cdp_cmd("Runtime.evaluate", {"expression": "document.getElementById('games')"})
        found = driver.execute_cdp_cmd("DOMDebugger.getEventListeners", {"objectId": handle["result"]["objectId"]})
        kinds = {"touchstart", "touchmove", "wheel"}
        return [one["type"] for one in found["listeners"] if one["type"] in kinds and not one["passive"]]

    with screen(driver, live, "phone", "standard"):
        assert blocking() == []
        arrange(driver)
        assert blocking() == ["touchmove"]
        click(driver, "arrange-done")
        assert blocking() == []


# What is on its way to another place or size right now. Colors and fades are no motion
MOVING = """
const moves = (one) => one.effect.getKeyframes().some((frame) => frame.transform || frame.scale);
return document.getAnimations().filter(moves).map((one) => one.effect.target.className);
"""


@THEMES
def test_less_motion_moves_games_without_gliding(driver, live, theme):
    with screen(driver, live, "phone", theme, {"motion": "less"}) as finger:
        arrange(driver)
        finger.lift("alpha")
        finger.move(*place(driver, "bravo", 1))
        wait_for(driver, f"{SHOWN}[0] === 'bravo'")
        assert driver.execute_script(MOVING) == []
        finger.up()
        wait_saved(driver, live, lambda data: data["order"][:2] == ["bravo", "alpha"])
        assert not driver.find_elements(By.CSS_SELECTOR, ".in-hand, .carried")
        assert driver.execute_script(MOVING) == []


def test_settings_leads_to_arranging(driver, live):
    with screen(driver, live, "desktop", "orb"):
        run(driver, "document.querySelector('.settings-pill').click()")
        wait_for(driver, "document.body.classList.contains('panel-open')")
        driver.find_element(By.CSS_SELECTOR, "#tab-body .arrange-games").click()
        wait_for(driver, f"{ARRANGING} && !document.body.classList.contains('panel-open')")
        # Settings has no place among the games to arrange
        assert not driver.find_elements(By.CSS_SELECTOR, ".settings-pill")
        click(driver, "arrange-done")
        assert driver.find_elements(By.CSS_SELECTOR, ".settings-pill")


def test_settings_offers_no_arranging_where_every_game_is_off(driver, live):
    live.hub.config.guild_from_id(GUILD_ID).data["disabled"] = KEYS
    driver.get(f"{live.url}/{DISCORD_QUERY}")
    wait_for(driver, "document.querySelector('.settings-pill')").click()
    wait_for(driver, "document.getElementById('field-theme')")
    assert not driver.find_elements(By.CLASS_NAME, "arrange-games")


def test_escape_closes_what_is_on_top_first(driver, live):
    def escape():
        ActionChains(driver).send_keys(Keys.ESCAPE).perform()

    settings, folder = "document.body.classList.contains('panel-open')", f"{INSIDE}.join() === 'bravo,delta'"
    no_folder = f"!{INSIDE}.length && {SHOWN}.join() === 'alpha,folder:fun,charlie,echo,foxtrot'"
    with screen(driver, live, "desktop", "standard", order=KEYS, folders=[FUN]):
        run(driver, "document.querySelector('[data-key=\"folder:fun\"]').click()")
        wait_for(driver, folder)
        # The box covers the gear, but the keyboard still reaches it
        run(driver, "document.getElementById('gear').focus()")
        ActionChains(driver).send_keys(Keys.ENTER).perform()
        wait_for(driver, settings)
        escape()
        assert run(driver, f"!{settings} && {folder}")
        escape()
        assert run(driver, no_folder)
        # Arranging, the open folder comes before the mode too
        arrange(driver)
        run(driver, "document.querySelector('[data-key=\"folder:fun\"]').click()")
        wait_for(driver, folder)
        escape()
        assert run(driver, f"{ARRANGING} && {no_folder}")
        escape()
        assert not run(driver, ARRANGING)
