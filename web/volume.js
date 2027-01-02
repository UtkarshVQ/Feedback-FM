// The volume: a slim tube of moving colour, as full as it is loud. Ribbons of light flow through it and flare with the music, and every
// kind of music has its own: slow silk for hip hop, fine threads for jazz, bubbles for pop, a live wire for techno, lightning for metal.
// M or a double click mutes, which empties the tube; the same again, or moving the slider, brings the sound back.

import { seen } from "./colours.js";
import { beat } from "./echo.js";
import { away, still } from "./motion.js";

const $ = id => document.getElementById(id);
const SAY_MS = 1300;
let muted = false, tell = () => {}, said;

export const volume = () => muted ? 0 : +$("volume").value;

function show() {
  const slider = $("volume"), words = muted ? "Muted" : `${Math.round(slider.value * 100)}%`, tube = slider.parentElement;
  tube.style.setProperty("--full", slider.value);
  tube.classList.toggle("muted", muted);
  $("loudness").textContent = slider.ariaValueText = words;
}
// The number above the handle, for a moment. It's there as well while the mouse is on it
function say() {
  const { classList } = $("volume").parentElement;
  classList.add("said");
  clearTimeout(said);
  said = setTimeout(() => classList.remove("said"), SAY_MS);
}
function change(quiet) { muted = quiet; show(); say(); tell(volume()); }
export function mute() {
  if (+$("volume").value) return change(!muted);
  $("volume").value = localStorage.volume = .5;  // from the very bottom there is nothing to go back to
  change(false);
}

export function setUp(onchange) {
  const slider = $("volume");
  let was = {}, pressed = 0;
  tell = onchange;
  slider.value = localStorage.volume ?? .9;
  slider.oninput = () => { localStorage.volume = slider.value; change(false); };
  slider.addEventListener("pointerdown", e => {
    if (e.timeStamp - pressed > 500) was = { muted, value: slider.value };  // a double click moves the handle first, so this is what it goes back to
    pressed = e.timeStamp;
    if (muted) change(false);
  });
  slider.ondblclick = () => { slider.value = localStorage.volume = was.value; muted = was.muted; mute(); };
  show();
  full = volume();
  requestAnimationFrame(frame);
}

// ---- what is in the tube ----

// How many ribbons, how long their waves are (in heights of the tube), how high, how fast they run, how bright their edges are, and how dark it is behind them
const KINDS = {
  rings: { ribbons: 3, long: 7.5, high: .3, pace: .6, edge: .65, dark: .12 }, strings: { ribbons: 5, long: 9, high: .3, pace: .7, edge: .6, dark: .24 }, bounce: { ribbons: 3, long: 5.5, high: .3, pace: 1.1, edge: .55, dark: 0 },
  tunnel: { ribbons: 3, long: 5, high: .24, pace: 1.4, edge: .7, dark: .5 }, shards: { ribbons: 3, long: 6, high: .32, pace: 1.3, edge: .5, dark: .52 }, mist: { ribbons: 3, long: 11, high: .36, pace: .35, edge: .25, dark: .1 },
};
const THUMB = 10, FRAME_MS = 33, MOST = 5, { sin, min, max, round, random, PI } = Math;
let full = 0, clock = random() * 100, last = 0, looked = -1e4, goal = null, ink = null, mix = { ...KINDS.rings }, flare = 0, bubbles = [], bolts = [], wire = [], rewired = 0;

const lerp = (a, b, k) => a + (b - a) * k, WHITE = [255, 255, 255];
const rgb = (colour, alpha = 1) => `rgb(${colour.map(round).join(" ")} / ${alpha})`, blend = (a, b, k) => a.map((v, i) => lerp(v, b[i], k));
function look() {
  const style = getComputedStyle(document.documentElement);
  goal = ["--accent", "--accent2", "--deep"].map(name => seen(style.getPropertyValue(name).trim()));
  ink ??= goal;
}

// A ribbon is two waves that keep crossing, so it seems to turn over. Where they meet it is thin and bright
function ribbon(pen, w, h, k) {
  const wave = 2 * PI / (mix.long * h * (1 + .17 * k)), run = clock * (.75 + .22 * k), high = h * mix.high * (.75 + .85 * flare), step = max(2, h / 6), middle = h * (.5 + .12 * sin(clock * .3 + k * 2.1));
  const one = x => middle + high * (sin(x * wave - run + k * 1.9) + .35 * sin(x * wave * 2.3 - run * 1.4 + k)), two = x => middle + high * 1.15 * sin(x * wave * .72 - run * .8 + k * 2.7 + 1);
  const fold = k % 2, a = fold ? ink[2] : blend(ink[0], WHITE, .14), b = fold ? blend(ink[2], ink[1], .3) : blend(ink[1], WHITE, .22), across = pen.createLinearGradient(0, 0, w, 0), loud = fold ? .5 : .24 + .26 * flare;  // every other one is a shadow, which gives the light ones something to stand out from
  for (let i = 0; i <= 4; i++) across.addColorStop(i / 4, rgb(i % 2 ? b : a, loud * (i % 2 ? 1 : .55)));
  pen.beginPath();
  for (let x = 0; x <= w + step; x += step) pen.lineTo(x, one(x));
  for (let x = w + step; x >= 0; x -= step) pen.lineTo(x, two(x));
  pen.globalAlpha = 1;
  pen.globalCompositeOperation = fold ? "source-over" : "screen";
  pen.fillStyle = across;
  pen.fill();
  pen.globalCompositeOperation = "screen";
  pen.beginPath();
  for (let x = 0; x <= w + step; x += step) pen.lineTo(x, one(x));
  pen.strokeStyle = rgb(blend(ink[fold], WHITE, .42));
  for (const [thick, strong] of [[.24, .16], [.07, .75]]) { pen.lineWidth = h * thick; pen.globalAlpha = mix.edge * strong * (.55 + .6 * flare); pen.stroke(); }
}

function strike(pen, points, wide, alpha) {
  for (const [w, a, colour] of [[4, .3, ink[1]], [2, .55, ink[1]], [1, 1, WHITE]]) {
    pen.globalAlpha = alpha * a;
    pen.strokeStyle = rgb(colour);
    pen.lineWidth = wide * w;
    pen.beginPath();
    for (const [x, y] of points) pen.lineTo(x, y);
    pen.stroke();
  }
}
const jagged = (from, to, h, rough) => { const n = max(3, round((to - from) / (h * .42))); return Array.from({ length: n + 1 }, (_, i) => [lerp(from, to, i / n), h * (.5 + (random() - .5) * rough)]); };

// The fine things that only some music has
const EXTRAS = {
  bounce(pen, w, h, { loud, hit }, dt) {
    if (random() < dt * (2 + 12 * loud + 12 * hit) && bubbles.length < 22) bubbles.push({ x: random() * w, y: h * 1.1, r: h * (.05 + .1 * random()), up: h * (.35 + .6 * random()), sway: random() * 9 });
    bubbles = bubbles.filter(b => b.y > -b.r);
    pen.fillStyle = "#fff";
    for (const b of bubbles) {
      b.y -= b.up * dt * (.6 + 1.4 * loud);
      b.x += sin(clock * 2 + b.sway) * h * .01;
      pen.globalAlpha = .5;
      pen.beginPath();
      pen.arc(b.x, b.y, b.r * (1 + .3 * hit), 0, 7);
      pen.fill();
    }
  },
  tunnel(pen, w, h, { loud, hit }) {  // one wire from end to end, always under power
    if (clock - rewired > .09) { rewired = clock; wire = jagged(0, w, h, .2 + .65 * loud); }
    strike(pen, wire, h * .045, .25 + .45 * loud + .2 * hit);
  },
  shards(pen, w, h, { loud, hit }, dt) {  // a bolt on every hit, which forks
    if (hit > .9 && !(bolts.at(-1)?.life > .75) || random() < dt * 1.2 * loud) {
      const from = random() * w * .5, to = min(w, from + w * (.3 + .6 * random())), main = jagged(from, to, h, .85), fork = main[1 + (random() * (main.length - 2) | 0)];
      bolts.push({ life: 1, lines: [main, [fork, ...jagged(fork[0] + h * .4, min(w, fork[0] + h * 2.4), h, 1.2)]] });
    }
    bolts = bolts.filter(b => (b.life -= dt * 3.4) > 0).slice(-4);
    for (const b of bolts) b.lines.forEach((points, i) => strike(pen, points, h * (.055 - .02 * i), b.life * (i ? .7 : 1)));
  },
};

function frame(t) {
  requestAnimationFrame(frame);
  const canvas = $("vial"), calm = still.matches;
  if (t - last < (calm ? 250 : FRAME_MS) || away() || !canvas.checkVisibility()) return;
  const dt = min(.1, (t - last) / 1000), now = beat(), kind = KINDS[now.move] ?? KINDS.rings, scale = min(2, devicePixelRatio || 1);
  last = t;
  if (t - looked > 250) { looked = t; look(); }
  flare = calm ? .3 : lerp(flare, min(1, now.loud * .85 + now.hit * .3), min(1, dt * 7));
  clock += calm ? 0 : dt * mix.pace * (.5 + 2 * flare);
  for (const key in mix) mix[key] = lerp(mix[key], kind[key], calm ? 1 : min(1, dt * 1.5));
  ink = ink.map((colour, i) => blend(colour, goal[i], calm ? 1 : min(1, dt * 2.5)));
  full = Math.abs(volume() - full) < .002 || calm ? volume() : lerp(full, volume(), min(1, dt * 14));
  const w = round(canvas.clientWidth * scale), h = round(canvas.clientHeight * scale);
  if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
  const pen = canvas.getContext("2d"), end = (THUMB / 2 + full * (canvas.clientWidth - THUMB)) * scale, [first, second, deep] = ink, behind = pen.createLinearGradient(0, 0, w, 0);
  pen.clearRect(0, 0, w, h);
  if (full < .004) return;
  pen.save();
  pen.beginPath();
  pen.rect(0, 0, end, h);
  pen.clip();
  // The colours belong to the tube, so turning it up uncovers the next one
  [[0, blend(first, deep, .35)], [.3, first], [.62, second], [1, blend(second, deep, .5)]].forEach(([at, colour]) => behind.addColorStop(at, rgb(blend(colour, deep, mix.dark))));
  pen.fillStyle = behind;
  pen.fillRect(0, 0, w, h);
  pen.lineJoin = pen.lineCap = "round";
  for (let k = 0; k < min(MOST, round(mix.ribbons)); k++) ribbon(pen, w, h, k);
  pen.globalCompositeOperation = "source-over";
  if (!calm) EXTRAS[now.move]?.(pen, end, h, now, dt);
  pen.restore();
}
