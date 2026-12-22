// The free spin's wheel: All In's brass wheel and stand with 20 equal slices in the table's green felt, or all in gold
// for a gold spin. A finger turns it, feels every peg and lets it fly. How hard the flick is sets how long it spins,
// never where it stops: the bot's answer names the prize, and the wheel slows down onto a slice that pays it. Angles
// are degrees clockwise from the top, the way the pointer reads them. freespin.js runs the screen around it.
import { Circle, Container, Graphics, Rectangle, Sprite, Text } from "../vendor/pixi.min.mjs";
import { PLACES, short } from "../freespin.js";
import {
  CENTER,
  clamp,
  FACE,
  HUB,
  loadWheelArt,
  makeBulbs,
  makeHall,
  makeHub,
  makePointer,
  makeRim,
  makeShade,
  makeShadow,
  makeStand,
  mod,
  onCircle,
  PEG_RING,
  RIM,
  wedge,
} from "./allin.js";
import { loadArt, rainCoins, sparkle } from "./art.js";
import { wait } from "./kit.js";

// The part of All In's scene that shows, in its pixels: closer round the wheel, so the wheel is bigger on a phone. A
// wide scene lower than SHORT_PX (a phone held sideways) shows the wheel without its stand
const WHOLE = { x: 30, y: 24, width: 500, height: 680 };
const WHEEL_ONLY = { x: 30, y: 24, width: 500, height: 462 };
const SHORT_PX = 460;
const BULBS = 40;
const BULB_SIZE = 0.875;
const SLICE = 360 / PLACES.length;
// The biggest size of prize, on the one slice that shades from the rim to the hub
const TOP = 4;
const DIGITS = '"Vegas Slab", "Rockwell Extra Bold", Georgia, serif';

// Greens for the everyday prizes, then cream, burgundy and gold as they grow
const GREEN = {
  sizes: [
    { fill: 0x0a3d21, ink: 0xe9cf7f },
    { fill: 0x17703f, ink: 0xf6ecd2 },
    { fill: 0xf3e6c4, ink: 0x0b4424 },
    { fill: 0x8e1a28, ink: 0xf8dc85 },
    { fill: 0xe8b746, ink: 0x4e0a10 },
  ],
  top: [0xb98928, 0xd9a83f, 0xf0c862, 0xfbe08c, 0xf3cd68, 0xd9a43a, 0xa9741b],
  under: 0x062814,
};
// A gold spin: bronze, gold and pale gold, with a ruby for the top prize
const GOLDEN = {
  sizes: [
    { fill: 0x7b5110, ink: 0xffeeb8 },
    { fill: 0xd9a83a, ink: 0x3a2306 },
    { fill: 0xfff0c2, ink: 0x7a4f10 },
    { fill: 0x4a0a12, ink: 0xf8dc85 },
    { fill: 0xc8202f, ink: 0xfff3cf },
  ],
  top: [0x8e0f1b, 0xb51a28, 0xd02634, 0xe03a45, 0xcc2331, 0xa9141f, 0x7d0c17],
  under: 0x3a2306,
};

// The flick, in degrees a millisecond: under WEAKEST it doesn't count as a spin, and the wheel flies between SLOWEST
// and FASTEST. A tap rocks the wheel back WIND_BACK degrees over WIND_MS, then pushes it to TAP_SPEED over PUSH_MS
const WEAKEST = 0.12;
const SLOWEST = 1.1;
const FASTEST = 2.8;
const TAP_SPEED = 1.7;
const PUSH_MS = 240;
const WIND_MS = 190;
const WIND_BACK = 9;
// A spin takes this long from the hand to the stop, by how hard the flick was, plus up to one more turn. However late
// the bot's answer comes, the wheel still slows for LEAST_STOP_MS. POWER is how sharply it gives its speed up. Someone
// who asked their device for less motion gets CALM_MS
const SHORTEST_MS = 4200;
const LONGEST_MS = 5800;
const LEAST_STOP_MS = 2600;
const CALM_MS = 700;
const POWER = 3.2;
// How far from a slice's middle it may stop, clear of the pegs at the slice's edges
const SPREAD = 5.6;
// With nobody holding it, a drifting wheel loses its speed over about this long
const DRIFT_MS = 260;
// The pointer: how far a peg bends it (radians) and over how many degrees. Clacks are at least CLACK_GAP_MS apart
const FLAP = 0.34;
const CONTACT = 3;
const CLACK_GAP_MS = 34;
// The face is drawn this many times, each a little behind the last, so a fast wheel blurs instead of flickering
const TRAIL = 15;

const calm = matchMedia("(prefers-reduced-motion: reduce)");

async function loadDigits() {
  try {
    await document.fonts.load(`24px ${DIGITS}`, "0123456789KMB.");
  } catch (e) {
    console.warn("Vegas: couldn't load the wheel's numbers", e);
  }
}

// A prize written down its slice, each mark upright under the pointer and smaller toward the hub. A decimal point stays
// beside its digit, so 1.5M reads "1." "5" "M"
function digitsOf(prize, ink) {
  const pile = new Container();
  const marks = short(prize).match(/\d\.?|[KMB]/g);
  // The first mark is clear of the pointer's tip, which reaches a little past the pegs
  let radius = PEG_RING - 13;
  let size = { 1: 38, 2: 37, 3: 34, 4: 30 }[marks.length] ?? 25;
  for (const words of marks) {
    const mark = new Text({ text: words, style: { fontFamily: DIGITS, fontSize: size, fill: ink }, resolution: 4 });
    mark.anchor.set(0.5);
    mark.y = -radius + size * 0.46;
    const room = 1.7 * Math.abs(mark.y) * Math.tan(((SLICE / 2) * Math.PI) / 180);
    mark.scale.set(Math.min(1, room / mark.width));
    radius -= size * 0.84;
    size *= 0.88;
    pile.addChild(mark);
  }
  return pile;
}

function makePegs() {
  const pegs = new Graphics();
  PLACES.forEach((_, place) => {
    const { x, y } = onCircle((place + 0.5) * SLICE, PEG_RING);
    pegs.circle(x + 1, y + 1.5, 4.4).fill({ color: 0x000000, alpha: 0.4 });
    pegs.circle(x, y, 4.4).fill(0x6e4a12);
    pegs.circle(x, y, 3.3).fill(0xe9c66a);
    pegs.circle(x - 1, y - 1, 1.3).fill({ color: 0xffffff, alpha: 0.85 });
  });
  return pegs;
}

function makeFace(prizes, look) {
  const face = new Container();
  const paint = new Graphics();
  paint.circle(0, 0, FACE).fill(look.under);
  PLACES.forEach((size, place) => {
    const from = (place - 0.5) * SLICE;
    if (size === TOP) {
      look.top.forEach((color, step) => wedge(paint, 0, FACE * (1 - step * 0.12), from, from + SLICE).fill(color));
    } else {
      wedge(paint, 0, FACE, from, from + SLICE).fill(look.sizes[size].fill);
    }
  });
  PLACES.forEach((_, place) => {
    const inner = onCircle((place + 0.5) * SLICE, HUB);
    const outer = onCircle((place + 0.5) * SLICE, FACE);
    paint.moveTo(inner.x, inner.y).lineTo(outer.x, outer.y);
  });
  paint.stroke({ width: 1.8, color: 0xd2a94a, alpha: 0.95 });
  face.addChild(paint);
  PLACES.forEach((size, place) => {
    const pile = digitsOf(prizes[size], look.sizes[size].ink);
    pile.angle = place * SLICE;
    face.addChild(pile);
  });
  face.addChild(makePegs());
  return face;
}

// A curved arrow beside the rim that says the wheel can be turned, and which way. Gone at the first touch
function makeHint() {
  const hint = new Graphics();
  const reach = RIM + 17;
  const from = onCircle(38, reach);
  hint.moveTo(from.x, from.y).arc(0, 0, reach, ((38 - 90) * Math.PI) / 180, ((70 - 90) * Math.PI) / 180);
  hint.stroke({ width: 7, color: 0xfff1bd, cap: "round" });
  const [tip, left, right] = [onCircle(76, reach), onCircle(69, RIM + 6), onCircle(69, RIM + 28)];
  hint.moveTo(tip.x, tip.y).lineTo(left.x, left.y).lineTo(right.x, right.y).closePath().fill(0xfff1bd);
  hint.position.set(CENTER.x, CENTER.y);
  return hint;
}

// How bright each bulb is, 0 to 1: a gentle shimmer at rest, a chase that turns with the wheel, and a flashing win
function bulbLevel(mode, index, since, angle) {
  if (mode === "spin") {
    return mod(index - Math.floor(angle / 9), 4) < 2 ? 1 : 0.15;
  }
  if (mode === "win" && since < 1300) {
    return Math.floor(since / 110) % 2 ? 0.35 : 1;
  }
  if (mode === "win") {
    return mod(index - Math.floor(since / 60), 3) === 0 ? 1 : 0.35;
  }
  return 0.72 + 0.14 * Math.sin(since / 650 + index * 0.85);
}

// stage: app, root and sound, prizes (what each size pays on this wheel, smallest first), gold, and
//   ask()          asks the bot for the spin: resolves with its answer ({size, prizes, gold, ...}), or null for none
//   say(what)      "weak" when a flick was too soft to count, "spinning" when the wheel is off, just before ask()
//   landed(answer) the wheel stopped on the answer's prize, or no answer came (null) and it can be spun again
export async function createScene(stage) {
  const [art] = await Promise.all([loadWheelArt(), loadArt(), loadDigits()]);
  return new PrizeWheel(stage, art);
}

class PrizeWheel {
  constructor(stage, art) {
    this.stage = stage;
    // The face's turn, the way it last went (1 is clockwise), and how fast it drifts when nobody holds it
    this.angle = -SLICE * 1.4;
    this.way = 1;
    this.velocity = 0;
    // The finger on the wheel, the spin under way ({ends, at(now), answer}), and whether the day's spin has landed
    this.grip = null;
    this.spin = null;
    this.done = false;
    this.closed = false;
    this.lights = { mode: "rest", since: performance.now() };
    // The pointer's last kick from a peg, when the last clack sounded, and the last frame's time and angle
    this.flap = { at: 0, from: 0 };
    this.lastClack = 0;
    this.last = { at: performance.now(), angle: this.angle };
    this.build(art);
    this.layout(stage.app.screen.width, stage.app.screen.height);
    this.paint(stage.prizes, stage.gold);
    this.frame = () => this.tick(performance.now());
    stage.app.ticker.add(this.frame);
    // Pixi passes on no cancelled touch, so the canvas is watched for one
    this.canvas = stage.app.canvas;
    this.cancelled = (event) => this.drop(event);
    this.canvas.addEventListener("pointercancel", this.cancelled);
  }

  build(art) {
    this.root = new Container();
    this.stage.root.addChild(this.root);
    this.stand = makeStand(art.stand);
    this.trail = Array.from({ length: TRAIL }, () => {
      const copy = new Sprite();
      copy.anchor.set(0.5);
      return copy;
    });
    this.disc = new Container({ label: "disc" });
    this.others = new Graphics();
    this.others.alpha = 0;
    this.flare = new Graphics();
    this.flare.blendMode = "add";
    this.flare.alpha = 0;
    this.disc.addChild(this.others, this.flare);
    this.bulbs = makeBulbs(BULBS);
    this.bulbs.forEach((bulb) => bulb.scale.set(BULB_SIZE));
    this.wheel = new Container({ label: "wheel" });
    this.wheel.position.set(CENTER.x, CENTER.y);
    this.wheel.addChild(makeRim(), ...this.trail, this.disc, makeShade(), ...this.bulbs, makeHub());
    this.wheel.eventMode = "static";
    this.wheel.cursor = "grab";
    this.wheel.hitArea = new Circle(0, 0, RIM + 18);
    this.wheel.on("pointerdown", (event) => this.grab(event));
    this.wheel.on("globalpointermove", (event) => this.drag(event));
    this.wheel.on("pointerup", (event) => this.letGo(event));
    this.wheel.on("pointerupoutside", (event) => this.letGo(event));
    this.pointer = makePointer();
    this.hint = makeHint();
    this.rain = new Container();
    this.sparks = new Container();
    this.root.addChild(makeHall(art.hall), this.rain, this.stand, makeShadow());
    this.root.addChild(this.wheel, this.hint, this.pointer, this.sparks);
  }

  // Paints these prizes on the wheel, green or gold. The face is one picture, sharp enough for the size it shows at
  paint(prizes, gold) {
    this.prizes = [...prizes];
    this.gold = gold;
    const { renderer } = this.stage.app;
    const face = makeFace(prizes, gold ? GOLDEN : GREEN);
    const texture = renderer.generateTexture({
      target: face,
      frame: new Rectangle(-FACE, -FACE, FACE * 2, FACE * 2),
      resolution: clamp(Math.ceil(1.15 * this.root.scale.x * renderer.resolution), 2, 4),
      antialias: true,
    });
    face.destroy({ children: true });
    this.trail.forEach((copy) => {
      copy.texture = texture;
    });
    this.painted?.destroy(true);
    this.painted = texture;
    this.stand.plate.text = gold ? "Gold spin" : "Free spin";
  }

  layout(width, height) {
    this.space = { width, height };
    this.short = width > height && height < SHORT_PX;
    const view = this.short ? WHEEL_ONLY : WHOLE;
    const scale = Math.min(width / view.width, height / view.height);
    this.root.scale.set(scale);
    this.root.position.set(
      (width - view.width * scale) / 2 - view.x * scale,
      (height - view.height * scale) / 2 - view.y * scale,
    );
  }

  // Where the win card starts, in CSS pixels down the scene: on the stand under the wheel's rim, or over the lower half
  // of a wheel shown without its stand
  cardTop() {
    return this.root.position.y + (CENTER.y + (this.short ? 28 : RIM + 8)) * this.root.scale.y;
  }

  // The wheel's middle, where the won coins leave from, in CSS pixels of the scene
  coinsFrom() {
    const { x, y } = this.root.position;
    return { x: x + CENTER.x * this.root.scale.x, y: y + CENTER.y * this.root.scale.y };
  }

  // ---- The hand ----

  fingerAngle(event) {
    const at = this.wheel.toLocal(event.global);
    return (Math.atan2(at.y, at.x) * 180) / Math.PI;
  }

  grab(event) {
    if (this.spin || this.done || this.grip) {
      return;
    }
    this.velocity = 0;
    const path = [{ at: performance.now(), angle: this.angle }];
    this.grip = { id: event.pointerId, last: this.fingerAngle(event), moved: 0, path };
    this.wheel.cursor = "grabbing";
    this.hint.visible = false;
  }

  drag(event) {
    const grip = this.grip;
    if (!grip || event.pointerId !== grip.id) {
      return;
    }
    const now = performance.now();
    const finger = this.fingerAngle(event);
    const step = mod(finger - grip.last + 180, 360) - 180;
    grip.last = finger;
    grip.moved += Math.abs(step);
    this.turnTo(this.angle + step, now);
    // The flick is read from the finger's last moments
    grip.path.push({ at: now, angle: this.angle });
    while (grip.path.length > 2 && now - grip.path[0].at > 90) {
      grip.path.shift();
    }
  }

  letGo(event) {
    const grip = this.grip;
    if (!grip || event.pointerId !== grip.id) {
      return;
    }
    this.drop(event);
    if (grip.moved < 2) {
      this.tap();
      return;
    }
    const [first, last] = [grip.path[0], grip.path.at(-1)];
    const still = performance.now() - last.at > 80;
    const speed = still ? 0 : (last.angle - first.angle) / Math.max(8, last.at - first.at);
    if (Math.abs(speed) < WEAKEST) {
      this.velocity = speed;
      this.stage.say("weak");
      return;
    }
    this.launch(speed, 0);
  }

  // The finger is gone, or a phone took the touch away
  drop(event) {
    if (this.grip?.id === event.pointerId) {
      this.grip = null;
      this.wheel.cursor = "grab";
    }
  }

  // A tap, or Enter on the keyboard: the wheel rocks back as a hand takes it, then goes
  async tap() {
    if (this.spin || this.done || this.grip) {
      return;
    }
    this.hint.visible = false;
    this.velocity = 0;
    const from = this.angle;
    const start = performance.now();
    const windBack = (now) => (WIND_BACK * (1 - Math.cos(Math.PI * clamp((now - start) / WIND_MS, 0, 1)))) / 2;
    this.spin = { ends: Infinity, at: (now) => from - windBack(now) };
    await wait(calm.matches ? 0 : WIND_MS);
    if (!this.closed) {
      this.launch(TAP_SPEED, PUSH_MS);
    }
  }

  // ---- A spin ----

  // The wheel leaves the hand at the hand's own speed, or is pushed up to `flick` over `push` ms, and keeps it until
  // the bot answers
  async launch(flick, push) {
    const way = Math.sign(flick);
    const speed = clamp(Math.abs(flick), SLOWEST, FASTEST);
    const start = performance.now();
    const from = this.angle;
    const gone = (t) => speed * (t < push ? (t * t) / (2 * push) : t - push / 2);
    this.spin = { ends: Infinity, at: (now) => from + way * gone(Math.max(0, now - start)) };
    this.setLights("spin");
    this.stage.say("spinning");
    const [answer] = await Promise.all([this.stage.ask(), wait(push)]);
    if (this.closed) {
      return;
    }
    if (!answer) {
      this.spin = null;
      this.velocity = way * speed;
      this.setLights("rest");
      this.stage.landed(null);
      return;
    }
    // The bot's prizes are the ones that count: they may have changed since the wheel was painted
    if (answer.gold !== this.gold || answer.prizes.join() !== this.prizes.join()) {
      this.paint(answer.prizes, answer.gold);
    }
    const hard = (speed - SLOWEST) / (FASTEST - SLOWEST);
    const wanted = SHORTEST_MS + (LONGEST_MS - SHORTEST_MS) * hard - (performance.now() - start);
    this.slowDown(answer, way * speed, calm.matches ? CALM_MS : Math.max(LEAST_STOP_MS, wanted));
  }

  // Gives the speed up over about `ms`, and exactly enough turns to stop on one of the slices that pay the prize
  slowDown(answer, velocity, ms) {
    const now = performance.now();
    const from = this.spin.at(now);
    const [way, speed] = [Math.sign(velocity), Math.abs(velocity)];
    const places = PLACES.flatMap((size, place) => (size === answer.size ? [place] : []));
    const place = places[Math.floor(Math.random() * places.length)];
    const goal = -(place * SLICE + (Math.random() * 2 - 1) * SPREAD);
    const least = (speed * ms) / POWER;
    const travel = least + mod(way * (goal - from) - least, 360);
    const lasts = (travel * POWER) / speed;
    this.spin = {
      answer,
      place,
      ends: now + lasts,
      at: (when) => from + way * travel * (1 - (1 - clamp((when - now) / lasts, 0, 1)) ** POWER),
    };
  }

  // ---- Turning ----

  turnTo(angle, now) {
    const before = this.angle;
    this.angle = angle;
    if (angle !== before) {
      this.way = Math.sign(angle - before);
    }
    if (Math.floor((angle + SLICE / 2) / SLICE) !== Math.floor((before + SLICE / 2) / SLICE)) {
      this.flap = { at: now, from: FLAP * this.way };
      if (now - this.lastClack >= CLACK_GAP_MS) {
        this.lastClack = now;
        this.stage.sound.play("clack");
      }
    }
  }

  // The pointer bends as a peg pushes its tip, snaps back as the peg slips past and wobbles to rest
  swing(now) {
    const since = now - this.flap.at;
    let lean = this.flap.from * Math.exp(-since / 90) * Math.cos((since / 150) * Math.PI * 2);
    const near = (mod(this.angle, SLICE) - SLICE / 2) * this.way;
    if (near > -CONTACT && near <= 0) {
      lean = this.way * Math.max(FLAP * (1 + near / CONTACT), lean * this.way);
    }
    this.pointer.rotation = -lean;
  }

  // Shows the face at its angle, with copies trailing behind it when it is fast
  smear(gap) {
    const behind = clamp(((this.angle - this.last.angle) / gap) * 17, -40, 40);
    const fast = Math.abs(behind) > 0.7;
    this.trail.forEach((copy, index) => {
      copy.visible = fast || index === TRAIL - 1;
      copy.alpha = fast ? 1 / (index + 1) : 1;
      copy.angle = this.angle - (behind * (TRAIL - 1 - index)) / TRAIL;
    });
    this.disc.angle = this.angle;
  }

  tick(now) {
    const gap = Math.max(1, now - this.last.at);
    const spin = this.spin;
    if (spin) {
      this.turnTo(spin.at(Math.min(now, spin.ends)), now);
      if (now >= spin.ends) {
        this.stop(spin);
      }
    } else if (!this.grip && Math.abs(this.velocity) > 0.002) {
      this.velocity *= Math.exp(-gap / DRIFT_MS);
      this.turnTo(this.angle + this.velocity * gap, now);
    }
    this.smear(gap);
    this.last = { at: now, angle: this.angle };
    this.swing(now);
    this.light(now);
    this.hint.alpha = 0.55 + 0.45 * Math.sin(now / 260);
    this.hint.angle = 4 * Math.sin(now / 260);
  }

  setLights(mode) {
    this.lights = { mode, since: performance.now() };
  }

  // The bulbs, and after a win the winning slice lit up with the others darkened
  light(now) {
    const since = now - this.lights.since;
    this.bulbs.forEach((bulb, index) => {
      const level = bulbLevel(this.lights.mode, index, since, this.angle);
      bulb.on.alpha = 0.25 + 0.75 * level;
      bulb.halo.alpha = level;
    });
    if (this.done) {
      this.others.alpha = 0.55 * clamp(since / 260, 0, 1);
      this.flare.alpha = 0.06 + 0.24 * Math.abs(Math.cos(since / 190)) * Math.max(0.3, 1 - since / 2600);
    }
  }

  // ---- The win ----

  stop({ answer, place }) {
    this.spin = null;
    this.velocity = 0;
    this.done = true;
    this.wheel.cursor = "default";
    const from = (place - 0.5) * SLICE;
    wedge(this.others, 0, FACE, from + SLICE, from + 360).fill(0x050302);
    wedge(this.flare, HUB, FACE, from, from + SLICE).fill(0xffe7a0);
    this.setLights("win");
    this.celebrate(answer.size);
    this.stage.landed(answer);
  }

  // Sparkles over the winning slice, more round the rim for a bigger prize, and a rain of coins for the top one
  celebrate(size) {
    const more = size === TOP ? [-70, 70, -30, 40, 0, -55, 60] : size === TOP - 1 || this.gold ? [-34, 34] : [];
    sparkle(this.sparks, CENTER.x, CENTER.y - FACE * 0.7, 1000);
    more.forEach((angle, index) => {
      const { x, y } = onCircle(angle, RIM);
      setTimeout(() => !this.closed && sparkle(this.sparks, CENTER.x + x, CENTER.y + y, 1000), 180 * (index + 1));
    });
    if (size === TOP && !calm.matches) {
      const { x, y } = this.root.position;
      const scale = this.root.scale.x;
      const { width, height } = this.space;
      rainCoins(this.rain, {
        left: -x / scale,
        top: -y / scale,
        right: (width - x) / scale,
        bottom: (height - y) / scale,
      });
    }
  }

  destroy() {
    this.closed = true;
    this.stage.app.ticker?.remove(this.frame);
    this.canvas.removeEventListener("pointercancel", this.cancelled);
  }
}
