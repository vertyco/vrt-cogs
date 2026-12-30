// The arranging mode: players put the menu in an order of their own, make folders and hide games, as on a phone's home
// screen. A game or a folder can be dragged (carry.js), moved with the keyboard, or moved with the buttons in the bar
// at the bottom, and a sheet fills a folder (foldersheet.js). Every change saves at once, and Undo takes it back.
// home.js knows what an arrangement is, menu.js draws it.
import { Carry } from "./carry.js";
import { $, clamp, el, option } from "./dom.js";
import { FolderSheet } from "./foldersheet.js";
import {
  FOLDER_NAME_MAX,
  folderKey,
  folderOf,
  hideGame,
  makeFolder,
  newId,
  openUp,
  place,
  renameFolder,
  shownItems,
} from "./home.js";
import { icon } from "./people.js";
import { askBot } from "./settings.js";

const HINT = "a game to hide it or put it in a folder. Drag its dots to move it.";
const KEY_HINT = "Space picks up a game, the arrow keys move it, and Space puts it down.";
const NOTHING = { order: [], folders: [], hidden: [] };
const MOVES = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 };
// The choice in the bar's list of folders that makes a new one. A folder's key has a colon
const NEW = "new";
const TOUCH = window.matchMedia("(pointer: coarse)");
// Where the bar's list of folders is too narrow for "Add to folder"
const NARROW = window.matchMedia("(max-width: 360px), (max-height: 340px)");

const same = (one, other) => JSON.stringify(one) === JSON.stringify(other);
const count = (games) => `${games.length} ${games.length === 1 ? "game" : "games"}`;

export class Arranger {
  // `menu` is what this needs from the menu around it: host and sounds, state() for what the bot last sent, show(on)
  // for the mode's own header and bar, draw() to show the arrangement as it is now, inOrb() for the theme, folder()
  // and openFolder(key or null), selected() and select(key) for the Orb's selection, ring for carry.js, picture(game)
  // for its icon, refresh() for the newest from the bot, sessionExpired(), ready() when a player is there to arrange,
  // covered() while something is over the menu, and tell(text or null) for a notice above the menu
  constructor(menu) {
    this.menu = menu;
    this.on = false;
    // The game or folder the bar's buttons act on in the Standard theme. In the Orb it is the selected pod
    this.chosen = null;
    // The game or folder in hand, and what is under it that would take it in
    this.hand = null;
    this.byKeys = false;
    this.taking = null;
    // What letting go would change. It shows on screen, and isn't part of the arrangement yet
    this.preview = null;
    // What the bar says until the player goes on, and the game it says it about
    this.told = null;
    this.toldAt = null;
    // Whether a folder just made by dragging still waits for its name
    this.unnamed = false;
    // The changes the bot doesn't have yet, each a function from one arrangement to the next, and the arrangements
    // before each change for Undo
    this.unsaved = [];
    this.past = [];
    this.saving = false;
    this.problem = null;
    this.carry = new Carry(this, menu.ring);
    this.sheet = new FolderSheet(this);
    // What had the keyboard's focus before the sheet
    this.opener = null;
    this.bindBar();
    $("games").addEventListener("click", (event) => this.clicked(event), { capture: true });
    $("games").addEventListener("contextmenu", (event) => this.rightClicked(event));
    document.addEventListener("keydown", (event) => this.keyed(event), { capture: true });
  }

  bindBar() {
    const press = (id, name, act) => {
      if (name) {
        $(id).append(icon(document, name));
      }
      $(id).addEventListener("click", act);
    };
    press("arrange", "arrange", (event) => this.opened(event));
    press("new-folder", "newFolder", () => this.openSheet());
    press("arrange-undo", "undo", () => this.undo());
    press("arrange-reset", null, () => this.reset());
    press("arrange-done", null, () => this.leave());
    press("move-earlier", "up", () => this.step(this.key(), -1, true));
    press("move-later", "down", () => this.step(this.key(), 1, true));
    press("hide-game", "shown", () => this.toggleHidden(this.key()));
    press("edit-games", "pick", () => this.openSheet(this.key()));
    press("open-folder", null, () => this.menu.openFolder(this.key()));
    press("save-again", null, () => this.save());
    $("hide-game").append(icon(document, "hidden"));
    $("name-box").append(icon(document, "pencil"));
    this.bindFolders($("folder-pick"));
    const name = $("folder-name");
    name.maxLength = FOLDER_NAME_MAX;
    name.addEventListener("change", () => this.rename(name.dataset.key, name.value));
    name.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        // Focus goes back to the folder, which the same press would then open
        event.preventDefault();
        name.blur();
        this.card(this.key())?.focus({ preventScroll: true });
      }
    });
    // The Orb's ring takes the arrow keys, but not from the bar's fields
    $("tools").addEventListener("keydown", (event) => {
      if (event.target.matches("input, select")) {
        event.stopPropagation();
      }
    });
    // Going from card to card chooses each, as moving along the Orb's ring does
    $("games").addEventListener("focusin", (event) => {
      const card = event.target.closest(".card[data-key]");
      if (card && this.on && !this.hand && !this.inOrb()) {
        this.choose(card.dataset.key);
      }
    });
  }

  // On a computer the arrow keys and letters go through a closed list one choice at a time, so what they stop at counts
  // once the player presses Enter or leaves the list
  bindFolders(list) {
    this.passing = false;
    const pick = () => {
      this.passing = false;
      const item = this.on && this.find(this.key());
      if (item && !item.games && list.value !== (folderOf(this.home, item.key) ?? "")) {
        this.pickFolder(item.key, list.value);
      }
    };
    list.addEventListener("pointerdown", () => (this.passing = false));
    list.addEventListener("keydown", (event) => {
      this.passing = event.key !== " " && !event.altKey;
      if (event.key === "Enter") {
        // Focus goes on to a game, which the same press would then open
        event.preventDefault();
        pick();
      }
    });
    list.addEventListener("change", () => this.passing || pick());
    list.addEventListener("blur", pick);
  }

  // ---------- The arrangement ----------

  get games() {
    return this.menu.state().games;
  }

  // The arrangement on this device: what the bot has, with the changes still on their way to it
  get home() {
    return this.unsaved.reduce((home, edit) => edit(home), this.menu.state().home);
  }

  // The same with what is in hand where letting go would put it
  get shown() {
    return this.preview ? this.preview(this.home) : this.home;
  }

  items() {
    return shownItems(this.games, this.shown, this.on);
  }

  // The list a game or folder stands in, and the key of the open folder that is, or null for the menu itself
  around(key) {
    const items = this.items();
    const folder = items.find((item) => item.key === this.menu.folder());
    const inside = folder?.games.some((game) => game.key === key);
    return inside ? { list: folder.games, into: folder.key } : { list: items, into: null };
  }

  find(key) {
    return this.around(key).list.find((item) => item.key === key);
  }

  // The change that puts a game or folder at a place in the list it stands in
  moveTo(key, index) {
    const { list, into } = this.around(key);
    const before = list.filter((item) => item.key !== key)[index]?.key ?? null;
    const { games } = this;
    return (home) => place(games, home, key, before, into);
  }

  // The change that takes a game out of its folder, to the place after the folder
  outOf(key, folder) {
    const items = shownItems(this.games, this.home, true);
    const after = items[items.findIndex((item) => item.key === folder) + 1]?.key ?? null;
    const { games } = this;
    return (home) => place(games, home, key, after);
  }

  // Makes a change, shows it and saves it. False when it changes nothing
  change(edit) {
    const before = this.home;
    if (same(edit(before), before)) {
      this.menu.draw();
      return false;
    }
    this.past.push(before);
    this.unsaved.push(edit);
    this.told = null;
    this.menu.draw();
    this.save();
    return true;
  }

  // Undo takes back what was done on this device. Put on top of a change from another one, it does nothing
  undo() {
    if (!this.past.length) {
      return;
    }
    this.putDown(true);
    const [before, now] = [this.past.pop(), this.home];
    this.unsaved.push((home) => (same(home, now) ? before : home));
    this.told = null;
    this.menu.draw();
    this.save();
  }

  reset() {
    this.putDown(false);
    if (this.change(() => NOTHING)) {
      this.say("Every game is back, from A to Z. Undo brings your menu back.");
      this.reveal(this.key());
    }
  }

  // One request at a time, and what changes meanwhile goes with the next. The bot takes an arrangement only when it was
  // made from the one it has. If another of the player's devices saved in between, the bot sends that one, and the
  // changes made here go on top of it
  async save() {
    if (this.saving) {
      return;
    }
    this.saving = true;
    this.problem = null;
    try {
      while (this.unsaved.length) {
        const [sent, { home }] = [this.unsaved.length, this];
        const reply = await askBot(this.menu.host, "/hub/api/home", { was: this.menu.state().home, home });
        const before = this.shown;
        this.menu.state().home = reply.home;
        // The bot also has it when it got the last request and only its answer was lost
        if (reply.saved || same(reply.home, home)) {
          this.unsaved.splice(0, sent);
        } else {
          this.past = [];
          this.told = "You changed this on another device too. Both changes are in now.";
        }
        if (!same(this.shown, before)) {
          this.menu.draw();
        }
      }
      this.menu.tell(null);
    } catch (e) {
      console.error(e);
      this.failed(e);
    } finally {
      this.saving = false;
      this.drawBar();
    }
  }

  // The changes stay on screen, and go to the bot with the next one or with the bar's button
  failed(e) {
    if (e.status === 401) {
      this.unsaved = [];
      this.close();
      this.menu.sessionExpired();
      return;
    }
    this.problem = `Couldn't save: ${e.message}`;
    this.warn();
  }

  // Outside the mode there is no bar to say that something isn't saved
  warn() {
    if (this.problem && !this.on) {
      this.menu.tell(`${this.problem} Your change is kept here. Arrange your games again to save it.`);
    }
  }

  // The bot's newest arrangement, unless something here is newer or in hand
  refresh(home) {
    if (!this.unsaved.length && !this.hand && !same(home, this.menu.state().home)) {
      this.menu.state().home = home;
      this.past = [];
      this.menu.draw();
    }
  }

  // ---------- In and out ----------

  isOpen() {
    return this.on;
  }

  inOrb() {
    return this.menu.inOrb();
  }

  open() {
    if (this.on || !this.menu.ready()) {
      return;
    }
    this.on = true;
    this.past = [];
    this.choose(null);
    this.told = null;
    this.carry.listen(true);
    this.menu.show(true);
    this.menu.draw();
    this.menu.refresh();
    this.save();
  }

  close() {
    if (!this.on) {
      return;
    }
    // A name still being typed counts
    $("folder-name").blur();
    this.sheet.close();
    this.carry.end(false);
    this.putDown(false);
    this.on = false;
    this.carry.listen(false);
    this.menu.show(false);
    this.menu.draw();
    this.warn();
  }

  // By a button, which then goes away, so from the keyboard focus goes on to a game
  opened(event) {
    this.open();
    if (this.on && event.detail === 0) {
      this.stop()?.focus({ preventScroll: true });
      this.say(TOUCH.matches ? this.hint() : KEY_HINT);
    }
  }

  hint() {
    return `${TOUCH.matches ? "Tap" : "Click"} ${HINT}`;
  }

  // Focus on a game stays there. The Done button goes away
  leave() {
    const onGame = $("games").contains(document.activeElement);
    this.putDown(true);
    this.close();
    if (!onGame) {
      (this.inOrb() ? this.card(this.menu.selected()) : $("arrange"))?.focus({ preventScroll: true });
    }
  }

  // ---------- Choosing ----------

  // What the bar's buttons act on. In an open folder with no game chosen in it, that is the folder
  key() {
    const folder = this.menu.folder();
    const key = this.inOrb() ? this.menu.selected() : this.chosen;
    const here = folder ? this.around(key).into === folder : this.find(key);
    return here ? key : folder;
  }

  choose(key) {
    this.chosen = key;
    if (key && this.inOrb()) {
      this.menu.select(key);
    }
    this.mark();
    this.drawBar();
  }

  card(key) {
    return key && $("games").querySelector(`.card[data-key="${CSS.escape(key)}"]`);
  }

  // The card that Tab stops at, on its way to the bar. The arrow keys go from card to card
  stop() {
    const [cards, key] = [this.cards(), this.key()];
    return cards.find((card) => card.dataset.key === key) ?? cards[0];
  }

  // The Orb's ring selected another pod (menu.js)
  selected() {
    if (this.on) {
      // A line about another game is over
      if (this.key() !== this.toldAt) {
        this.told = null;
      }
      this.mark();
      this.drawBar();
    }
  }

  // While arranging nothing in the menu opens a game: a tap chooses it, and a tap on a folder opens the folder
  clicked(event) {
    const item = event.target.closest("[data-key]");
    if (this.carry.justDropped() || (this.on && item)) {
      event.preventDefault();
      event.stopPropagation();
    }
    if (!this.on || !item || this.carry.justDropped()) {
      return;
    }
    const { key } = item.dataset;
    if (this.hand) {
      this.putDown(true);
    } else if (!item.classList.contains("card")) {
      this.menu.openFolder(null);
    } else if (this.find(key).games) {
      this.menu.openFolder(key);
    } else {
      this.told = null;
      this.choose(key);
      this.reveal(key);
    }
  }

  // Scrolls a game out from behind the bar. The Orb's ring turns to it by itself. A card gliding to its new place
  // scrolls once it is there: until then the browser takes it to be where the glide shows it
  async reveal(key) {
    const card = !this.inOrb() && this.card(key);
    if (card) {
      await Promise.allSettled(card.getAnimations().map((glide) => glide.finished));
      if (!this.carry.held) {
        card.scrollIntoView({ block: "nearest" });
      }
    }
  }

  // A right click on a game, or the keyboard's menu key, starts arranging with that one. A finger's long press sends the
  // same event, and by then it has the game in hand
  rightClicked(event) {
    const card = event.target.closest(".card[data-key]");
    if (!card || this.carry.press || (!this.on && !this.menu.ready())) {
      return;
    }
    event.preventDefault();
    this.menu.sounds.play("select");
    this.open();
    this.told = null;
    this.choose(card.dataset.key);
  }

  // ---------- In hand: the finger or the mouse (carry.js) ----------

  canLift(mouse) {
    return this.on || (!mouse && this.menu.ready());
  }

  lift(key) {
    this.open();
    this.putDown(true);
    this.hand = key;
    this.byKeys = false;
    this.choose(key);
    this.menu.sounds.play("select");
    return this.card(key);
  }

  // What is under the game in hand: `index`, the place the others leave open for it, and over the middle of another
  // game or a folder, `take`, the one that would take it in, and `drop`, its place, for a game let go of before that
  // shows. Until the game in hand is past the one it is over, that one stays where it is
  goal(key, { index, side, middle, out }) {
    if (out) {
      return { out };
    }
    const { list, into } = this.around(key);
    const from = list.findIndex((item) => item.key === key);
    const over = clamp(index, 0, list.length - 1);
    if (over === from) {
      return { index: over };
    }
    const beside = over > from ? over - 1 : over + 1;
    if (middle && into === null && !this.find(key).games) {
      return { index: beside, drop: over, take: list[over].key };
    }
    return { index: side === Math.sign(over - from) ? over : beside };
  }

  makeRoom(key, index) {
    const from = this.around(key).list.findIndex((item) => item.key === key);
    if (from === index) {
      return;
    }
    this.preview = this.moveTo(key, index);
    this.menu.sounds.move(index - from);
    this.menu.draw();
  }

  offer(key, taking) {
    this.taking = taking;
    this.mark();
    const into = taking && this.find(taking);
    if (into) {
      this.menu.sounds.play("select");
      this.say(into.games ? `Let go to put it in ${into.name}.` : `Let go to make a folder with ${into.name}.`);
    } else {
      this.say(null);
    }
  }

  // Held outside its open folder for a moment, the game leaves it: the folder closes, and the menu makes room
  leaveFolder(key) {
    const folder = this.menu.folder();
    if (folder) {
      this.preview = this.outOf(key, folder);
      this.menu.openFolder(null);
    }
  }

  // Returns the card the game in hand glides to, and whether it goes into that one. Without a goal it goes back
  drop(key, goal, taking) {
    if (taking) {
      this.preview = null;
      this.giveTo(key, taking);
    } else if (goal?.out) {
      this.leaveFolder(key);
    } else if (goal) {
      this.makeRoom(key, goal.drop ?? goal.index);
    }
    const edit = goal ? this.preview : null;
    this.preview = null;
    this.taking = null;
    this.say(null);
    if (edit) {
      this.change(edit);
    } else if (!taking) {
      this.menu.draw();
    }
    const card = this.card(key);
    return { card: card ?? this.card(folderOf(this.home, key)), into: !card };
  }

  landed() {
    this.hand = null;
    this.mark();
    this.drawBar();
    // The bar shows the name again now that nothing is in hand
    if (this.unnamed) {
      this.unnamed = false;
      this.nameFolder();
    }
  }

  // ---------- Folders and hidden games ----------

  giveTo(key, taking) {
    const { games } = this;
    const id = newId();
    const folder = this.find(taking).games ? taking : null;
    this.change((home) => (folder ? place(games, home, key, null, folder) : makeFolder(games, home, id, taking, key)));
    this.menu.sounds.play("confirm");
    this.choose(folder ?? folderOf(this.home, key));
    this.unnamed = !folder;
  }

  // A new folder waits for its name. A phone's keyboard would come up over the menu unasked, so there the bar says
  // where to type it
  nameFolder() {
    if (TOUCH.matches) {
      this.say("New folder made. Tap its name to change it.");
    } else {
      $("folder-name").focus({ preventScroll: true });
      $("folder-name").select();
    }
  }

  // The sheet with a folder's name and a switch for every game, for a new folder without a key
  openSheet(key = null) {
    this.putDown(true);
    this.told = null;
    this.opener = document.activeElement;
    this.sheet.open(this.home.folders.find((folder) => folderKey(folder) === key));
  }

  // One of the sheet's switches. The first game in makes the folder
  fill(id, name, key, on) {
    const { games } = this;
    const folder = folderKey({ id });
    if (!on) {
      this.change(this.outOf(key, folder));
    } else if (this.home.folders.some((one) => one.id === id)) {
      this.change((home) => place(games, home, key, null, folder));
    } else {
      this.change((home) => {
        const made = makeFolder(games, home, id, key);
        return name ? renameFolder(made, folder, name) : made;
      });
    }
  }

  takeApart(key) {
    const { games } = this;
    const { name } = this.home.folders.find((folder) => folderKey(folder) === key);
    this.change((home) => openUp(games, home, key));
    this.say(`${name} is gone, and its games are back in your menu.`);
    // The button that opened the sheet went with the folder
    this.stop()?.focus({ preventScroll: true });
  }

  // The folder is chosen once its sheet closes, ready to be moved
  closed(key) {
    if (this.on && this.find(key)) {
      this.choose(key);
    }
    this.opener?.focus({ preventScroll: true });
  }

  picture(game) {
    return this.menu.picture(game);
  }

  // The bar's list of folders: into one, into a new one, or out of the one it is in
  pickFolder(key, value) {
    const { games } = this;
    const id = newId();
    const inList = document.activeElement === $("folder-pick");
    this.told = null;
    if (value && value !== NEW) {
      this.change((home) => place(games, home, key, null, value));
      this.choose(this.menu.folder() ? null : value);
    } else {
      // Both ways the game leaves the folder it is in, so the menu shows where it went
      this.change(value ? (home) => makeFolder(games, home, id, key) : this.outOf(key, folderOf(this.home, key)));
      if (this.menu.folder()) {
        this.menu.openFolder(null);
      }
      this.choose(value ? folderOf(this.home, key) : key);
    }
    // A folder has no list of folders, so focus goes on to what is chosen now
    if (inList) {
      this.stop()?.focus({ preventScroll: true });
    }
    if (value === NEW) {
      this.nameFolder();
    }
  }

  rename(key, value) {
    const name = value.replace(/\s+/g, " ").trim();
    if (name && this.find(key)?.games) {
      this.change((home) => renameFolder(home, key, name));
    }
    this.drawBar();
  }

  toggleHidden(key) {
    const hide = !this.home.hidden.includes(key);
    this.change((home) => hideGame(home, key, hide));
  }

  // ---------- Buttons and keys ----------

  // One place earlier or later: at once with the bar's buttons, and only shown while the keyboard holds it
  step(key, by, button = false) {
    const { list } = this.around(key);
    const from = list.findIndex((item) => item.key === key);
    const to = clamp(from + by, 0, list.length - 1);
    if (to === from) {
      return;
    }
    const edit = this.moveTo(key, to);
    this.told = null;
    if (this.hand) {
      this.preview = edit;
      this.menu.draw();
    } else {
      this.change(edit);
    }
    this.menu.sounds.move(by, button);
    this.reveal(key);
  }

  pickUp(key) {
    this.hand = key;
    this.byKeys = true;
    this.choose(key);
    this.menu.sounds.play("select");
    this.say(`Holding ${this.find(key).name}. Arrow keys move it, Space puts it down, Escape puts it back.`);
  }

  // Ends what the keyboard holds, where it is or back where it was
  putDown(keep) {
    const { preview, hand } = this;
    if (!hand) {
      return;
    }
    this.preview = null;
    this.hand = null;
    this.say(null);
    if (preview && keep) {
      this.change(preview);
    } else {
      this.menu.draw();
    }
    // A card that moves in the page loses the keyboard's focus
    if (this.byKeys) {
      this.card(hand)?.focus({ preventScroll: true });
    }
  }

  keyed(event) {
    const typing = event.target.closest?.("input, select");
    if (event.key === "Escape" && this.escaped(typing)) {
      event.stopImmediatePropagation();
      return;
    }
    if (event.key === "Tab" && this.byKeys) {
      this.putDown(true);
    }
    // A game in the hand of a finger or the mouse leaves the keys nothing to do
    if (this.carry.held && event.key in MOVES) {
      event.stopImmediatePropagation();
      return;
    }
    const card = event.target.closest?.("#games .card[data-key]");
    if (!this.on || typing || !card || this.carry.held) {
      return;
    }
    const by = this.hand || !this.inOrb() ? this.keyStep(event.key) : 0;
    if (event.key === " ") {
      if (!event.repeat) {
        this.hand ? this.putDown(true) : this.pickUp(card.dataset.key);
      }
    } else if (by && this.hand) {
      this.step(this.hand, by);
      this.card(this.hand).focus({ preventScroll: true });
    } else if (by) {
      this.focusBy(card, by);
    } else {
      return;
    }
    event.preventDefault();
    event.stopImmediatePropagation();
  }

  // In a grid up and down go a whole row
  keyStep(key) {
    const row = key === "ArrowUp" || key === "ArrowDown";
    return (MOVES[key] ?? 0) * (row && !this.inOrb() ? this.columns() : 1);
  }

  columns() {
    const cards = this.cards();
    return Math.max(1, cards.filter((card) => card.offsetTop === cards[0].offsetTop).length);
  }

  // The cards of the open folder, or of the menu
  cards() {
    const box = $("games").querySelector("#orb-list, .folder-view:not(.closing) .folder-games") ?? $("games");
    return [...box.querySelectorAll(":scope > .card")];
  }

  focusBy(card, by) {
    const cards = this.cards();
    this.told = null;
    cards[clamp(cards.indexOf(card) + by, 0, cards.length - 1)].focus();
  }

  // Escape ends one thing at a time: typing, what is in hand, the open folder, and then the mode
  escaped(typing) {
    if (this.menu.covered()) {
      return false;
    }
    if (typing && this.on) {
      this.passing = false;
      typing.value = this.find(this.key()).name ?? "";
      this.drawBar();
      typing.blur();
    } else if (this.carry.held) {
      this.carry.end(false);
    } else if (this.hand) {
      this.putDown(false);
    } else if (this.menu.folder()) {
      this.menu.openFolder(null);
    } else if (this.on) {
      this.menu.sounds.play("back");
      this.leave();
    } else {
      return false;
    }
    return true;
  }

  // ---------- What the mode shows ----------

  // The menu was drawn again (menu.js)
  drawn() {
    // Another device put the game in hand into a folder, so it has no card left to carry
    if (this.carry.held && this.hand && !this.card(this.hand)) {
      this.carry.end(false);
    }
    this.carry.redrawn();
    this.mark();
    this.drawBar();
  }

  mark() {
    const { hidden } = this.shown;
    const inside = new Map(this.items().map((item) => [item.key, item.games?.map((game) => game.key)]));
    // A folder with every game hidden is not in the menu either
    const tucked = (key) => (inside.get(key) ?? [key]).every((game) => hidden.includes(game));
    const chosen = this.on && !this.inOrb() ? this.key() : null;
    const stop = this.on && this.stop();
    for (const card of $("games").querySelectorAll(".card[data-key]")) {
      const { key } = card.dataset;
      card.tabIndex = stop && card !== stop ? -1 : 0;
      card.classList.toggle("chosen", key === chosen);
      card.classList.toggle("in-hand", key === this.hand && !this.byKeys);
      card.classList.toggle("held", key === this.hand && this.byKeys);
      card.classList.toggle("taking", key === this.taking);
      this.markHidden(card, this.on && tucked(key));
      this.markGrip(card);
    }
  }

  markHidden(card, hidden) {
    card.classList.toggle("tucked", hidden);
    const eye = card.querySelector(".tucked-eye");
    if (!hidden) {
      eye?.remove();
    } else if (!eye) {
      const sign = document.createElement("span");
      sign.className = "tucked-eye";
      sign.setAttribute("role", "img");
      sign.setAttribute("aria-label", "Hidden");
      sign.append(icon(document, "hidden"));
      (card.querySelector(".pod") ?? card).append(sign);
    }
  }

  // The dots a game is dragged by. In the Orb they ride on the part of the tab that ends at the screen's edge. They
  // are for the eye and the pointer: the keyboard has keys of its own
  markGrip(card) {
    const grip = card.querySelector(".grip");
    if (!this.on) {
      grip?.remove();
    } else if (!grip) {
      const dots = el("span", "grip");
      dots.setAttribute("aria-hidden", "true");
      dots.append(icon(document, "grip"));
      (card.querySelector(".plate-bg") ?? card).append(dots);
    }
  }

  // Shows a line in the bar until the next choice, or with null what the bar says by itself
  say(text) {
    this.told = text;
    this.toldAt = this.key();
    this.drawBar();
  }

  drawBar() {
    if (!this.on) {
      return;
    }
    const home = this.home;
    this.enable("arrange-undo", this.past.length);
    this.enable("arrange-reset", !same(home, NOTHING));
    const key = this.key();
    const item = key && this.find(key);
    $("tools-row").hidden = !item;
    $("name-box").hidden = !item?.games;
    $("tools").classList.toggle("holding", Boolean(this.hand));
    $("tools").classList.toggle("failed", Boolean(this.problem));
    $("tools").classList.toggle("for-folder", Boolean(item?.games));
    if (item) {
      this.drawTools(item, home);
    }
    $("tools-name").textContent = item ? item.name : "";
    $("save-again").hidden = !this.problem;
    const chosen = item && (this.chosen || this.past.length || home.hidden.includes(key));
    const line = this.problem ?? this.told ?? (chosen ? this.placeLine(item) : this.hint());
    if ($("tools-say").textContent !== line) {
      $("tools-say").textContent = line;
    }
  }

  // A button that has nothing left to do is still there for the keyboard, whose focus would otherwise be lost
  enable(id, useful) {
    $(id).setAttribute("aria-disabled", String(!useful));
  }

  // The buttons stay the same nodes, so pressing one again and again never loses it
  drawTools(item, home) {
    const name = $("folder-name");
    if (name.dataset.key !== item.key) {
      // On an iPhone the field may keep the focus when the player goes on to another folder. What they typed is the
      // name of the one before
      name.blur();
      name.dataset.key = item.key;
    }
    const { list } = this.around(item.key);
    const at = list.findIndex((other) => other.key === item.key);
    const folder = Boolean(item.games);
    const move = (id, way, possible) => {
      $(id).setAttribute("aria-label", `Move ${item.name} ${way}`);
      $(id).title = `Move ${way}`;
      this.enable(id, possible);
    };
    move("move-earlier", "earlier", at > 0);
    move("move-later", "later", at < list.length - 1);
    $("edit-games").hidden = !folder;
    $("edit-games").setAttribute("aria-label", `Edit ${item.name}`);
    $("open-folder").hidden = !folder || item.key === this.menu.folder();
    $("folder-pick").hidden = folder;
    $("hide-game").hidden = folder;
    if (folder && document.activeElement !== name) {
      name.value = item.name;
    }
    if (!folder) {
      this.drawFolders(item, home);
      const hidden = home.hidden.includes(item.key);
      const act = hidden ? "Show" : "Hide";
      $("hide-game").classList.toggle("showing", hidden);
      $("hide-game").querySelector("span").textContent = act;
      $("hide-game").setAttribute("aria-label", `${act} ${item.name}`);
      $("hide-game").title = hidden ? "Show in your menu" : "Hide from your menu";
    }
  }

  drawFolders(item, home) {
    const folders = home.folders.map((folder) => [folderKey(folder), folder.name]);
    const inside = folderOf(home, item.key);
    const add = NARROW.matches ? "Folder" : "Add to folder";
    const choices = [["", inside ? "Take out of folder" : add], ...folders, [NEW, "+ New folder"]];
    const list = $("folder-pick");
    if (this.passing) {
      return;
    }
    // Drawn again only when they differ, or an open list would close
    if (list.dataset.shown !== JSON.stringify(choices)) {
      list.dataset.shown = JSON.stringify(choices);
      list.replaceChildren(...choices.map(([value, label]) => option(value, label)));
    }
    list.value = inside ?? "";
    list.setAttribute("aria-label", `Folder for ${item.name}`);
  }

  placeLine(item) {
    if (item.games && item.key === this.menu.folder()) {
      return `${count(item.games)}.`;
    }
    if (this.home.hidden.includes(item.key)) {
      return "Hidden from your menu. Show brings it back.";
    }
    const { list, into } = this.around(item.key);
    const seen = list.filter((other) => !this.home.hidden.includes(other.key));
    const where = into ? this.items().find((other) => other.key === into).name : "your menu";
    return `Place ${seen.findIndex((other) => other.key === item.key) + 1} of ${seen.length} in ${where}.`;
  }
}
