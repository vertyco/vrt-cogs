// The settings panel: how the menu looks at each level (the player's own, the server's, the bot-wide defaults), which
// games are on, and the Stats tab. Edits are staged and previewed on the menu behind the panel, and nothing is kept
// until Save. menu.js owns the menu itself and hands this file what it needs from it.
import { $, el, option } from "./dom.js";
import { icon } from "./people.js";
import { request } from "./sdk.js";
import { StatsPanel } from "./stats.js";

const TAB_NAMES = { look: "My look", server: "This server", defaults: "Defaults", stats: "Stats" };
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
  motion: "Less makes the menu calmer, and every game that has a calm version.",
  music: "Plays only while the menu sounds are on.",
};
const CHOICES = {
  theme: [["standard", "Standard"], ["orb", "Orb"]],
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
  // the panel opens (1) or closes (-1), focusOpener(), sessionExpired() and arrange(event), which starts arranging the
  // games
  constructor(menu) {
    this.menu = menu;
    // The open tab and its staged edits. Both are null while the panel is closed
    this.tab = null;
    this.staged = null;
    // The volume saves still on their way. Each waits for the one before, so the bot keeps the last one sent
    this.volumeSaves = Promise.resolve();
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
  }

  closeByPlayer() {
    if (!this.isOpen()) {
      return;
    }
    this.menu.sounds.play("back");
    this.close();
    this.menu.focusOpener();
  }

  selectTab(tab) {
    this.tab = tab;
    this.staged = this.stagedFrom(tab);
    status("");
    this.renderPanel();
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

  // What a look tab falls back to: the built-in look plus the levels before the tab's own
  inherited() {
    const looks = this.state.looks;
    const below = LEVELS.slice(0, LEVELS.indexOf(TAB_LEVEL[this.tab]));
    return Object.assign({}, looks.builtin, ...below.map((level) => looks[level]));
  }

  // The preview leaves out levels after the tab's own, so an admin sees the server look even if they set their own.
  // What only My look holds stays the player's own on every tab
  previewLook() {
    const look = { ...this.inherited(), ...this.staged.look };
    if (this.tab !== "look") {
      PLAYER_FIELDS.forEach((name) => (look[name] = this.state.look[name]));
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
    const body = $("tab-body");
    if (this.tab === "stats") {
      const load = (query) => askBot(this.menu.host, `/hub/api/stats?${query}`);
      body.replaceChildren(new StatsPanel(load, () => this.menu.sessionExpired()).root);
    } else {
      body.replaceChildren(
        ...this.lookEditor(),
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

  lookEditor() {
    const base = this.inherited();
    const fields = this.themeFields(base);
    if (this.tab !== "look") {
      return fields;
    }
    const own = ["motion", "text"].map((name) => this.choiceField(name, base));
    const arrange = this.state.games.length ? [this.arrangeButton()] : [];
    return [...arrange, ...fields, this.gameVolumeField(), ...own];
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
  // sounds. Their volume slider and their music's switch sit under theirs in My look alone
  themeFields(base) {
    if (this.previewLook().theme === "orb") {
      const menuSounds = this.choiceField("sounds", base);
      const mine = this.tab === "look";
      if (mine) {
        menuSounds.append(this.menuVolume());
      }
      return [
        this.choiceField("theme", base),
        this.colorField("glow", base),
        this.choiceField("details", base),
        menuSounds,
        ...(mine ? [this.choiceField("music", base)] : []),
        this.choiceField("fps", base),
      ];
    }
    return [
      this.choiceField("theme", base),
      this.choiceField("layout", base),
      this.colorField("accent", base),
      this.choiceField("background", base),
      this.choiceField("details", base),
      this.choiceField("fps", base),
    ];
  }

  // The menu sounds' volume. One short sound at the new level, so the player hears where it landed
  menuVolume() {
    const sounds = this.menu.sounds;
    return this.volumeSlider("volume", "Menu sounds volume", (level) => sounds.setVolume(level), () => sounds.play("move"));
  }

  gameVolumeField() {
    return field("gameVolume", this.volumeSlider("gameVolume", FIELD_NAMES.gameVolume));
  }

  // A volume, 0 to 100. It changes as the slider moves, and saves once let go, on its own: the tab's other edits
  // still wait for Save
  volumeSlider(name, label, moved = () => {}, landed = () => {}) {
    const slider = el("input", "volume");
    slider.type = "range";
    slider.id = `field-${name}`;
    slider.min = "0";
    slider.max = "100";
    slider.step = "5";
    slider.value = String(this.previewLook()[name]);
    slider.setAttribute("aria-label", label);
    const fill = () => slider.style.setProperty("--level", `${slider.value}%`);
    fill();
    slider.addEventListener("input", () => {
      this.staged.look[name] = Number(slider.value);
      fill();
      moved(this.staged.look[name]);
    });
    slider.addEventListener("change", () => {
      const level = Number(slider.value);
      landed();
      // Counts at once, so a game opened before the save is through is already as loud as asked
      this.state.look[name] = level;
      this.saveVolume(name, level);
    });
    return slider;
  }

  choiceField(name, base) {
    const select = el("select");
    select.id = `field-${name}`;
    // What only the player sets has no server or bot-wide default to fall back to
    const own = PLAYER_FIELDS.includes(name);
    if (!own) {
      const fallback = CHOICES[name].find(([value]) => value === base[name]);
      select.append(option("", `Default (${fallback ? fallback[1] : base[name]})`));
    }
    for (const [value, label] of CHOICES[name]) {
      select.append(option(String(value), label));
    }
    const staged = this.staged.look[name] ?? (own ? base[name] : "");
    select.value = String(staged);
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
    row.append(this.swatch(name, null, base[name], current === undefined));
    for (const color of ACCENTS) {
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
    picker.addEventListener("change", () => this.renderPanel());
    const ring = el("span", "custom-color");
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
      if (value === null) {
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

  // A look goes out as changes only, so a page left open on one device doesn't undo what the player saved on another.
  // After Reset every field goes
  saveBody() {
    const { cleared, look, saved } = this.staged;
    const names = this.tab === "look" ? [...FIELDS, ...PLAYER_FIELDS] : FIELDS;
    const changed = names.filter((name) => cleared || look[name] !== saved[name]);
    const body = { tab: this.tab, look: Object.fromEntries(changed.map((name) => [name, look[name] ?? null])) };
    if (this.tab in SWITCHES) {
      body.disabled = this.staged.disabled;
    }
    if (this.labelsTab(this.tab)) {
      body.economyLabels = this.staged.economyLabels;
    }
    return body;
  }

  // Takes the menu the bot sends back after a save. False when the save failed, once the panel says why
  async sendSettings(body) {
    const { home } = this.state;
    try {
      const state = await askBot(this.menu.host, "/hub/api/settings", body);
      // Games arranged since the bot was asked are newer than this answer
      if (this.state.home !== home) {
        state.home = this.state.home;
      }
      this.menu.setState(state);
      return true;
    } catch (e) {
      if (e.status === 401) {
        await this.menu.sessionExpired();
      } else {
        status(e.message);
      }
      return false;
    }
  }

  async save() {
    status("Saving…");
    if (!(await this.sendSettings(this.saveBody()))) {
      return;
    }
    // The panel may have closed while the save was on its way
    if (!this.isOpen()) {
      this.menu.render();
      return;
    }
    this.staged = this.stagedFrom(this.tab);
    this.renderPanel();
    status("Saved.");
  }

  // Only the volume is sent, so it saves without the tab's other edits, which stay on screen
  saveVolume(name, level) {
    this.volumeSaves = this.volumeSaves
      .then(async () => {
        if ((await this.sendSettings({ tab: "look", look: { [name]: level } })) && !this.isOpen()) {
          this.menu.render();
        }
      })
      .catch((e) => console.error(e));
  }

  // Reset is staged like any other edit: it shows the level above and saves nothing until Save
  reset() {
    this.staged.look = {};
    this.staged.cleared = true;
    this.renderPanel();
    status("Reset. Save to keep it.");
  }
}
