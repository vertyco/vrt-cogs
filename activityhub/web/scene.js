// The scene behind the Orb's menu, drawn by the graphics chip: the wall of cells all around, the glass orb with its
// glowing core, the claws that grip it, and the blades and rings behind it. All the glass is shaded the way the
// console's dashboard did it: a surface facing the player is almost clear, and the more it turns away the brighter it
// glows. orb.js draws a plain scene on a device that can't run this one.

import { seeded } from "./orb.js";

// ---------- Shapes ----------

const { PI, abs, cos, hypot, sign, sin, sqrt } = Math;
const TURN = PI * 2;
// How far the claws' hub leans toward the player, in radians
const LEAN = -0.62;
const rad = (degrees) => (degrees * PI) / 180;
const mix = (a, b, t) => a + (b - a) * t;
// A power that keeps its base's sign, which squares off a circle
const bend = (v, power) => sign(v) * abs(v) ** power;

// A plate of glass with round edges, and a hole through it if `hole` is given as [half width, half height, x, y].
// `square` runs from 1, an oval outline, down to a box with round corners, or up to a star of four points with hollow
// sides between them, and `star` is the same for the hole. `place` puts a point of the flat plate, where x and y run
// from -1 to 1 and z is its height off the middle, where it belongs around the orb
function plate({ thick, square = 0.6, star = 1, edge = 0.5, hole = [0, 0, 0, 0], around = 56, across = 14, place }) {
  const at = (angle, v) => {
    // A squared outline bunches its points at the corners, so they are spread back along its sides
    const side = Math.round(angle / (PI / 2));
    const u = (side + bend((angle / (PI / 2) - side) * 2, Math.max(1 / square, 1)) / 2) * (PI / 2);
    const [c, s] = [bend(cos(u), square), bend(sin(u), square)];
    const [hc, hs] = [bend(cos(u), star), bend(sin(u), star)];
    const t = 0.5 + 0.5 * bend(cos(v), edge);
    return place(mix(hole[2] + hole[0] * hc, c, t), mix(hole[3] + hole[1] * hs, s, t), thick * bend(sin(v), edge));
  };
  return surface(at, around, across);
}

// A ball, `aside` of the middle, or a ring of the given radius with a flat band for its section
const ball = (radius, aside = 0) =>
  surface((u, v) => {
    const side = sin(v / 2);
    return [aside + radius * side * cos(u), radius * cos(v / 2), radius * side * sin(u)];
  }, 64, 40);

function ring(radius, wide, thick) {
  const at = (u, v) => {
    const r = radius + wide * bend(cos(v), 0.4);
    return [r * cos(u), r * sin(u), thick * bend(sin(v), 0.4)];
  };
  return surface(at, 120, 10);
}

// A ribbed hose round the right side of a ring of the given radius, `reach` degrees up and down, closed at its ends
function hose(radius, thick, reach, ribs) {
  const at = (u, v) => {
    const along = u / PI - 1;
    const r = thick * (0.86 + 0.14 * bend(sin(u * ribs), 0.5)) * sqrt(Math.max(1 - along ** 20, 0));
    const out = radius + r * cos(v);
    return [out * cos(rad(reach) * along), out * sin(rad(reach) * along), r * sin(v)];
  };
  return surface(at, ribs * 8, 10);
}

// A closed surface as a grid of corners, each with the way the surface faces there, worked out from its slope, and the
// triangles between them
function surface(at, around, across) {
  const wide = around + 1;
  const corners = new Float32Array(wide * (across + 1) * 6);
  const joins = new Uint16Array(around * across * 6);
  const step = 1e-3;
  let next = 0;
  for (let j = 0; j <= across; j++) {
    for (let i = 0; i <= around; i++) {
      // Half a step off the seams, where a squared circle has no slope
      const [u, v] = [((i + 0.5) / around) * TURN, ((j + 0.5) / across) * TURN];
      const [here, b, d] = [at(u, v), at(u + step, v), at(u, v + step)];
      const [ux, uy, uz] = [b[0] - here[0], b[1] - here[1], b[2] - here[2]];
      const [vx, vy, vz] = [d[0] - here[0], d[1] - here[1], d[2] - here[2]];
      const n = [uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx];
      const length = hypot(n[0], n[1], n[2]) || 1;
      corners.set(here, next);
      corners.set([n[0] / length, n[1] / length, n[2] / length], next + 3);
      next += 6;
    }
  }
  next = 0;
  for (let j = 0; j < across; j++) {
    for (let i = 0; i < around; i++) {
      const k = j * wide + i;
      joins.set([k, k + 1, k + wide, k + 1, k + wide + 1, k + wide], next);
      next += 6;
    }
  }
  return { corners, joins };
}

// Puts a plate on the orb like a claw's joint. The claws hold the orb from a hub on its right: `from` and `to` are how
// far round from the hub the joint reaches, in degrees, `turn` which claw it is on, `wide` its half width at each end
// and `off` how far it stands off the orb's middle
function claw({ from, to, turn, wide, off }) {
  return (x, y, z) => {
    const t = (x + 1) / 2;
    const away = rad(mix(from, to, t));
    const side = rad(turn) + (y * mix(wide[0], wide[1], t)) / Math.max(sin(away), 0.3);
    const r = off + z;
    return [r * cos(away), r * sin(away) * cos(side), r * sin(away) * sin(side)];
  };
}

// Puts a plate on the orb like a cap along its outline as the player sees it: `from` and `to` are how far round it
// reaches, in degrees, `near` and `far` how far it comes over the orb's front and back, and `off` as in claw. The caps
// lean with the claws (draw), so they start out leaning the other way
function shield({ from, to, near, far, off }) {
  const [c, s] = [cos(LEAN), sin(LEAN)];
  return (x, y, z) => {
    const round = rad(mix(from, to, (x + 1) / 2));
    const over = rad(mix(far, near, (y + 1) / 2));
    const [side, front] = [(off + z) * cos(round) * cos(over), (off + z) * sin(over)];
    return [side * c - front * s, (off + z) * sin(round) * cos(over), side * s + front * c];
  };
}

// A blade standing out behind the orb, pointed at both ends
function blade({ angle, from, to, wide, lean, back }) {
  const [c, s] = [cos(rad(angle)), sin(rad(angle))];
  return (x, y, z) => {
    const t = (x + 1) / 2;
    const r = mix(from, to, t);
    const side = y * wide * sqrt(Math.max(sin(PI * mix(0.12, 0.96, t)), 0)) + lean * sin(PI * t);
    return [r * c - side * s, r * s + side * c, back + z - 0.25 * t];
  };
}

// Every part of the orb: its shape, what it moves with (draw), the color and strength of its edge and of its face, how
// much it hides what is behind it, how wide its bright rim is, and how far it thins out over the orb's face. Drawn in
// this order, from the back. The shapes take a phone a while to work out, so each is left as the work to do (build)
function parts() {
  const list = [];
  const add = (move, look, shape) => list.push({ move, ...look, shape });
  const ghost = { edge: ["glass", 0.24], face: ["glass", 0.13], hides: 0.4 };
  const jelly = { edge: ["rim", 0.9], face: ["glass", 0.4], hides: 0.8, rim: 0.6 };
  const crease = { edge: ["inside", 1], face: ["inside", 0.15], hides: 0.8, rim: 0.7 };
  const cap = { edge: ["rim", 0.8], face: ["glass", 0.74], hides: 1.15, rim: 0.2, thins: 1 };
  const scoop = { edge: ["rim", 0.95], face: ["glass", 0.25], hides: 0.8, rim: 0.34, thins: 0.6 };
  // Behind: the blades, the needle and the arcs
  for (const [angle, to] of [[70, 2.15], [-66, 2.2]]) {
    const place = blade({ angle, from: 0.4, to, wide: 0.3, lean: angle > 0 ? 0.16 : -0.16, back: -0.5 });
    add("blades", ghost, () => plate({ thick: 0.05, square: 0.9, hole: [0.15, 0.26, 0.05, 0], place }));
  }
  const needle = blade({ angle: 178, from: 0.7, to: 2.4, wide: 0.06, lean: 0.03, back: -0.4 });
  add("blades", ghost, () => plate({ thick: 0.05, square: 0.9, hole: [0.7, 0.35, -0.1, 0], place: needle }));
  add("ring", { ...ghost, edge: ["glass", 0.16], face: ["glass", 0.08] }, () => ring(1, 0.045, 0.05));
  // What the pods hang on
  add("ring", { ...ghost, edge: ["glass", 0.28], face: ["glass", 0.12] }, () => hose(1, 0.045, 52, 38));
  add("arc", { ...ghost, edge: ["glass", 0.25], face: ["glass", 0.1] }, () => ring(1.13, 0.006, 0.006));
  // The core glows through all the glass in front of it
  list.push({ core: true });
  // The orb is two bubbles of glass, one in the other, which lie closest at the left and leave a thick band at the
  // right
  add("orb", { edge: ["inside", 0.45], face: ["glass", 0.02], hides: 1, rim: 0.6 }, () => ball(0.92, -0.065));
  add("orb", { edge: ["rim", 0.9], face: ["glass", 0.04], hides: 0.8, rim: 0.26 }, () => ball(1));
  // The claws, over the top and under the bottom: a joint of thick jelly by the hub, and a broad cap round the far side
  for (const turn of [0, 180]) {
    const knuckle = claw({ from: 24, to: 78, turn: turn + (turn ? -8 : 8), wide: [0.3, 0.36], off: 1.02 });
    const hole = { hole: [0.62, 0.8, 0, 0], star: 2.4 };
    const size = { thick: 0.12, square: 0.75, edge: 0.45, around: 120, across: 32 };
    add("claws", jelly, () => plate({ ...size, ...hole, place: knuckle }));
    // A thin star of four points in the jelly, which shows as its folds
    const fold = claw({ from: 24, to: 74, turn: turn + (turn ? -16 : 16), wide: [0.5, 0.6], off: 1.06 });
    add("claws", crease, () => plate({ thick: 0.06, square: 3, edge: 1, around: 160, across: 16, place: fold }));
  }
  // The upper cap stands well off the orb, and the lower one hugs it with a lip under it
  const upper = shield({ from: 72, to: 166, near: 64, far: -8, off: 1.14 });
  add("claws", cap, () => plate({ thick: 0.07, square: 0.36, edge: 1, around: 120, across: 24, place: upper }));
  const lower = shield({ from: 206, to: 318, near: 30, far: -10, off: 1.03 });
  add("claws", scoop, () => plate({ thick: 0.07, square: 0.36, edge: 1, around: 120, across: 24, place: lower }));
  const lip = shield({ from: 214, to: 288, near: 36, far: -8, off: 1.15 });
  add("claws", scoop, () => plate({ thick: 0.05, square: 0.36, edge: 1, around: 120, across: 24, place: lip }));
  return list;
}

// ---------- The graphics chip's programs ----------

// GRAIN is a little noise, which keeps the soft greens from showing steps
const HEAD = `#version 300 es
precision highp float;
#define GRAIN ((texelFetch(points, ivec2(gl_FragCoord.xy) % 28, 0).w - 0.5) / 160.0)
`;

// One triangle over the whole screen
const COVER_VERTEX = `${HEAD}
out vec2 place;
void main() {
  place = vec2(gl_VertexID == 1 ? 3.0 : -1.0, gl_VertexID == 2 ? 3.0 : -1.0);
  gl_Position = vec4(place, 0.0, 1.0);
}`;

// Draws the wall's cells once into a tile that repeats: how far each spot is from the nearest crack between two
// cells, and a number of its cell's own. Each cell holds one point, and a spot belongs to the point nearest to it
const CELLS = 28;
const CELLS_FRAGMENT = `${HEAD}
uniform sampler2D points;
in vec2 place;
out vec4 color;
vec4 cell(ivec2 at) {
  return texelFetch(points, (at + ${CELLS}) % ${CELLS}, 0);
}
void main() {
  vec2 spot = (place * 0.5 + 0.5) * ${CELLS}.0;
  ivec2 home = ivec2(floor(spot));
  vec2 nearest = vec2(9.0);
  ivec2 owner = home;
  for (int j = -2; j <= 2; j++) {
    for (int i = -2; i <= 2; i++) {
      ivec2 at = home + ivec2(i, j);
      vec2 to = vec2(at) + cell(at).xy - spot;
      if (dot(to, to) < dot(nearest, nearest)) {
        nearest = to;
        owner = at;
      }
    }
  }
  float crack = 9.0;
  for (int j = -2; j <= 2; j++) {
    for (int i = -2; i <= 2; i++) {
      ivec2 at = home + ivec2(i, j);
      vec2 to = vec2(at) + cell(at).xy - spot;
      vec2 apart = to - nearest;
      if (dot(apart, apart) > 1e-5) {
        crack = min(crack, dot((to + nearest) * 0.5, normalize(apart)));
      }
    }
  }
  color = vec4(clamp(crack * 3.0, 0.0, 1.0), cell(owner).z, 0.0, 1.0);
}`;

// The wall is the inside of a great ball. For each spot on the screen this finds where the eye's line meets it, and
// draws the cracks and the ball's own long lines there.
const WALL_FRAGMENT = `${HEAD}
// How many of the long lines there are around the ball, each way
#define ARCS 54.0
uniform sampler2D cells;
uniform sampler2D points;
uniform vec2 shape;
uniform vec2 look;
uniform float back;
uniform vec3 dark;
uniform vec3 bright;
uniform vec3 line;
uniform vec2 rest;
in vec2 place;
out vec4 color;
void main() {
  vec3 way = normalize(vec3(place * shape, -1.0));
  vec2 tilt = vec2(cos(look.y), sin(look.y));
  vec2 pan = vec2(cos(look.x), sin(look.x));
  way.yz = vec2(way.y * tilt.x - way.z * tilt.y, way.y * tilt.y + way.z * tilt.x);
  way.xz = vec2(way.x * pan.x - way.z * pan.y, way.x * pan.y + way.z * pan.x);
  vec3 eye = vec3(-pan.y * tilt.x, tilt.y, pan.x * tilt.x) * back;
  float along = dot(eye, way);
  vec3 hit = eye + way * (sqrt(along * along + 1.0 - back * back) - along);
  vec2 globe = vec2(atan(hit.x, -hit.z), asin(clamp(hit.y, -1.0, 1.0))) / 6.2831853;
  vec2 spot = globe * 3.0;
  // The slopes of the way round jump where it starts over, so they come from the hit itself
  vec2 wide = vec2(length(fwidth(hit)) * 0.4775);
  vec2 cell = textureGrad(cells, spot, vec2(wide.x, 0.0), vec2(0.0, wide.y)).rg;
  float crack = cell.r / 3.0;
  float soft = wide.x * ${CELLS}.0;
  float web = (1.0 - smoothstep(0.0, 0.01 + soft, crack)) * (0.55 + 0.6 * cell.g);
  vec2 grid = abs(fract(globe * ARCS + 0.5) - 0.5);
  float arcs = 1.0 - smoothstep(0.0, 0.016 + wide.x * ARCS * 0.4, min(grid.x, grid.y));
  // Darkest behind the menu, and lit toward the two far ends of the screen. (shape is 1.2 along its longer side)
  float lit = clamp(length((place - rest) * shape * shape * 1.04) / 1.45, 0.0, 1.0);
  vec3 base = mix(dark, bright, lit * lit * 0.7);
  float strength = 0.05 + 0.17 * lit;
  vec3 shown = base * (0.93 + 0.14 * cell.g) + line * (web * strength + arcs * (0.025 + 0.19 * lit));
  color = vec4(shown + GRAIN, 1.0);
}`;

const GLASS_VERTEX = `${HEAD}
layout(location = 0) in vec3 at;
layout(location = 1) in vec3 facing;
uniform mat3 turn;
uniform vec3 move;
uniform float size;
uniform vec4 frame;
out vec3 face;
out vec3 sight;
void main() {
  vec3 spot = turn * at * size + move;
  face = turn * facing;
  // The eye is five orbs away
  sight = vec3(0.0, 0.0, 5.0) - spot;
  float depth = (5.0 - spot.z) / 5.0;
  gl_Position = vec4(frame.xy * depth + spot.xy * frame.zw, 0.0, depth);
}`;

const GLASS_FRAGMENT = `${HEAD}
uniform vec4 edge;
uniform vec4 front;
uniform float rim;
uniform float hides;
uniform float thins;
uniform sampler2D points;
in vec3 face;
in vec3 sight;
out vec4 color;
void main() {
  float toward = abs(dot(normalize(face), normalize(sight)));
  // Clear where it faces the player, thicker and deeper in color as it turns away, and a bright line along its rim
  vec4 deep = vec4(front.rgb * 1.3, mix(front.a, edge.a, 0.45));
  vec4 glass = mix(edge, mix(deep, front, smoothstep(0.1, 0.85, toward)), smoothstep(0.0, rim, toward));
  // Some of it thins out where it comes round to the orb's front or back, so it never lies over the core
  glass.a *= 1.0 - thins * smoothstep(0.45, 1.15, abs(5.0 - sight.z));
  color = vec4(glass.rgb * glass.a + GRAIN, glass.a * hides);
}`;

// The glowing core and the spark of light on the glass: soft round spots
const GLOW_VERTEX = `${HEAD}
uniform vec4 frame;
uniform vec3 spot;
out vec2 place;
void main() {
  place = vec2(gl_VertexID % 2 == 0 ? -1.0 : 1.0, gl_VertexID < 2 ? -1.0 : 1.0);
  gl_Position = vec4(frame.xy + (spot.xy + place * spot.z) * frame.zw, 0.0, 1.0);
}`;

const GLOW_FRAGMENT = `${HEAD}
uniform vec3 low;
uniform vec3 high;
uniform vec3 soft;
uniform sampler2D points;
in vec2 place;
out vec4 color;
void main() {
  // It fades over a longer way toward the upper left, where its light is lowest
  float far = max(0.0, dot(place, vec2(-0.85, 0.53)));
  float alpha = soft.z * (1.0 - smoothstep(soft.x * (1.0 - 0.9 * far), soft.y, length(place)));
  color = vec4(mix(low, high, smoothstep(-0.85, 0.15, dot(place, vec2(0.62, -0.78)))) * alpha + GRAIN * alpha, alpha);
}`;

// Starts building a program. The chip can do that beside the page where it knows how, so what it says about the program
// is only asked for once it's needed (spotsOf)
function program(gl, vertex, fragment) {
  const made = gl.createProgram();
  for (const [kind, source] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
    const shader = gl.createShader(kind);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(made, shader);
  }
  gl.linkProgram(made);
  return made;
}

// A finished program, with the places its inputs go
function spotsOf(gl, made) {
  if (!gl.getProgramParameter(made, gl.LINK_STATUS) && !gl.isContextLost()) {
    const logs = gl.getAttachedShaders(made).map((shader) => gl.getShaderInfoLog(shader));
    throw new Error(`The Orb's scene didn't build: ${gl.getProgramInfoLog(made)} ${logs.join(" ")}`);
  }
  const spots = {};
  for (let i = 0; i < gl.getProgramParameter(made, gl.ACTIVE_UNIFORMS); i++) {
    const { name } = gl.getActiveUniform(made, i);
    spots[name] = gl.getUniformLocation(made, name);
  }
  return { made, spots };
}

// ---------- Moving it ----------

// Rows of a turn about each axis, as the graphics chip reads a matrix: column by column
const turnX = (a) => [1, 0, 0, 0, cos(a), sin(a), 0, -sin(a), cos(a)];
const turnY = (a) => [cos(a), 0, -sin(a), 0, 1, 0, sin(a), 0, cos(a)];
const turnZ = (a) => [cos(a), sin(a), 0, -sin(a), cos(a), 0, 0, 0, 1];
const times = (a, b) =>
  b.map((_, i) => {
    const [down, from] = [i % 3, i - (i % 3)];
    return a[down] * b[from] + a[down + 3] * b[from + 1] + a[down + 6] * b[from + 2];
  });

// How long working out shapes may hold a frame up
const SHAPES_MS = 5;

// How long going from one menu to another takes. The sound that plays with it (sounds.js) is loudest in the middle,
// and so is the flight
const TRAVEL_MS = 1150;
// How far the eye turns along the wall on the way, in radians, and how much nearer the orb comes
const TRAVEL_TURN = 1.35;
const TRAVEL_NEAR = 0.24;
// How far the blades lean into it, in radians. The claws go all the way round
const TRAVEL_LEAN = 0.9;
// How much brighter the wall's lines get on the way
const WALL_LIGHT = 1.1;
// How long the orb takes to rise out of the dark when the menu comes up, how small it starts, and how far its claws and
// the wall turn on the way
const RISE_MS = 1000;
const RISE_FROM = 0.45;
const RISE_TURN = 1.1;
// How far the claws swing with a move along the ring, and how fast they settle: how hard they are pulled back and how
// soon the swing dies out, both per second. A fast flick through the games swings them no harder than the most
const SWING = 5.2;
const SWING_MOST = 9;
const PULL = 70;
const DRAG = 7.5;
// The eye tips down the wall as the menu goes down its list: how far at most, in radians, how many games are most of
// the way there, and how fast it follows, per second. Any further and an upright phone would see the point under the
// ball where all the long lines meet
const TIP = 0.22;
const TIP_GAMES = 9;
const FOLLOW = 9;
// A pulse of the core dies out this fast, per second
const FADE = 4.5;
// How long after a game opens the scene gives up its memory
const REST_MS = 1000;
// The scene drifts slowly while nobody touches it, so a phone draws it at half the rate then
const IDLE_MS = 30;

const smooth = (t) => t * t * t * (t * (6 * t - 15) + 10);
const settle = (t) => 1 - (1 - t) ** 4;

// Which scene shows: this one, the plain one under it, or neither while this one is being built (orb.css)
function cover(canvas, look) {
  for (const name of ["drawn", "plain"]) {
    canvas.parentElement?.classList.toggle(name, name === look);
  }
}

export class OrbScene {
  // Null on a device that can't draw it, or only slowly, without its graphics chip. `plain` is called when
  // the plain scene has to take over after all: the chip can't manage this one, or the device took the chip away
  static on(canvas, plain) {
    const gl = canvas.getContext("webgl2", {
      alpha: false,
      depth: false,
      antialias: true,
      powerPreference: "low-power",
      failIfMajorPerformanceCaveat: true,
    });
    cover(canvas, gl ? "" : "plain");
    return gl && new OrbScene(canvas, gl, plain);
  }

  constructor(canvas, gl, plain) {
    this.canvas = canvas;
    this.gl = gl;
    this.plain = plain;
    // Whether the plain scene shows instead
    this.resting = false;
    // Whether the chip has built everything, and the frame that looks again when it hasn't
    this.ready = false;
    this.waiting = null;
    this.shown = false;
    this.still = false;
    this.tones = null;
    // The orb's middle, its radius and the ring's, in the page's pixels
    this.at = null;
    // The claws' swing and its speed, the core's pulse, the eye's direction, and the flight under way
    this.swing = 0;
    this.speed = 0;
    this.glow = 0;
    this.heading = 0;
    this.flight = null;
    // How far the eye has tipped down the wall, and where it is going
    this.tip = 0;
    this.tipTo = 0;
    // How much of its rise is done, from 0 to 1
    this.risen = 1;
    this.time = 0;
    this.last = 0;
    this.frame = null;
    this.build();
    // A phone may take the chip away from a page in the background, and give it back later
    canvas.addEventListener("webglcontextlost", (event) => {
      event.preventDefault();
      cancelAnimationFrame(this.waiting);
      this.stop();
      this.giveUp();
    });
    canvas.addEventListener("webglcontextrestored", () => this.build());
  }

  // Building the programs takes a phone a good part of a second the first time. The menu comes up without waiting for
  // it, and the orb rises once they are done
  build() {
    const { gl } = this;
    const beside = gl.getExtension("KHR_parallel_shader_compile");
    const programs = [
      program(gl, COVER_VERTEX, WALL_FRAGMENT),
      program(gl, GLASS_VERTEX, GLASS_FRAGMENT),
      program(gl, GLOW_VERTEX, GLOW_FRAGMENT),
      program(gl, COVER_VERTEX, CELLS_FRAGMENT),
    ];
    const list = parts();
    const look = () => {
      // The shapes are worked out while the chip is busy, a few a frame, so the page never waits for them all
      const until = performance.now() + SHAPES_MS;
      for (const part of list.filter((one) => typeof one.shape === "function")) {
        if (performance.now() > until) {
          this.waiting = requestAnimationFrame(look);
          return;
        }
        part.shape = part.shape();
      }
      if (beside && !programs.every((made) => gl.getProgramParameter(made, beside.COMPLETION_STATUS_KHR))) {
        this.waiting = requestAnimationFrame(look);
        return;
      }
      try {
        this.finish(list, programs.map((made) => spotsOf(gl, made)));
      } catch (e) {
        console.error(e);
        this.giveUp();
      }
    };
    look();
  }

  giveUp() {
    this.ready = false;
    this.resting = true;
    cover(this.canvas, "plain");
    this.plain();
  }

  finish(list, [wall, glass, light, cells]) {
    const { gl } = this;
    Object.assign(this, { parts: list, wall, glass, light });
    this.empty = gl.createVertexArray();
    for (const part of this.parts.filter((one) => one.shape)) {
      part.solid = gl.createVertexArray();
      part.count = part.shape.joins.length;
      gl.bindVertexArray(part.solid);
      gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
      gl.bufferData(gl.ARRAY_BUFFER, part.shape.corners, gl.STATIC_DRAW);
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
      gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, part.shape.joins, gl.STATIC_DRAW);
      for (const place of [0, 1]) {
        gl.enableVertexAttribArray(place);
        gl.vertexAttribPointer(place, 3, gl.FLOAT, false, 24, place * 12);
      }
      delete part.shape;
    }
    gl.bindVertexArray(null);
    this.drawCells(cells);
    this.ready = true;
    this.resting = false;
    cover(this.canvas, "drawn");
    this.draw();
    this.run();
  }

  // The random points the cells grow around, the same on every visit, and the tile of cells made from them
  drawCells(cells) {
    const { gl } = this;
    const random = seeded(2001);
    const dots = Uint8Array.from({ length: CELLS * CELLS * 4 }, () => random() * 256);
    this.points = this.texture(CELLS, CELLS, dots, gl.NEAREST);
    const size = 1024;
    this.cells = this.texture(size, size, null, gl.LINEAR_MIPMAP_LINEAR);
    const target = gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER, target);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, this.cells, 0);
    gl.disable(gl.BLEND);
    gl.viewport(0, 0, size, size);
    gl.useProgram(cells.made);
    gl.bindVertexArray(this.empty);
    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_2D, this.points);
    gl.uniform1i(cells.spots.points, 1);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.deleteFramebuffer(target);
    gl.deleteProgram(cells.made);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, this.cells);
    gl.generateMipmap(gl.TEXTURE_2D);
  }

  texture(wide, high, data, smaller) {
    const { gl } = this;
    const made = gl.createTexture();
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, made);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, wide, high, 0, gl.RGBA, gl.UNSIGNED_BYTE, data);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, smaller);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, data ? gl.NEAREST : gl.LINEAR);
    return made;
  }

  setTones(tones) {
    this.tones = Object.fromEntries(Object.entries(tones).map(([name, rgb]) => [name, rgb.map((v) => v / 255)]));
    this.refresh();
  }

  // Puts the orb where the page has it. The scene covers the whole window
  place(middle, radius, ring) {
    if (!this.shown) {
      return;
    }
    const most = window.matchMedia("(pointer: coarse)").matches ? 1.5 : 2;
    const [w, h] = [window.innerWidth, window.innerHeight];
    // A big screen with fine pixels would have the chip draw far more of them than the soft glass needs
    const scale = Math.min(window.devicePixelRatio || 1, most, sqrt(3.7e6 / (w * h)));
    const [wide, high] = [Math.round(w * scale), Math.round(h * scale)];
    this.at = { middle, radius, ring, size: [w, h] };
    if (this.canvas.width !== wide || this.canvas.height !== high) {
      // Which empties it, so it is drawn again at once
      this.canvas.width = wide;
      this.canvas.height = high;
      this.draw();
    } else {
      this.refresh();
    }
  }

  // Whether the menu shows, with the scene behind it. A game gets the scene's memory once the menu has faded out, and
  // place() takes it back
  setShown(on) {
    if (on === this.shown) {
      return;
    }
    this.shown = on;
    this.flight = null;
    clearTimeout(this.rest);
    if (on) {
      this.risen = this.still ? 1 : 0;
      this.refresh();
      this.run();
    } else {
      this.stop();
      this.rest = setTimeout(() => {
        this.canvas.width = this.canvas.height = 1;
        this.at = null;
      }, REST_MS);
    }
  }

  // Holds the scene still, for a player who wants less motion or a phone that runs hot
  setStill(on) {
    if (on === this.still) {
      return;
    }
    this.still = on;
    this.flight = null;
    this.risen = 1;
    this.swing = this.speed = this.glow = 0;
    this.refresh();
    this.run();
  }

  // The selection moved along the ring, one way or the other: the claws swing, and the core lights up
  nudge(way) {
    if (!this.still) {
      this.speed = Math.min(Math.max(this.speed + way * SWING, -SWING_MOST), SWING_MOST);
      this.glow = 1;
    }
  }

  // The place in the list that the menu is at, which is part way between two games while a finger turns the ring
  follow(place) {
    this.tipTo = TIP * Math.tanh(place / TIP_GAMES);
  }

  // Flies on to another menu, or back
  travel(way) {
    if (this.still) {
      return;
    }
    // A flight cut short carries on from where it was. Whole turns of the claws look like none
    const { near, turn, lean, along } = this.flown();
    this.heading += along;
    this.flight = { way, done: 0, left: { near, turn: turn - TURN * Math.round(turn / TURN), lean } };
    this.glow = 1;
  }

  // Where the flight has everything now: how near the orb is, how far the claws have turned, how far the blades lean
  // and how far along the wall the eye is. All of it ends as it began, give or take whole turns
  flown() {
    if (!this.flight) {
      return { near: 0, turn: 0, lean: 0, along: 0 };
    }
    const { way, left } = this.flight;
    const done = smooth(this.flight.done);
    const middle = sin(PI * done);
    return {
      near: Math.max(middle, left.near * (1 - done)),
      turn: way * TURN * done + left.turn * (1 - done),
      lean: way * TRAVEL_LEAN * middle + left.lean * (1 - done),
      along: way * TRAVEL_TURN * done,
    };
  }

  // Draws a scene that holds still again after a change
  refresh() {
    if (this.shown && (this.still || !this.frame)) {
      this.draw();
    }
  }

  run() {
    if (this.ready && this.shown && !this.still && !this.frame) {
      this.last = performance.now();
      this.frame = requestAnimationFrame((now) => this.next(now));
    }
  }

  stop() {
    cancelAnimationFrame(this.frame);
    this.frame = null;
  }

  next(now) {
    this.frame = null;
    if (!this.shown || this.still) {
      return;
    }
    const passed = now - this.last;
    const moving = this.flight || this.risen < 1 || abs(this.tipTo - this.tip) > 0.001;
    const idle = !moving && this.glow < 0.02 && abs(this.speed) < 0.05;
    if (!idle || passed >= IDLE_MS) {
      this.last = now;
      this.advance(Math.min(passed, 100) / 1000);
      this.draw();
    }
    this.frame = requestAnimationFrame((then) => this.next(then));
  }

  advance(seconds) {
    this.time += seconds;
    // In small steps, so a slow frame can't throw the swing out
    for (let left = seconds; left > 0; left -= 1 / 120) {
      const step = Math.min(left, 1 / 120);
      this.speed += (-PULL * this.swing - DRAG * this.speed) * step;
      this.swing += this.speed * step;
    }
    this.glow *= Math.exp(-FADE * seconds);
    this.tip += (this.tipTo - this.tip) * (1 - Math.exp(-FOLLOW * seconds));
    this.risen = Math.min(this.risen + (seconds * 1000) / RISE_MS, 1);
    if (this.flight) {
      this.flight.done += (seconds * 1000) / TRAVEL_MS;
      if (this.flight.done >= 1) {
        this.heading += this.flight.way * TRAVEL_TURN;
        this.flight = null;
      }
    }
  }

  draw() {
    const { gl, at, tones, time } = this;
    if (!this.ready || !this.shown || !at || !tones || gl.isContextLost()) {
      return;
    }
    const flown = this.flown();
    const { near } = flown;
    const up = settle(this.risen);
    const below = (1 - up) * RISE_TURN;
    gl.viewport(0, 0, this.canvas.width, this.canvas.height);
    this.drawWall(this.heading + flown.along - below, near);
    const [w, h] = at.size;
    const big = at.radius * (1 + TRAVEL_NEAR * near) * (RISE_FROM + (1 - RISE_FROM) * up);
    const drift = sin(time * 0.7) * 0.016;
    const middle = [(at.middle[0] / w) * 2 - 1, 1 - (at.middle[1] / h) * 2];
    this.spot = [...middle, (big / w) * 2, (big / h) * 2];
    const swing = this.swing - below * 2;
    // The hub leans toward the player, so the claws show their insides
    const lean = times(turnZ(-0.06 + sin(time * 0.31) * 0.03), turnY(LEAN + sin(time * 0.23) * 0.07));
    const flat = turnZ(0);
    const moves = {
      orb: [flat, drift, 1],
      claws: [times(lean, turnX(swing * 0.9 + flown.turn + sin(time * 0.4) * 0.09)), drift, 1],
      blades: [turnZ(-swing * 0.35 - flown.lean + sin(time * 0.17) * 0.06), drift * 0.5, 1],
      ring: [flat, 0, at.ring / at.radius],
      arc: [turnZ(time * 0.02), 0, at.ring / at.radius],
    };
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    for (const part of this.parts) {
      if (part.core) {
        this.drawCore(drift, up);
      } else {
        this.drawPart(part, moves[part.move]);
      }
    }
    this.drawGlow([-0.37, 0.47 + drift, 0.05], tones.white, tones.white, [0.25, 1, 1]);
  }

  drawWall(heading, near) {
    const { gl, tones } = this;
    const { made, spots } = this.wall;
    const [w, h] = this.at.size;
    gl.disable(gl.BLEND);
    gl.useProgram(made);
    gl.bindVertexArray(this.empty);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, this.cells);
    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_2D, this.points);
    gl.uniform1i(spots.cells, 0);
    gl.uniform1i(spots.points, 1);
    // The screen's longer side sees about 100 degrees
    const wide = 1.2 / Math.max(w, h);
    gl.uniform2f(spots.shape, w * wide, h * wide);
    gl.uniform2f(spots.look, heading + sin(this.time * 0.11) * 0.05, 0.12 - this.tip + sin(this.time * 0.09) * 0.03);
    gl.uniform1f(spots.back, 0.5 - near * 0.75);
    gl.uniform3fv(spots.dark, tones.wall);
    gl.uniform3fv(spots.bright, tones.lit);
    // The wall lights up as the eye flies along it
    gl.uniform3fv(spots.line, tones.glass.map((v) => v * (1 + near * WALL_LIGHT)));
    gl.uniform2f(spots.rest, -0.05, 0);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }

  drawPart(part, [turn, up, size]) {
    const { gl, tones } = this;
    const { made, spots } = this.glass;
    gl.useProgram(made);
    gl.bindVertexArray(part.solid);
    gl.uniform4fv(spots.frame, this.spot);
    gl.uniformMatrix3fv(spots.turn, false, turn);
    gl.uniform3f(spots.move, 0, up, 0);
    gl.uniform1f(spots.size, size);
    const bright = 1 + this.glow * 0.25;
    gl.uniform4f(spots.edge, ...tones[part.edge[0]], Math.min(part.edge[1] * bright, 1));
    gl.uniform4f(spots.front, ...tones[part.face[0]], Math.min(part.face[1] * bright, 1));
    gl.uniform1f(spots.rim, part.rim ?? 0.5);
    gl.uniform1f(spots.hides, part.hides);
    gl.uniform1f(spots.thins, part.thins ?? 0);
    gl.uniform1i(spots.points, 1);
    gl.drawElements(gl.TRIANGLES, part.count, gl.UNSIGNED_SHORT, 0);
  }

  drawCore(drift, up) {
    const { tones, glow } = this;
    // The core lights as the orb rises
    const lift = (tone, by) => tone.map((v) => Math.min(v * up * (1 + by * glow), 1));
    const breath = 1 + sin(this.time * 0.9) * 0.015 + glow * 0.04;
    // The orb is full of its own green light around the core
    this.drawGlow([0, drift, 1], lift(tones.inside, 0), lift(tones.inside, 0), [0.62, 1.06, 0.92]);
    this.drawGlow([0.03, -0.12 + drift, 0.93 * breath], lift(tones.sunset, 0.3), lift(tones.sun, 0.15), [0.72, 1, 1]);
  }

  drawGlow(spot, low, high, soft) {
    const { gl } = this;
    const { made, spots } = this.light;
    gl.useProgram(made);
    gl.bindVertexArray(this.empty);
    gl.uniform4fv(spots.frame, this.spot);
    gl.uniform3fv(spots.spot, spot);
    gl.uniform3fv(spots.low, low);
    gl.uniform3fv(spots.high, high);
    gl.uniform3fv(spots.soft, soft);
    gl.uniform1i(spots.points, 1);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  }
}
