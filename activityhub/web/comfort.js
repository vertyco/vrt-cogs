// What a player sets once for every game: less motion, and how loud games are. The menu page applies the motion to
// itself, and each game's page gets both before any of its own scripts run (dress), so a game needs no code for them.
// A player who set neither gets every page exactly as its author made it.
const REDUCED = /\(\s*prefers-reduced-motion\s*(?::\s*reduce\s*)?\)/g;
const FULL = /\(\s*prefers-reduced-motion\s*:\s*no-preference\s*\)/g;
// Conditions that always and never hold. Unlike "all" and "not all" they fit in a longer query, after an "and". Never
// can't be a width of 0, which a game's frame has until the menu page is laid out around it
const ALWAYS = "(min-width: 0px)";
const NEVER = "(min-width: 9999999px)";

const device = window.matchMedia("(prefers-reduced-motion: reduce)");
const chosen = { less: false, volume: 100 };
// The menu page's own rules made to hold still, with the words they had, to put back
const stilled = new Map();

// Whether the menu page itself should hold still. Read each time, since the player can change it in Settings
export const calm = {
  get matches() {
    return chosen.less || device.matches;
  },
};

// Answers a page's question about reduced motion with yes, and leaves the rest of the question alone
function answered(query) {
  return String(query).replace(REDUCED, ALWAYS).replace(FULL, NEVER);
}

// Turns on every rule of a stylesheet meant for reduced motion
function still(sheet, changed) {
  let rules;
  try {
    rules = sheet.cssRules;
  } catch (e) {
    console.debug("ActivityHub: a stylesheet from another site keeps its motion", e);
    return;
  }
  for (const rule of rules) {
    const words = rule.media?.mediaText ?? "";
    if (words !== answered(words)) {
      changed?.set(rule, words);
      rule.media.mediaText = answered(words);
    }
    if (rule.cssRules) {
      still(rule, changed);
    } else if (rule.styleSheet) {
      still(rule.styleSheet, changed);
    }
  }
}

// Every stylesheet a page loads from now on. A load event doesn't bubble, but the document sees it on its way down
function whenStyled(doc, seen) {
  doc.addEventListener("load", (event) => event.target.sheet && seen(event.target.sheet), { capture: true });
}

whenStyled(document, (sheet) => chosen.less && still(sheet, stilled));

export function setComfort(look) {
  chosen.volume = look.gameVolume;
  const less = look.motion === "less";
  if (less === chosen.less) {
    return;
  }
  chosen.less = less;
  if (less) {
    [...document.styleSheets].forEach((sheet) => still(sheet, stilled));
  } else {
    stilled.forEach((words, rule) => (rule.media.mediaText = words));
    stilled.clear();
  }
}

// What a game's page opened now would get, to tell whether one opened earlier got the same
export function comfort() {
  return JSON.stringify(chosen);
}

// Everything a page sends to its speakers passes one more volume first. The player's volume, 0 to 100, is squared
// like the menu's own (sounds.js), so the slider's middle sounds about half as loud
function turnDown(view, level) {
  const { connect, disconnect } = view.AudioNode.prototype;
  const outs = new WeakMap();
  // A page also draws sound into a file or a buffer (OfflineAudioContext), which nobody hears
  const heard = (node) => node instanceof view.AudioDestinationNode && node.context instanceof view.AudioContext;
  const outFor = (speakers) => {
    if (!outs.has(speakers)) {
      const out = new view.GainNode(speakers.context, { gain: (level / 100) ** 2 });
      connect.call(out, speakers);
      outs.set(speakers, out);
    }
    return outs.get(speakers);
  };
  view.AudioNode.prototype.connect = function (to, ...rest) {
    if (!heard(to)) {
      return connect.call(this, to, ...rest);
    }
    connect.call(this, outFor(to), ...rest);
    return to;
  };
  view.AudioNode.prototype.disconnect = function (...args) {
    return disconnect.apply(this, heard(args[0]) ? [outFor(args[0]), ...args.slice(1)] : args);
  };
}

export function dress(view) {
  if (chosen.less) {
    const { matchMedia } = view;
    view.matchMedia = (query) => matchMedia.call(view, answered(query));
    whenStyled(view.document, (sheet) => still(sheet));
  }
  if (chosen.volume < 100) {
    turnDown(view, chosen.volume);
  }
}
