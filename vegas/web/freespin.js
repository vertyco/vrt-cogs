// The free daily spin: its prizes, the strip on the menu, and the wheel's own screen. The bot draws each spin and pays
// it. This page asks for it and turns the wheel to the prize the bot's answer names.
import { Application, Container } from "./vendor/pixi.min.mjs";
import { button, make, money } from "./format.js";

// ---------- The prizes ----------

// The same numbers as vegas/common/freespin.py. A card holds this many spins, and the last one is gold and pays double
export const CARD = 7;
// How many of the wheel's equal slices pay each size of prize, smallest first, and each size's share of the average in
// tenths. The biggest has no share of its own: it takes what the others leave
export const COUNTS = [7, 6, 4, 2, 1];
const TENTHS = [2, 4, 8, 15];
// The average an admin may set
export const LOWEST = 5;
export const HIGHEST = 1_000_000_000;
// The size of prize on each slice, clockwise. No two slices side by side pay the same
export const PLACES = [4, 1, 0, 2, 0, 1, 3, 0, 1, 2, 0, 1, 0, 2, 0, 3, 1, 0, 2, 1];

// What a normal spin's sizes of prize pay for an average, smallest first
export function prizesFor(average) {
  const small = TENTHS.map((tenths) => Math.max(1, Math.floor((tenths * average + 5) / 10)));
  const top = PLACES.length * average - small.reduce((sum, prize, size) => sum + prize * COUNTS[size], 0);
  return [...small, top];
}

// Each size's chance and what it pays on a normal and on a gold spin, as the settings and the House rules list them
export function prizeRows(prizes) {
  return prizes.map((prize, size) => [`${COUNTS[size]} in ${PLACES.length}`, money(prize), money(prize * 2)]);
}

// A prize as its slice shows it: whole up to 9,999, then short, as 10K or 1.5M
export function short(amount) {
  const units = [[1e9, "B"], [1e6, "M"], [1e3, "K"]];
  const [size, mark] = units.find(([least]) => amount >= Math.max(least, 1e4)) ?? [1, ""];
  return mark ? `${Math.floor(amount / (size / 10)) / 10}${mark}` : String(amount);
}

// ---------- The day's spin ----------

// The spin as it stands now. The bot said when the next day comes, so a used spin turns ready by itself then
export function asOfNow(spin) {
  if (!spin || spin.ready || Date.now() < spin.nextAt) {
    return spin;
  }
  return { ...spin, ready: true, card: spin.card % CARD, won: 0, held: false };
}

// Whether the spin that is ready is the card's gold one
function isGold(spin) {
  return spin.card === CARD - 1;
}

function prizesOn(spin) {
  return isGold(spin) ? spin.prizes.map((prize) => prize * 2) : spin.prizes;
}

// How long until the next free spin: 6h 14m, or 14m in the last hour
function untilNext(spin) {
  const minutes = Math.max(1, Math.ceil((spin.nextAt - Date.now()) / 60000));
  return minutes >= 60 ? `${Math.floor(minutes / 60)}h ${minutes % 60}m` : `${minutes}m`;
}

// What to say about the next spin once today's is taken. An admin may have turned the spin off meanwhile
function nextWords(spin) {
  if (!spin) {
    return "That was today's free spin";
  }
  return spin.ready ? "A new free spin is waiting" : `Next free spin in ${untilNext(spin)}`;
}

// Writes words into a node only when they changed
function write(node, words) {
  if (node.textContent !== words) {
    node.textContent = words;
  }
}

// ---------- The card ----------

// The card's places: a dot for each spin and a star for the gold one. Made once, then filled in place
function makeCard() {
  const card = make("span", "card-dots");
  card.setAttribute("role", "img");
  for (let place = 1; place < CARD; place += 1) {
    card.append(make("i", "dot"));
  }
  card.append(make("i", "star", "★"));
  return card;
}

// Fills this many places. `fresh` pops the last of them, the one just filled
function fillCard(card, filled, fresh = false) {
  card.setAttribute("aria-label", `${filled} of ${CARD} spins on your card`);
  [...card.children].forEach((mark, index) => {
    mark.classList.toggle("full", index < filled);
    mark.classList.toggle("fresh", fresh && index === filled - 1);
  });
}

// What the card means for the player, before or after the day's spin
function cardWords(filled, ready) {
  const left = CARD - 1 - filled;
  if (left < 0) {
    return "Card full. A new card next";
  }
  if (left === 0) {
    return ready ? "This is your 7th spin" : "Your next spin is gold";
  }
  return left === 1 ? "1 more spin until a gold one" : `${left} more spins until a gold one`;
}

// ---------- The menu's strip ----------

// The little wheel's color for each size of prize, on an everyday and on a gold strip
const GREENS = ["#0a3d21", "#17703f", "#f3e6c4", "#8e1a28", "#f0c862"];
const GOLDS = ["#7b5110", "#d9a83a", "#fff0c2", "#4a0a12", "#c8202f"];

function littleWheel(gold) {
  const slice = 360 / PLACES.length;
  const colors = gold ? GOLDS : GREENS;
  const stops = PLACES.map((size, place) => `${colors[size]} ${place * slice}deg ${(place + 1) * slice}deg`);
  return `conic-gradient(from ${-slice / 2}deg, ${stops.join(", ")})`;
}

// The first thing on the casino's menu: a button to the wheel while the day's spin waits, then one slim line that says
// what it won and counts down to the next. Both are made once and only changed in place, since a button rebuilt
// between a press and its release loses the tap
export class SpinStrip {
  constructor(menu, onOpen) {
    this.ready = button("", "free", onOpen);
    const wheel = make("span", "mini-wheel");
    this.face = make("i");
    wheel.append(this.face);
    this.title = make("span", "title");
    this.line = make("span", "line");
    this.card = makeCard();
    const words = make("span", "words");
    words.append(this.title, this.line, this.card);
    this.ready.append(wheel, words, make("span", "button primary", "Spin"));
    this.used = make("div", "free used");
    const next = make("span", "", "Next free spin in ");
    this.left = make("b");
    next.append(this.left);
    this.won = make("span", "won");
    this.used.append(next, this.won);
    this.gold = null;
    menu.prepend(this.ready, this.used);
    this.render(null);
  }

  render(spin) {
    this.ready.hidden = !spin?.ready;
    this.used.hidden = !spin || spin.ready;
    if (!spin) {
      return;
    }
    if (!spin.ready) {
      write(this.left, untilNext(spin));
      write(this.won, spin.held ? `${money(spin.won)} held for review` : `Won ${money(spin.won)} today`);
      return;
    }
    const gold = isGold(spin);
    const top = money(prizesOn(spin).at(-1));
    write(this.title, gold ? "Your gold spin" : "Your free spin");
    write(this.line, gold ? `Win double, up to ${top}` : `Win up to ${top}`);
    fillCard(this.card, spin.card);
    if (this.gold !== gold) {
      this.gold = gold;
      this.ready.classList.toggle("golden", gold);
      this.face.style.background = littleWheel(gold);
    }
  }
}

// ---------- The wheel's screen ----------

const HOW_TO = "Flick the wheel, or tap it";
// On a device that can't draw the wheel
const NO_WHEEL = "Tap here to spin";
const HELD = "It's over the payout limit, so it's held until an admin releases it.";
const NO_ANSWER = "Couldn't reach the casino. Try again in a moment.";
// How long the bot has to answer, and how long to wait before asking again. After the last one the page gives up
const ANSWER_MS = 6000;
const ASK_AGAIN_MS = [800, 2000];
// The win card keeps this far off the scene's bottom edge
const CARD_EDGE = 6;
// The won coins: how many, how far round the wheel's middle they pop out, and their flight to the balance
const COINS = 11;
const MANY_COINS = 26;
const POP = { near: 14, wide: 52, high: 44 };
const FLIGHT_MS = 900;
const FLIGHT_WAIT_MS = 600;
const COIN_GAP_MS = 48;

const calm = matchMedia("(prefers-reduced-motion: reduce)");

function $(id) {
  return document.getElementById(id);
}

function wait(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

// The promise's answer, or a failure when none came within ms
function within(ms, promise) {
  return Promise.race([
    promise,
    wait(ms).then(() => {
      throw new Error(`no answer in ${ms} ms`);
    }),
  ]);
}

// Whether the bot itself said no, in words for the player. Anything else is an answer that got lost, or a bot that
// broke. A 404 is the hub's own answer while the casino's cog is being reloaded
function refused(e) {
  return e.status >= 400 && e.status < 500 && e.status !== 404;
}

export class SpinScreen {
  // page: sound, currency(), toast(text), and
  //   api(name, data)  asks the bot
  //   spin()           the player's free spin by the newest facts, or null while there is none
  //   casinoOpen()     whether the casino is open
  //   connected()      whether the bot can be asked. Tells the player why when it can't
  //   heard(me)        passes on the player's facts from an answer
  //   balances()       the balance the top bar shows, and the newest one the bot sent
  //   showBalance(n)   puts a number in the top bar
  //   changed()        the player started or stopped spinning
  //   settle()         the coins have landed, so the top bar may show the newest facts
  //   leave(why)       walks back to the menu and says why
  constructor(page) {
    this.page = page;
    // "waiting" for the player's hand, "turning", or "won" until they walk back
    this.phase = "waiting";
    this.how = HOW_TO;
    // While true the top bar keeps the old balance, so it never gives the prize away: from the flick to the last coin
    this.holding = false;
    this.gold = isGold(page.spin());
    this.scene = null;
    this.app = null;
    // Set when this device can't draw the wheel. A press anywhere on the screen then takes the spin without it
    this.blank = false;
    // Set when the bot was asked for the spin and never answered. It may have paid it all the same
    this.unheard = false;
    this.closed = false;
    this.listening = new AbortController();
    this.card = makeCard();
    this.words = make("span");
    $("spin-card").replaceChildren(this.card, this.words);
    this.listen();
    this.draw();
    this.start();
  }

  get title() {
    return this.gold ? "Gold spin" : "Free daily spin";
  }

  get turning() {
    return this.phase === "turning";
  }

  listen() {
    const { signal } = this.listening;
    const stage = $("spin-scene");
    stage.addEventListener(
      "keydown",
      (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          this.press();
        }
      },
      { signal },
    );
    // The wheel answers its own presses; this is for a device that can't draw it
    $("spin").addEventListener("click", () => this.blank && this.press(), { signal });
    $("spin-home").addEventListener("click", () => this.page.leave(""), { signal });
    stage.focus({ preventScroll: true });
  }

  press() {
    if (this.scene) {
      this.scene.tap();
    } else if (this.blank && this.phase === "waiting") {
      this.say("spinning");
      this.ask().then((answer) => !this.closed && this.landed(answer));
    }
  }

  async start() {
    const host = $("spin-scene");
    try {
      const app = new Application();
      await app.init({
        resizeTo: host,
        backgroundAlpha: 0,
        antialias: true,
        autoDensity: true,
        resolution: Math.min(window.devicePixelRatio || 1, 2),
      });
      if (this.closed) {
        app.destroy(true);
        return;
      }
      this.app = app;
      const root = new Container();
      app.stage.addChild(root);
      const { createScene } = await import("./scenes/freespin.js");
      const scene = await createScene(this.stage(app, root));
      if (this.closed) {
        scene.destroy();
        return;
      }
      this.scene = scene;
      this.observer = new ResizeObserver(() => this.layout());
      this.observer.observe(host);
      this.layout();
      host.append(app.canvas);
      // An admin's save while the art loaded
      this.update();
    } catch (e) {
      // Walking away while the art loads takes the graphics from under it
      if (this.closed) {
        return;
      }
      console.error("Vegas: couldn't start the wheel's graphics", e);
      this.blank = true;
      this.how = NO_WHEEL;
      this.draw();
      this.page.toast("This device couldn't draw the wheel. You can still spin.");
    }
  }

  // What the wheel gets to draw with and to act for the player (scenes/freespin.js describes each part)
  stage(app, root) {
    const spin = this.page.spin();
    return {
      app,
      root,
      sound: this.page.sound,
      prizes: spin ? prizesOn(spin) : [0, 0, 0, 0, 0],
      gold: this.gold,
      ask: () => this.ask(),
      say: (what) => this.say(what),
      landed: (answer) => this.landed(answer),
    };
  }

  layout() {
    const host = $("spin-scene");
    if (!this.scene || !host.clientWidth) {
      return;
    }
    this.app.resize();
    this.scene.layout(host.clientWidth, host.clientHeight);
    this.placeCard();
  }

  // Puts the win card where the scene keeps room for it. A tall card on a small screen moves up to stay whole
  placeCard() {
    const high = $("spin-scene").clientHeight;
    const card = $("spin-result");
    const wanted = this.scene ? this.scene.cardTop() : high / 3;
    const lowest = high - card.offsetHeight - CARD_EDGE;
    card.style.setProperty("--card-top", `${Math.max(0, Math.min(wanted, lowest))}px`);
  }

  // The words beside the wheel
  draw() {
    const spin = this.page.spin();
    const waiting = this.phase === "waiting";
    if (waiting && spin) {
      write($("spin-status"), this.how);
      write($("spin-note"), this.gold ? "Every prize is doubled." : "Every slice wins.");
      write(this.words, cardWords(spin.card, true));
      fillCard(this.card, spin.card);
    } else if (this.phase === "won") {
      write($("spin-status"), nextWords(spin));
    }
    $("spin-note").hidden = this.phase === "won";
    $("spin-home").hidden = this.phase !== "won";
  }

  // The bot sent new facts or settings, or time passed. A wheel already turning keeps its prizes until it stops
  update() {
    const spin = this.page.spin();
    if (this.phase === "waiting") {
      if (!spin) {
        this.page.leave(this.page.casinoOpen() ? "The free spin was turned off." : "The casino is closed.");
        return;
      }
      if (!spin.ready) {
        const won = `Your spin went through. You won ${money(spin.won)} ${this.page.currency()}.`;
        this.page.leave(this.unheard ? won : "You already took today's free spin.");
        return;
      }
      this.gold = isGold(spin);
      const prizes = prizesOn(spin);
      if (this.scene && (this.scene.gold !== this.gold || this.scene.prizes.join() !== prizes.join())) {
        this.scene.paint(prizes, this.gold);
      }
    }
    this.draw();
  }

  // ---- A spin ----

  // Asks the bot for the day's spin. An answer can get lost after the bot has paid. Asking again is safe, since it
  // gives the same spin back and pays nothing. Resolves with null when the bot refuses or can't be reached, after
  // saying why
  async ask() {
    if (!this.page.connected()) {
      return null;
    }
    for (const pause of [...ASK_AGAIN_MS, null]) {
      try {
        const answer = await within(ANSWER_MS, this.page.api("free_spin"));
        this.page.heard(answer.me);
        return answer;
      } catch (e) {
        if (refused(e)) {
          this.page.toast(e.message);
          return null;
        }
        console.warn("Vegas: the free spin got no answer", e);
        if (pause !== null) {
          await wait(pause);
        }
      }
    }
    this.unheard = true;
    this.page.toast(NO_ANSWER);
    return null;
  }

  say(what) {
    if (what === "weak") {
      this.how = "Give it a harder flick";
      this.draw();
      return;
    }
    this.how = this.blank ? NO_WHEEL : HOW_TO;
    this.phase = "turning";
    this.holding = true;
    write($("spin-status"), "Spinning...");
    this.page.changed();
  }

  // The wheel stopped on the answer's prize, or no answer came
  landed(answer) {
    this.phase = answer ? "won" : "waiting";
    this.page.changed();
    if (!answer) {
      this.finish();
      return;
    }
    const big = answer.gold || answer.size >= 3;
    this.page.sound.play(big ? "bigwin" : "win");
    $("spin-big").replaceChildren(make("span", "number", money(answer.won)), ` ${this.page.currency()}`);
    $("spin-small").textContent = answer.held ? HELD : "Added to your balance";
    $("spin-result").hidden = false;
    this.placeCard();
    fillCard(this.card, answer.card, true);
    write(this.words, cardWords(answer.card, false));
    this.draw();
    if (document.activeElement === $("spin-scene")) {
      $("spin-home").focus({ preventScroll: true });
    }
    if (answer.held || calm.matches || !this.scene) {
      this.finish();
    } else {
      this.flyCoins(big ? MANY_COINS : COINS).then(() => !this.closed && this.finish());
    }
  }

  finish() {
    this.holding = false;
    this.page.settle();
  }

  // Coins pop out round the wheel's middle, hang for a moment and stream into the balance, which counts up as they land
  async flyCoins(count) {
    const scene = $("spin-scene").getBoundingClientRect();
    const spot = this.scene.coinsFrom();
    const purse = $("purse").getBoundingClientRect();
    const from = { x: scene.left + spot.x, y: scene.top + spot.y };
    const goal = { x: purse.left + 20, y: purse.top + purse.height / 2 };
    const [before, after] = this.page.balances();
    let landed = 0;
    const flights = Array.from({ length: count }, async (_, index) => {
      await flyCoin(from, goal, index);
      if (this.closed) {
        return;
      }
      landed += 1;
      this.page.showBalance(before + Math.round(((after - before) * landed) / count));
      if (landed % 2) {
        this.page.sound.play("chip");
      }
    });
    await Promise.all(flights);
  }

  close() {
    this.closed = true;
    this.holding = false;
    this.listening.abort();
    this.observer?.disconnect();
    try {
      this.scene?.destroy();
      this.app?.destroy(true, { children: true });
    } catch (e) {
      console.warn("Vegas: couldn't tidy up the wheel's graphics", e);
    }
    $("spin-scene").replaceChildren();
    $("coins").replaceChildren();
    $("spin-result").hidden = true;
  }
}

// One coin's flight, over everything on the page. Resolves when it lands
async function flyCoin(from, goal, index) {
  const coin = make("img");
  coin.src = `art/kit/coin-${index % 2 ? "tails" : "heads"}.png`;
  coin.alt = "";
  $("coins").append(coin);
  const angle = Math.random() * Math.PI * 2;
  const reach = POP.near + Math.random() * (POP.wide - POP.near);
  const out = { x: from.x + Math.cos(angle) * reach, y: from.y + Math.sin(angle) * POP.high };
  const at = ({ x, y }, size) => `translate(${x}px, ${y}px) scale(${size})`;
  const hang = at({ x: out.x, y: out.y + 5 }, 1.1);
  const flight = coin.animate(
    [
      { transform: at(from, 0.3), opacity: 0, easing: "cubic-bezier(0.1, 0.8, 0.3, 1)" },
      { transform: at(out, 1.1), opacity: 1, offset: 0.36 },
      { transform: hang, opacity: 1, offset: 0.46, easing: "cubic-bezier(0.55, 0, 0.8, 0.5)" },
      { transform: at(goal, 0.6), opacity: 1 },
    ],
    { duration: FLIGHT_MS, delay: FLIGHT_WAIT_MS + index * COIN_GAP_MS, fill: "both" },
  );
  await flight.finished;
  coin.remove();
}
