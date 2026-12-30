import { $, clamp, el, option } from "./dom.js";
import { mark, startHost } from "./host.js";
import { request } from "./sdk.js";
import { FrameRate } from "./fps.js";
import { RESTED_MS, glide, restingPlace, speed, stretch } from "./glide.js";
import { Arranger } from "./arrange.js";
import { calm, setComfort } from "./comfort.js";
import { folderOf, shownItems } from "./home.js";
import { MenuSounds } from "./sounds.js";
import {
  applyGlow,
  blendPanels,
  buildArm,
  drawWeb,
  flyMenus,
  gearIcon,
  introPills,
  turnArm,
  turnPanels,
} from "./orb.js";
import { OrbScene } from "./scene.js";
import { PressHold, avatar, elsewhereLine, icon, initial, personRow, statusText } from "./people.js";
import { SettingsPanel } from "./settings.js";

// Settings is the orb theme's last pill, with an empty key, in place of the gear button
const SETTINGS_ITEM = { key: "", name: "Settings", description: "Change how this menu looks, or arrange your games." };
// The first pill of an open folder's ring, which leads back to the menu. No game's key has a colon
const BACK = ":back";
// How many of a folder's games its card or pod shows
const TRAY = 4;
const HID_ALL = "You hid every game. Arrange to see them.";
// How long the mouse rests on a card (or the keyboard on it) before its players show
const HOVER_MS = 250;
const HOVER_LEAVE_MS = 150;
const ROW_MAX = 5;
const SCREEN_MAX = 4;
// The gap kept between a list and the edge of the screen
const EDGE = 8;
// The header row's parts as menu.css draws them, to fit the row to the room: the button's padding and border, the
// first face, how much of each face after it shows, the "+N" after the last (with room for three characters), and
// the whole button when it is only a count. A little room is left over so a rounding never squeezes the name
const STACK_PAD = 16;
const FACE_FIRST = 26;
const FACE_NEXT = 20;
const FACE_MORE = 34;
const COUNT_ONLY = 64;
const FIT_SLACK = 4;
// The server's name keeps this many em of its text, or all of it when it is shorter
const NAME_KEEP_EM = 6;
// Under this width the invite pill is only its icon
const COMPACT_WIDTH = 480;
// A currency line with less room than this for its words (about two letters and the "…") shows only its coin
const LINE_ROOM = 24;
// What a finger shows pressed (bindPress), how long the Standard list waits before it does, and how long a quick
// tap's press stays
const PRESSABLE = "#games .card, #games .pill, .bar button, .tools button";
const PRESS_WAIT_MS = 80;
const PRESS_FLASH_MS = 100;
// Discord's thermal states from serious up: the phone is hot, and the Orb's background holds still to let it cool
const HOT = 2;
const HOT_NOTE = "Your phone is running hot, so the menu's moving background is paused until it cools down.";
// The lists with Join buttons or a button to press: a card's players, the header's people, the Orb screen's players
const PEOPLE_LISTS = "#hover-people, #people-row, .screen-people";
// Where this device keeps the look the menu last showed, so the next visit opens in it while the player logs in
// instead of opening in the plain look and changing a moment later
const LOOK_KEY = "activityhub:look";
const LOOK_COLOR = /^#[0-9a-f]{6}$/i;
// Where this device keeps that it has shown the tip about arranging, how many games it takes for that to be worth
// saying, when it comes after the menu does and how long it stays
const TIP_KEY = "activityhub:arrange-tip";
const TIP_GAMES = 4;
const TIP_AFTER_MS = 1400;
const TIP_MS = 12000;
// How much bigger the player's text size makes the menu's text (menu.css)
const TEXT_SIZES = { normal: 1, large: 1.15, larger: 1.3 };
// A phone held upright, as orb.css lays it out
const UPRIGHT = window.matchMedia("(max-aspect-ratio: 4/5)");
// A phone or tablet, where a finger is the main way in, and the Orb's ring is a picker
const TOUCH = window.matchMedia("(pointer: coarse)");
// A device set to less motion, on top of the player's own choice (comfort.js)
const LESS_MOTION = window.matchMedia("(prefers-reduced-motion: reduce)");

const page = {
  host: null,
  state: null,
  tab: null,
  staged: null,
  retried: false,
  // The arranging mode (arrange.js), the folder that is open, and every folder on show by its key
  arranger: null,
  folder: null,
  folders: new Map(),
  // What the Orb's ring holds now, the pill that is selected, and the one in hand with its place in the ring (carry.js)
  items: [],
  selected: null,
  carried: null,
  // What the notice says about a change to the arrangement that couldn't be saved
  unsavedNotice: null,
  touch: false,
  // Where the mouse last was, and where it was when the wheel or the arrow keys last took the selection from it
  pointer: null,
  hoverHeld: null,
  orbScroll: 0,
  // The finger sliding along the ring, and how far the wheel has turned toward its next step
  swipe: null,
  wheel: 0,
  // The touch screen's picker: the game in its middle row, which is part way between two while it turns, whether a
  // finger or a glide is turning it, the glide's next frame, and when the tap that caught it lifted (0 for none)
  pick: 0,
  turning: false,
  glide: null,
  swallowClick: 0,
  // Where the Orb's ring is and how many rows fit on it (measureRing)
  ring: null,
  // The first look at the menu, and each return from a game, plays the menu's opening
  intro: true,
  // The scene behind the Orb (scene.js), null on a device that can't draw it, and undefined until the Orb first shows.
  // And whether the menu shows, not a game
  scene: undefined,
  inMenu: true,
  // The Orb theme's tones from orb.js, and the size and color the web behind the orb was last drawn at
  tones: null,
  webDrawn: "",
  // The card whose players the hover list shows, and the timer that opens or closes it
  hoverTimer: null,
  hoverKey: null,
  // Holds the people lists as they are while a press is under way in one of them
  hold: null,
  // The count each game's bubble last showed, so drawing the cards again isn't taken for a new arrival
  counts: new Map(),
  // Watches the Orb screen's size, which the people list changes
  screenWatch: null,
  // The settings panel (settings.js)
  settings: null,
  // The player left the game this page was opened for before the login was done
  wentBack: false,
};
const sounds = new MenuSounds();
const frameRate = new FrameRate();

// ---------- Loading ----------

// Browsers can refuse storage inside Discord's frame, and what is there may be from an older version, so a look that
// can't be read or isn't whole counts as none
function rememberedLook() {
  try {
    const look = JSON.parse(localStorage.getItem(LOOK_KEY));
    const whole =
      look &&
      ["standard", "orb"].includes(look.theme) &&
      [look.accent, look.glow].every((color) => LOOK_COLOR.test(color)) &&
      look.text in TEXT_SIZES;
    return whole ? look : null;
  } catch (e) {
    console.debug("ActivityHub: no look remembered on this device", e);
    return null;
  }
}

function rememberLook(look) {
  try {
    localStorage.setItem(LOOK_KEY, JSON.stringify(look));
  } catch (e) {
    console.debug("ActivityHub: this device can't remember the menu's look", e);
  }
}

// The page starts out loading (index.html), which shows placeholders where the games will be. It ends with the first
// menu, or with a notice saying why there is none
function doneLoading() {
  document.body.classList.remove("loading");
}

async function start() {
  mark("menu script running");
  const remembered = rememberedLook();
  if (remembered) {
    applyLook(remembered);
  }
  page.host = startHost({
    onGameClosed: gameClosed,
    onJoin: (key, follow) => openGame(key, follow),
    onSessionExpired: sessionExpired,
    onStat: (text) => frameRate.setStat(text),
    onLatency: (ms) => frameRate.setLatency(ms),
    // Shown until the menu loads, which hides it, in case Discord answers after all
    onDiscordSilent: (text) => {
      closeExpected();
      showNotice(text);
    },
    onHeat: heatChanged,
  });
  page.host.cover("fps", frameRate.node);
  page.settings = new SettingsPanel({
    host: page.host,
    sounds,
    state: () => page.state,
    setState: (state) => {
      page.state = state;
    },
    applyLook,
    renderGames,
    render,
    turn: turnMenu,
    focusOpener,
    sessionExpired,
    tell: tellUnsaved,
    arrange: (event) => page.arranger.opened(event),
  });
  page.arranger = new Arranger({
    host: page.host,
    sounds,
    state: () => page.state,
    draw: () => renderGames(true),
    // The header changes with the mode, and its row of faces is fitted to the room
    show: (on) => {
      document.body.classList.toggle("arranging", on);
      page.hold.request();
    },
    inOrb: orbTheme,
    folder: () => page.folder,
    openFolder,
    picture: gameIcon,
    selected: () => (page.selected === BACK ? page.folder : page.selected),
    select: (key) => pillFor(key) && selectPill(pillFor(key), true),
    ring: {
      at: ringPlace,
      ends: ringEnds,
      row: () => page.ring.row,
      carry: carryPill,
      turn: turnRow,
      settle: settleRing,
      back: () => Boolean(page.folder),
    },
    refresh: refreshMenu,
    ready: () => canArrange() && !covered(),
    covered,
    tell: tellUnsaved,
    sessionExpired,
  });
  bindOrb();
  openExpected();
  // A remembered Orb look has its scene behind the placeholders from the start
  if (orbTheme() && !page.host.frame) {
    drawOrbWeb();
  }
  page.hold = new PressHold((node) => Boolean(node.closest?.(PEOPLE_LISTS)), redrawPeople);
  bindHover();
  bindCurrencyTip();
  bindPress();
  bindHeat();
  // A frame later, since a fit changes the rows' sizes and the observer would otherwise see a loop
  new ResizeObserver(() => requestAnimationFrame(fitCurrencyLines)).observe($("games"));
  page.host.presence.listen(peopleChanged);
  // The menu shows as soon as the bot has logged the player in; Discord accepting the login finishes after
  page.host.ready.catch((e) => {
    if (page.state) {
      console.error(e);
      showNotice(`Couldn't finish logging in to Discord: ${e.message}`);
    }
  });
  try {
    await page.host.loggedIn;
  } catch (e) {
    console.error(e);
    closeExpected();
    doneLoading();
    showNotice(`Couldn't log in to Discord: ${e.message}`);
    return;
  }
  if (!page.host.inDiscord && !page.host.browser) {
    showNotice("Preview: open this from Discord to play online and to save settings.");
  }
  await loadState();
}

// A page opened for one game loads it during the login. The login then says whether the player really gets it
function openExpected() {
  const game = page.host.expected;
  if (game) {
    page.host.setGames([game]);
    // A game this device can't open says why once the menu is there
    if (page.host.canOpen(game.key)) {
      openGame(game.key);
    }
  }
  // From here on an open game hides the menu by itself
  $("hub-config")?.removeAttribute("data-launch");
  showScene();
}

// Back to the loading menu: the login failed, or gave the player no game or another one
function closeExpected() {
  if (page.host.frame) {
    page.host.closeGame(false);
    showMenu(true);
  }
}

// The login brings the first menu with it; later loads ask the bot again
async function fetchState() {
  const login = page.host.login;
  if (login && login.menu) {
    const menu = login.menu;
    login.menu = null;
    return menu;
  }
  // The game a launch button asked for waits for the window Discord opens, so a normal web browser leaves it there
  return request(`/hub/api/menu${page.host.browser ? "?launch=skip" : ""}`, { session: login?.session });
}

// A game's own address leads a normal web browser here, and the game opens once its player is logged in
function wantedGame() {
  const key = page.host.browser && page.host.login ? new URLSearchParams(location.search).get("game") : null;
  return page.state.games.some((game) => game.key === key) ? key : null;
}

async function loadState() {
  try {
    page.state = await fetchState();
  } catch (e) {
    closeExpected();
    doneLoading();
    if (e.status === 401 && !page.retried) {
      await sessionExpired();
    } else if (e.status === 401) {
      showNotice("Your session expired. Close this activity and open it again.");
    } else {
      showNotice(`Couldn't load the menu: ${e.message}`, noticeButton("Try again", loadState));
    }
    return;
  }
  page.retried = false;
  if (page.host.inDiscord) {
    hideNotice();
  } else if (page.host.browser) {
    browserNotice();
    // The way out is in the header from now on, also when a game opens before the menu is drawn
    page.hold.request();
  }
  const launch = page.wentBack ? null : (page.state.launch ?? wantedGame());
  page.host.setGames(page.state.games);
  if (launch && page.host.canOpen(launch)) {
    openLaunch(launch);
    return;
  }
  closeExpected();
  render();
  mark("menu shown");
  // A launch this device can't open says why, and the menu's music plays as usual
  if (launch) {
    page.host.refuseOpen(launch);
  } else {
    setTimeout(tipArranging, TIP_AFTER_MS);
  }
  sounds.play("enter");
}

// Tells a player who never arranged anything that they can, once on each device. A press on it starts arranging, and
// a press anywhere else, or a while, puts it away
function tipArranging() {
  const { home, games } = page.state;
  const arranged = !home || home.order.length || home.folders.length || home.hidden.length;
  if (arranged || !canArrange() || games.length < TIP_GAMES || covered() || page.arranger.isOpen() || tipShown()) {
    return;
  }
  const tip = $("arrange-tip");
  tip.hidden = false;
  const done = new AbortController();
  const end = (event) => {
    if (!event?.target.closest?.("#arrange-tip")) {
      tip.hidden = true;
      done.abort();
    }
  };
  document.addEventListener("pointerdown", end, { signal: done.signal, capture: true });
  document.addEventListener("keydown", end, { signal: done.signal, capture: true });
  tip.addEventListener("click", (event) => {
    end();
    page.arranger.opened(event);
  }, { signal: done.signal });
  setTimeout(end, TIP_MS);
}

// Whether this device has shown the tip before. One that can't remember never shows it, or it would come every time
function tipShown() {
  try {
    const shown = localStorage.getItem(TIP_KEY) !== null;
    localStorage.setItem(TIP_KEY, "shown");
    return shown;
  } catch (e) {
    console.debug("ActivityHub: this device can't remember the tip about arranging", e);
    return true;
  }
}

// Straight to the game a launch button asked for, which may already be loading. The menu is only drawn once the
// player comes back to it (gameClosed), so drawing it never holds the game up
function openLaunch(key) {
  doneLoading();
  applyLook(page.state.look);
  rememberLook(page.state.look);
  // A game that began loading during the login may have opened before this device knew the player's own settings
  if (!page.host.hasOpen(key)) {
    openGame(key);
  }
  mark("launched game opened");
}

// The bot restarted and forgot every session. The menu never reloads inside Discord (Discord allows one
// toolkit handshake per Activity), so it asks the still-connected toolkit for a fresh login instead.
async function sessionExpired() {
  if (page.host.browser) {
    location.replace("/?login=ended");
    return;
  }
  showMenu(true);
  page.settings.close();
  page.retried = true;
  try {
    await page.host.relogin();
  } catch (e) {
    console.error(e);
    showNotice("Your session expired. Close this activity and open it again.");
    return;
  }
  await loadState();
}

function showNotice(text, ...controls) {
  $("notice").replaceChildren(el("span", "", text), ...controls);
  $("notice").hidden = false;
  layoutOrb();
}

function noticeButton(label, pressed, kind = "secondary") {
  const button = el("button", kind, label);
  button.type = "button";
  button.addEventListener("click", pressed);
  return button;
}

function hideNotice() {
  $("notice").hidden = true;
  layoutOrb();
}

// What a normal web browser still needs before its player can play: a login, then a server when there are several
function browserNotice() {
  const host = page.host;
  if (host.login) {
    hideNotice();
  } else if (!host.servers) {
    const game = new URLSearchParams(location.search).get("game");
    const login = `${host.browser}/hub/login${game ? `?game=${encodeURIComponent(game)}` : ""}`;
    showNotice(
      host.problem ?? "Preview: log in to play online and to save settings.",
      noticeButton("Log in with Discord", () => location.assign(login), "primary"),
    );
  } else if (host.servers.length) {
    pickServer();
  } else {
    showNotice(host.problem);
  }
}

// Scores, payouts and hidden games go by the server, so the player says which one
function pickServer() {
  const servers = el("select");
  servers.setAttribute("aria-label", "Server");
  servers.append(...page.host.servers.map((server) => option(server.id, server.name)));
  servers.value = page.host.login?.player.guildId ?? page.host.servers[0].id;
  const choice = el("div", "server-choice");
  choice.append(servers, noticeButton("Play here", () => page.host.playIn(servers.value), "primary"));
  showNotice("Pick a server to play in.", choice);
}

async function logOut() {
  try {
    await request("/hub/api/logout", { body: {} });
  } catch (e) {
    console.error(e);
    showNotice(`Couldn't log out: ${e.message}`);
    return;
  }
  location.replace("/");
}

// The cards, the pills, Join and a launch all come here. A game the player can't open on this device or in this place
// says so instead
function openGame(key, follow = null) {
  if (!page.host.canOpen(key)) {
    page.host.refuseOpen(key);
    return;
  }
  page.arranger.close();
  page.settings.close();
  hideHover();
  page.selected = key;
  showMenu(false);
  page.host.openGame(key, follow);
}

function gameClosed() {
  showMenu(true);
  // Back was pressed during the login, so the menu shows once the login is done
  if (!page.state) {
    page.wentBack = true;
    return;
  }
  page.intro = true;
  render();
  sounds.play("leave");
  focusSelected();
  refreshMenu();
}

// A game's currency line can change while it is open (an admin turns its payouts on or off), the player may have
// arranged the menu on another device, and inside Discord the menu never loads again. So coming back from a game asks
// once more, and so does arranging. The badges change in place, so a click already on its way to a card isn't lost
async function refreshMenu() {
  const { home } = page.state;
  let fresh;
  try {
    fresh = await request("/hub/api/menu?launch=skip", { session: page.host.login?.session });
  } catch (e) {
    console.error(e);
    return;
  }
  const lines = new Map(fresh.games.map((game) => [game.key, game.economy ?? null]));
  for (const game of page.state.games) {
    const line = lines.has(game.key) ? lines.get(game.key) : (game.economy ?? null);
    if ((game.economy ?? null) !== line) {
      game.economy = line;
      placeBadges(game.key, line);
    }
  }
  // An arrangement saved since the bot was asked is newer than this answer
  if (page.state.home === home) {
    page.arranger.refresh(fresh.home);
  }
}

// The badge on a game's card, and on the Orb's screen while that game is the one shown
function placeBadges(key, line) {
  const texts = [...document.querySelectorAll(`#games .card[data-key="${CSS.escape(key)}"] .text`)];
  const people = document.querySelector(`#orb-screen .screen-people[data-key="${CSS.escape(key)}"]`);
  if (people) {
    texts.push(people.parentElement);
  }
  for (const text of texts) {
    text.querySelector(".economy")?.remove();
    if (line) {
      text.insertBefore(economyBadge(line), text.querySelector(".screen-people"));
    }
  }
}

// ---------- The menu ----------

function readableOn(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.6 ? "#111214" : "#ffffff";
}

function applyLook(look) {
  const root = document.documentElement.style;
  root.setProperty("--accent", look.accent);
  root.setProperty("--on-accent", readableOn(look.accent));
  root.setProperty("--text-scale", TEXT_SIZES[look.text]);
  setComfort(look);
  document.body.dataset.background = look.background;
  document.body.dataset.theme = look.theme;
  if (look.theme === "orb") {
    page.tones = applyGlow(look.glow);
  }
  showScene();
  listenForRing(look.theme === "orb");
  sounds.setMusic(look.music);
  sounds.setEnabled(look.theme === "orb" && look.sounds);
  sounds.setVolume(look.volume);
  frameRate.setEnabled(look.fps);
  const games = $("games");
  games.className = `games ${look.theme === "orb" ? "orb-menu" : look.layout}`;
  games.classList.toggle("no-details", !look.details);
}

// The menu's own sound and moving background stop while a game is open
function showMenu(on) {
  page.inMenu = on;
  sounds.setInMenu(on);
  showScene();
  if (on && orbTheme()) {
    drawOrbWeb();
  }
}

// The scene is made when the Orb first shows, so neither the Standard theme nor a button that opens straight into a
// game pays for it
function showScene() {
  const on = orbTheme() && page.inMenu && !$("hub-config")?.hasAttribute("data-launch");
  if (on && page.scene === undefined) {
    page.scene = OrbScene.on($("orb-glass"), () => page.inMenu && drawOrbWeb());
  }
  if (!page.scene) {
    return;
  }
  if (on) {
    page.scene.setTones(page.tones);
  }
  page.scene.setStill(calm.matches || document.body.classList.contains("hot"));
  page.scene.setShown(on);
}

function orbTheme() {
  return document.body.dataset.theme === "orb";
}

// On a phone or tablet the Orb's ring is a picker that a finger turns
function picking() {
  return orbTheme() && TOUCH.matches;
}

function render() {
  if (!page.state) {
    return;
  }
  doneLoading();
  page.host.setGames(page.state.games);
  // A save in Settings may come through while the player already arranges. The cards then stay, with the one in hand,
  // but each theme carries games in its own way, so another theme ends the arranging
  if (page.state.look.theme !== document.body.dataset.theme) {
    page.arranger.close();
  }
  applyLook(page.state.look);
  rememberLook(page.state.look);
  renderHeader();
  renderGames(page.arranger.isOpen());
  $("gear").hidden = page.state.tabs.length === 0;
  $("arrange").hidden = !canArrange();
  $("hub-version").textContent = `ActivityHub ${page.state.version}`;
  peopleChanged();
}

function renderHeader() {
  const player = page.state.player;
  let name = "Activities";
  let image = null;
  if (player && player.guildId) {
    name = player.guildName;
    image = player.guildIcon;
  } else if (player) {
    // The name Discord shows for them, not their account handle
    name = player.displayName || player.username;
    image = player.avatar;
  }
  $("who-name").textContent = name;
  const img = $("who-icon");
  const letter = $("who-letter");
  letter.textContent = initial(name);
  letter.hidden = Boolean(image);
  img.hidden = !image;
  if (image) {
    // Discord's frame may block outside images; the letter takes over when it does
    img.onerror = () => {
      img.hidden = true;
      letter.hidden = false;
    };
    img.src = image;
  }
}

// A failed save after the player has left the arranging mode or the settings, until one gets through
function tellUnsaved(text) {
  const shown = page.unsavedNotice;
  page.unsavedNotice = text;
  if (text) {
    showNotice(text);
  } else if (shown && $("notice").textContent === shown) {
    hideNotice();
  }
}

// Only a logged in player's order can be saved. The bot's own preview, outside Discord, has nobody
function canArrange() {
  return Boolean(page.state?.player && page.state.games.length);
}

// The games and folders as the player arranged them, without the games they hid, unless they are arranging now. With
// `keep`, the cards and pods that show the same as before stay, and glide to their places
function renderGames(keep = false) {
  const items = shownItems(page.state.games, page.arranger.shown, page.arranger.isOpen());
  page.folders = new Map(items.filter((item) => item.games).map((folder) => [folder.key, folder]));
  const folder = page.folders.get(page.folder);
  page.folder = folder ? folder.key : null;
  document.body.classList.toggle("folder-open", Boolean(folder) && !orbTheme());
  if (orbTheme()) {
    renderOrb(folder ? [{ key: BACK, name: folder.name, folder }, ...folder.games] : withSettings(items), keep);
  } else {
    renderCards(items, folder, keep);
  }
  page.arranger.drawn();
  // Settings previews redraw the cards too, and the bubbles go back on them with the rest
  updateBubbles();
  fitCurrencyLines();
}

// What each card and pill shows, to tell which can stay as they are
const faces = new WeakMap();

// One card or pill for each item, in order. One that shows the same as before stays the same node, so its picture
// doesn't load again and it can glide to its new place
function fillItems(box, items, make) {
  const old = new Map([...box.querySelectorAll(":scope > [data-key]")].map((node) => [node.dataset.key, node]));
  const nodes = items.map((item) => {
    const face = JSON.stringify([item, page.host.onlyOn(item.key)]);
    const node = old.get(item.key);
    if (node && faces.get(node) === face) {
      return node;
    }
    const made = make(item);
    faces.set(made, face);
    return made;
  });
  const staying = new Set(nodes);
  old.forEach((node) => staying.has(node) || node.remove());
  let at = box.firstElementChild;
  for (const node of nodes) {
    // The one standing here has gone further on, and is put down when its turn comes
    if (at !== node && at?.nextElementSibling === node) {
      at = node;
    }
    if (at === node) {
      at = node.nextElementSibling;
    } else {
      box.insertBefore(node, at);
    }
  }
}

// Each currency line shows only its coin when its row leaves too little room for a few of its words. Every class
// comes off before any width is read, so the rows are measured once, at the size they take with their words
function fitCurrencyLines() {
  const badges = [...document.querySelectorAll("#games .card .economy")];
  for (const badge of badges) {
    badge.classList.remove("coin-only");
  }
  const short = badges.filter((badge) => {
    const words = badge.querySelector(".economy-text");
    return words.scrollWidth > words.clientWidth && words.clientWidth < LINE_ROOM;
  });
  for (const badge of short) {
    badge.classList.add("coin-only");
  }
}

// A game's currency line: a coin, then the game's own words as plain text. The words also go in the accessible
// name, since a narrow card cuts them short, and showCurrencyTip shows a cut line whole
function economyBadge(line) {
  const badge = el("span", "economy");
  badge.setAttribute("aria-label", line);
  const coin = el("span", "coin");
  coin.setAttribute("aria-hidden", "true");
  badge.append(coin, el("span", "economy-text", line));
  return badge;
}

function cardText(game) {
  const text = el("span", "text");
  text.append(el("span", "name", game.name));
  if (game.games) {
    text.append(el("span", "desc", gameCount(game.games)));
  } else if (game.description) {
    text.append(el("span", "desc", game.description));
  }
  if (game.economy) {
    text.append(economyBadge(game.economy));
  }
  const note = page.host.onlyOn(game.key);
  if (note) {
    text.append(el("span", "platform-note", note));
  }
  return text;
}

// ---------- The Standard theme's cards and folders ----------

const GLIDE_MS = 220;
const GLIDE_EASE = "cubic-bezier(0.2, 0.8, 0.2, 1)";
// The glides under way, to end them before the cards' new places are measured
let glides = [];

function renderCards(items, folder, keep) {
  const games = $("games");
  if (!keep) {
    games.replaceChildren();
  }
  glideCards(keep, () => {
    games.querySelector(":scope > .empty")?.remove();
    fillItems(games, items, (item) => (item.games ? folderCard(item) : gameCard(item)));
    if (!items.length) {
      games.append(emptyState());
    }
    renderFolder(folder);
  });
}

// Runs a change to the cards, then lets each glide from where it was to where it is now, and new ones grow in. Only
// moves and fades, which the graphics chip does by itself, and only for cards that are on the screen
function glideCards(keep, change) {
  const cards = () => [...$("games").querySelectorAll(".card[data-key]")];
  const places = () => new Map(cards().map((card) => [card, card.getBoundingClientRect()]));
  const before = keep && !calm.matches ? places() : null;
  change();
  glides.forEach((one) => one.cancel());
  glides = [];
  if (!before) {
    return;
  }
  const seen = (box) => box.bottom > 0 && box.top < window.innerHeight;
  for (const [card, to] of places()) {
    const from = before.get(card);
    const timing = { duration: GLIDE_MS, easing: GLIDE_EASE };
    if (!from && seen(to)) {
      glides.push(card.animate([{ opacity: 0, transform: "scale(0.85)" }, { opacity: 1, transform: "none" }], timing));
    } else if (from && (from.left !== to.left || from.top !== to.top) && (seen(from) || seen(to))) {
      const start = `translate(${from.left - to.left}px, ${from.top - to.top}px)`;
      glides.push(card.animate([{ transform: start }, { transform: "none" }], timing));
    }
  }
}

// Up to four of a folder's games side by side on a small tray: pictures on a card, icons on a pod or a compact row
function folderTray(folder, kind) {
  const tray = el("span", `${kind} tray`);
  tray.setAttribute("aria-hidden", "true");
  for (const game of folder.games.slice(0, TRAY)) {
    const cell = el("span", "cell");
    const picture = kind === "thumb" && game.thumbnail;
    cell.append(picture ? thumbnail(game, () => cell.append(gameIcon(game))) : gameIcon(game));
    tray.append(cell);
  }
  return tray;
}

const gameCount = (games) => `${games.length} ${games.length === 1 ? "game" : "games"}`;

function folderCard(folder) {
  const card = el("button", "card folder has-thumb");
  card.type = "button";
  card.dataset.key = folder.key;
  card.append(folderTray(folder, "thumb"), folderTray(folder, "icon"), cardText(folder));
  card.addEventListener("click", () => openFolder(folder.key));
  return card;
}

// Opens a folder, or with null goes back from the open one to the menu
function openFolder(key) {
  const left = page.folder;
  page.folder = key;
  hideHover();
  sounds.play(key ? "enter" : "leave");
  if (orbTheme()) {
    page.selected = key ? page.folders.get(key).games[0].key : (page.carried?.key ?? left);
    if (key) {
      // The way back shows above the first game
      page.orbScroll = 0;
    }
    page.scene?.travel(key ? 1 : -1);
    const old = $("orb-list");
    renderGames();
    // With a pod in hand, brought out of its folder, the menu stays put around it
    if (!page.carried) {
      flyMenus(old, $("orb-list"), key ? 1 : -1);
    }
    turnPanels(null, document.querySelector("#orb-screen .screen-face"), true);
    turnArm(document.querySelector("#orb-screen .screen-arm"), true);
    focusSelected();
    return;
  }
  const card = document.querySelector(`#games .card[data-key="${CSS.escape(key ?? left)}"]`);
  const closing = key ? null : document.querySelector("#games .folder-view");
  if (closing) {
    // On its way out the box is only a picture: its cards are the menu's again
    closing.className = "folder-view closing";
    closing.querySelectorAll("[data-key]").forEach((node) => delete node.dataset.key);
  }
  renderGames(true);
  if (key) {
    growFolder(document.querySelector("#games .folder-view"), card, false);
    document.querySelector("#games .folder-box").focus({ preventScroll: true });
    return;
  }
  growFolder(closing, card, true);
  focusCard(left);
}

// The box grows out of its card, and shrinks back into it
function growFolder(view, card, away) {
  const box = view.querySelector(".folder-box");
  if (calm.matches || !card?.isConnected) {
    if (away) {
      view.remove();
    }
    return;
  }
  const [from, to] = [card.getBoundingClientRect(), box.getBoundingClientRect()];
  const middle = (one) => [one.left + one.width / 2, one.top + one.height / 2];
  const [[x, y], [bx, by]] = [middle(from), middle(to)];
  const small = `translate(${x - bx}px, ${y - by}px) scale(${from.width / to.width})`;
  const timing = { duration: GLIDE_MS, easing: GLIDE_EASE, fill: "both" };
  if (away) {
    Object.assign(timing, { duration: 160, direction: "reverse" });
  }
  view.querySelector(".folder-shade").animate([{ opacity: 0 }, { opacity: 1 }], timing);
  const growing = box.animate([{ opacity: 0, transform: small }, { opacity: 1, transform: "none" }], timing);
  growing.finished.then(() => (away ? view.remove() : growing.cancel()));
}

// Focus on a card shows its players after a moment, which only the player moving the focus asks for
function focusCard(key) {
  document.querySelector(`#games .card[data-key="${CSS.escape(key)}"]`)?.focus({ preventScroll: true });
  clearTimeout(page.hoverTimer);
}

// The open folder: its games in a box over the menu, which dims and takes no presses meanwhile
function renderFolder(folder) {
  const games = $("games");
  let view = games.querySelector(".folder-view:not(.closing)");
  for (const card of games.querySelectorAll(":scope > .card")) {
    card.inert = Boolean(folder);
  }
  if (!folder) {
    view?.remove();
    return;
  }
  if (!view) {
    view = folderView();
    games.append(view);
  }
  view.querySelector(".folder-title").textContent = folder.name;
  const box = view.querySelector(".folder-box");
  box.setAttribute("aria-label", folder.name);
  box.style.setProperty("--across", clamp(folder.games.length, 2, 4));
  fillItems(view.querySelector(".folder-games"), folder.games, gameCard);
}

function folderView() {
  const view = el("div", "folder-view");
  const shade = el("div", "folder-shade");
  shade.addEventListener("click", () => openFolder(null));
  const box = el("section", "folder-box");
  box.tabIndex = -1;
  const close = el("button", "icon-button");
  close.type = "button";
  close.setAttribute("aria-label", "Close folder");
  close.append(icon(document, "close"));
  close.addEventListener("click", () => openFolder(null));
  const head = el("header", "folder-head");
  head.append(el("h2", "folder-title"), close);
  box.append(head, el("div", "folder-games"));
  view.append(shade, box);
  return view;
}

// Grid and list cards show the thumbnail in place of the icon; compact cards keep the icon
function gameCard(game) {
  const card = el("button", "card");
  card.type = "button";
  card.dataset.key = game.key;
  card.classList.toggle("wrong-platform", Boolean(page.host.onlyOn(game.key)));
  if (game.thumbnail) {
    card.classList.add("has-thumb");
    card.append(thumbnail(game, () => card.classList.remove("has-thumb")));
  }
  card.append(gameIcon(game), cardText(game));
  card.addEventListener("click", () => openGame(game.key));
  return card;
}

function thumbnail(game, failed) {
  const img = el("img", "thumb");
  img.alt = "";
  // Decoded off the page's own thread, so a long list of pictures doesn't hold up a scroll or a tap
  img.decoding = "async";
  img.addEventListener("error", () => {
    img.remove();
    failed();
  });
  img.src = game.thumbnail;
  return img;
}

function gameIcon(game) {
  const box = el("span", "icon");
  const letter = el("span", "", initial(game.name));
  if (!game.icon) {
    box.append(letter);
    return box;
  }
  const img = el("img");
  img.alt = "";
  img.addEventListener("error", () => img.replaceWith(letter));
  img.src = game.icon;
  box.append(img);
  return box;
}

// ---------- The orb theme ----------

// How far apart the pods sit along the ring, for a pod of size 1
const ROW_SPACING = 1.24;
// The step in a tab's top edge sits this share of the middle row's tab back from its end (orb.css)
const PLATE_STEP = 0.72;
// How far each row tips away from the middle one, in degrees, as if the menu curved around the player
const TILT = 0.45;
// How near the middle row a picker's pill gets its lit parts' layers (orb.css): a little before it starts to light
const LIGHTING_ROWS = 1.5;
// How far the scroll wheel turns before the selection moves one pill
const WHEEL_STEP = 50;
// How far the mouse moves, after the wheel or the arrow keys moved the selection, before pointing picks a pill again
const HOVER_SLACK = 12;
// How far a finger slides before the selection moves one pill, and before a touch counts as a slide at all
const SWIPE_STEP = 44;
const SWIPE_START = 10;
// How fast a finger must be moving as it lifts, in pixels per millisecond, for the picker to keep turning, and how
// soon after the finger that caught a turning picker lifts its click comes
const FLICK_SPEED = 0.3;
const CAUGHT_CLICK_MS = 600;

// Settings has no place in what the player arranges
function withSettings(items) {
  return page.state.tabs.length > 0 && !page.arranger.isOpen() ? [...items, SETTINGS_ITEM] : items;
}

function renderOrb(items, keep) {
  const before = page.items;
  page.items = items;
  const keys = items.map((item) => item.key);
  if (!keys.includes(page.selected)) {
    // A game in a folder that is closed has its folder's pill, and anything else is gone
    const folder = folderOf(page.arranger.home, page.selected);
    page.selected = keys.includes(folder) ? folder : (keys.find((key) => key !== BACK) ?? null);
  }
  if (keep && $("orb-list")) {
    updateRing(items, before);
    return;
  }
  // The pills are made again, so no finger or glide is turning them any more
  stopGlide();
  page.turning = false;
  page.swipe = null;
  const row = page.carried ? page.carried.place - ringMiddle()[0] : 0;
  const list = el("div", "orb-list");
  list.id = "orb-list";
  fillItems(list, items, orbPill);
  const screen = orbScreen();
  screen.hidden = items.length === 0;
  // A player who hid every game reads so on Settings' panel (screenFace)
  const empty = page.state.games.length ? [] : [emptyState()];
  $("games").replaceChildren(list, orbArrow(-1), orbArrow(1), screen, ...empty);
  const pill = selectedPill();
  if (pill) {
    selectPill(pill, true);
  }
  measureRing();
  if (page.carried) {
    // A pod in hand, brought out of a folder, stays where the finger has it
    turnRow(Math.round(keys.indexOf(page.carried.key) - row - ringMiddle()[0]));
    page.carried.place = ringMiddle()[0] + row;
  }
  placePills();
  drawOrbWeb();
  if (page.intro && pill) {
    page.intro = false;
    const shown = [...list.querySelectorAll(".pill:not(.off-ring)")];
    const settled = shown.filter((one) => one.dataset.key !== page.carried?.key);
    introPills(settled, list);
    turnPanels(null, screen.querySelector(".screen-face"), true);
    turnArm(screen.querySelector(".screen-arm"), true);
  }
  // The pills glide between places from now on, but not into their first ones
  requestAnimationFrame(() => list.classList.add("placed"));
}

// The ring after a change to the arrangement. The pills that stay glide to their places, and the ring stays where it is
// under a pod in hand, also when hidden games come in above it
function updateRing(items, before) {
  fillItems($("orb-list"), items, orbPill);
  const at = (list, key) => list.findIndex((item) => item.key === key);
  const held = page.carried?.key;
  if (held && at(items, held) >= 0) {
    const added = (list, old) => list.slice(0, at(list, held)).filter((item) => at(old, item.key) < 0).length;
    const shift = added(items, before) - added(before, items);
    page.pick += shift;
    page.orbScroll += shift;
  } else if (!held && !page.turning) {
    page.pick = Math.max(0, at(items, page.selected));
  }
  measureRing();
  const pill = selectedPill();
  if (pill && !pill.classList.contains("selected")) {
    selectPill(pill, true);
  } else {
    placePills();
  }
}

// A part of a tab's picture (orb.css): its edge, with the lit fill and the dark fill over it
function platePart(name) {
  const part = el("span", name);
  part.append(el("span", "plate-lit"), el("span", "plate-dark"));
  return part;
}

function pillKind(item) {
  if (item.key === BACK) {
    return "pill back-pill";
  }
  return item.key ? `card pill${item.games ? " folder" : ""}` : "pill settings-pill";
}

// The pod holds the game's icon, small ones of a folder's games, an arrow for the way back, or a cog for Settings
function podIcon(item) {
  if (item.key === BACK) {
    const arrow = el("span", "back-icon");
    arrow.append(icon(document, "back"));
    return arrow;
  }
  if (item.games) {
    return folderTray(item, "icon");
  }
  return item.key ? gameIcon(item) : gearIcon();
}

function pressPill(item) {
  if (item.key === BACK || item.games) {
    openFolder(item.games ? item.key : null);
    return;
  }
  if (!item.key) {
    sounds.play("openSettings");
    page.settings.open();
    return;
  }
  // A game this device can't open says so instead of opening, so it makes no opening sound
  if (page.host.canOpen(item.key)) {
    sounds.play("enter");
  }
  openGame(item.key);
}

// The tab holds the item's name. The way back out of a folder wears the folder's, so the ring says where it is
function orbPill(item) {
  const pill = el("button", pillKind(item));
  pill.type = "button";
  if (item.key === BACK) {
    pill.setAttribute("aria-label", `Back from ${item.name}`);
  }
  pill.dataset.key = item.key;
  pill.classList.toggle("wrong-platform", Boolean(item.key && page.host.onlyOn(item.key)));
  const pod = el("span", "pod");
  // The picker fades a lit copy of the icon in over the plain one (orb.css)
  const lit = podIcon(item);
  lit.classList.add("lit-icon");
  pod.append(podIcon(item), lit);
  const plate = el("span", "plate");
  const view = el("span", "plate-window");
  view.append(platePart("plate-bg"));
  plate.append(platePart("plate-cap"), view, cardText(item));
  pill.append(pod, plate, el("span", "clamp"));
  // Pointing at a pill selects it once the mouse moves. When the list scrolls, the pills glide along the ring under
  // a still mouse, and that isn't the player pointing. While arranging only a click selects, or the mouse would select
  // others on its way to the buttons in the bar
  pill.addEventListener("pointermove", (event) => {
    if (event.pointerType === "mouse" && !page.hoverHeld && !page.arranger.isOpen()) {
      pointAt(pill);
    }
  });
  // Keyboard focus selects the pill it lands on. A finger's tap focuses the pill too (or the bubble on it), and on a
  // touch screen's picker selecting would turn the pill away from under the finger before its game or list opens
  pill.addEventListener("focus", () => {
    if (!picking() || !page.touch) {
      selectPill(pill, page.touch);
    }
  });
  pill.addEventListener("click", () => pressPill(item));
  return pill;
}

function orbArrow(step) {
  const arrow = el("button", `orb-arrow ${step < 0 ? "up" : "down"}`);
  arrow.type = "button";
  arrow.tabIndex = -1;
  arrow.hidden = true;
  arrow.setAttribute("aria-label", step < 0 ? "Previous" : "Next");
  arrow.addEventListener("click", () => {
    moveSelection(step);
    sounds.move(step, true);
  });
  return arrow;
}

// The selected item's panel, hanging from its arm
function orbScreen() {
  const screen = el("div", "orb-screen");
  screen.id = "orb-screen";
  screen.append(buildArm(), el("div", "screen-faces"));
  // The panel grows and shrinks as faces and their lists change, and the room for it changes with the window
  page.screenWatch?.disconnect();
  // A frame later, since a fit that changes the panel's size would otherwise be seen as a loop in the observer
  page.screenWatch = new ResizeObserver(() => requestAnimationFrame(fitScreenPeople));
  page.screenWatch.observe(screen);
  return screen;
}

// Rows are evenly spaced around the orb's middle, and each pod sits on the ring at its row's height, so the
// list curves around the orb. Measured only when the screen, the header or the list changes, so a move along the
// ring only writes the pills' places and never makes the browser lay the page out mid-swipe
function measureRing() {
  const pills = [...document.querySelectorAll("#games .pill")];
  page.ring = null;
  if (!orbTheme() || !pills.length) {
    return;
  }
  // On a phone held upright the panel and the orb sit below the header (orb.css), so they move with it
  const header = [document.querySelector(".bar"), $("notice")].filter((node) => !node.hidden);
  const head = `${Math.max(...header.map((node) => node.getBoundingClientRect().bottom))}px`;
  if (document.body.style.getPropertyValue("--head") !== head) {
    document.body.style.setProperty("--head", head);
  }
  const ring = document.querySelector(".orb-ring");
  const [cx, cy] = middleOf(ring);
  // The pods sit on the middle of the tube, not its outer edge
  const radius = ring.offsetWidth / 2 - parseFloat(getComputedStyle(ring).borderTopWidth) / 2;
  const pod = pills[0].querySelector(".pod").offsetWidth;
  let row = pod * ROW_SPACING;
  // The rows stay clear of the header, of the panel where it sits above the ring (a phone held upright) and of
  // the bottom edge, with room past their ends for the arrows
  const screen = $("orb-screen").getBoundingClientRect();
  const top = screen.height && screen.bottom < cy ? screen.bottom + row * 0.9 : parseFloat(head) + row / 2;
  const bottom = window.innerHeight - parseFloat(getComputedStyle($("menu")).paddingBottom) - row * 0.9;
  const reach = Math.max(0, Math.min(radius * 0.85, cy - top, bottom - cy));
  const spread = parseFloat(getComputedStyle(document.body).getPropertyValue("--row-spread"));
  // The selected tab leans out a little further than the rest, so it gets that much room too
  const edge = window.innerWidth - parseFloat(getComputedStyle($("menu")).paddingRight) - 22;
  $("orb-list").classList.toggle("picker", picking());
  if (picking()) {
    // The selected game sits in the middle row, with as many rows each side as fit, and no more than the games fill.
    // Rows to spare spread out along the ring, as far as the layout allows (orb.css)
    const fit = Math.floor(reach / row);
    const half = Math.min(fit, pills.length - 1);
    if (half && half < fit && spread) {
      row = Math.min(pod * spread, reach / half);
    }
    page.ring = { cx, cy, radius, pod, row, half, edge };
    fitTabs(pills[0]);
    return;
  }
  const rows = Math.min(pills.length, Math.floor((2 * reach) / row) + 1);
  // When every pill fits, the rows spread out along the ring, as far as the layout allows (orb.css)
  if (rows === pills.length && rows > 1 && spread) {
    row = Math.min(pod * spread, (2 * reach) / (rows - 1));
  }
  page.ring = { cx, cy, radius, pod, row, rows, edge };
  fitTabs(pills[0]);
}

// Each pod's place on the ring for its row, counted from the middle row
function ringSpot(at) {
  const { cx, cy, radius, row } = page.ring;
  const dy = at * row;
  return [cx + Math.sqrt(Math.max(0, radius ** 2 - dy ** 2)), cy + dy];
}

// A tab past the edge of the screen slides its picture back under the pod, so it ends at the edge (orb.css)
function placePill(pill, at) {
  const [x, y] = ringSpot(at);
  const { pod, span, edge } = page.ring;
  pill.style.transform = `translate(${x}px, ${y}px) rotate(${at * TILT}deg)`;
  pill.querySelector(".plate-bg").style.transform = `translateX(${Math.min(0, edge - (x - pod / 2 + span))}px)`;
}

// Where the step in every tab's top edge sits, and how long a name can be before it's cut, both from the middle row's
// tab, as wide as the edge of the screen leaves it (orb.css). Measured with the ring, never while it turns
function fitTabs(pill) {
  const { pod, edge } = page.ring;
  const plate = pill.querySelector(".plate");
  const [x] = ringSpot(0);
  const start = x - pod / 2 + plate.offsetLeft;
  const shown = Math.min(x - pod / 2 + pill.offsetWidth, edge) - start;
  const padding = getComputedStyle(plate);
  const list = $("orb-list").style;
  list.setProperty("--plate-step", `${shown * PLATE_STEP}px`);
  list.setProperty("--name-max", `${shown - parseFloat(padding.paddingLeft) - parseFloat(padding.paddingRight)}px`);
  page.ring.span = pill.offsetWidth;
}

// With more pills than rows, the rows scroll to keep the selected pill in view. On a touch screen the ring is a picker
// instead (placePicker)
function placePills() {
  const pills = [...document.querySelectorAll("#games .pill")];
  if (!page.ring || !orbTheme() || !pills.length) {
    return;
  }
  if (page.ring.half !== undefined) {
    placePicker(pills);
    return;
  }
  const { row, rows } = page.ring;
  if (!page.carried) {
    const index = Math.max(0, pills.findIndex((pill) => pill.dataset.key === page.selected));
    page.orbScroll = clamp(page.orbScroll, index - rows + 1, index);
    page.scene?.follow(index);
  }
  page.orbScroll = clamp(page.orbScroll, 0, pills.length - rows);
  const middle = (rows - 1) / 2;
  pills.forEach((pill, i) => {
    const at = placeOf(pill, i) - page.orbScroll;
    placePill(pill, at - middle);
    pill.style.opacity = "";
    pill.style.removeProperty("--lit");
    pill.classList.toggle("off-ring", at < -0.5 || at > rows - 0.5);
  });
  // Each arrow sits just past the end pod it leads from
  placeArrow("up", ringSpot(-middle), -1, page.orbScroll > 0, row);
  placeArrow("down", ringSpot(middle), 1, page.orbScroll + rows < pills.length, row);
}

// The picker turns to page.pick, the game in the middle row, which is part way between two games while a finger turns
// it. A pod passing the last row fades away over the next one, and each pill is lit by how near the middle it is
// (orb.css), in steps too small to see, so the pills far from the middle aren't styled again every frame. The pills
// within a row and a half of the middle are lighting: their lit parts get layers of their own, ready before they blend
function placePicker(pills) {
  const { row, half } = page.ring;
  pills.forEach((pill, i) => {
    const inHand = pill.dataset.key === page.carried?.key;
    const at = placeOf(pill, i) - page.pick;
    const shown = inHand ? 1 : clamp(half + 1 - Math.abs(at), 0, 1);
    placePill(pill, clamp(at, -half - 1, half + 1));
    pill.style.opacity = shown < 1 ? String(shown) : "";
    pill.classList.toggle("off-ring", shown < 0.5);
    pill.classList.toggle("lighting", Math.abs(at) < LIGHTING_ROWS);
    // A pod in hand is the lit one wherever it is
    const near = page.carried ? Number(inHand) : clamp(1 - Math.abs(at), 0, 1);
    const lit = String(Math.round(near * 100) / 100);
    if (pill.style.getPropertyValue("--lit") !== lit) {
      pill.style.setProperty("--lit", lit);
    }
  });
  page.scene?.follow(page.pick);
  placeArrow("up", ringSpot(-half), -1, page.pick > half + 0.5, row);
  placeArrow("down", ringSpot(half), 1, pills.length - 1 - page.pick > half + 0.5, row);
}

// ---------- A pod in hand (carry.js) ----------

// A pill's place in the list, which for the one in hand is where the finger has it, part way between two others
function placeOf(pill, index) {
  return pill.dataset.key === page.carried?.key ? page.carried.place : index;
}

// The place in the middle of the ring, and how many rows it shows to each side
function ringMiddle() {
  const { half, rows } = page.ring;
  return half === undefined ? [page.orbScroll + (rows - 1) / 2, (rows - 1) / 2] : [page.pick, half];
}

// The place in the list at a height on the screen
function ringPlace(y) {
  return ringMiddle()[0] + (y - page.ring.cy) / page.ring.row;
}

// The first and the last place on the ring
function ringEnds() {
  const [middle, reach] = ringMiddle();
  return [Math.max(0, middle - reach), Math.min(pillCount() - 1, middle + reach)];
}

// A finger that turned or caught the ring is about to carry a pod, so the ring comes to rest
function settleRing() {
  page.swipe = null;
  if (page.turning) {
    stopTurning();
  }
}

// Puts a pod where the finger has it, or with null lets it glide to its own place. Only the first and the last call of
// a carry touch the other pills
function carryPill(key, place) {
  const holding = page.carried?.key === key;
  page.carried = key === null ? null : { key, place };
  const pill = holding && key !== null ? pillFor(key) : null;
  if (pill) {
    placePill(pill, place - ringMiddle()[0]);
    return;
  }
  if (key === null) {
    page.pick = Math.max(0, page.items.findIndex((item) => item.key === page.selected));
  }
  placePills();
}

function turnRow(step) {
  page.pick = clamp(page.pick + step, 0, pillCount() - 1);
  page.orbScroll += step;
  placePills();
}

function placeArrow(name, [x, y], side, show, row) {
  const arrow = document.querySelector(`.orb-arrow.${name}`);
  arrow.hidden = !show;
  arrow.style.transform = `translate(${x}px, ${y + side * row * 0.62}px)`;
}

// Where the middle of the ring is, however far the scene is zoomed in while a game opens
function middleOf(ring) {
  return [ring.offsetLeft + ring.offsetWidth / 2, ring.offsetTop + ring.offsetHeight / 2];
}

// Puts the scene's orb in the middle of the ring. Without the scene, the plain web is drawn around the orb in the glow
// color, again only when the screen's size or the color changes
function drawOrbWeb() {
  const tube = document.querySelector(".orb-ring");
  const center = middleOf(tube);
  const wide = tube.offsetWidth;
  if (page.scene) {
    const thick = parseFloat(getComputedStyle(tube).borderTopWidth);
    page.scene.place(center, document.querySelector(".orb").offsetWidth / 2, (wide - thick) / 2);
  }
  if (page.scene && !page.scene.resting) {
    return;
  }
  const drawn = [window.innerWidth, window.innerHeight, ...center, wide, page.tones.main].join();
  if (drawn === page.webDrawn) {
    return;
  }
  page.webDrawn = drawn;
  drawWeb($("orb-web"), center, wide * 0.36, page.tones.main);
}

function moveSelection(step) {
  const pills = [...document.querySelectorAll("#games .pill")];
  const next = pills[clamp(pills.indexOf(selectedPill()) + step, 0, pills.length - 1)];
  if (next) {
    pointAt(next);
  }
}

// Keyboard focus follows the selection, but the selection can't wait for it: Discord shows the menu in a frame from
// another site, and WebKit (every iPhone) ignores focus() there until the player's first tap. The focus listener
// selects first when focus does move, so this only selects when it didn't
function pointAt(pill) {
  pill.focus({ preventScroll: true });
  selectPill(pill, page.touch);
}

function pillFor(key) {
  return document.querySelector(`#games .pill[data-key="${CSS.escape(key)}"]`);
}

function selectedPill() {
  return page.selected === null ? null : pillFor(page.selected);
}

function selectPill(pill, quiet) {
  const before = document.querySelector("#games .pill.selected");
  if (pill === before) {
    return;
  }
  const pills = [...document.querySelectorAll("#games .pill")];
  const step = Math.sign(pills.indexOf(pill) - pills.indexOf(before));
  if (before) {
    before.classList.remove("selected");
  }
  pill.classList.add("selected");
  page.selected = pill.dataset.key;
  // A list opened from another pod's bubble belongs to that pod
  if (page.hoverKey && page.hoverKey !== page.selected) {
    hideHover();
  }
  showOnScreen(page.items.find((item) => item.key === page.selected), !quiet);
  // A picker turns the selected game to its middle row, unless a finger or a glide is turning it there already, or has
  // the pod in hand
  if (picking() && !page.turning && !page.carried) {
    page.pick = pills.indexOf(pill);
  }
  placePills();
  if (!quiet) {
    sounds.move(step);
    page.scene?.nudge(step);
  }
  page.arranger.selected();
}

// The panel shows the new item at once, so the page always says what is selected. With a turn, the old panel
// turns away on the arm while the new one turns in. On a touch screen's picker, which passes a game with every row a
// finger slides, the panels blend instead, and the ones still fading out stay until they have
function showOnScreen(item, turn) {
  const faces = document.querySelector("#orb-screen .screen-faces");
  const face = screenFace(item);
  const blend = picking();
  if (!blend) {
    faces.querySelectorAll(".leaving").forEach((node) => node.remove());
  }
  const old = faces.querySelector(".screen-face:not(.leaving)");
  if (!old || !turn) {
    faces.replaceChildren(face);
    fitScreenPeople();
    return;
  }
  old.classList.add("leaving");
  old.setAttribute("aria-hidden", "true");
  faces.prepend(face);
  fitScreenPeople();
  if (blend) {
    blendPanels(old, face);
    return;
  }
  turnPanels(old, face, false);
  turnArm(document.querySelector("#orb-screen .screen-arm"), false);
}

function screenFace(item) {
  const face = el("div", "screen-face");
  const picture = el("div", "screen-picture");
  const folder = item.folder ?? (item.games ? item : null);
  if (folder) {
    picture.append(folderTray(folder, "thumb"));
  } else if (item.thumbnail) {
    picture.append(thumbnail(item, () => picture.append(screenIcon(item))));
  } else {
    picture.append(screenIcon(item));
  }
  const text = el("div", "screen-text");
  text.append(el("h2", "screen-name", item.name));
  // The way back to the games stays even for a player who turned descriptions off
  const hidAll = !item.key && page.state.games.length > 0 && !document.querySelector("#games .card");
  if (hidAll) {
    text.append(el("p", "screen-desc always", HID_ALL));
  } else if (folder) {
    const names = folder.games.map((game) => game.name).join(", ");
    text.append(el("p", "screen-desc", item.key === BACK ? "Back to all your games." : names));
  } else if (item.description) {
    text.append(el("p", "screen-desc", item.description));
  }
  if (item.economy) {
    text.append(economyBadge(item.economy));
  }
  const note = item.key ? page.host.onlyOn(item.key) : null;
  if (note) {
    text.append(el("p", "platform-note", note));
  }
  if (item.key && item.key !== BACK) {
    const people = el("div", "screen-people");
    people.dataset.key = item.key;
    people.tabIndex = -1;
    fillScreenPeople(people);
    text.append(people);
  }
  face.append(picture, text);
  return face;
}

function screenIcon(item) {
  const letter = el("span", "screen-letter", item.key ? initial(item.name) : undefined);
  if (!item.key) {
    letter.append(gearIcon());
  }
  if (!item.icon) {
    return letter;
  }
  const img = el("img", "screen-icon");
  img.alt = "";
  img.addEventListener("error", () => img.replaceWith(letter));
  img.src = item.icon;
  return img;
}

// Settings opening or closing flies the scene on to it and back, and the arm swings round with it. Closing brings the
// panel back round on the arm, from behind where Settings stood
function turnMenu(step) {
  if (!orbTheme()) {
    return;
  }
  page.scene?.travel(step);
  turnArm(document.querySelector("#orb-screen .screen-arm"), true);
  if (step < 0) {
    turnPanels(null, document.querySelector("#orb-screen .screen-face"), true);
  }
}

function focusSelected() {
  const pill = orbTheme() ? selectedPill() : null;
  if (pill) {
    pill.focus({ preventScroll: true });
  }
}

// Keyboard focus goes back to what opened Settings: its pod in the Orb, the gear in the Standard theme
function focusOpener() {
  if (orbTheme()) {
    focusSelected();
  } else {
    $("gear").focus({ preventScroll: true });
  }
}

// A game, Settings, the people panel or the hub's message box is over the menu
function covered() {
  const people = page.host.people;
  const panel = page.settings.isOpen() || page.arranger.sheet.isOpen() || people.isOpen() || people.isAsking();
  return panel || Boolean(page.host.frame);
}

// The ring takes the arrow keys, the wheel and slides only while nothing covers it. A panel over it scrolls the usual
// way, and its keys stay its own
function ringFree() {
  return orbTheme() && !covered();
}

// Up and down, the scroll wheel, or a swipe move between the pills like a controller. A tap opens a game without
// the move sound.
function bindOrb() {
  document.addEventListener(
    "pointerdown",
    (event) => {
      page.touch = event.pointerType === "touch";
    },
    { capture: true },
  );
  // Runs before the pill's own listener, so the move that ends a hold also selects the pill under the mouse
  document.addEventListener(
    "pointermove",
    (event) => {
      if (event.pointerType !== "mouse") {
        return;
      }
      page.pointer = [event.clientX, event.clientY];
      const held = page.hoverHeld;
      if (held && Math.hypot(event.clientX - held[0], event.clientY - held[1]) >= HOVER_SLACK) {
        holdHover(null);
      }
    },
    { capture: true },
  );
  document.addEventListener("keydown", (event) => {
    page.touch = false;
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (!step || !ringFree()) {
      return;
    }
    event.preventDefault();
    holdHover(page.pointer);
    moveSelection(step);
  });
  window.addEventListener("resize", layoutOrb);
  // A tablet whose keyboard and trackpad come and go changes between the picker and the computer's ring
  TOUCH.addEventListener("change", render);
  LESS_MOTION.addEventListener("change", showScene);
  // Discord's buttons and the phone's notch (the safe area), and the header's font arriving, move the header and the
  // menu's edges without resizing the window. The header takes the top's room as padding, so its whole box is
  // watched; the menu takes the other sides' room as padding around what it holds. A frame later, like the other
  // observers here
  const edges = new ResizeObserver(() => requestAnimationFrame(layoutOrb));
  edges.observe(document.querySelector(".bar"), { box: "border-box" });
  edges.observe($("menu"));
  bindSwipe();
}

// The wheel and the arrow keys keep the selection until the mouse moves away from where it was, so a hand resting
// on the mouse can scroll the whole list. Meanwhile the pill under the mouse doesn't light up, only the selected one
function holdHover(at) {
  page.hoverHeld = at;
  document.body.classList.toggle("hover-held", Boolean(at));
}

// The ring's wheel and slides hold the page still, and a listener that may do that makes the browser wait for this
// script before every scroll. So they listen only while the Orb shows, and the Standard theme's list scrolls at once
function listenForRing(on) {
  const change = on ? "addEventListener" : "removeEventListener";
  document[change]("wheel", turnRing, { passive: false });
  document[change]("touchmove", holdStill, { passive: false });
}

function turnRing(event) {
  if (!ringFree()) {
    return;
  }
  event.preventDefault();
  holdHover([event.clientX, event.clientY]);
  // A mouse wheel moves one pill per notch; a touchpad's many small turns add up to the same
  page.wheel += event.deltaMode === WheelEvent.DOM_DELTA_LINE ? event.deltaY * 33 : event.deltaY;
  if (Math.abs(page.wheel) >= WHEEL_STEP) {
    const turn = page.carried ? turnRow : moveSelection;
    turn(Math.sign(page.wheel));
    page.wheel = 0;
  }
}

// Some phones still scroll or bounce the page under a finger, which would take the slide away from the ring, so a
// slide holds the page still itself
function holdStill(event) {
  if (page.swipe || page.carried) {
    event.preventDefault();
  }
}

// The screen's size and the header place the ring and the panel. Behind a game the scene is hidden and has no
// size, so the menu waits to be shown again, which places it
function layoutOrb() {
  if (orbTheme() && page.state && !page.host.frame) {
    measureRing();
    placePills();
    drawOrbWeb();
    fitScreenPeople();
  }
}

// A finger sliding up or down along the ring, or left and right across the screen, moves through the games. On a touch
// screen the ring is a picker the finger turns (turnPicker). A computer's touch screen keeps the computer's ring, where
// the selection follows the finger one pill per step, so sliding down or right moves to the next one
function bindSwipe() {
  document.addEventListener("pointerdown", (event) => {
    // A second finger joining in leaves the first one's slide alone
    if (!event.isPrimary) {
      return;
    }
    page.swallowClick = 0;
    const touch = ringFree() && event.pointerType === "touch";
    const [x, y, time] = [event.clientX, event.clientY, event.timeStamp];
    page.swipe = touch ? { id: event.pointerId, x, y, time, moves: [] } : null;
    // A finger landing on a turning picker holds it where it is
    if (touch && page.turning) {
      stopGlide();
    }
    // One on a game's handle carries the game (carry.js), from a ring at rest
    if (touch && event.target.closest(".grip")) {
      settleRing();
    }
  });
  document.addEventListener("pointermove", (event) => {
    const swipe = page.swipe;
    if (!swipe || event.pointerId !== swipe.id) {
      return;
    }
    const [dx, dy] = [event.clientX - swipe.x, event.clientY - swipe.y];
    // The first clear direction holds for the rest of the slide, so a thumb's curve doesn't switch it
    if (!swipe.axis && Math.hypot(dx, dy) >= SWIPE_START) {
      swipe.axis = Math.abs(dx) > Math.abs(dy) ? "x" : "y";
      if (picking()) {
        // The picker follows the finger from the distance that told a slide from a tap, so it doesn't jump by that
        // much. A fast slide's first move goes well past it, and the picker keeps the rest of that move
        const along = swipe.axis === "x" ? dx : dy;
        swipe[swipe.axis] += Math.sign(along) * Math.min(Math.abs(along), SWIPE_START);
        swipe.from = page.pick;
        // Where the finger was a moment ago, so a flick that is over in one more move still has a speed
        swipe.moves.push([swipe.time, page.pick]);
        startTurning();
      }
    }
    if (!swipe.axis) {
      swipe.time = event.timeStamp;
    }
    if (swipe.axis && picking()) {
      turnPicker(swipe, event);
    } else if (swipe.axis) {
      slideSteps(swipe, dx, dy);
    }
  });
  document.addEventListener("pointerup", (event) => letGo(event, true));
  document.addEventListener("pointercancel", (event) => letGo(event, false));
  // The tap that caught a turning picker opens nothing. Its click comes straight after the finger lifts, so a click
  // much later, like one from the keyboard, is never taken for it
  document.addEventListener(
    "click",
    (event) => {
      const caught = page.swallowClick > 0 && performance.now() - page.swallowClick < CAUGHT_CLICK_MS;
      page.swallowClick = 0;
      if (caught) {
        event.preventDefault();
        event.stopPropagation();
      }
    },
    { capture: true },
  );
  // A phone can hide the Activity mid-slide, and the finger's release then never arrives
  document.addEventListener("visibilitychange", () => {
    page.swipe = null;
    if (page.turning) {
      stopTurning();
    }
  });
  // iPhones draw a pressed button's :active look only on a page that listens for touches
  document.addEventListener("touchstart", () => {}, { passive: true });
}

// Every whole step counts and the rest carries over, so a fast slide that arrives in a few big moves goes as far as a
// slow one
function slideSteps(swipe, dx, dy) {
  const steps = Math.trunc({ x: dx, y: dy }[swipe.axis] / SWIPE_STEP);
  if (steps) {
    swipe[swipe.axis] += steps * SWIPE_STEP;
    // A slide sounds like the arrow keys, unlike a tap on a pill, which opens it with the select sound
    page.touch = false;
    moveSelection(steps);
  }
}

// The games follow the finger, so sliding up (or left) brings the next ones to the middle row, and past either end the
// picker stretches
function turnPicker(swipe, event) {
  const travel = swipe.axis === "y" ? event.clientY - swipe.y : event.clientX - swipe.x;
  const place = stretch(swipe.from - travel / page.ring.row, pillCount() - 1);
  swipe.moves.push([event.timeStamp, place]);
  turnTo(place);
}

// The finger lifts. A picker it turned keeps turning as fast as the finger flicked it and slows to rest on a whole
// game; one it only held comes to rest on the nearest game, and that tap opens nothing. A cancelled touch flicks
// nothing and sends no click
function letGo(event, lifted) {
  const swipe = page.swipe;
  if (!swipe || event.pointerId !== swipe.id) {
    return;
  }
  page.swipe = null;
  if (!page.turning) {
    return;
  }
  page.swallowClick = lifted && !swipe.axis ? performance.now() : 0;
  const velocity = swipe.axis && lifted ? speed(swipe.moves, event.timeStamp) : 0;
  const to = restingPlace(page.pick, velocity, pillCount() - 1, FLICK_SPEED / page.ring.row);
  const path = glide(page.pick, to, velocity);
  // A flicked picker has been still since the finger's last move, which came a moment before the lift. The glide
  // counts that moment as its own and makes it up at once, so the picker never stops and starts again under a flick
  const moved = swipe.moves[swipe.moves.length - 1];
  const since = velocity && moved ? clamp(event.timeStamp - moved[0], 0, RESTED_MS) : 0;
  const started = performance.now() - since;
  const frame = (time) => {
    turnTo(path.at(time - started));
    page.glide = time - started < path.duration ? requestAnimationFrame(frame) : null;
    if (!page.glide) {
      stopTurning();
    }
  };
  if (since) {
    turnTo(path.at(since));
  }
  page.glide = requestAnimationFrame(frame);
}

// While a finger or a glide turns the picker, the pills follow page.pick frame by frame, with no easing of their own
function startTurning() {
  stopGlide();
  page.turning = true;
  $("orb-list").classList.add("turning");
}

// The picker at a place, with the game nearest the middle row selected. Passing each game makes the sound of a move
function turnTo(place) {
  page.pick = place;
  const pills = [...document.querySelectorAll("#games .pill")];
  const nearest = pills[clamp(Math.round(place), 0, pills.length - 1)];
  if (nearest && nearest.dataset.key !== page.selected) {
    selectPill(nearest, false);
  } else {
    placePills();
  }
}

function stopGlide() {
  cancelAnimationFrame(page.glide);
  page.glide = null;
}

// The picker rests with the selected game in the middle row, and the pills ease between places again
function stopTurning() {
  stopGlide();
  page.turning = false;
  $("orb-list")?.classList.remove("turning");
  const pills = [...document.querySelectorAll("#games .pill")];
  page.pick = Math.max(0, pills.indexOf(selectedPill()));
  placePills();
}

function pillCount() {
  return document.querySelectorAll("#games .pill").length;
}

// A finger's press shows on the card, pod or button under it at once in the Orb, where nothing scrolls, and a moment
// later in the Standard list, where a finger landing may be starting a scroll. It goes as soon as the finger slides,
// and a quick tap's press stays for a moment. iPhones draw :active late or not at all, and can leave it stuck
function bindPress() {
  let press = null;
  const lift = () => {
    if (press) {
      clearTimeout(press.timer);
      press.node.classList.remove("pressed");
      press = null;
    }
  };
  const options = { capture: true };
  document.addEventListener(
    "pointerdown",
    (event) => {
      if (!event.isPrimary) {
        return;
      }
      lift();
      // A finger catching a turning picker presses nothing
      const node = event.pointerType === "touch" && !page.turning ? event.target.closest?.(PRESSABLE) : null;
      if (!node) {
        return;
      }
      const show = () => node.classList.add("pressed");
      press = { id: event.pointerId, node, x: event.clientX, y: event.clientY, timer: null };
      if (orbTheme()) {
        show();
      } else {
        press.timer = setTimeout(show, PRESS_WAIT_MS);
      }
    },
    options,
  );
  document.addEventListener(
    "pointermove",
    (event) => {
      const moved = press?.id === event.pointerId && Math.hypot(event.clientX - press.x, event.clientY - press.y);
      if (moved >= SWIPE_START) {
        lift();
      }
    },
    options,
  );
  document.addEventListener(
    "pointerup",
    (event) => {
      if (press?.id === event.pointerId) {
        const { node, timer } = press;
        press = null;
        clearTimeout(timer);
        node.classList.add("pressed");
        setTimeout(() => node.classList.remove("pressed"), PRESS_FLASH_MS);
      }
    },
    options,
  );
  document.addEventListener("pointercancel", lift, options);
  window.addEventListener("scroll", lift, { capture: true, passive: true });
  // A phone hiding the Activity, or the window losing focus, may keep the finger's release from ever arriving
  document.addEventListener("visibilitychange", lift);
  window.addEventListener("blur", lift);
}

// A phone running hot holds the Orb's background still (showScene), and a sign in the header says why when tapped
function heatChanged(state) {
  document.body.classList.toggle("hot", state >= HOT);
  showScene();
  // The sign takes room in the header, which the row of faces is fitted to
  page.hold.request();
}

function bindHeat() {
  const sign = $("hot");
  sign.append(icon(document, "hot"));
  sign.addEventListener("click", () => page.host.people.tell(HOT_NOTE));
}

// The included games are always installed, so an empty menu usually means games were turned off, or the player hid
// every one
function emptyState() {
  const box = el("div", "empty");
  if (page.state.games.length) {
    const arrange = el("button", "secondary", "Arrange your games");
    arrange.type = "button";
    arrange.addEventListener("click", (event) => page.arranger.opened(event));
    box.append(el("p", "", HID_ALL), arrange);
    return box;
  }
  box.append(el("p", "", "No games to play here yet."));
  if (page.state.tabs.includes("server")) {
    const help = "Turn games on in Settings, or install a game cog. Making your own? See DEVELOPERS.md in the ActivityHub cog.";
    box.append(el("p", "", help));
  }
  return box;
}

// ---------- Who's here ----------

function menuPeople() {
  return page.host.presence.view(null);
}

// A game, or the games of a folder
function gamesOf(key) {
  return page.folders.get(key)?.games.map((game) => game.key) ?? [key];
}

// The others in this window playing a game, or any game of a folder, where each one's line starts with the game
function playing(key) {
  const games = gamesOf(key);
  const people = menuPeople().filter((person) => !person.you && games.includes(person.game));
  if (!page.folders.has(key)) {
    return people;
  }
  return people.map((person) => ({ ...person, status: [person.gameName, person.status].filter(Boolean).join(": ") }));
}

function playingElsewhere(key) {
  return gamesOf(key).reduce((sum, game) => sum + (page.host.presence.elsewhere[game] || 0), 0);
}

const nameOf = (key) => page.folders.get(key)?.name ?? page.host.gameName(key);

function joinPerson(person) {
  page.host.join(person);
}

// What a person's row shows
function rowSignature(person) {
  return [person.id, person.name, person.avatar, statusText(person), Boolean(person.away)];
}

// Fills a box with the parts `build` makes, unless `shown` says it already has them. Lists come up to 4 times a
// second, mostly with new game data nobody sees, and drawing a list again reloads its pictures
function drawPeople(box, shown, build) {
  if (box.dataset.shown === shown) {
    return false;
  }
  // Keyboard focus on a button in the box goes back to that button, or to the box itself once that person has gone
  const focused = box !== document.activeElement && box.contains(document.activeElement) ? document.activeElement : null;
  box.dataset.shown = shown;
  box.replaceChildren(...build());
  if (focused) {
    const same = focused.dataset.join === undefined ? `.${focused.classList[0]}` : `[data-join="${CSS.escape(focused.dataset.join)}"]`;
    (box.querySelector(same) || box).focus();
  }
  return true;
}

// A game covers the menu but shares its page, so redrawing and measuring the hidden lists would stall the game's
// frames. Closing the game draws the menu again, lists included (gameClosed)
function peopleChanged() {
  if (!page.state || page.host.frame) {
    return;
  }
  updateBubbles();
  page.hold.request();
}

// The lists drawn again from the newest people. Buttons in them wait for a press to end first (page.hold)
function redrawPeople() {
  renderPeopleRow();
  const boxes = document.querySelectorAll("#orb-screen .screen-face:not(.leaving) .screen-people");
  if ([...boxes].map(fillScreenPeople).includes(true)) {
    fitScreenPeople();
  }
  if (page.hoverKey) {
    showHover(page.hoverKey);
  }
}

// The count on each card's corner (an Orb pod's, in that theme), changed in place so nothing else redraws
function updateBubbles() {
  let moved = false;
  for (const card of document.querySelectorAll("#games .card[data-key]")) {
    const key = card.dataset.key;
    const count = playing(key).length;
    const holder = card.querySelector(".pod") || card;
    let bubble = holder.querySelector(".bubble");
    // A title runs clear of the bubble in the layouts where it reaches that far, which changes the room for its
    // currency line
    moved = moved || card.classList.contains("has-bubble") !== count > 0;
    card.classList.toggle("has-bubble", count > 0);
    if (!count) {
      bubble?.remove();
      page.counts.delete(key);
      continue;
    }
    if (!bubble) {
      bubble = el("span", "bubble");
      bubble.addEventListener("click", (event) => bubbleTapped(event, key));
      holder.append(bubble);
    }
    if ((page.counts.get(key) || 0) < count) {
      // Restarting the pop needs a reflow between taking the class off and putting it back
      bubble.classList.remove("pop");
      void bubble.offsetWidth;
      bubble.classList.add("pop");
    }
    page.counts.set(key, count);
    bubble.textContent = count > 9 ? "9+" : String(count);
    bubble.setAttribute("aria-label", `${count} playing ${nameOf(key)}`);
  }
  if (moved) {
    fitCurrencyLines();
  }
}

// Whether the Orb screen is showing this game's players right now. It has no room for them on a small screen
function screenListsPlayers(key) {
  const box = document.querySelector(`#orb-screen .screen-face:not(.leaving) .screen-people[data-key="${CSS.escape(key)}"]`);
  return Boolean(box && box.getClientRects().length);
}

// The bubble shows the list instead of opening the game. Where the Orb screen lists the selected game's players, a
// tap there only selects the pod
function bubbleTapped(event, key) {
  event.preventDefault();
  event.stopPropagation();
  const card = event.currentTarget.closest(".card");
  if (orbTheme()) {
    // Selecting turns a picker's pod to the middle row, which would leave a list opened beside it behind, so on an
    // upright phone, whose panel lists no players, the tap only opens the list
    if (!picking() || !UPRIGHT.matches) {
      pointAt(card);
    }
    if (screenListsPlayers(key)) {
      return;
    }
  }
  if (page.hoverKey === key) {
    hideHover();
  } else {
    showHover(key, card);
  }
}

function bindHover() {
  const games = $("games");
  const box = $("hover-people");
  games.addEventListener("pointerover", (event) => {
    const card = event.target.closest(".card[data-key]");
    if (event.pointerType === "mouse" && card && !orbTheme()) {
      hoverSoon(card);
    }
  });
  games.addEventListener("pointerout", (event) => {
    const card = event.target.closest(".card[data-key]");
    if (event.pointerType === "mouse" && card && !card.contains(event.relatedTarget) && !box.contains(event.relatedTarget)) {
      hoverLeft();
    }
  });
  games.addEventListener("focusin", (event) => {
    const card = event.target.closest(".card[data-key]");
    if (card && !orbTheme()) {
      hoverSoon(card);
    }
  });
  games.addEventListener("focusout", (event) => {
    if (!box.contains(event.relatedTarget)) {
      hoverLeft();
    }
  });
  // Only a mouse leaves a list by moving away: a finger lifted from it, after a scroll, has not gone anywhere
  box.addEventListener("pointerenter", (event) => {
    if (event.pointerType === "mouse") {
      clearTimeout(page.hoverTimer);
    }
  });
  box.addEventListener("pointerleave", (event) => {
    if (event.pointerType === "mouse") {
      hoverLeft();
    }
  });
  // The list follows the last card in the page, so Tab goes from that card into its Join buttons. A timer from the
  // card that focus just left would otherwise swap or close the list under the keyboard, and the list closes when
  // focus leaves it for anything but a card
  box.addEventListener("focusin", () => clearTimeout(page.hoverTimer));
  box.addEventListener("focusout", (event) => {
    if (!box.contains(event.relatedTarget)) {
      hoverLeft();
    }
  });
  // A long list scrolls, so the Orb's wheel and swipe, which move its selection, leave presses and turns in it alone
  box.addEventListener("pointerdown", (event) => event.stopPropagation());
  box.addEventListener("wheel", (event) => event.stopPropagation(), { passive: true });
  // The header row is fitted to the width of the name, the name's font arrives after the first draw, and the window
  // changes size
  window.addEventListener("resize", () => page.hold.request());
  document.fonts?.addEventListener("loadingdone", () => page.hold.request());
  document.addEventListener("pointerdown", (event) => {
    if (page.hoverKey && !box.contains(event.target) && !event.target.closest(".bubble")) {
      hideHover();
    }
  });
  // The list is placed on the screen, so when the page scrolls (a long Standard menu) it moves with its card instead
  // of staying behind
  window.addEventListener(
    "scroll",
    () => {
      if (page.hoverKey) {
        showHover(page.hoverKey);
      }
    },
    { passive: true },
  );
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      hideHover();
    }
  });
}

// While arranging, a card under the mouse or the keyboard is there to be moved
function hoverSoon(card) {
  clearTimeout(page.hoverTimer);
  if (page.hoverKey !== card.dataset.key && !page.arranger.isOpen()) {
    page.hoverTimer = setTimeout(() => showHover(card.dataset.key, card), HOVER_MS);
  }
}

// A moment to move onto the list, so its Join buttons can be reached
function hoverLeft() {
  clearTimeout(page.hoverTimer);
  page.hoverTimer = setTimeout(hideHover, HOVER_LEAVE_MS);
}

function peopleList(people) {
  const list = el("ul", "hub-people-list");
  list.append(...people.map((person) => personRow(document, person, joinPerson)));
  return list;
}

function hoverParts(people, elsewhere) {
  const parts = [];
  if (people.length) {
    parts.push(peopleList(people));
  }
  if (elsewhere) {
    parts.push(el("p", "hover-elsewhere", elsewhereLine(elsewhere)));
  }
  return parts;
}

function showHover(key, card = document.querySelector(`#games .card[data-key="${CSS.escape(key)}"]`)) {
  const people = playing(key);
  const elsewhere = playingElsewhere(key);
  if (!card || (!people.length && !elsewhere)) {
    hideHover();
    return;
  }
  const box = $("hover-people");
  drawPeople(box, JSON.stringify([key, people.map(rowSignature), elsewhere]), () => hoverParts(people, elsewhere));
  box.setAttribute("aria-label", `Playing ${nameOf(key)}`);
  box.hidden = false;
  page.hoverKey = key;
  placeHover(box, card);
}

// Under the card, or above it when there is no room below. The list is never taller than the screen: with more
// players than fit it scrolls, so the last Join stays reachable. It keeps clear of the notch and Discord's buttons
// on every side
function placeHover(box, card) {
  const safe = getComputedStyle(page.host.safeArea);
  const low = EDGE + parseFloat(safe.paddingTop);
  const high = window.innerHeight - EDGE - parseFloat(safe.paddingBottom);
  const left = EDGE + parseFloat(safe.paddingLeft);
  const right = window.innerWidth - EDGE - parseFloat(safe.paddingRight);
  box.style.maxHeight = `${Math.max(0, high - low)}px`;
  box.style.maxWidth = `${Math.max(0, right - left)}px`;
  const height = box.offsetHeight;
  const at = card.getBoundingClientRect();
  const below = at.bottom + 6;
  const top = below + height > high ? at.top - height - 6 : below;
  box.style.left = `${clamp(at.left, left, Math.max(left, right - box.offsetWidth))}px`;
  box.style.top = `${clamp(top, low, Math.max(low, high - height))}px`;
}

function hideHover() {
  clearTimeout(page.hoverTimer);
  const box = $("hover-people");
  const key = page.hoverKey;
  const hadFocus = !box.hidden && box.contains(document.activeElement);
  page.hoverKey = null;
  box.hidden = true;
  // Focus in a list that goes (Escape, or its last player leaving) goes back to its card, or the browser would drop
  // it to the page and a keyboard player would start over
  const card = hadFocus && key ? document.querySelector(`#games .card[data-key="${CSS.escape(key)}"]`) : null;
  if (card) {
    card.focus({ preventScroll: true });
    // Focus on a card shows its list after a moment, and this one was just put away
    clearTimeout(page.hoverTimer);
  }
}

// A currency line cut short shows whole while the mouse is on it or the keyboard is on its card. A tap or a click
// never shows it, since those open the game
function bindCurrencyTip() {
  const games = $("games");
  games.addEventListener("pointerover", (event) => {
    const badge = event.target.closest(".economy");
    if (event.pointerType === "mouse" && badge) {
      showCurrencyTip(badge);
    } else {
      hideCurrencyTip();
    }
  });
  games.addEventListener("pointerout", (event) => {
    if (!event.relatedTarget?.closest?.(".economy")) {
      hideCurrencyTip();
    }
  });
  games.addEventListener("focusin", (event) => {
    const card = event.target.closest(".card[data-key]");
    const badge = card?.querySelector(".economy");
    if (badge && !orbTheme() && card.matches(":focus-visible")) {
      showCurrencyTip(badge);
    }
  });
  games.addEventListener("focusout", hideCurrencyTip);
  games.addEventListener("click", hideCurrencyTip);
  window.addEventListener("scroll", hideCurrencyTip, { passive: true });
  window.addEventListener("resize", hideCurrencyTip);
}

// Just above the badge, which keeps the card's own words, its bubble and its players' list below clear. Below the
// badge when there is no room above, and never past the notch or Discord's buttons
function showCurrencyTip(badge) {
  const words = badge.querySelector(".economy-text");
  if (!words || (!badge.classList.contains("coin-only") && words.scrollWidth <= words.clientWidth)) {
    hideCurrencyTip();
    return;
  }
  const tip = $("currency-tip");
  const coin = el("span", "coin");
  tip.replaceChildren(coin, el("span", "", words.textContent));
  tip.hidden = false;
  const safe = getComputedStyle(page.host.safeArea);
  const low = EDGE + parseFloat(safe.paddingTop);
  const left = EDGE + parseFloat(safe.paddingLeft);
  const right = window.innerWidth - EDGE - parseFloat(safe.paddingRight);
  tip.style.maxWidth = `${Math.max(0, right - left)}px`;
  const at = badge.getBoundingClientRect();
  const above = at.top - tip.offsetHeight - 4;
  tip.style.left = `${clamp(at.left, left, Math.max(left, right - tip.offsetWidth))}px`;
  tip.style.top = `${above >= low ? above : at.bottom + 4}px`;
}

function hideCurrencyTip() {
  $("currency-tip").hidden = true;
}

// How wide the header row's button is with this many faces. With none it is only the count
function stackWidth(faces, others) {
  if (!faces) {
    return COUNT_ONLY;
  }
  return STACK_PAD + FACE_FIRST + (faces - 1) * FACE_NEXT + (others > faces ? FACE_MORE : 0);
}

// How many faces the header row has room for, possibly none (then it is only the count). The row never shrinks and
// the server's name does, with an ellipsis, so this is the one place that decides how they share the line: the name
// keeps NAME_KEEP_EM of its text (all of it when it is shorter) and the row takes the rest
function faceCount(others) {
  const bar = document.querySelector(".bar");
  const who = document.querySelector(".who");
  const name = $("who-name");
  const barStyle = getComputedStyle(bar);
  const whoStyle = getComputedStyle(who);
  const inside = bar.clientWidth - parseFloat(barStyle.paddingLeft) - parseFloat(barStyle.paddingRight);
  // A menu that isn't showing has no width to fit to
  if (inside <= 0) {
    return Math.min(others, ROW_MAX);
  }
  // The buttons and the hot phone sign take no room while hidden, and the Orb has no gear (Settings is a pod there)
  const spacing = parseFloat(barStyle.columnGap);
  const width = (node) => (node.offsetWidth ? node.offsetWidth + spacing : 0);
  const buttons = [$("gear"), $("hot"), $("arrange"), document.querySelector(".arrange-head")];
  const beside = buttons.reduce((sum, node) => sum + width(node), 0);
  const share = whoStyle.maxWidth.endsWith("%") ? (inside * parseFloat(whoStyle.maxWidth)) / 100 : Infinity;
  const gap = parseFloat(whoStyle.columnGap);
  // What the name and the row share: the badge and the gap after it come first, then the gap and margin before the row
  const room = Math.min(inside - beside, share) - who.querySelector(".badge").offsetWidth - 2 * gap;
  // The Orb's name has padding for its glow and the margins to cancel it, so its text is what it takes of the line
  const nameStyle = getComputedStyle(name);
  const margins = parseFloat(nameStyle.marginLeft) + parseFloat(nameStyle.marginRight);
  const keep = Math.min(name.scrollWidth + margins, NAME_KEEP_EM * parseFloat(nameStyle.fontSize));
  const rowRoom = room - keep - parseFloat(getComputedStyle($("people-row")).marginLeft) - FIT_SLACK;
  for (let faces = Math.min(others, ROW_MAX); faces > 0; faces -= 1) {
    if (stackWidth(faces, others) <= rowRoom) {
      return faces;
    }
  }
  // Not even one face fits: the count, unless that is wider than one face would be
  return stackWidth(1, others) <= COUNT_ONLY ? 1 : 0;
}

// Everyone else in the window next to the server's name, or an invite when nobody else is here. Without the menu
// link there is no list at all, and the row goes away with it
function renderPeopleRow() {
  const row = $("people-row");
  if (page.host.browser) {
    renderBrowserRow(row);
    return;
  }
  const people = menuPeople();
  if (!page.host.inDiscord || !page.host.login || !people.length) {
    row.hidden = true;
    return;
  }
  const others = people.filter((person) => !person.you);
  const faces = others.slice(0, others.length ? faceCount(others.length) : 0);
  const compact = window.innerWidth < COMPACT_WIDTH;
  // The status lines only show in the faces' tooltips, so they are set in place and don't count as a new row
  const shown = JSON.stringify([
    others.length,
    compact,
    faces.map((person) => [
      person.id,
      person.name,
      person.avatar,
      Boolean(person.away),
      person.game,
      page.host.gameName(person.game),
      page.host.gameIcon(person.game),
    ]),
  ]);
  drawPeople(row, shown, () => [others.length ? peopleStack(others, faces) : invitePill(compact)]);
  row.querySelectorAll(".face").forEach((face, i) => {
    face.title = `${faces[i].name}: ${statusText(faces[i])}`;
  });
  row.hidden = false;
}

// A normal web browser has no Discord window with people in it. Its player gets the way to another server there, and
// the way out
function renderBrowserRow(row) {
  const { login, servers } = page.host;
  row.hidden = !servers;
  if (!servers) {
    return;
  }
  const compact = window.innerWidth < COMPACT_WIDTH;
  drawPeople(row, `browser ${compact}`, () => [
    ...(login && servers.length > 1 ? [headerPill("servers", "Switch server", pickServer, compact)] : []),
    headerPill("leave", "Log out", logOut, compact),
  ]);
}

function invitePill(compact) {
  return headerPill("invite", "Invite friends", () => page.host.invite(), compact);
}

// A phone's header has no room for the words, so the pill is only its icon
function headerPill(name, label, pressed, compact) {
  const pill = el("button", "invite-pill");
  pill.type = "button";
  if (compact) {
    pill.classList.add("compact");
    pill.append(icon(document, name));
    pill.title = label;
    pill.setAttribute("aria-label", label);
  } else {
    pill.textContent = label;
  }
  pill.addEventListener("click", pressed);
  return pill;
}

function peopleStack(others, faces) {
  const open = el("button", "people-stack");
  open.type = "button";
  open.setAttribute("aria-label", `Who's here: ${others.length} ${others.length === 1 ? "other" : "others"}`);
  if (!faces.length) {
    // No room for a face: the people icon and how many
    open.classList.add("count-only");
    open.append(icon(document, "people"), el("span", "more", String(others.length)));
  } else {
    open.append(...faces.map(headerFace));
    if (others.length > faces.length) {
      open.append(el("span", "more", `+${others.length - faces.length}`));
    }
  }
  open.addEventListener("click", () => page.host.people.open());
  return open;
}

// The game's first letter, for a game without a picture or whose picture won't load, as on its card
function letterBadge(game) {
  return el("span", "game-badge letter", initial(page.host.gameName(game)));
}

// A face with a small badge for the game they're in
function headerFace(person) {
  const face = el("span", "face");
  face.append(avatar(document, person));
  if (!person.game) {
    return face;
  }
  const picture = page.host.gameIcon(person.game);
  if (picture) {
    const badge = el("img", "game-badge");
    badge.alt = "";
    badge.addEventListener("error", () => badge.replaceWith(letterBadge(person.game)));
    badge.src = picture;
    face.append(badge);
  } else {
    face.append(letterBadge(person.game));
  }
  return face;
}

function screenParts(people, elsewhere) {
  const parts = [];
  if (people.length) {
    parts.push(el("p", "screen-people-title", "Playing now"), peopleList(people.slice(0, SCREEN_MAX)));
    if (people.length > SCREEN_MAX) {
      parts.push(el("p", "screen-more", `and ${people.length - SCREEN_MAX} more`));
    }
  }
  if (elsewhere) {
    parts.push(el("p", "hover-elsewhere", elsewhereLine(elsewhere)));
  }
  return parts;
}

// The Orb screen's "Playing now" for the game it shows
function fillScreenPeople(box) {
  const people = playing(box.dataset.key);
  const elsewhere = playingElsewhere(box.dataset.key);
  const shown = JSON.stringify([people.slice(0, SCREEN_MAX).map(rowSignature), people.length, elsewhere]);
  const drew = drawPeople(box, shown, () => screenParts(people, elsewhere));
  box.hidden = !people.length && !elsewhere;
  return drew;
}

// The screen lists its players only while the panel still fits between the header and the bottom edge. A window too
// short for that leaves the list out, and the pod's bubble opens the hover list instead (screenListsPlayers). The list
// goes back in first, so the measure is of the panel as it would be; both happen before the browser draws, so nothing
// flickers
function fitScreenPeople() {
  const screen = document.getElementById("orb-screen");
  if (!screen || !orbTheme() || page.host.frame) {
    return;
  }
  screen.classList.remove("no-room");
  // A panel without a players' list (Settings, nobody playing, or an upright phone, whose panel never shows one) has
  // nothing to fit, so a swipe through the games measures nothing
  const people = screen.querySelector(".screen-face:not(.leaving) .screen-people");
  if (!people || people.hidden || UPRIGHT.matches) {
    return;
  }
  const panel = screen.getBoundingClientRect();
  if (!panel.height) {
    return;
  }
  const bottom = window.innerHeight - parseFloat(getComputedStyle($("menu")).paddingBottom) - EDGE;
  const top = document.querySelector(".bar").getBoundingClientRect().bottom;
  screen.classList.toggle("no-room", panel.bottom > bottom || panel.top < top);
}

start();
