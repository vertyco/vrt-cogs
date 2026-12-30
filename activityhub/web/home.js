// How a player arranged their menu, the same for both themes. The bot keeps it in three parts (common/menu.py):
// `order`, every game's key in reading order; `folders`, each { id, name, games }; and `hidden`, the games they took
// out. Here the first two are read together as a list of items, each a game's key or a folder, which sits where the
// first of its games is in the order. Games this menu doesn't have right now (off in this server, not loaded, or not
// for this player) stay in the list, so they keep their places for when they are back. No function changes what it is
// given, so an arrangement from before a change is still there to go back to.

// The bot cuts a longer name
export const FOLDER_NAME_MAX = 30;
const NEW_FOLDER = "New folder";
// A game's key never has a colon, so no game can go by a folder's key
const FOLDER = "folder:";

export const folderKey = (folder) => FOLDER + folder.id;
const isFolder = (item) => typeof item !== "string";
const keyOf = (item) => (isFolder(item) ? folderKey(item) : item);

function readHome(games, { order, folders }) {
  const holder = new Map(folders.flatMap((folder) => folder.games.map((key) => [key, folder])));
  // A game the player never placed, like one installed since, comes after everything they did, in the menu's own order
  const keys = [...order, ...games.map((game) => game.key), ...holder.keys()];
  return [...new Set(keys.map((key) => holder.get(key) ?? key))];
}

// What the menu draws: a game as the bot sent it, and a folder as { key, name, games }. Hidden games come only with
// `all`, for the player to bring back, and a folder with nothing to show in it doesn't come at all
export function shownItems(games, home, all = false) {
  const byKey = new Map(games.map((game) => [game.key, game]));
  const shown = (key) => byKey.has(key) && (all || !home.hidden.includes(key));
  const draw = (item) => {
    const inside = (isFolder(item) ? item.games : [item]).filter(shown).map((key) => byKey.get(key));
    return isFolder(item) && inside.length ? [{ key: keyOf(item), name: item.name, games: inside }] : inside;
  };
  return readHome(games, home).flatMap(draw);
}

// The key of the folder a game is in, or null
export function folderOf(home, key) {
  const folder = home.folders.find((item) => item.games.includes(key));
  return folder ? folderKey(folder) : null;
}

// In front of `before`, or of the folder that one is in now, since another device may have put it there. Without it,
// last
function insert(list, item, before) {
  const at = list.findIndex((other) => keyOf(other) === before || (isFolder(other) && other.games.includes(before)));
  return at < 0 ? [...list, item] : [...list.slice(0, at), item, ...list.slice(at)];
}

function put(items, key, before, into) {
  const item = items.find((other) => keyOf(other) === key) ?? key;
  const rest = items
    .filter((other) => other !== item)
    .map((other) => {
      if (!isFolder(other)) {
        return other;
      }
      const inside = other.games.filter((game) => game !== key);
      return { ...other, games: keyOf(other) === into ? insert(inside, key, before) : inside };
    })
    .filter((other) => !isFolder(other) || other.games.length);
  return into === null ? insert(rest, item, before) : rest;
}

// A change that leaves everything where it was saves no order, which nobody chose then
function arranged(games, home, change) {
  const before = readHome(games, home);
  const items = change(before);
  if (JSON.stringify(items) === JSON.stringify(before)) {
    return home;
  }
  return {
    ...home,
    order: items.flatMap((item) => (isFolder(item) ? item.games : [item])),
    folders: items.filter(isFolder),
  };
}

// Puts a game or a folder in front of the item `before`, or last without one: on the home screen, or in the folder
// `into`. A folder never goes into a folder, and one that has lost its last game is gone
export function place(games, home, key, before = null, into = null) {
  if (into !== null && key.startsWith(FOLDER)) {
    return home;
  }
  return arranged(games, home, (items) => put(items, key, before, into));
}

export function newId() {
  return Math.random().toString(36).slice(2, 12);
}

// "New folder", or "New folder 2" and so on, so that two can be told apart before they have names of their own
function newName({ folders }) {
  const taken = folders.map((folder) => folder.name);
  let name = NEW_FOLDER;
  for (let i = 2; taken.includes(name); i++) {
    name = `${NEW_FOLDER} ${i}`;
  }
  return name;
}

// Makes a folder of a game, standing where the game stood, with the game dropped on it, if any. A change whose answer
// got lost is made again on top of what the bot has, where the folder already is
export function makeFolder(games, home, id, key, dropped = null) {
  if (home.folders.some((folder) => folder.id === id)) {
    return home;
  }
  const folder = { id, name: newName(home), games: [key] };
  return arranged(games, home, (items) => {
    const from = folderOf(home, key);
    const out = from ? put(items, key, from, null) : items;
    const made = out.map((item) => (item === key ? folder : item));
    return dropped === null ? made : put(made, dropped, null, keyOf(folder));
  });
}

// Takes a folder away and leaves its games where it stood
export function openUp(games, home, key) {
  return arranged(games, home, (items) => items.flatMap((item) => (keyOf(item) === key ? item.games : [item])));
}

export function renameFolder(home, key, name) {
  return { ...home, folders: home.folders.map((folder) => (folderKey(folder) === key ? { ...folder, name } : folder)) };
}

export function hideGame(home, key, hide) {
  const hidden = home.hidden.filter((other) => other !== key);
  return { ...home, hidden: hide ? [...hidden, key] : hidden };
}
