// ActivityHub helper for game pages. Games import it with: import { connect } from "activityhub";
// Inside Discord a game runs in a frame inside the hub menu, which owns the only Discord toolkit
// connection Discord allows per Activity. This file borrows that login through window.parent.
import { buttonWrap, fillButton, PREVIEW_TEXT, useStyles } from "./people.js";

const GAME_PATH = /^\/games\/([a-z0-9-]+)\//;
// Internal: the Discord event saying how hot the phone is, which the menu listens to on phones
export const HEAT_EVENT = "THERMAL_STATE_UPDATE";
// Each browser has its own words for a request that never got an answer ("Failed to fetch", "Load failed")
const UNREACHABLE = "Couldn't reach the bot. Check your connection and try again.";

export class HubError extends Error {
  constructor(message, status) {
    super(message);
    this.name = "HubError";
    this.status = status;
  }
}

// Internal: host.js and menu.js use this. Games use hub.api(). With keepalive the browser finishes the request even
// after the page is gone
export async function request(path, { body, session, keepalive = false } = {}) {
  const headers = {};
  if (session) {
    headers.Authorization = `Bearer ${session}`;
  }
  const options = { method: body === undefined ? "GET" : "POST", headers, keepalive };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  let resp;
  let text;
  try {
    resp = await fetch(path, options);
    text = await resp.text();
  } catch (e) {
    console.warn(`ActivityHub: no answer from ${path}`, e);
    throw new HubError(UNREACHABLE, 0);
  }
  let data;
  try {
    data = JSON.parse(text);
  } catch (e) {
    if (resp.ok) {
      // Something other than the bot answered, like a proxy's error page. Returning {} would hide that
      throw new HubError("The bot's reply wasn't valid JSON.", resp.status);
    }
    data = null;
  }
  if (!resp.ok) {
    throw new HubError(data?.error || `Request failed (${resp.status})`, resp.status);
  }
  return data;
}

function findHost() {
  if (window.parent === window) {
    return null;
  }
  try {
    return window.parent.activityhubHost || null;
  } catch (e) {
    console.warn("ActivityHub: the surrounding page isn't the hub menu", e);
    return null;
  }
}

export function backToMenu() {
  const host = findHost();
  if (host) {
    host.closeGame();
  } else {
    location.href = `/${location.search}`;
  }
}

function gameRoot() {
  const match = location.pathname.match(GAME_PATH);
  return match ? `/games/${match[1]}/` : "/";
}

function gameKey() {
  const match = location.pathname.match(GAME_PATH);
  return match ? match[1] : null;
}

// A listener that isn't a function, like the result of calling one by mistake, would only fail on every update
function needListener(name, listener) {
  if (typeof listener !== "function") {
    throw new TypeError(`hub.${name}() needs a function, got ${typeof listener}`);
  }
}

// hub.onPeople: the listener gets the list as this game sees it, and goes away with the game's page
function watchPeople(host, key, listener) {
  needListener("onPeople", listener);
  const stop = host.presence.listen(() => listener(host.presence.view(key)));
  window.addEventListener("pagehide", stop, { once: true });
  return stop;
}

// A game page opened on its own has the whole window, with nothing of the hub's or Discord's over it
function lonelyLayout() {
  return {
    width: window.innerWidth,
    height: window.innerHeight,
    safe: { top: 0, right: 0, bottom: 0, left: 0 },
    covered: [],
  };
}

// hub.onLayout: the listener gets the layout each time it changes, and goes away with the game's page
function watchLayout(host, listener) {
  needListener("onLayout", listener);
  if (!host) {
    const resized = () => listener(lonelyLayout());
    window.addEventListener("resize", resized);
    return () => window.removeEventListener("resize", resized);
  }
  const stop = host.onLayout(() => listener(host.layout()));
  window.addEventListener("pagehide", stop, { once: true });
  return stop;
}

// A game page opened on its own has no menu around it, so its people button only says where to go
function lonelyButton() {
  useStyles(document);
  const wrap = buttonWrap(document, () => {});
  const button = wrap.querySelector("button");
  fillButton(button, []);
  button.title = PREVIEW_TEXT;
  button.setAttribute("aria-label", PREVIEW_TEXT);
  return wrap;
}

function withSession(options, session) {
  const headers = new Headers(options.headers || {});
  if (session) {
    headers.set("Authorization", `Bearer ${session}`);
  }
  return { ...options, headers };
}

function unavailable() {
  return Promise.reject(new HubError("Open this activity from Discord to use this.", 0));
}

// Shows a game's own figure after the menu's frame rate, like "30 TPS". A page opened on its own has no counter
function stat(host, text) {
  if (host) {
    host.setStat(text);
  }
}

function offlineHub(host) {
  return {
    player: null,
    discord: null,
    offline: true,
    platform: null,
    api: unavailable,
    socket: unavailable,
    fetch: (path, options = {}) => fetch(`${gameRoot()}raw/${path}`, options),
    stat: (text) => stat(host, text),
    // A new array on each read, like the online hub's, so a game that edits one doesn't see its edit on the next
    get people() {
      return [];
    },
    follow: null,
    status: () => {},
    busy: () => {},
    onPeople(listener) {
      needListener("onPeople", listener);
      return () => {};
    },
    peopleButton: () => (host ? host.people.frameButton(document) : lonelyButton()),
    openPeople: () => host?.people.open(),
    get layout() {
      return host ? host.layout() : lonelyLayout();
    },
    onLayout: (listener) => watchLayout(host, listener),
    backToMenu,
  };
}

// Close codes the hub sends before a live connection is ready
// Internal: the menu link (presence.js) uses this too. The hub only closes a ready connection with it when a login
// from a normal web browser ends
export const CLOSE_SESSION = 4001;
const CLOSE_NO_SOCKET = 4004;
// Codes after which the helper opens a live connection again by itself: a restart of the bot, ActivityHub or the
// game, or a player who fell behind (1001), a dropped network (1006), and what proxies send when the server behind
// them restarts (1012 to 1014)
const RECONNECT_CODES = new Set([1001, 1006, 1012, 1013, 1014]);
// How long the helper keeps trying after a drop, and the longest wait between two tries
const RECONNECT_FOR_MS = 60000;
const RECONNECT_MAX_WAIT_MS = 15000;
// How often the helper times a round trip to the bot and back, for conn.latency and the frame rate counter
const ECHO_MS = 2000;

// Why a live connection closed before it was ready, for the game's catch
function closedEarly(code) {
  if (code === CLOSE_NO_SOCKET) {
    const message = 'This game has no live connection. Add "socket" to activityhub_game() and reload the cog.';
    return new HubError(message, code);
  }
  return new HubError(`The live connection closed (${code}).`, code);
}

// One WebSocket to the hub at `path`. The first message carries the session pass (and anything else in `first`).
// Resolves with the socket once the hub has checked the login, and hands every later message and the close to
// `events`
function openLink(path, first, events) {
  return new Promise((resolve, reject) => {
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${scheme}://${location.host}${path}`);
    let ready = false;
    ws.addEventListener("open", () => ws.send(JSON.stringify(first)));
    ws.addEventListener("message", (event) => {
      let data;
      try {
        data = JSON.parse(event.data);
      } catch (e) {
        console.warn("ActivityHub: dropped a live message that isn't JSON", e);
        return;
      }
      if (data && data.activityhub === "ready") {
        ready = true;
        resolve(ws);
      } else if (data && data.activityhub === "ping") {
        // The hub's heartbeat. Answering it shows the hub this player is still here, even through a proxy that
        // drops the browser's own WebSocket pings
        ws.send(JSON.stringify({ activityhub: "pong" }));
      } else if (data && data.activityhub === "echo") {
        events.echo(data.t);
      } else {
        events.message(data);
      }
    });
    ws.addEventListener("close", (event) => {
      if (!ready) {
        reject(closedEarly(event.code));
        return;
      }
      events.close(event.code);
    });
  });
}

// Internal: the menu link (presence.js) uses this too. What hub.socket() resolves with. It stays the same object
// while the helper reconnects by itself, so the game's handlers keep working. `open(events)` resolves with a ready
// WebSocket, logging the player in again when needed. `showLatency(ms)` gets each round trip it times, and null
// while there is no connection
export function liveConnection(open, showLatency) {
  const handlers = [];
  const held = [];
  const closers = [];
  const reconnecting = [];
  const reconnected = [];
  let ws = null;
  let closing = false;
  let ended = false;
  let latency = null;
  let echoTimer = null;

  function setLatency(ms) {
    latency = ms;
    showLatency(ms);
  }

  // The bot answers straight away, behind what it already queued to this player, so this is the delay they feel
  function measure() {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ activityhub: "echo", t: performance.now() }));
    }
  }

  function end(code) {
    if (!ended) {
      ended = true;
      clearInterval(echoTimer);
      closers.forEach((handler) => handler(code));
    }
  }

  async function reconnect(code) {
    reconnecting.forEach((handler) => handler(code));
    const giveUpAt = performance.now() + RECONNECT_FOR_MS;
    for (let attempt = 0; ; attempt += 1) {
      // Longer waits after each failed try, with a random part, so a whole window doesn't reconnect at once
      const wait = Math.min(RECONNECT_MAX_WAIT_MS, 1000 * 2 ** attempt);
      await new Promise((resolve) => setTimeout(resolve, wait / 2 + (Math.random() * wait) / 2));
      if (closing) {
        return;
      }
      let link;
      try {
        link = await open(events);
      } catch (e) {
        if (!closing && RECONNECT_CODES.has(e.status) && performance.now() < giveUpAt) {
          continue;
        }
        end(e.status ?? CLOSE_SESSION);
        return;
      }
      if (closing) {
        link.close(1000);
        return;
      }
      ws = link;
      measure();
      reconnected.forEach((handler) => handler());
      return;
    }
  }

  const events = {
    message(data) {
      if (handlers.length) {
        handlers.forEach((handler) => handler(data));
      } else {
        held.push(data);
      }
    },
    echo(sent) {
      if (typeof sent === "number") {
        setLatency(Math.round(performance.now() - sent));
      }
    },
    close(code) {
      ws = null;
      setLatency(null);
      if (closing || !RECONNECT_CODES.has(code)) {
        end(code);
      } else {
        reconnect(code);
      }
    },
  };

  const conn = {
    get latency() {
      return latency;
    },
    send(data) {
      const text = JSON.stringify(data);
      // The socket would send the word "undefined", which the hub drops without telling anyone
      if (text === undefined) {
        throw new TypeError(
          `conn.send() needs a JSON value (an object, array, string, number, boolean or null), got ${typeof data}`,
        );
      }
      // Nothing is kept for later while the helper reconnects: an old input would be stale by the time it arrived
      if (!ws || ws.readyState !== WebSocket.OPEN) {
        return false;
      }
      ws.send(text);
      return true;
    },
    on(handler) {
      handlers.push(handler);
      held.splice(0).forEach((data) => handler(data));
    },
    onClose(handler) {
      closers.push(handler);
    },
    onReconnecting(handler) {
      reconnecting.push(handler);
    },
    onReconnected(handler) {
      reconnected.push(handler);
    },
    close() {
      if (closing) {
        return;
      }
      closing = true;
      if (ws) {
        // Its close event ends the connection
        ws.close(1000);
      } else {
        end(1000);
      }
    },
  };

  return {
    async start() {
      ws = await open(events);
      measure();
      echoTimer = setInterval(measure, ECHO_MS);
      return conn;
    },
  };
}

// The menu's Discord toolkit as one game page sees it. The toolkit outlives this frame, so a listener left
// behind keeps running after the game closes, and one that throws stops later listeners too, since the
// toolkit's event bus has no try/catch. Every listener this page added is removed when the page goes away.
function frameDiscord(host) {
  const sdk = host.sdk;
  // event name -> listener -> the arguments it was subscribed with
  const subscribed = new Map();
  const subscribe = async (event, listener, ...args) => {
    // The toolkit adds the listener before asking Discord, so it stays even when Discord refuses
    if (typeof listener === "function") {
      if (!subscribed.has(event)) {
        subscribed.set(event, new Map());
      }
      subscribed.get(event).set(listener, args);
    }
    const result = await sdk.subscribe(event, listener, ...args);
    // Discord sends the phone's heat as soon as a page subscribes. The toolkit only asks Discord for the first
    // listener, which is the menu's, so the game's listener gets the last heat from here instead
    if (event === HEAT_EVENT && host.heat && subscribed.get(event)?.has(listener)) {
      listener(host.heat);
    }
    return result;
  };
  const unsubscribe = (event, listener, ...args) => {
    subscribed.get(event)?.delete(listener);
    return sdk.unsubscribe(event, listener, ...args);
  };
  window.addEventListener("pagehide", () => {
    for (const [event, listeners] of subscribed) {
      for (const [listener, args] of listeners) {
        sdk.unsubscribe(event, listener, ...args).catch((e) => console.warn("ActivityHub: couldn't unsubscribe", e));
      }
    }
    subscribed.clear();
  });
  // Methods run with the toolkit itself as `this`: called on the wrapper, one that uses private class state throws
  const bound = new Map();
  return new Proxy(sdk, {
    get(target, name) {
      if (name === "subscribe") {
        return subscribe;
      }
      if (name === "unsubscribe") {
        return unsubscribe;
      }
      const value = Reflect.get(target, name);
      if (typeof value !== "function") {
        return value;
      }
      if (!bound.has(value)) {
        bound.set(value, value.bind(target));
      }
      return bound.get(value);
    },
  });
}

// A bot restart or an ActivityHub reload forgets every login. The menu's Discord connection is still good, so a
// fresh login fixes it without leaving the page. Requests refused together share one login. When the login fails,
// the player is sent back to the menu's login screen, unless `expire` is false: the caller then has to cope with the
// error itself. Nothing on the page can renew a normal web browser's login, so there is nothing to cope with there
async function freshSession(host, used, expire = true) {
  if (host.login.session !== used) {
    return host.login.session;
  }
  try {
    return (await host.relogin()).session;
  } catch (e) {
    if (expire || host.browser) {
      host.sessionExpired();
    } else {
      console.warn("ActivityHub: couldn't log in again", e);
    }
    throw e;
  }
}

// Internal: opens the live connection at `path` for liveConnection, logging in again once if the hub has forgotten
// the login. `extra` rides along with the session pass on the first connection only, so a reconnect never repeats it.
// With `expire` false a login that can't be renewed fails the connection quietly instead of ending the player's
// session, which the menu link needs: it can wait and try again, and it must not close the game that is open
export function liveOpener(host, path, extra = {}, expire = true) {
  let once = extra;
  return async function open(events) {
    const sent = once;
    once = {};
    const used = host.login.session;
    try {
      return await openLink(path, { ...sent, session: used }, events);
    } catch (e) {
      if (e.status !== CLOSE_SESSION) {
        throw e;
      }
    }
    const session = await freshSession(host, used, expire);
    try {
      return await openLink(path, { ...sent, session }, events);
    } catch (e) {
      if (expire && e.status === CLOSE_SESSION) {
        host.sessionExpired();
      }
      throw e;
    }
  };
}

function onlineHub(host, login) {
  const root = gameRoot();
  const key = gameKey();
  // Only the game's first live connection says who the player followed. hub.follow keeps it for the page
  let unsentFollow = host.follow ? { follow: host.follow.id } : {};
  const expiredFetch = (resp) => resp.status === 401 && resp.headers.get("X-ActivityHub") === "session-expired";
  return {
    player: login.player,
    // A normal web browser has no Discord around the page to talk to
    discord: host.sdk ? frameDiscord(host) : null,
    offline: false,
    platform: host.platform,
    // { keepalive: true } lets a save sent on pagehide reach the bot after the game's frame is gone
    async api(name, data, options) {
      const keepalive = options?.keepalive === true;
      const path = `${root}api/${encodeURIComponent(name)}`;
      const body = data ?? {};
      const used = host.login.session;
      try {
        return await request(path, { body, session: used, keepalive });
      } catch (e) {
        if (e.status !== 401) {
          throw e;
        }
      }
      // Actions answer 401 before any handler runs, so sending it again can't run the action twice
      const session = await freshSession(host, used);
      try {
        return await request(path, { body, session, keepalive });
      } catch (e) {
        if (e.status === 401) {
          host.sessionExpired();
        }
        throw e;
      }
    },
    async fetch(path, options = {}) {
      const url = `${root}raw/${path}`;
      const used = host.login.session;
      const resp = await fetch(url, withSession(options, used));
      if (!expiredFetch(resp)) {
        return resp;
      }
      const session = await freshSession(host, used);
      if (options.body instanceof ReadableStream) {
        // A stream is used up once sent. Later requests have the fresh login, but this one can't go again
        console.warn("ActivityHub: the login expired and a streamed body can't be sent twice, so this got 401");
        return resp;
      }
      const retried = await fetch(url, withSession(options, session));
      if (expiredFetch(retried)) {
        host.sessionExpired();
      }
      return retried;
    },
    socket() {
      // Taken now, so a connection opened at the same time doesn't repeat it, and given back when this one fails
      // to open, so the game's next try still carries it
      const extra = unsentFollow;
      unsentFollow = {};
      return liveConnection(liveOpener(host, `${root}ws`, extra), (ms) => host.setLatency(ms))
        .start()
        .catch((e) => {
          if (!("follow" in unsentFollow)) {
            unsentFollow = extra;
          }
          throw e;
        });
    },
    stat: (text) => stat(host, text),
    follow: host.follow ? { ...host.follow } : null,
    get people() {
      return host.presence.view(key);
    },
    onPeople: (listener) => watchPeople(host, key, listener),
    status: (text, data) => host.setStatus(text, data),
    busy: (on) => host.setBusy(on),
    peopleButton: () => host.people.frameButton(document),
    openPeople: () => host.people.open(),
    get layout() {
      return host.layout();
    },
    onLayout: (listener) => watchLayout(host, listener),
    backToMenu,
  };
}

export async function connect() {
  const host = findHost();
  if (host) {
    const login = await host.ready;
    return login ? onlineHub(host, login) : offlineHub(host);
  }
  if (new URLSearchParams(location.search).has("frame_id")) {
    // Inside Discord only the menu may start the Discord toolkit, so a game opened on its own goes there
    location.replace(`/${location.search}`);
    return new Promise(() => {});
  }
  return offlineHub(null);
}
