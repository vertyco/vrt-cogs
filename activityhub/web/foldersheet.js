// The sheet that fills a folder: its name, and a switch for every game. Dragging games in one at a time is slow with
// many of them. Every change counts at once and Undo takes it back, like the rest of arranging (arrange.js), so the
// sheet has nothing to save or cancel.
import { $, el } from "./dom.js";
import { FOLDER_NAME_MAX, folderKey, folderOf, newId } from "./home.js";
import { icon } from "./people.js";

export class FolderSheet {
  // `owner` is the arranging mode: games, home, picture(game) for a game's icon, fill(id, name, key, on) to put a game
  // in or take it out, rename(key, name), takeApart(key), and closed(key) once the sheet is gone
  constructor(owner) {
    this.owner = owner;
    // The folder's id while the sheet is open. A new folder has one from the start, and exists with its first game
    this.id = null;
    this.rows = [];
    $("sheet-close").append(icon(document, "close"));
    $("sheet-name").maxLength = FOLDER_NAME_MAX;
    $("sheet-close").addEventListener("click", () => this.close());
    $("sheet-scrim").addEventListener("click", () => this.close());
    $("sheet-done").addEventListener("click", () => this.close());
    $("sheet-remove").addEventListener("click", () => this.remove());
    $("sheet-name").addEventListener("change", () => this.named());
    $("sheet-name").addEventListener("keydown", (event) => {
      // The name counts, and the keys still go to the sheet
      if (event.key === "Enter") {
        $("sheet-title").focus({ preventScroll: true });
      }
    });
    $("folder-sheet").addEventListener("keydown", (event) => {
      event.stopPropagation();
      if (event.key === "Escape") {
        this.close();
      }
    });
    $("folder-sheet").inert = true;
  }

  isOpen() {
    return this.id !== null;
  }

  get key() {
    return folderKey(this);
  }

  folder() {
    return this.owner.home.folders.find((folder) => folder.id === this.id);
  }

  // Opens a folder, or without one a new folder
  open(folder = null) {
    this.id = folder?.id ?? newId();
    this.empty = !folder;
    $("sheet-title").textContent = folder ? "Edit folder" : "New folder";
    $("sheet-name").value = folder?.name ?? "";
    this.list();
    this.draw();
    document.body.classList.add("sheet-open");
    $("folder-sheet").inert = false;
    $("menu").inert = true;
    $("sheet-games").scrollTop = 0;
    // On a phone the field would bring up the keyboard over the games
    if (window.matchMedia("(pointer: coarse)").matches) {
      $("sheet-title").focus({ preventScroll: true });
    } else {
      $("sheet-name").focus({ preventScroll: true });
      $("sheet-name").select();
    }
  }

  close() {
    if (!this.isOpen()) {
      return;
    }
    // A name still being typed counts
    $("sheet-name").blur();
    const { key } = this;
    this.id = null;
    document.body.classList.remove("sheet-open");
    $("folder-sheet").inert = true;
    $("menu").inert = false;
    this.owner.closed(key);
  }

  // What is in the folder comes first. The rows keep their places while the sheet is open, so none moves away from
  // under a finger as it is switched
  list() {
    const { games, home } = this.owner;
    const inside = (game) => folderOf(home, game.key) === this.key;
    this.rows = [...games.filter(inside), ...games.filter((game) => !inside(game))].map((game) => this.row(game));
    $("sheet-games").replaceChildren(...this.rows.map((row) => row.node));
  }

  row(game) {
    const node = el("label", "switch");
    const input = el("input");
    input.type = "checkbox";
    input.dataset.key = game.key;
    input.addEventListener("change", () => {
      this.owner.fill(this.id, this.typed(), game.key, input.checked);
      this.draw();
    });
    const note = el("small", "switch-note");
    const name = el("span", "switch-name", game.name);
    name.append(note);
    node.append(this.owner.picture(game), name, input);
    return { node, input, note, key: game.key };
  }

  draw() {
    const { home } = this.owner;
    for (const { input, note, key } of this.rows) {
      const folder = folderOf(home, key);
      input.checked = folder === this.key;
      const other = folder && !input.checked && home.folders.find((one) => folderKey(one) === folder);
      note.textContent = other ? `In ${other.name}` : "";
    }
    const count = this.rows.filter(({ input }) => input.checked).length;
    $("sheet-count").textContent = count ? `${count} in this folder` : "Pick the games that go in it";
    $("sheet-remove").hidden = !this.folder();
    // Until a new folder has its first game there is nothing to be done with
    this.empty &&= !this.folder();
    $("sheet-done").disabled = this.empty;
    $("sheet-name").placeholder = this.folder()?.name ?? "New folder";
  }

  typed() {
    return $("sheet-name").value.replace(/\s+/g, " ").trim();
  }

  named() {
    if (this.folder()) {
      this.owner.rename(this.key, this.typed());
      $("sheet-name").value = this.folder().name;
    }
  }

  remove() {
    const { key } = this;
    this.close();
    this.owner.takeApart(key);
  }
}
