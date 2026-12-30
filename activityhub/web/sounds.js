// Menu sounds for the Orb theme, all from the dashboard it copies: one for each move and button, and the background
// tracks

// The loudest the menu gets, at the player's volume of 100
const VOLUME = 0.18;
// Each sound's file and its own level under that. The background is nearly all bass, which a phone hardly plays, so
// these stand out far more than their levels suggest, and sit well under it. The short ones are uncompressed, since a
// phone may add silence to the start of an mp3 and the sound would lag behind the finger
const EFFECTS = {
  // Into the menu, a folder or a game, and back out of a folder or a game
  enter: { file: "menu-in.mp3", level: 0.06 },
  leave: { file: "menu-out.mp3", level: 0.06 },
  openSettings: { file: "settings-open.mp3", level: 0.07 },
  closeSettings: { file: "settings-close.mp3", level: 0.055 },
  // The selection scrolls up or down the list, or a game in hand does. One short beep in two tones: `rate` plays it
  // higher or lower
  scrollUp: { file: "scroll.wav", level: 0.055, rate: 1.15 },
  scrollDown: { file: "scroll.wav", level: 0.055, rate: 0.86 },
  // The same by one of the menu's up and down buttons
  up: { file: "up.wav", level: 0.05 },
  down: { file: "down.wav", level: 0.055 },
  // Opens, picks or switches something
  select: { file: "select.wav", level: 0.028 },
  // Closes something, or takes it back
  back: { file: "back.wav", level: 0.028 },
  // Settles something: Done, Save, OK
  confirm: { file: "confirm.wav", level: 0.06 },
};
// What pressing each button sounds like, by the first line it fits. Those under null make their own sound as they move
// through the list or lead to another menu, or have nothing left to do
const PRESSES = [
  ["select", ".bubble"],
  [null, '[aria-disabled="true"], .pill, .orb-arrow, #close, #scrim, #open-folder, #move-earlier, #move-later'],
  // The box with a question has Leave and Stay. With a message it has only the second, as OK
  [
    "confirm",
    `#arrange-done, #sheet-done, #save, #save-again, .hub-confirm-leave,
    .hub-confirm-leave[hidden] + .hub-confirm-stay`,
  ],
  [
    "back",
    `#arrange-undo, #arrange-reset, #sheet-close, #sheet-remove, #sheet-scrim, #reset, .hub-panel-close,
    .hub-people-scrim, .hub-confirm-stay`,
  ],
  ["select", "button"],
];
// The background tracks in the order they play, over and over, starting at a random one each time the page opens. The
// levels make all three sound equally loud
const TRACKS = [
  { file: "ambient-engine-room.mp3", level: 0.3 },
  { file: "ambient-communication.mp3", level: 0.55 },
  { file: "ambient-hydro-thunder.mp3", level: 0.43 },
];
// Seconds one track takes to fade into the next, and the background to fade in when the menu shows
const TRACK_FADE = 6;
const MENU_FADE = 1.5;
// The next track loads this many seconds before its turn: enough for a slow connection, and no sooner, since a decoded
// track takes about 20 MB
const TRACK_LEAD = 20;

// The player's volume, 0 to 100, is squared so the slider's middle sounds about half as loud, not nearly as loud
function masterGain(level) {
  return VOLUME * (level / 100) ** 2;
}

// A rise from silence to the level. One track falling along it while another rises keeps the two together equally loud
function fadeCurve(level) {
  return Float32Array.from({ length: 65 }, (_, i) => level * Math.sin((i / 64) * (Math.PI / 2)));
}

function activated() {
  return !navigator.userActivation || navigator.userActivation.hasBeenActive;
}

export class MenuSounds {
  constructor() {
    this.enabled = false;
    // Whether the background tracks play along with the other menu sounds
    this.music = true;
    this.inMenu = true;
    this.ctx = null;
    this.volume = null;
    // The player's volume from My look, 0 to 100
    this.level = 100;
    this.buffers = {};
    // The background while it plays or loads: the tracks heard or lined up, two of them during a fade, and the timer
    // that loads the next one
    this.ambient = null;
    // The track to start with and how many seconds into it, so it picks up where it stopped
    this.track = Math.floor(Math.random() * TRACKS.length);
    this.trackAt = 0;
    // The sound asked for last, and what fades out the one that is playing, if any
    this.asked = null;
    this.hush = null;
    // Browsers only let a page make sound after the player clicks, taps or presses a key,
    // unless the frame around it allows autoplay. A finger's pointerdown doesn't count, its pointerup and touchend do
    for (const type of ["pointerdown", "pointerup", "touchend", "keydown"]) {
      document.addEventListener(type, () => this.unlock(), { capture: true });
    }
    document.addEventListener("visibilitychange", () => this.updateAmbient());
    // Ahead of the button's own work, which may take the button away or play another sound in this one's place
    document.addEventListener("click", (event) => this.pressed(event.target), { capture: true });
    document.addEventListener("change", (event) => this.changed(event.target), { capture: true });
  }

  setEnabled(on) {
    this.enabled = on;
    if (on) {
      this.prepare();
    }
    this.updateAmbient();
  }

  setMusic(on) {
    this.music = on;
    this.updateAmbient();
  }

  // Takes effect at once, so a slider being dragged is heard as it moves
  setVolume(level) {
    this.level = level;
    if (this.volume) {
      this.volume.gain.value = masterGain(level);
    }
  }

  // The background plays only while the menu shows; a game brings its own sound
  setInMenu(on) {
    this.inMenu = on;
    this.updateAmbient();
  }

  prepare() {
    if (this.ctx) {
      return;
    }
    this.ctx = new AudioContext();
    this.volume = this.ctx.createGain();
    this.volume.gain.value = masterGain(this.level);
    this.volume.connect(this.ctx.destination);
    this.ctx.addEventListener("statechange", () => this.updateAmbient());
    // Ready before they are first needed, or they would come late
    for (const { file } of Object.values(EFFECTS)) {
      this.load(file).catch((e) => console.error(e));
    }
  }

  unlock() {
    if (!this.enabled) {
      return;
    }
    this.prepare();
    if (this.ctx.state === "suspended") {
      this.ctx.resume().catch((e) => console.error(e));
    }
  }

  // Before the first click a hover makes no sound, rather than every hover sounding at once on that click
  run(start) {
    if (!this.enabled) {
      return;
    }
    this.unlock();
    if (this.ctx.state === "running") {
      start();
    } else if (activated()) {
      this.ctx.resume().then(start, (e) => console.error(e));
    }
  }

  // A game brings its own sounds, so the hub's buttons over one make none
  pressed(target) {
    const line = this.inMenu && PRESSES.find(([, buttons]) => target.closest(buttons));
    if (line && line[0]) {
      this.play(line[0]);
    }
  }

  // A choice from a list, or a switch
  changed(target) {
    if (this.inMenu && target.matches("select, input[type=checkbox]")) {
      this.play("select");
    }
  }

  // Up the list, toward its first game, or down it: by scrolling, or with a button
  move(step, button = false) {
    const names = button ? ["up", "down"] : ["scrollUp", "scrollDown"];
    this.play(names[step < 0 ? 0 : 1]);
  }

  // One sound at a time: each takes the place of the one before, so quick moves don't pile up into a roar. When one
  // press asks for two, only the last plays
  play(name) {
    const { file, level, rate = 1 } = EFFECTS[name];
    const asked = Symbol(name);
    this.asked = asked;
    this.run(() => {
      this.load(file).then(
        (buffer) => {
          if (this.asked !== asked) {
            return;
          }
          const source = this.ctx.createBufferSource();
          const gain = this.ctx.createGain();
          gain.gain.value = level;
          source.buffer = buffer;
          source.playbackRate.value = rate;
          source.connect(gain).connect(this.volume);
          source.start();
          this.hush?.();
          this.hush = () => {
            gain.gain.setTargetAtTime(0, this.ctx.currentTime, 0.01);
            source.stop(this.ctx.currentTime + 0.2);
          };
        },
        (e) => console.error(e),
      );
    });
  }

  load(file) {
    if (!this.buffers[file]) {
      this.buffers[file] = fetch(new URL(`sounds/${file}`, import.meta.url))
        .then((resp) => {
          if (!resp.ok) {
            throw new Error(`Couldn't load the sound ${file} (${resp.status})`);
          }
          return resp.arrayBuffer();
        })
        .then((data) => this.ctx.decodeAudioData(data))
        .catch((e) => {
          // A failed load is tried again next time instead of silencing the sound for the whole visit
          delete this.buffers[file];
          throw e;
        });
    }
    return this.buffers[file];
  }

  // All sound goes through Web Audio, never an <audio> element: on a phone an element takes over the sound and pauses
  // the player's own music or audiobook
  updateAmbient() {
    const want = this.enabled && this.music && this.inMenu && !document.hidden && this.ctx && this.ctx.state === "running";
    if (want && !this.ambient) {
      this.startAmbient();
    } else if (!want && this.ambient) {
      this.stopAmbient();
    }
  }

  async startAmbient() {
    const ambient = { playing: [], timer: 0 };
    this.ambient = ambient;
    let buffer;
    try {
      buffer = await this.loadTrack(this.track);
    } catch (e) {
      console.error(e);
      if (this.ambient === ambient) {
        this.ambient = null;
      }
      return;
    }
    // A game may have opened while the track was loading
    if (this.ambient === ambient) {
      this.playTrack(buffer, this.track, this.trackAt, this.ctx.currentTime, MENU_FADE);
    }
  }

  // Only the track that plays keeps its decoded sound, so a phone gets that memory back once it ends
  loadTrack(track) {
    const { file } = TRACKS[track];
    const loading = this.load(file);
    delete this.buffers[file];
    return loading;
  }

  // Plays a track from `at` seconds into it, rising over `fade` seconds from the moment `starts`, and has the next one
  // take over as it falls at its end
  playTrack(buffer, track, at, starts, fade) {
    const ambient = this.ambient;
    const curve = fadeCurve(TRACKS[track].level);
    const turn = starts + buffer.duration - at - TRACK_FADE;
    const gain = this.ctx.createGain();
    gain.gain.setValueCurveAtTime(curve, starts, fade);
    gain.gain.setValueCurveAtTime(curve.slice().reverse(), turn, TRACK_FADE);
    const source = this.ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(gain).connect(this.volume);
    source.start(starts, at);
    const playing = { source, track, at, starts, left: buffer.duration - at };
    ambient.playing.push(playing);
    source.onended = () => {
      ambient.playing = ambient.playing.filter((other) => other !== playing);
    };
    const wait = turn - TRACK_LEAD - this.ctx.currentTime;
    ambient.timer = setTimeout(() => this.lineUpNext(ambient, buffer, track, turn), wait * 1000);
  }

  async lineUpNext(ambient, buffer, track, turn) {
    let next = (track + 1) % TRACKS.length;
    let upcoming;
    try {
      upcoming = await this.loadTrack(next);
    } catch (e) {
      // Without a connection the same track plays again
      console.error(e);
      [next, upcoming] = [track, buffer];
    }
    if (this.ambient === ambient) {
      this.playTrack(upcoming, next, 0, Math.max(turn, this.ctx.currentTime), TRACK_FADE);
    }
  }

  stopAmbient() {
    const { playing, timer } = this.ambient;
    this.ambient = null;
    clearTimeout(timer);
    const now = this.ctx.currentTime;
    const heard = playing.filter(({ starts }) => starts <= now).at(-1);
    if (heard) {
      const played = now - heard.starts;
      // A track about to end anyway gives way to the next one
      const ending = heard.left - played < 2 * TRACK_FADE;
      this.track = ending ? (heard.track + 1) % TRACKS.length : heard.track;
      this.trackAt = ending ? 0 : heard.at + played;
    }
    for (const { source } of playing) {
      source.stop();
      source.disconnect();
    }
  }
}
