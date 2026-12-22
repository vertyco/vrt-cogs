// What every table scene shares: animation helpers, fitting a scene drawn at a fixed size into the space it gets, and
// players' names and places on it. The art kit (cards, chips, dice, coins) lives in scenes/art.js; this file stays the
// generic helpers.
import { NAME_MAX, shortName } from "../lobby.js";
import { Container } from "../vendor/pixi.min.mjs";

export function wait(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export const ease = {
  linear: (t) => t,
  out: (t) => 1 - (1 - t) ** 3,
  inOut: (t) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2),
  back: (t) => 1 + 2.70158 * (t - 1) ** 3 + 1.70158 * (t - 1) ** 2,
};

// Moves an object's numeric properties (x, y, alpha, rotation, or scale.x through "scale") to new values over ms.
// Resolves when done. A destroyed object stops the tween at once
export function tween(target, to, ms, curve = ease.out) {
  if (target.destroyed) {
    return Promise.resolve();
  }
  const from = {};
  for (const key of Object.keys(to)) {
    from[key] = key === "scale" ? target.scale.x : target[key];
  }
  const start = performance.now();
  return new Promise((resolve) => {
    const step = (now) => {
      if (target.destroyed) {
        resolve();
        return;
      }
      // A frame's time can come a hair before the tween started, so the share is kept between 0 and 1
      const t = Math.min(1, Math.max(0, (now - start) / ms));
      const k = curve(t);
      for (const [key, end] of Object.entries(to)) {
        const value = from[key] + (end - from[key]) * k;
        if (key === "scale") {
          target.scale.set(value);
        } else {
          target[key] = value;
        }
      }
      if (t < 1) {
        requestAnimationFrame(step);
      } else {
        resolve();
      }
    };
    requestAnimationFrame(step);
  });
}

// A scene drawn at width x height, scaled to fit inside the space it gets and centered there
export function fitted(width, height) {
  const root = new Container();
  root.design = { width, height };
  return root;
}

export function fit(root, spaceWidth, spaceHeight) {
  const { width, height } = root.design;
  const scale = Math.min(spaceWidth / width, spaceHeight / height);
  root.scale.set(scale);
  root.position.set((spaceWidth - width * scale) / 2, (spaceHeight - height * scale) / 2);
}

// How big to draw words so they still read on a phone, where the whole scene is drawn small: `size` in the scene's own
// units, or whatever comes to `least` px on the screen
export function readable(root, size, least = 10) {
  return Math.max(size, least / (root.scale.x || 1));
}

// Cuts a drawn name to the lobby's length, and then to `room`, so neighbours' names never run together
export function fitName(piece, room) {
  const name = piece.text;
  let most = NAME_MAX;
  piece.text = shortName(name, most);
  while (piece.width > room && most > 2) {
    most -= 1;
    piece.text = shortName(name, most);
  }
}

// Who gets a place when a table has `most` of them, and how many fold into a "+N" in the last one. The viewer always
// gets a place
export function seatsFor(players, me, most) {
  if (players.length <= most) {
    return { shown: players, more: 0 };
  }
  const shown = players.slice(0, most - 1);
  const mine = players.find((player) => player.id === me);
  if (mine && !shown.includes(mine)) {
    shown[shown.length - 1] = mine;
  }
  return { shown, more: players.length - shown.length };
}
