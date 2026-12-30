// Carrying a game or a folder by hand: a finger resting on it, or a mouse dragging it, lifts it, the others make room
// where it would land, and letting go puts it there. arrange.js knows what each place means; this file follows the
// pointer. The themes carry differently. In the Standard theme a smaller copy of the card follows the pointer, and the
// card itself is the gap it would fall into. In the Orb the pod slides along its ring like a bead.
import { calm } from "./comfort.js";
import { $, clamp, el } from "./dom.js";

// A game's handle (arrange.js) lifts it as soon as the pointer moves. Anywhere else on it a finger may be scrolling.
// How long one rests on a game before it lifts: in the menu long enough that a slow tap still opens the game, and
// shorter once the player is arranging
const HOLD_MENU_MS = 450;
const HOLD_MS = 200;
// How far a finger may drift while it rests, and how far a mouse goes before its press is a drag
const DRIFT = 10;
const MOUSE_DRAG = 5;
// How long the carried game is over a place before the others make room, at rest over another game before the two show
// as a folder, and outside an open folder before it closes
const ROOM_MS = 70;
const TAKE_MS = 260;
const LEAVE_MS = 240;
// A hand is never quite still, so a game that stays within this many pixels is at rest
const RESTING = 8;
// The share of a place to each side of its middle that means "into this one", and the outer rest "before" or "after"
// it. Rows are mostly passed on the way to a place among them, so theirs is smaller
const MIDDLE = 0.27;
const ROW_MIDDLE = 0.22;
// How much a card shrinks in hand, and how near its middle comes to the pointer, so that what the player sees over a
// place and what they point at are the same. A row of a list keeps its width. One held by its dots keeps them under
// the pointer instead
const CARD = { scale: 0.74, x: 0.3, y: 0.3 };
const ROW = { scale: 0.97, x: 1, y: 0.4 };
// Near the top or bottom edge the page scrolls, this many pixels a millisecond at most. In a low window the edges are
// narrower, so that there is still room between them
const EDGE = 72;
const EDGE_SHARE = 0.25;
const EDGE_SPEED = 0.9;
// How far past an open folder's box still counts as in it
const BOX_SLACK = 20;
// How far past the last pod on the ring the finger is when the ring turns, in rows, and how long each row takes
const TURN_PAST = 0.55;
const TURN_MS = 240;
const LAND_MS = 200;
const GULP_MS = 280;
// Moves further apart than this are glided over, up to the longest wait
const SPARSE_MS = 50;
const SPARSE_MAX_MS = 200;
// The click that comes after letting go is not a tap
const CLICK_MS = 400;

const point = (event) => [event.clientX, event.clientY];

// Where a card's place is on the screen, without the glide it may be on
function placeOf(card) {
  const parent = card.offsetParent;
  const box = parent.getBoundingClientRect();
  const scrolled = parent === document.body ? 0 : parent.scrollTop;
  const [width, height] = [card.offsetWidth, card.offsetHeight];
  return { left: box.left + card.offsetLeft, top: box.top + card.offsetTop - scrolled, width, height };
}

// The Standard theme's cards, in the menu or in the box of an open folder
class Cards {
  constructor(games) {
    this.games = games;
    this.slots = null;
  }

  box() {
    return this.games.querySelector(".folder-view:not(.closing) .folder-games");
  }

  grab() {}

  lift(card, from, [x, y], byDots) {
    const way = this.games.classList.contains("grid") ? CARD : ROW;
    const [cx, cy] = [from.left + from.width / 2, from.top + from.height / 2];
    const near = byDots ? [way.scale, way.scale] : [way.x, way.y];
    this.start = [x, y];
    this.from = from;
    this.offset = [(cx - x) * near[0], (cy - y) * near[1]];
    this.copy = card.cloneNode(true);
    delete this.copy.dataset.key;
    this.copy.classList.remove("pressed", "in-hand");
    // Decoded with the page, or the copy would show its picture a frame late
    this.copy.querySelectorAll("img").forEach((img) => (img.decoding = "sync"));
    this.ghost = el("div", "carried");
    this.ghost.setAttribute("aria-hidden", "true");
    Object.assign(this.ghost.style, {
      left: `${from.left}px`,
      top: `${from.top}px`,
      width: `${from.width}px`,
      height: `${from.height}px`,
    });
    this.ghost.append(this.copy);
    this.games.append(this.ghost);
    this.look = `translate(${x + this.offset[0] - cx}px, ${y + this.offset[1] - cy}px) scale(${way.scale})`;
    this.copy.style.transform = this.look;
    if (!calm.matches) {
      this.copy.animate([{ transform: "none" }, { transform: this.look }], { duration: 160, easing: "ease-out" });
    }
    const [bar, tools] = [document.querySelector(".bar"), $("tools")].map((node) => node.getBoundingClientRect());
    this.edges = [bar.bottom, tools.top];
  }

  follow([x, y]) {
    this.moved = `translate3d(${x - this.start[0]}px, ${y - this.start[1]}px, 0)`;
    this.ghost.style.transform = this.moved;
  }

  // Where every card's place is, without the glide it may be on, inside the box or the page that scrolls them
  measure() {
    const cards = (this.box() ?? this.games).querySelectorAll(":scope > .card");
    this.slots = [...cards].map((card) => ({
      left: card.offsetLeft,
      top: card.offsetTop,
      width: card.offsetWidth,
      height: card.offsetHeight,
    }));
    this.parent = cards[0]?.offsetParent ?? document.body;
  }

  // The place under the middle of the copy, or the nearest one
  spot(at) {
    const [x, y] = [at[0] + this.offset[0], at[1] + this.offset[1]];
    this.point = [x, y];
    const box = this.box()?.parentElement.getBoundingClientRect();
    const outside = (low, value, high) => value < low - BOX_SLACK || value > high + BOX_SLACK;
    if (box && (outside(box.left, x, box.right) || outside(box.top, y, box.bottom))) {
      return { out: true };
    }
    if (!this.slots) {
      this.measure();
    }
    const parent = this.parent.getBoundingClientRect();
    this.point = [x - parent.left, y - parent.top + (this.box()?.scrollTop ?? 0)];
    return nearest(this.slots, ...this.point);
  }

  scroll([, y], ms) {
    const box = this.box();
    const around = box?.getBoundingClientRect();
    const [top, bottom] = box ? [around.top, around.bottom] : this.edges;
    const edge = Math.min(EDGE, (bottom - top) * EDGE_SHARE);
    const past = Math.max(0, y - bottom + edge) - Math.max(0, top + edge - y);
    if (past) {
      (box ?? document.scrollingElement).scrollTop += Math.round(clamp(past / edge, -1, 1) * EDGE_SPEED * ms);
    }
  }

  // Glides the copy to the card it lands on or in, then `done` shows the real one
  land(card, into, done) {
    const { ghost, copy, from, look, moved } = this;
    // Once only: a glide cut short by the next game picked up still comes to its end later
    const finish = () => {
      if (ghost.isConnected) {
        ghost.remove();
        done();
      }
    };
    if (calm.matches || !card) {
      finish();
      return () => {};
    }
    const to = placeOf(card);
    ghost.classList.add("landing");
    const size = into ? 0.2 : to.width / from.width;
    const place = `translate3d(${to.left + to.width / 2 - from.left - from.width / 2}px, ${
      to.top + to.height / 2 - from.top - from.height / 2
    }px, 0)`;
    const timing = { duration: LAND_MS, easing: "cubic-bezier(0.2, 0.8, 0.2, 1)", fill: "forwards" };
    copy.animate([{ transform: look }, { transform: `scale(${size})`, opacity: into ? 0 : 1 }], timing);
    ghost.animate([{ transform: moved }, { transform: place }], timing).finished.then(finish, () => {});
    return finish;
  }
}

// Which place is under a point, on which side of its middle, and whether it is right over it
function nearest(slots, x, y) {
  const last = slots.length - 1;
  const end = slots[last];
  if (y > end.top + end.height || (y > end.top && x > end.left + end.width)) {
    return { index: last, side: 1, middle: false };
  }
  const away = ({ left, top, width, height }) =>
    Math.hypot(Math.max(left - x, 0, x - left - width), Math.max(top - y, 0, y - top - height));
  const index = slots.reduce((best, slot, i) => (away(slot) < away(slots[best]) ? i : best), 0);
  const slot = slots[index];
  const [dx, dy] = [(x - slot.left) / slot.width - 0.5, (y - slot.top) / slot.height - 0.5];
  // One under the other, a list's rows are passed up and down. A grid's cards are passed sideways
  const rows = slots.length > 1 && slots.every((other) => other.left === slots[0].left);
  const middle = rows ? Math.abs(dy) < ROW_MIDDLE : Math.max(Math.abs(dx), Math.abs(dy)) < MIDDLE;
  // Straight above or below the middle of a card, a game may be on its way there, so it is on neither side of that
  // card, which stays where it is
  const side = rows || Math.abs(dx) >= MIDDLE ? Math.sign(rows ? dy : dx) : 0;
  return { index, side, middle };
}

// The Orb's pods. menu.js knows the ring: `ring.at(y)` is the place in the list at a height, `ring.ends()` the first
// and last places it shows, `ring.row()` how far apart they are, `ring.carry(key, place)` puts the pod in hand at one,
// and `ring.turn(step)` turns it by one row
class Pods {
  constructor(ring) {
    this.ring = ring;
    this.turned = 0;
  }

  // Before anything else changes, so the ring doesn't turn to the pod while it is in hand
  grab(card, from, [, y]) {
    this.key = card.dataset.key;
    this.ring.settle();
    const index = Math.round(this.ring.at(from.top + from.height / 2));
    this.grip = this.ring.at(y) - index;
    this.ring.carry(this.key, index);
  }

  lift(card, from, at) {
    this.follow(at);
  }

  follow([, y]) {
    this.wanted = this.ring.at(y) - this.grip;
    const [first, last] = this.ring.ends();
    this.place = clamp(this.wanted, first - 0.4, last + 0.4);
    this.ring.carry(this.key, this.place);
  }

  measure() {}

  spot() {
    const index = Math.max(0, Math.round(this.place));
    const off = this.place - index;
    this.point = [0, this.place * this.ring.row()];
    // An open folder's ring starts with the way back out of it
    const out = this.ring.back() ? 1 : 0;
    const middle = Math.abs(off) < ROW_MIDDLE;
    return index < out ? { out: true } : { index: index - out, side: off < 0 ? -1 : 1, middle };
  }

  scroll(at, ms, time) {
    const [first, last] = this.ring.ends();
    const past = Math.max(0, this.wanted - last - TURN_PAST) - Math.max(0, first - TURN_PAST - this.wanted);
    if (past && time - this.turned > TURN_MS) {
      this.turned = time;
      this.ring.turn(Math.sign(past));
    }
  }

  // The pod glides from the finger to its row by itself. One that took it in, opened up around it, closes with a gulp
  land(card, into, done) {
    this.ring.carry(null);
    done();
    if (into && card && !calm.matches) {
      const pod = card.querySelector(".pod");
      const rest = getComputedStyle(pod).transform;
      pod.animate([{ transform: "scale(1.42)" }, { transform: "scale(0.9)" }, { transform: rest }], GULP_MS);
    }
    return () => {};
  }
}

export class Carry {
  constructor(arranger, ring) {
    this.arranger = arranger;
    this.ring = ring;
    this.games = $("games");
    // A finger or a mouse button that is down on a game, and the same once it has lifted the game
    this.press = null;
    this.held = null;
    // Ends the glide of the last game let go of
    this.landing = () => {};
    this.dropped = -CLICK_MS;
    this.games.addEventListener("pointerdown", (event) => this.pressed(event));
    this.games.addEventListener("contextmenu", (event) => this.press && event.preventDefault());
    this.holdPage = (event) => this.held && event.cancelable && event.preventDefault();
  }

  // A listener that may hold the page still makes every scroll wait for it first, so the menu has none until the player
  // arranges. The hold that opens the mode locks the page instead (menu.css)
  listen(on) {
    this.games[on ? "addEventListener" : "removeEventListener"]("touchmove", this.holdPage, { passive: false });
  }

  justDropped() {
    return performance.now() - this.dropped < CLICK_MS;
  }

  pressed(event) {
    const card = event.target.closest(".card[data-key]");
    const mouse = event.pointerType === "mouse";
    if (!card || !event.isPrimary || event.button !== 0 || this.held || !this.arranger.canLift(mouse)) {
      return;
    }
    this.forget();
    const listening = new AbortController();
    const [from, at] = [point(event), point(event)];
    const byDots = Boolean(event.target.closest(".grip"));
    const press = { id: event.pointerId, mouse, byDots, card, from, at, last: at, when: 0, wait: 0, listening };
    this.press = press;
    if (!mouse) {
      press.timer = setTimeout(() => this.lift(), this.arranger.isOpen() ? HOLD_MS : HOLD_MENU_MS);
    }
    this.follow(press, event.target, { signal: listening.signal, capture: true, passive: true });
  }

  // A finger's touch events go to the node it came down on, even once that is redrawn elsewhere or gone, and keep
  // coming when the browser takes the finger for a scroll. So they lead, and pointer events serve the mouse and a pen
  follow(press, node, options) {
    const own = (act) => (event) => event.pointerId === press.id && act(event);
    // A mouse button let go of outside the window tells nobody, until the mouse comes back without it
    const moved = (event) => (press.mouse && !event.buttons ? this.end(false) : this.moved(point(event)));
    document.addEventListener("pointermove", own(moved), options);
    document.addEventListener("pointerup", own(() => this.end(true)), options);
    document.addEventListener("pointercancel", own((event) => {
      if (!this.held || event.pointerType !== "touch") {
        this.end(false);
      }
    }), options);
    node.addEventListener("touchmove", (event) => this.moved(point(event.targetTouches[0])), options);
    node.addEventListener("touchend", () => this.end(true), options);
    node.addEventListener("touchcancel", () => this.end(false), options);
    // A list that starts to scroll takes the finger with it
    window.addEventListener("scroll", () => !this.held && this.forget(), options);
    document.addEventListener("visibilitychange", () => this.end(false), options);
    window.addEventListener("resize", () => this.end(false), options);
    // Not every card's blur, which moving its node to make room brings about
    window.addEventListener("blur", (event) => event.target === window && this.end(false), options);
  }

  moved(at) {
    const { press } = this;
    // A finger's move comes as a pointer event and as a touch event
    if (at[0] === press.at[0] && at[1] === press.at[1]) {
      return;
    }
    const now = performance.now();
    Object.assign(press, { last: this.where(now), at, when: now, wait: now - press.when });
    if (this.held) {
      return;
    }
    const far = Math.hypot(at[0] - press.from[0], at[1] - press.from[1]);
    if ((press.mouse || press.byDots) && far >= MOUSE_DRAG) {
      this.lift();
    } else if (far >= DRIFT) {
      this.forget();
    }
  }

  // Where the pointer is. The hold that opens the mode started as an ordinary touch, which Chrome on Android may take
  // for a scroll, and then it tells about the finger only five times a second. What is in hand glides from one to the
  // next
  where(now) {
    const { last, at, when, wait } = this.press;
    if (wait < SPARSE_MS) {
      return at;
    }
    const way = clamp((now - when) / Math.min(wait, SPARSE_MAX_MS), 0, 1);
    return [last[0] + (at[0] - last[0]) * way, last[1] + (at[1] - last[1]) * way];
  }

  forget() {
    clearTimeout(this.press?.timer);
    this.press?.listening.abort();
    this.press = null;
  }

  lift() {
    const { press } = this;
    const { key } = press.card.dataset;
    clearTimeout(press.timer);
    this.landing();
    if (!press.card.isConnected || !this.arranger.canLift(press.mouse)) {
      this.forget();
      return;
    }
    // Where the card is now: opening the mode may bring hidden games back and move it
    const from = press.card.getBoundingClientRect();
    this.held = {
      key,
      time: performance.now(),
      from: press.at,
      moved: false,
      place: null,
      placeSince: 0,
      rest: null,
      restSince: 0,
      taking: null,
    };
    this.lane = this.arranger.inOrb() ? new Pods(this.ring) : new Cards(this.games);
    this.lane.grab(press.card, from, press.at);
    const card = this.arranger.lift(key);
    document.documentElement.classList.add("carrying");
    if (press.mouse) {
      this.games.setPointerCapture(press.id);
    }
    this.lane.lift(card, from, press.at, press.byDots);
    this.frame = requestAnimationFrame((time) => this.tick(time));
  }

  // One step a frame, however many moves the pointer made since the last
  tick(time) {
    const { held, lane } = this;
    const at = this.where(performance.now());
    lane.follow(at);
    // It stays where it was until it is carried somewhere: the hold that opens the mode may bring hidden games in,
    // which puts others under the finger
    held.moved ||= Math.hypot(at[0] - held.from[0], at[1] - held.from[1]) > DRIFT;
    if (held.moved) {
      lane.scroll(at, Math.min(50, time - held.time), time);
      this.aim(lane.spot(at), time);
    }
    held.time = time;
    this.frame = requestAnimationFrame((next) => this.tick(next));
  }

  // The others make room as the game passes, and one it rests on takes it in. A list that scrolls or turns under it
  // moves it too
  aim(spot, time) {
    const { held, lane } = this;
    const goal = this.arranger.goal(held.key, spot);
    const place = goal.out ? "out" : goal.index;
    if (place !== held.place) {
      Object.assign(held, { place, placeSince: time });
    }
    const [x, y] = lane.point;
    if (!held.rest || Math.hypot(x - held.rest[0], y - held.rest[1]) > RESTING) {
      Object.assign(held, { rest: [x, y], restSince: time });
    }
    const over = goal.take ?? null;
    const taking = over === held.taking || time - held.restSince >= TAKE_MS ? over : null;
    if (taking !== held.taking) {
      held.taking = taking;
      this.arranger.offer(held.key, taking);
    }
    const passed = time - held.placeSince;
    if (goal.out && passed >= LEAVE_MS) {
      this.arranger.leaveFolder(held.key);
    } else if (!goal.out && !taking && passed >= ROOM_MS) {
      this.arranger.makeRoom(held.key, goal.index);
    }
  }

  // The cards were drawn again, so their places are new
  redrawn() {
    if (this.held && this.lane) {
      this.lane.slots = null;
    }
  }

  // Letting go does what the screen shows: into the folder that lights up, or into the gap. Let go of before either
  // shows, the game takes the place it is over
  end(dropped) {
    const { held, lane, press } = this;
    this.forget();
    if (!held) {
      return;
    }
    cancelAnimationFrame(this.frame);
    lane.follow(press.at);
    const goal = dropped && held.moved ? this.arranger.goal(held.key, lane.spot(press.at)) : null;
    this.held = null;
    this.dropped = performance.now();
    document.documentElement.classList.remove("carrying");
    const { card, into } = this.arranger.drop(held.key, goal, dropped ? held.taking : null);
    this.landing = lane.land(card, into, () => {
      this.landing = () => {};
      this.arranger.landed();
    });
  }
}
