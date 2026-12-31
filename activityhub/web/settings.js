// The settings panel: how the menu looks at each level (the player's own, the server's, the bot-wide defaults), which
// games are on, and the Stats tab. What a player sets in My look counts and saves at once. The other tabs change the
// menu for everyone, so there an edit only previews on the menu behind the panel until Save. menu.js owns the menu
// itself and hands this file what it needs from it.
import { $, el, option } from "./dom.js";
import { icon } from "./people.js";
import { request } from "./sdk.js";
import { StatsPanel } from "./stats.js";

const TAB_NAMES = { look: "My look", server: "This server", defaults: "Defaults", stats: "Stats" };
// Who a tab's settings are for, at its top
const TAB_NOTES = {
  look: "Only you see these. They save as you change them.",
  server: "What everyone in this server starts with, shown here as they see it. Players can still choose their own.",
  defaults: "What every server starts with, shown here as they see it, until a server sets its own.",
};
// Each look tab edits one saved level and falls back to the levels before it
const LEVELS = ["global", "guild", "user"];
const TAB_LEVEL = { defaults: "global", server: "guild", look: "user" };
// Tabs with game on/off switches: the state list they come from and their heading
const SWITCHES = {
  server: { list: "switches", legend: "Activities in this server" },
  defaults: { list: "globalSwitches", legend: "Activities in every server" },
};
const FIELDS = ["theme", "layout", "accent", "glow", "background", "details", "sounds", "fps"];
// Fields only My look saves: the bot refuses them as a server or bot-wide default
const PLAYER_FIELDS = ["volume", "music", "gameVolume", "motion", "text"];
const FIELD_NAMES = {
  theme: "Theme",
  layout: "Layout",
  accent: "Accent color",
  glow: "Glow color",
  background: "Background",
  details: "Descriptions",
  sounds: "Menu sounds",
  fps: "Frame rate",
  music: "Menu music",
  gameVolume: "Games volume",
  motion: "Motion",
  text: "Menu text size",
};
// A line under the fields whose name doesn't say where they act
const NOTES = {
  gameVolume: "For every game, on top of the game's own volume.",
  motion: "Calmer menu, and calmer games that can be. Off follows your device.",
};
const CHOICES = {
  theme: [["orb", "Orb"], ["standard", "Standard"]],
  layout: [["grid", "Grid"], ["list", "List"], ["compact", "Compact"]],
  background: [["dark", "Dark"], ["darker", "Darker"], ["gradient", "Gradient"]],
  details: [[true, "Show"], [false, "Hide"]],
  sounds: [[true, "On"], [false, "Off"]],
  fps: [[true, "Show"], [false, "Hide"]],
  music: [[true, "On"], [false, "Off"]],
  motion: [["device", "Like my device"], ["less", "Less"]],
  text: [["normal", "Normal"], ["large", "Large"], ["larger", "Larger"]],
};
const TRUE_FALSE = new Set(["details", "sounds", "fps", "music"]);
// What the switches in My look say, and the values they switch between when those aren't true and false
const SWITCH_NAMES = {
  details: "Game descriptions",
  sounds: "Menu sounds",
  music: "Menu music",
  fps: "Frame rate counter",
  motion: "Less motion",
};
const SWITCH_VALUES = { motion: ["less", "device"] };
// The picture on a choice's button
const CHOICE_ICONS = {
  theme: { standard: "tiles", orb: "orb" },
  layout: { grid: "tiles", list: "rows", compact: "lines" },
};
const ACCENTS = ["#5865F2", "#57F287", "#FEE75C", "#EB459E", "#ED4245", "#00A8FC", "#F0B232", "#99AAB5"];

function refocus(selector) {
  const target = document.querySelector(selector);
  if (target && !target.disabled) {
    target.focus();
  }
}

function status(text) {
  $("panel-status").textContent = text;
}

function sameColor(a, b) {
  return Boolean(a) && a.toLowerCase() === b.toLowerCase();
}

function field(name, control) {
  const box = el("div", "field");
  const label = el("label", "field-label", FIELD_NAMES[name]);
  if (control.tagName === "SELECT") {
    label.htmlFor = control.id;
  }
  box.append(label, control);
  if (name in NOTES) {
    const note = el("p", "field-note", NOTES[name]);
    note.id = `note-${name}`;
    control.setAttribute("aria-describedby", note.id);
    box.append(note);
  }
  return box;
}

// The built-in look with the first `count` of the saved levels on top
function lookBelow(looks, count) {
  return Object.assign({}, looks.builtin, ...LEVELS.slice(0, count).map((name) => looks[name]));
}

// A bot restart forgets every login. A request goes again once with a fresh login, like a game's request does, so
// the edits on screen aren't thrown away
export async function askBot(host, path, body) {
  try {
    return await request(path, { body, session: host.login?.session });
  } catch (e) {
    if (e.status !== 401 || !host.inDiscord) {
      throw e;
    }
    // Without a fresh login the refusal stands, and the menu says the session expired
    const login = await host.relogin().catch((failed) => {
      console.error(failed);
      throw e;
    });
    return request(path, { body, session: login.session });
  }
}

export class SettingsPanel {
  // `menu` is what the panel needs from the menu around it: host and sounds, state() and setState(state) for what the
  // bot last sent, applyLook(look) and renderGames() to preview an edit, render() to draw the saved menu, turn(step) as
  // the panel opens (1) or closes (-1), focusOpener(), sessionExpired(), tell(text), a notice over the menu that null
  // takes away, and arrange(event), which starts arranging the games
  constructor(menu) {
    this.menu = menu;
    // The open tab and its staged edits. Both are null while the panel is closed
    this.tab = null;
    this.staged = null;
    // The last save asked for. Each waits for the one before, so the bot keeps the last one sent and its answers come
    // in that order
    this.saves = Promise.resolve();
    // The changes in My look that the bot doesn't have yet, null for a field that goes back to the server's
    this.unsent = {};
    // Why the last of them didn't get through, or null
    this.problem = null;
    // The player's look from before Reset, while the button can still bring it back
    this.beforeReset = null;
    $("gear").append(icon(document, "gear"));
    $("close").append(icon(document, "close"));
    $("gear").addEventListener("click", () => this.open());
    $("close").addEventListener("click", () => this.closeByPlayer());
    $("scrim").addEventListener("click", () => this.closeByPlayer());
    $("save").addEventListener("click", () => this.save());
    $("reset").addEventListener("click", () => this.reset());
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        this.closeByPlayer();
      }
    });
    $("panel").inert = true;
  }

  get state() {
    return this.menu.state();
  }

  isOpen() {
    return this.staged !== null;
  }

  // Keyboard focus moves into the panel, so Tab doesn't wander through the menu behind it first
  open() {
    this.selectTab(this.state.tabs[0]);
    this.menu.turn(1);
    document.body.classList.add("panel-open");
    $("panel").inert = false;
    $("panel").setAttribute("aria-hidden", "false");
    $("tabs").querySelector('[aria-selected="true"]')?.focus({ preventScroll: true });
    if (this.hasUnsent()) {
      this.saveOwn();
    }
  }

  // Closing drops unsaved edits: the menu goes back to the saved state
  close() {
    if (!this.isOpen()) {
      return;
    }
    document.body.classList.remove("panel-open");
    $("panel").inert = true;
    $("panel").setAttribute("aria-hidden", "true");
    this.tab = null;
    this.staged = null;
    this.menu.render();
    this.menu.turn(-1);
    this.warn();
  }

  closeByPlayer() {
    if (!this.isOpen()) {
      return;
    }
    this.menu.sounds.play("closeSettings");
    this.close();
    this.menu.focusOpener();
  }

  selectTab(tab) {
    this.tab = tab;
    this.staged = this.stagedFrom(tab);
    this.forgetReset();
    status("");
    this.renderPanel();
    $("tab-body").scrollTop = 0;
  }

  stagedFrom(tab) {
    // Stats has nothing to stage, but an open panel always has something staged
    if (tab === "stats") {
      return {};
    }
    const state = this.state;
    const saved = state.looks[TAB_LEVEL[tab]];
    const staged = { look: { ...saved }, saved, cleared: false };
    if (tab in SWITCHES) {
      staged.disabled = state[SWITCHES[tab].list].filter((game) => !game.on).map((game) => game.key);
    }
    if (this.labelsTab(tab)) {
      staged.economyLabels = state.economyLabels.on;
    }
    return staged;
  }

  // What a look tab falls back to: the levels before the tab's own
  inherited() {
    return lookBelow(this.state.looks, LEVELS.indexOf(TAB_LEVEL[this.tab]));
  }

  // The preview leaves out levels after the tab's own, so an admin sees the server look even if they set their own.
  // What only My look holds stays the player's own on every tab, and so do the menu sounds: a player who turned them off
  // never hears them
  previewLook() {
    const look = { ...this.inherited(), ...this.staged.look };
    if (this.tab !== "look") {
      ["sounds", ...PLAYER_FIELDS].forEach((name) => (look[name] = this.state.look[name]));
    }
    return look;
  }

  preview() {
    this.menu.applyLook(this.tab === "stats" ? this.state.look : this.previewLook());
    this.menu.renderGames();
  }

  renderPanel() {
    $("tabs").replaceChildren(...this.state.tabs.map((tab) => this.tabButton(tab)));
    $("panel").classList.toggle("read-only", this.tab === "stats");
    $("panel").classList.toggle("own", this.tab === "look");
    const body = $("tab-body");
    if (this.tab === "stats") {
      const load = (query) => askBot(this.menu.host, `/hub/api/stats?${query}`);
      body.replaceChildren(new StatsPanel(load, () => this.menu.sessionExpired()).root);
    } else {
      body.replaceChildren(
        el("p", "tab-note", TAB_NOTES[this.tab]),
        ...(this.tab === "look" ? this.ownLook() : this.themeFields(this.inherited())),
        ...(this.tab in SWITCHES ? [this.switchEditor()] : []),
        ...(this.labelsTab(this.tab) ? [this.labelsEditor()] : []),
      );
    }
    this.preview();
  }

  tabButton(tab) {
    const button = el("button", "tab", TAB_NAMES[tab]);
    button.type = "button";
    button.dataset.tab = tab;
    button.setAttribute("role", "tab");
    button.setAttribute("aria-selected", String(tab === this.tab));
    button.addEventListener("click", () => this.selectTab(tab));
    return button;
  }

  // ---------- Look fields ----------

  // My look in three parts. What depends on something that is off isn't shown
  ownLook() {
    const base = this.inherited();
    const look = this.previewLook();
    const orb = look.theme === "orb";
    const part = (title, ...fields) => {
      const box = el("section", "part");
      box.append(el("h3", "part-title", title), ...fields);
      return box;
    };
    const looks = orb
      ? [this.colorField("glow", base)]
      : [this.pickField("layout"), this.colorField("accent", base), this.pickField("background")];
    const heard = el("div", "part-more");
    heard.append(this.menuVolume(), this.ownSwitch("music"));
    heard.hidden = !look.sounds;
    const menuSounds = orb ? [this.ownSwitch("sounds", (on) => (heard.hidden = !on)), heard] : [];
    return [
      ...(this.state.games.length ? [this.arrangeButton()] : []),
      part("Look", this.pickField("theme"), ...looks, this.ownSwitch("details")),
      part("Sound", ...menuSounds, this.gameVolumeField()),
      part("Comfort", this.pickField("text"), this.ownSwitch("motion"), this.ownSwitch("fps")),
    ];
  }

  // One of the player's own choices: shown at once, and saved. Picking what the server has anyway goes back to
  // following the server
  setOwn(name, value) {
    this.forgetReset();
    const own = value === this.inherited()[name] ? undefined : value;
    if (own === undefined) {
      delete this.staged.look[name];
    } else {
      this.staged.look[name] = own;
    }
    this.keepOwn({ [name]: own ?? null });
  }

  // A change counts here before the bot has it, so closing the panel or opening a game right away shows it too
  keepOwn(changes) {
    Object.assign(this.unsent, changes);
    this.layOwn(this.state);
    this.saveOwn();
  }

  hasUnsent() {
    return Object.keys(this.unsent).length > 0;
  }

  // Puts the changes the bot doesn't have yet on top of what it sent
  layOwn(state) {
    if (!this.hasUnsent()) {
      return;
    }
    for (const [name, value] of Object.entries(this.unsent)) {
      if (value === null) {
        delete state.looks.user[name];
      } else {
        state.looks.user[name] = value;
      }
    }
    state.look = lookBelow(state.looks, LEVELS.length);
  }

  saveOwn() {
    status("Saving…");
    return this.queue(() => this.sendOwn());
  }

  // Everything the bot doesn't have yet goes in one request, so a change that didn't get through goes with the next
  // one. True when the bot has it all
  async sendOwn() {
    const sent = { ...this.unsent };
    const shown = this.drawn();
    const problem = await this.sendSettings({ tab: "look", look: sent });
    if (!problem) {
      for (const name of Object.keys(sent).filter((one) => this.unsent[one] === sent[one])) {
        delete this.unsent[name];
      }
    }
    this.problem = this.hasUnsent() ? problem : null;
    this.warn();
    if (!this.isOpen()) {
      // Closing the panel drew the menu, and drawing it again takes the cards from under a finger
      if (shown !== this.drawn()) {
        this.menu.render();
      }
    } else if (!problem && this.tab === "look" && !this.hasUnsent()) {
      this.staged.look = { ...this.state.looks.user };
      status("Saved.");
    }
    return !problem;
  }

  // A save that didn't get through has a button in the panel to try again, and a notice over the menu once the panel is
  // closed
  warn() {
    const notice = `${this.problem} Your change is kept here. Open Settings again to save it.`;
    $("panel").classList.toggle("unsaved", Boolean(this.problem));
    this.menu.tell(this.problem && !this.isOpen() ? notice : null);
  }

  // What the menu shows of the state
  drawn() {
    const { look, games, home, tabs } = this.state;
    return JSON.stringify([look, games, home, tabs]);
  }

  // A row of buttons, one for each choice, with the player's pressed
  pickField(name) {
    const row = el("div", "picks");
    row.id = `field-${name}`;
    row.setAttribute("role", "group");
    row.setAttribute("aria-label", FIELD_NAMES[name]);
    const now = this.previewLook()[name];
    for (const [value, label] of CHOICES[name]) {
      const button = el("button", "pick");
      button.type = "button";
      button.dataset.value = value;
      button.setAttribute("aria-pressed", String(value === now));
      if (CHOICE_ICONS[name]) {
        button.append(icon(document, CHOICE_ICONS[name][value]));
      }
      button.append(el("span", "", label));
      button.addEventListener("click", () => {
        this.setOwn(name, value);
        // Each theme has fields of its own
        if (name === "theme") {
          this.renderPanel();
          refocus(`#field-theme [data-value="${value}"]`);
          return;
        }
        row.childNodes.forEach((other) => other.setAttribute("aria-pressed", String(other === button)));
        this.preview();
      });
      row.append(button);
    }
    return field(name, row);
  }

  ownSwitch(name, switched = () => {}) {
    const [on, off] = SWITCH_VALUES[name] ?? [true, false];
    const row = this.switchRow(SWITCH_NAMES[name], this.previewLook()[name] === on, (checked) => {
      this.setOwn(name, checked ? on : off);
      this.preview();
      switched(checked);
    });
    const input = row.querySelector("input");
    input.id = `field-${name}`;
    if (name in NOTES) {
      const note = el("small", "switch-note", NOTES[name]);
      note.id = `note-${name}`;
      input.setAttribute("aria-describedby", note.id);
      row.querySelector(".switch-name").append(note);
    }
    return row;
  }

  // The games themselves are arranged in the menu (arrange.js), and players look for that here too
  arrangeButton() {
    const button = el("button", "secondary arrange-games", "Arrange your games");
    button.type = "button";
    button.prepend(icon(document, "arrange"));
    button.addEventListener("click", (event) => {
      this.close();
      this.menu.arrange(event);
    });
    return button;
  }

  // The orb theme has its own background and layout, its glow color in place of the accent, and only it has menu
  // sounds
  themeFields(base) {
    const names = this.previewLook().theme === "orb" ? ["details", "sounds", "fps"] : ["background", "details", "fps"];
    const color = names.includes("sounds") ? "glow" : "accent";
    const choices = names.map((name) => this.choiceField(name, base));
    const layout = color === "accent" ? [this.choiceField("layout", base)] : [];
    return [this.choiceField("theme", base), ...layout, this.colorField(color, base), ...choices];
  }

  menuVolume() {
    const { sounds } = this.menu;
    const heard = () => sounds.play("confirm");
    return this.volumeSlider("volume", "Menu volume", (level) => sounds.setVolume(level), heard);
  }

  gameVolumeField() {
    const box = this.volumeSlider("gameVolume", FIELD_NAMES.gameVolume);
    const note = el("p", "field-note", NOTES.gameVolume);
    note.id = "note-gameVolume";
    box.querySelector("input").setAttribute("aria-describedby", note.id);
    box.append(note);
    return box;
  }

  // A volume, 0 to 100, with its name and how loud it is above it. It is heard as it moves, and saves once let go
  volumeSlider(name, label, moved = () => {}, landed = () => {}) {
    const slider = el("input", "volume");
    slider.type = "range";
    slider.id = `field-${name}`;
    slider.min = "0";
    slider.max = "100";
    slider.step = "5";
    slider.value = String(this.previewLook()[name]);
    const title = el("label", "volume-name", label);
    title.htmlFor = slider.id;
    const level = el("output", "volume-level");
    level.htmlFor = slider.id;
    const fill = () => {
      slider.style.setProperty("--level", `${slider.value}%`);
      level.textContent = slider.value === "0" ? "Off" : `${slider.value}%`;
    };
    fill();
    slider.addEventListener("input", () => {
      this.staged.look[name] = Number(slider.value);
      fill();
      moved(this.staged.look[name]);
    });
    slider.addEventListener("change", () => {
      landed();
      this.forgetReset();
      this.staged.look[name] = Number(slider.value);
      this.keepOwn({ [name]: this.staged.look[name] });
    });
    const box = el("div", "volume-field");
    box.append(title, level, slider);
    return box;
  }

  choiceField(name, base) {
    const select = el("select");
    select.id = `field-${name}`;
    const fallback = CHOICES[name].find(([value]) => value === base[name]);
    select.append(option("", `Default (${fallback ? fallback[1] : base[name]})`));
    for (const [value, label] of CHOICES[name]) {
      select.append(option(String(value), label));
    }
    select.value = String(this.staged.look[name] ?? "");
    select.addEventListener("change", () => {
      if (select.value === "") {
        delete this.staged.look[name];
      } else {
        this.staged.look[name] = TRUE_FALSE.has(name) ? select.value === "true" : select.value;
      }
      if (name === "theme") {
        this.renderPanel();
        refocus("#field-theme");
      } else {
        this.preview();
      }
    });
    return field(name, select);
  }

  // The accent color in the Standard theme and the glow color in the Orb theme: a default, the preset colors and
  // a picker for any other, which sits in a rainbow ring so it doesn't pass for one more preset
  colorField(name, base) {
    const row = el("div", "swatches");
    row.id = `field-${name}`;
    const current = this.staged.look[name];
    const presets = ACCENTS.filter((color) => !sameColor(color, base[name]));
    row.append(this.swatch(name, null, base[name], current === undefined));
    for (const color of presets) {
      row.append(this.swatch(name, color, color, sameColor(current, color)));
    }
    const picker = el("input");
    picker.type = "color";
    picker.setAttribute("aria-label", `Custom ${FIELD_NAMES[name].toLowerCase()}`);
    picker.value = (current || base[name]).toLowerCase();
    picker.addEventListener("input", () => {
      this.staged.look[name] = picker.value;
      this.preview();
    });
    picker.addEventListener("change", () => {
      if (this.tab === "look") {
        this.setOwn(name, picker.value);
      }
      this.renderPanel();
    });
    const ring = el("span", "custom-color");
    ring.classList.toggle("chosen", current !== undefined && !presets.some((color) => sameColor(color, current)));
    ring.append(picker);
    row.append(ring);
    return field(name, row);
  }

  swatch(name, value, color, pressed) {
    const button = el("button", value === null ? "swatch default" : "swatch");
    button.type = "button";
    button.dataset.swatch = value === null ? "default" : value;
    button.style.backgroundColor = color;
    button.title = value === null ? `Default (${color})` : color;
    button.setAttribute("aria-label", button.title);
    button.setAttribute("aria-pressed", String(pressed));
    button.addEventListener("click", () => {
      if (this.tab === "look") {
        this.setOwn(name, value ?? this.inherited()[name]);
      } else if (value === null) {
        delete this.staged.look[name];
      } else {
        this.staged.look[name] = value;
      }
      this.renderPanel();
      refocus(`.swatch[data-swatch="${button.dataset.swatch}"]`);
    });
    return button;
  }

  // ---------- Server switches ----------

  // One row with a switch: the whole row takes the tap
  switchRow(name, on, changed) {
    const input = el("input");
    input.type = "checkbox";
    input.checked = on;
    input.addEventListener("change", () => changed(input.checked));
    const label = el("label", "switch");
    label.append(el("span", "switch-name", name), input);
    return label;
  }

  switchEditor() {
    const { list, legend } = SWITCHES[this.tab];
    const switches = this.state[list];
    const box = el("fieldset", "switches");
    box.append(el("legend", "field-label", legend));
    for (const game of switches) {
      const row = this.switchRow(game.name, !this.staged.disabled.includes(game.key), (on) => {
        const off = new Set(this.staged.disabled);
        if (on) {
          off.delete(game.key);
        } else {
          off.add(game.key);
        }
        this.staged.disabled = [...off];
      });
      row.querySelector("input").dataset.key = game.key;
      box.append(row);
    }
    if (!switches.length) {
      box.append(el("p", "", "No activities installed yet."));
    }
    return box;
  }

  // The tab holding the currency labels switch: the server tab, or the owner's defaults tab with a global bank
  labelsTab(tab) {
    return this.state.economyLabels?.tab === tab;
  }

  labelsEditor() {
    const row = this.switchRow("Show currency labels", this.staged.economyLabels, (on) => {
      this.staged.economyLabels = on;
    });
    row.querySelector("input").id = "economy-labels";
    const box = el("fieldset", "switches");
    box.append(el("legend", "field-label", "Games that use currency"), row);
    return box;
  }

  // ---------- Save and reset ----------

  // A look goes out as changes only, so a page left open on one device doesn't undo what was saved on another. After
  // Reset every field goes
  saveBody() {
    const { cleared, look, saved } = this.staged;
    const changed = FIELDS.filter((name) => cleared || look[name] !== saved[name]);
    const body = { tab: this.tab, look: Object.fromEntries(changed.map((name) => [name, look[name] ?? null])) };
    if (this.tab in SWITCHES) {
      body.disabled = this.staged.disabled;
    }
    if (this.labelsTab(this.tab)) {
      body.economyLabels = this.staged.economyLabels;
    }
    return body;
  }

  queue(job) {
    const done = this.saves.then(job);
    this.saves = done.catch((e) => console.error(e));
    return done;
  }

  // Takes the menu the bot sends back after a save. Returns what went wrong, or null, and the panel says it too
  async sendSettings(body) {
    const { home } = this.state;
    try {
      const state = await askBot(this.menu.host, "/hub/api/settings", body);
      // Games arranged since the bot was asked are newer than this answer
      if (this.state.home !== home) {
        state.home = this.state.home;
      }
      this.layOwn(state);
      this.menu.setState(state);
      return null;
    } catch (e) {
      if (e.status === 401) {
        // Whoever logs in next starts from what the bot has
        this.unsent = {};
        await this.menu.sessionExpired();
      } else {
        status(e.message);
      }
      return e.message;
    }
  }

  // On My look the button only shows after a save that didn't get through, to try again
  async save() {
    if (this.tab === "look") {
      this.saveOwn();
      return;
    }
    const { staged } = this;
    const body = this.saveBody();
    status("Saving…");
    if (await this.queue(() => this.sendSettings(body))) {
      return;
    }
    // While the save was on its way the panel may have closed, or gone on to another tab with edits of its own
    if (!this.isOpen()) {
      this.menu.render();
    } else if (this.staged === staged) {
      this.staged = this.stagedFrom(this.tab);
      this.renderPanel();
      status("Saved.");
    }
  }

  forgetReset() {
    this.beforeReset = null;
    $("reset").textContent = "Reset";
  }

  // The player's own look goes back to the server's, and the same button brings it back. The bot is asked first what
  // it has, so what another of the player's devices saved comes back too
  async resetOwn() {
    const { staged, beforeReset } = this;
    if (!beforeReset && (!(await this.saveOwn()) || this.staged !== staged || this.beforeReset)) {
      return;
    }
    const look = beforeReset ?? {};
    this.beforeReset = beforeReset ? null : { ...this.state.looks.user };
    this.staged.look = { ...look };
    this.keepOwn(Object.fromEntries([...FIELDS, ...PLAYER_FIELDS].map((name) => [name, look[name] ?? null])));
    this.renderPanel();
    $("reset").textContent = this.beforeReset ? "Undo reset" : "Reset";
  }

  // On the other tabs Reset is staged like any other edit: it shows the level above and saves nothing until Save
  reset() {
    if (this.tab === "look") {
      this.resetOwn();
      return;
    }
    this.staged.look = {};
    this.staged.cleared = true;
    this.renderPanel();
    status("Reset. Save to keep it.");
  }
}
