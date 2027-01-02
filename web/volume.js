// The volume: a glass tube with the music in it, filled as far as it is loud. What flows in there depends on the kind of music:
// syrup for hip hop, ink for jazz, bubbles for pop, a live wire for techno, forked lightning for metal, and fog for ambient.
// Next to it is the speaker: press that to mute, which empties the tube, and again to bring the sound back.

import { seen } from "./colours.js";
import { beat } from "./echo.js";
import { still } from "./motion.js";

const $ = id => document.getElementById(id);
let muted = false, tell = () => {};

export const volume = () => muted ? 0 : +$("volume").value;

function show() {
  const off = muted || !+$("volume").value;
  $("mute").classList.toggle("off", off);
  $("mute").ariaPressed = String(off);
  $("mute").title = off ? "Unmute" : "Mute";
}

export function setUp(onchange) {
  tell = onchange;
  $("volume").value = localStorage.volume ?? .9;
  $("volume").oninput = e => { muted = false; localStorage.volume = e.target.value; show(); tell(volume()); };
  $("mute").onclick = () => {
    if (!+$("volume").value) { $("volume").value = localStorage.volume = .5; muted = false; } else muted = !muted;  // from the very bottom there is nothing to go back to
    show();
    tell(volume());
  };
  show();
  full = volume();
  requestAnimationFrame(frame);
}

// ---- what is in the tube ----

// How thick it is (wide: broad folds), how hard the edges between its two colours are, how fast it runs, and how dark
const KINDS = {
  rings: { wide: .55, edge: .3, pace: .5, dark: .1 }, strings: { wide: 1.1, edge: .9, pace: .6, dark: .2 }, bounce: { wide: .8, edge: .45, pace: 1, dark: 0 },
  tunnel: { wide: .9, edge: 1.3, pace: 1.3, dark: .58 }, shards: { wide: 1.3, edge: .7, pace: 1.1, dark: .62 }, mist: { wide: .45, edge: 2, pace: .35, dark: .1 },
};
const THUMB = 8, FRAME_MS = 33, TALL = 10, { sin, min, max, round, random } = Math;
const small = document.createElement("canvas"), brush = small.getContext("2d");
let full = 0, clock = random() * 100, last = 0, looked = -1e4, goal = null, ink = null, mix = { ...KINDS.rings }, sheet = null, bubbles = [], bolts = [], wire = [], rewired = 0;

const lerp = (a, b, k) => a + (b - a) * k, soft = x => { x = min(1, max(0, x)); return x * x * (3 - 2 * x); };
function look() {
  const style = getComputedStyle(document.documentElement);
  goal = ["--accent", "--accent2", "--deep"].flatMap(name => seen(style.getPropertyValue(name).trim()));
  ink ??= [...goal];
}

// Two colours that don't quite mix, folded into each other. A small picture, which the browser smooths
function liquid(wide) {
  if (!sheet || small.width !== wide) { small.width = wide; small.height = TALL; sheet = brush.createImageData(wide, TALL); }
  const out = sheet.data, t = clock, c = ink;
  for (let j = 0, o = 0; j < TALL; j++) {
    const y = j / TALL, round_ = 1.12 - .42 * (y * 2 - .75) ** 2;  // lighter along the top, darker underneath, like something round
    for (let i = 0; i < wide; i++, o += 4) {
      const x = i / TALL * mix.wide, u = x + .5 * sin(y * 3 + t * .7) + .3 * sin(x * 1.3 - t * .4 + y * 2), v = y * 1.6 + .6 * sin(x * .9 - t * .5) + .25 * sin(x * 2.3 + t * .6);
      const n = sin(u * 1.9 + v * 1.4 - t * .5) + .6 * sin(v * 2.6 - u * 1.1 + t * .35), k = soft(.5 + n / (2 * mix.edge)), seam = max(0, 1 - Math.abs(n) / (.16 + .2 * mix.edge)) * .3;
      const shade = mix.dark + .28 * soft(sin(u * 1.2 - v * 1.8 + t * .3) - .1);
      for (let p = 0; p < 3; p++) { const a = lerp(c[p], c[3 + p], k); out[o + p] = (lerp(a, c[6 + p], min(1, shade)) + seam * (255 - a) * (1 - mix.dark)) * round_; }
      out[o + 3] = 255;
    }
  }
  brush.putImageData(sheet, 0, 0);
}

function strike(pen, points, wide, alpha) {
  const draw = (w, a, style) => { pen.globalAlpha = a; pen.strokeStyle = style; pen.lineWidth = w; pen.beginPath(); for (const [x, y] of points) pen.lineTo(x, y); pen.stroke(); };
  draw(wide * 4, alpha * .3, `rgb(${ink.slice(3, 6).map(round)})`);
  draw(wide * 2, alpha * .55, `rgb(${ink.slice(3, 6).map(round)})`);
  draw(wide, alpha, "#fff");
}
const jagged = (from, to, h, rough) => { const n = max(3, round((to - from) / (h * .42))); return Array.from({ length: n + 1 }, (_, i) => [lerp(from, to, i / n), h * (.5 + (random() - .5) * rough)]); };

// The fine things that move in it, drawn sharp on top
const EXTRAS = {
  bounce(pen, w, h, { loud, hit }, dt) {
    if (random() < dt * (3 + 22 * loud + 20 * hit) && bubbles.length < 40) bubbles.push({ x: random() * w, y: h * 1.1, r: h * (.05 + .13 * random()), up: h * (.35 + .6 * random()), sway: random() * 9 });
    bubbles = bubbles.filter(b => b.y > -b.r);
    for (const b of bubbles) {
      b.y -= b.up * dt * (.6 + 1.4 * loud);
      b.x += sin(clock * 2 + b.sway) * h * .01;
      pen.globalAlpha = .75;
      pen.lineWidth = h * .035;
      pen.strokeStyle = pen.fillStyle = "#fff";
      pen.beginPath();
      pen.arc(b.x, b.y, b.r * (1 + .35 * hit), 0, 7);
      pen.stroke();
      pen.globalAlpha = .22;
      pen.fill();
    }
  },
  strings(pen, w, h, { loud }) {
    for (let k = 0; k < 3; k++) {
      pen.globalAlpha = .2 + .4 * loud;
      pen.strokeStyle = "#fff";
      pen.lineWidth = h * (.03 + .015 * k);
      pen.beginPath();
      for (let i = 0; i <= 60; i++) { const x = i / 60 * w; pen.lineTo(x, h * (.5 + (.1 + .3 * loud) * sin(x / h * (.8 + .25 * k) - clock * (2 + .6 * k) + k * 2) + .1 * sin(x / h * 2.1 + clock + k))); }
      pen.stroke();
    }
  },
  tunnel(pen, w, h, { loud, hit }) {  // one wire from end to end, always under power
    if (clock - rewired > .09) { rewired = clock; wire = [jagged(0, w, h, .25 + .55 * loud), jagged(0, w, h, .2 + .9 * loud)]; }
    wire.forEach((points, i) => strike(pen, points, h * (.05 - .015 * i), (.3 + .5 * loud + .2 * hit) * (i ? .5 : 1)));
  },
  shards(pen, w, h, { loud, hit }, dt) {  // a bolt on every hit, which forks
    if (hit > .9 && !(bolts.at(-1)?.life > .75) || random() < dt * 1.6 * loud) {
      const from = random() * w * .5, to = min(w, from + w * (.3 + .6 * random())), main = jagged(from, to, h, .85), fork = main[1 + (random() * (main.length - 2) | 0)];
      bolts.push({ life: 1, lines: [main, [fork, ...jagged(fork[0] + h * .4, min(w, fork[0] + h * 2.4), h, 1.2)]] });
    }
    bolts = bolts.filter(b => (b.life -= dt * 3.4) > 0).slice(-5);
    for (const b of bolts) b.lines.forEach((points, i) => strike(pen, points, h * (.055 - .02 * i), b.life * (i ? .7 : 1)));
  },
};

function frame(t) {
  requestAnimationFrame(frame);
  const canvas = $("vial"), calm = still.matches;
  if (t - last < (calm ? 250 : FRAME_MS) || !canvas.checkVisibility()) return;
  const dt = min(.1, (t - last) / 1000), now = beat(), kind = KINDS[now.move] ?? KINDS.rings, scale = min(2, devicePixelRatio || 1);
  last = t;
  if (t - looked > 250) { looked = t; look(); }
  clock += calm ? 0 : dt * mix.pace * (.35 + 2.4 * now.loud + .8 * now.hit);
  for (const key in mix) mix[key] = lerp(mix[key], kind[key], calm ? 1 : min(1, dt * 1.5));
  ink = ink.map((v, i) => lerp(v, goal[i], calm ? 1 : min(1, dt * 2.5)));
  full = Math.abs(volume() - full) < .002 || calm ? volume() : lerp(full, volume(), min(1, dt * 14));
  const w = round(canvas.clientWidth * scale), h = round(canvas.clientHeight * scale);
  if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
  const pen = canvas.getContext("2d"), end = (THUMB / 2 + full * (canvas.clientWidth - THUMB)) * scale;
  pen.clearRect(0, 0, w, h);
  if (full < .004) return;
  liquid(max(8, round(w / h * TALL)));
  pen.save();
  pen.beginPath();  // its surface is never quite flat
  pen.moveTo(0, 0);
  for (let i = 0; i <= 8; i++) pen.lineTo(end + h * (.05 + .12 * now.loud) * sin(i * .8 + clock * 3), i / 8 * h);
  pen.lineTo(0, h);
  pen.clip();
  pen.imageSmoothingQuality = "high";
  pen.drawImage(small, 0, 0, w, h);
  pen.lineJoin = pen.lineCap = "round";
  if (!calm) EXTRAS[now.move]?.(pen, end, h, now, dt);
  pen.restore();
}
