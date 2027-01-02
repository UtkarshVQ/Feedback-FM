// The picture behind the lyrics, drawn by the sound. Each frame is the last one, faded and moved a little, with
// something new on top: video feedback, in a small canvas so it costs next to nothing. Every family of genres moves its own way.

import { blend, css, hueOfInstrument, hues, instrumentsIn, nearest, rangeOf } from "./colours.js";
import { away, still } from "./motion.js";

const canvas = document.getElementById("echo"), pen = canvas.getContext("2d");
const WIDE = 520, FRAME_MS = 33, TAU = 2 * Math.PI;
let last = 0, clock = 0, loud = 0, low = 0, usual = 0, hit = 0, struck = 0, move = "rings", bits = [], shade = "";

const FAMILIES = {
  rings: ["trap", "chill rap", "r&b", "lo-fi hip hop"],
  shards: ["metal", "rock", "pop punk", "indie rock", "heavy drum and bass"],
  bounce: ["pop", "disco", "funk", "afrobeats", "reggaeton", "polka", "for you"],
  tunnel: ["edm", "techno", "deep house", "french house", "uk garage", "synthwave", "drum and bass"],
  strings: ["jazz", "blues", "soul", "country", "acoustic folk", "bossa nova", "reggae"],
  mist: ["ambient", "cinematic orchestral"],
};
// Every instrument, and the singer, has a place on the edge of the stage. While it can be heard its colour bleeds in from there,
// the louder the further. Where two of them meet they mix, and in the middle is the colour of all of them together
const PART_S = 5, MOST = 8, stage = document.getElementById("stage"), root = document.documentElement;
const PULL = { vocals: 1.1, drums: .7, percussion: .7 };  // the rest: 1
const ink = document.getElementById("ink"), brush = ink.getContext("2d"), GRID = 64;
let parts = [], heart = null, sheet = null, at = 0, spans = [], frames = 0, tones = new Uint8Array(512);
export function wearSong(track) {
  const names = [...new Set([...(track.vocals?.length ? ["vocals"] : []), ...(track.instruments ?? instrumentsIn(track.band ?? ""))])].slice(0, MOST);
  spans = track.vocals ?? [];
  parts = names.map((name, i) => {
    const heard = track.parts?.[name], most = heard ? Math.max(...heard) : 0;
    return { name, hue: hueOfInstrument(name), range: rangeOf(name), pull: PULL[name] ?? 1, side: (i + .5) / names.length * TAU - TAU * .4, heard: most >= .04 ? heard.map(v => .15 + .85 * Math.sqrt(v / most)) : null, level: 0, top: .15 };
  });
  document.getElementById("players").replaceChildren(...parts.map(p => {
    const e = Object.assign(document.createElement("span"), { textContent: p.name });
    e.style.setProperty("--ink", p.hue);
    return p.label = e;
  }));
}
export function follow(position) { at = position; }

function listen(rate) {
  for (const p of parts) {
    const [a, b] = p.range.map(f => Math.min(511, Math.round(f / rate * 1024)));
    let sum = 0;
    for (let i = a; i <= b; i++) sum += tones[i];
    const playing = p.name === "vocals" ? +spans.some(([x, y]) => at >= x - .1 && at <= y) : p.heard ? p.heard[Math.min(p.heard.length - 1, Math.max(0, Math.floor(at / PART_S)))] : 1;
    const now = sum / (b - a + 1) / 255;
    p.top = Math.max(now, .15, p.top * .9995);
    const strength = (now / p.top) ** 2 * playing;  // against its own loudest, so a quiet instrument counts too
    p.level += (strength - p.level) * (strength > p.level ? .22 : .045);  // comes in quickly, lingers a little
    p.label.style.setProperty("--on", Math.min(1, p.level * 1.3).toFixed(2));
  }
}
const rad = h => [Math.cos(h * Math.PI / 180) * .2, Math.sin(h * Math.PI / 180) * .2];
const LIGHT = Uint8ClampedArray.from({ length: 1025 }, (_, i) => { const v = i / 1024; return 255 * (v <= .0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - .055); });
const byte = v => LIGHT[v <= 0 ? 0 : v >= 1 ? 1024 : Math.round(v * 1024)];

function colour() {
  const [h, h2] = hues();
  if (h === undefined) return;  // no song yet
  const loud = parts.map(p => Math.min(1, p.level * 1.5) * p.pull), goal = blend([[h, .35], [h2, .2], ...parts.map((p, i) => [p.hue, loud[i]])]);
  heart = heart ? heart.map((v, i) => v + (goal[i] - v) * .14) : goal;
  if (++frames % 2) return;
  paint(h, h2, loud);
  if (frames % 6) return;
  // The rest of the page takes a little of it
  const top = loud.indexOf(Math.max(...loud)), second = top >= 0 && loud[top] > .2 ? parts[top].hue : h2;
  stage.style.setProperty("--stage", css(heart, .5));
  stage.style.setProperty("--ring", css(heart.map(v => v * .55), .92, .08));
  root.style.setProperty("--mood", css(heart, .5));
  root.style.setProperty("--mood2", css(blend([[second, 1], [h2, 1]]), .58));
}

// A few thousand dots, each its own mixture, stretched over the stage by the browser, which smooths them
function paint(h, h2, loud) {
  const w = GRID, tall = Math.min(96, Math.max(24, Math.round(GRID * stage.clientHeight / Math.max(1, stage.clientWidth))));
  if (ink.width !== w || ink.height !== tall || !sheet) { ink.width = w; ink.height = tall; sheet = brush.createImageData(w, tall); }
  const out = sheet.data, [mid, mid2] = heart, [a1, b1] = rad(h), [a2, b2] = rad(h2);
  const from = parts.map((p, i) => {
    const a = p.side + .16 * Math.sin(clock * .21 + i * 2.1), c = Math.cos(a), s = Math.sin(a), k = 1.08 / Math.max(Math.abs(c), Math.abs(s)), far = .3 + .34 * loud[i];
    return [c * k, s * k, loud[i] * 2.6, 1 / (2 * far * far), ...rad(p.hue)];
  }).filter(p => p[2] > .02);
  for (let y = 0, o = 0; y < tall; y++) {
    const v = y / (tall - 1) * 2 - 1;
    for (let x = 0; x < w; x++, o += 4) {
      const u = x / (w - 1) * 2 - 1, wu = u + .11 * Math.sin(v * 2.6 + clock * .37) + .05 * Math.sin(v * 6.1 - clock * .5), wv = v + .11 * Math.sin(u * 2.3 - clock * .31) + .05 * Math.sin(u * 5.3 + clock * .43);
      const centre = .12 + 1.5 * Math.exp(-(wu * wu + wv * wv) * 1.9), side = .5 + .3 * (wu - wv);
      let sum = centre + .35, a = mid * centre + .35 * (a1 + (a2 - a1) * side), b = mid2 * centre + .35 * (b1 + (b2 - b1) * side);
      for (const [px, py, much, tight, pa, pb] of from) {
        const k = much * Math.exp(-((wu - px) ** 2 + (wv - py) ** 2) * tight);
        sum += k; a += k * pa; b += k * pb;
      }
      a /= sum; b /= sum;
      const strong = .245 / (Math.hypot(a, b) + .045), L = .49;  // opposite colours would go grey where they meet. One lightness everywhere, so the words stay readable
      a *= strong; b *= strong;
      const l = (L + .3963377774 * a + .2158037573 * b) ** 3, m = (L - .1055613458 * a - .0638541728 * b) ** 3, s = (L - .0894841775 * a - 1.291485548 * b) ** 3;
      out[o] = byte(4.0767416621 * l - 3.3077115913 * m + .2309699292 * s);
      out[o + 1] = byte(-1.2684380046 * l + 2.6097574011 * m - .3413193965 * s);
      out[o + 2] = byte(-.0041960863 * l - .7034186147 * m + 1.707614701 * s);
      out[o + 3] = 255;
    }
  }
  brush.putImageData(sheet, 0, 0);
}

const familyOf = genre => Object.keys(FAMILIES).find(f => FAMILIES[f].includes(genre));
export const moveOf = genre => familyOf(genre) ?? familyOf(nearest[genre]) ?? "rings";
export function wearMove(genre) { move = moveOf(genre); }
/** How the music moves right now, for whatever else wants to move along. */
export const beat = () => ({ move, loud, hit });

// The last frame again: bigger, turned, shifted or fainter
function again(fade, grow = 1, spin = 0, dx = 0, dy = 0) {
  const w = canvas.width, h = canvas.height;
  pen.globalCompositeOperation = "copy";
  pen.globalAlpha = fade;
  pen.translate(w / 2 + dx, h / 2 + dy);
  pen.rotate(spin);
  pen.scale(grow, grow);
  pen.drawImage(canvas, -w / 2, -h / 2);
  pen.setTransform(1, 0, 0, 1, 0, 0);
  pen.globalCompositeOperation = "source-over";
}
function line(points, wide, closed = false) {
  pen.lineWidth = wide;
  pen.beginPath();
  for (const [x, y] of points) pen.lineTo(x, y);
  if (closed) pen.closePath();
  pen.stroke();
}

// Everything is measured by the shorter side, so shapes keep theirs. A bigger or longer stage gets more of them, not wider ones
const USUAL = 520 * 230, corner = (w, h) => Math.hypot(w, h) / 2, room = (w, h) => Math.min(4, Math.max(1, w * h / USUAL));

// With no music there is something else to see, so nobody has to wonder. While a station is being looked for, slow pulses go out from the
// middle, and whatever they pass lights up. When nothing plays at all, a calm sea in the dark
const SPARKS = Array.from({ length: 54 }, (_, i) => { const a = i * 2.39996, d = Math.sqrt((i + .5) / 54); return [Math.cos(a) * d, Math.sin(a) * d, .6 + (i * 7 % 10) / 10]; });
const QUIET_S = 1;
let idle = "search", quiet = QUIET_S, shown = "", since = 0;
/** "search" while something is being looked for or connected to, "off" if nothing will play, and "" when there is a station. */
export function waiting(kind) { idle = kind; }
function moveNow(sound, dt) {
  quiet = sound ? 0 : quiet + dt;
  const now = idle || (quiet > QUIET_S ? "off" : move);
  since += dt;
  if (now !== shown) {
    shown = now;
    since = 0;
    stage.classList.toggle("silent", now === "off");
    stage.classList.toggle("seeking", now === "search");
  }
  return now;
}

const MOVES = {
  search(wave, w, h) {
    again(.93, 1.004);
    const far = corner(w, h), short = Math.min(w, h), come = Math.min(1, since / .8), breath = .5 + .5 * Math.sin(clock * 1.9), fronts = [0, 1, 2].map(k => (clock / 5.4 + k / 3) % 1);
    for (const p of fronts) {
      pen.globalAlpha = come * .5 * Math.sin(Math.PI * Math.min(1, p * 1.02)) ** .8 * (1 - p * .6);
      line(Array.from({ length: 121 }, (_, i) => { const a = i / 120 * TAU, r = far * p * (1 + .035 * Math.sin(a * 3 + clock * .8) + .02 * Math.sin(a * 5 - clock * 1.1)); return [w / 2 + Math.cos(a) * r, h / 2 + Math.sin(a) * r]; }), 1.2 + 5 * (1 - p), true);
    }
    for (const [x, y, size] of SPARKS) {
      const at = Math.hypot(x * w, y * h) / 2 / far, lit = Math.max(...fronts.map(p => Math.exp(-(((at - p) / .045) ** 2))));
      pen.globalAlpha = come * (.05 + .8 * lit);
      pen.beginPath();
      pen.arc(w / 2 + x * w / 2, h / 2 + y * h / 2, size * (1 + 2.6 * lit), 0, TAU);
      pen.fill();
    }
    const r = short * (.2 + .05 * breath), g = pen.createRadialGradient(w / 2, h / 2, 0, w / 2, h / 2, r);
    g.addColorStop(0, shade);
    g.addColorStop(1, shade.replace(")", " / 0)"));
    pen.globalAlpha = come * (.03 + .03 * breath);
    pen.fillStyle = g;
    pen.fillRect(0, 0, w, h);
  },
  off(wave, w, h) {
    if (since < .7 && !still.matches) return again(.9);  // the last of the song goes first
    const come = still.matches ? 1 : Math.min(1, (since - .7) / 1.6);
    pen.clearRect(0, 0, w, h);
    for (let k = 0; k < 5; k++) {
      const y = h * (.6 + k * .085), tall = h * (.018 + .009 * k), sea = Array.from({ length: 81 }, (_, i) => { const x = i / 80; return [x * w, y + tall * (Math.sin(x * (7 - k * .6) + clock * (.32 + k * .07) + k * 1.9) + .5 * Math.sin(x * (13 - k) - clock * (.25 + k * .05) + k))]; });
      pen.globalAlpha = come * (.045 + .012 * k);
      pen.beginPath();
      for (const [x, at] of sea) pen.lineTo(x, at);
      pen.lineTo(w, h);
      pen.lineTo(0, h);
      pen.fill();
      pen.globalAlpha = come * (.2 + .05 * k);
      line(sea, 1 + .2 * k);
    }
    for (const [x, y, size] of SPARKS.slice(0, 30)) {  // and a few lights above it that come and go
      pen.globalAlpha = come * .42 * Math.max(0, Math.sin(clock * .45 * size + x * 9 + y * 5)) ** 2;
      pen.beginPath();
      pen.arc(w / 2 + x * w / 2 + 6 * Math.sin(clock * .1 + y * 4), h * .29 + y * h * .27, size * .9, 0, TAU);
      pen.fill();
    }
  },
  // Slow liquid ripples from the middle, as many as it takes to reach the corners
  rings(wave, w, h) {
    again(.955, 1.012 + .03 * loud);
    const n = 160, short = Math.min(w, h), turn = clock * .13;
    for (let k = 0, base = .3 + .07 * loud; short * base < corner(w, h) * .92; k++, base += .36) {
      pen.globalAlpha = (.25 + .6 * loud) / (1 + k * .35);
      line(Array.from({ length: n + 1 }, (_, i) => {
        const a = i / n * TAU + k * .7, edge = Math.min(1, i / 12, (n - i) / 12), r = short * (base + (wave[(i * 6 + k * 170) % 1024] * .22 * edge || .012 * Math.sin(a * 3 + clock)));
        return [w / 2 + Math.cos(a + turn) * r, h / 2 + Math.sin(a + turn) * r];
      }), 1.2 + 2.6 * loud, true);
    }
  },
  // Jagged bolts that crack outward on every hit, and shake
  shards(wave, w, h) {
    again(.86, 1.05 + .06 * hit, 0, (Math.random() - .5) * 14 * hit, (Math.random() - .5) * 10 * hit);
    pen.globalAlpha = .3 + .7 * Math.max(hit, loud * .5);
    const far = corner(w, h);
    for (let k = 0, n = Math.round((3 + 6 * hit) * room(w, h)); k < n; k++) {
      const a = Math.random() * TAU, pts = [];
      for (let d = Math.min(w, h) * .16; d < far; d += 30) { const off = (Math.random() - .5) * 26; pts.push([w / 2 + Math.cos(a) * d - Math.sin(a) * off, h / 2 + Math.sin(a) * d + Math.cos(a) * off]); }
      line(pts, 1 + 2.5 * hit);
    }
  },
  // Bubbles that jump on the beat and pop
  bounce(wave, w, h) {
    again(.8, 1);
    const many = room(w, h);
    if (struck || bits.length < 7 * many) for (let i = 0; i < (struck ? 5 * many : 1) && bits.length < 46 * many; i++) bits.push({ x: Math.random() * w, y: h + 10, up: 3.5 * Math.sqrt(h / 220) + Math.random() * 5.5 * Math.sqrt(h / 220), r: 4 + Math.random() * 15, side: (Math.random() - .5) * 1.6 });
    bits = bits.filter(b => b.y < h + 30);
    for (const b of bits) {
      b.x += b.side; b.y -= b.up; b.up -= .13;
      const r = b.r * (1 + .55 * hit);
      pen.globalAlpha = .55;
      pen.beginPath();
      pen.arc(b.x, b.y, r, 0, TAU);
      if (b.r > 11) { pen.lineWidth = 2.5; pen.stroke(); } else pen.fill();
    }
  },
  // Straight down a corridor of squares, one for each beat
  tunnel(wave, w, h) {
    again(.94, 1.045 + .025 * loud, .006);
    pen.globalAlpha = Math.min(1, .25 + .5 * loud + .75 * hit);
    const short = Math.min(w, h), s = .2 + .06 * loud, a = clock * .25;
    line([0, 1, 2, 3].map(i => { const b = a + i * TAU / 4; return [w / 2 + Math.cos(b) * short * s, h / 2 + Math.sin(b) * short * s]; }), 1 + 3 * hit, true);
  },
  // A handful of strings, plucked
  strings(wave, w, h) {
    again(.83, 1, 0, 0, -.6);
    const n = Math.max(4, Math.round(h / 46)), gap = h / n;
    for (let k = 0; k < n; k++) {
      pen.globalAlpha = .28 + .5 * loud;
      const y = h * (k + .5) / n, size = gap * (.6 + 1.5 * loud) * (k % 2 ? 1 : .7);
      line(Array.from({ length: 66 }, (_, i) => { const x = i / 65, held = Math.sin(x * Math.PI); return [x * w, y + held * (Math.sin(x * (5 + k % 5) + clock * (1 + k % 5 * .17)) * gap * .17 + (wave[(i * 7 + k * 90) % 1024] || 0) * size)]; }), 1.1 + .35 * (k % 5));
    }
  },
  // Large soft clouds, hardly moving
  mist(wave, w, h) {
    again(.9, 1.004);
    for (let k = 0, n = Math.round(4 * room(w, h)); k < n; k++) {
      const x = w * (.5 + .42 * Math.sin(clock * .13 * (k % 4 + 1) + k * 2)), y = h * (.5 + .4 * Math.cos(clock * .11 * (k % 4 + 1) + k)), r = Math.min(w, h * 2) * (.13 + .12 * loud), g = pen.createRadialGradient(x, y, 0, x, y, r);
      g.addColorStop(0, shade);
      g.addColorStop(1, shade.replace(")", " / 0)"));
      pen.globalAlpha = .07 + .08 * loud;
      pen.fillStyle = g;
      pen.beginPath();
      pen.arc(x, y, r, 0, TAU);
      pen.fill();
    }
  },
};

export function start(player) {
  const wave = new Float32Array(1024);
  function frame(t) {
    requestAnimationFrame(frame);
    if (t - last < FRAME_MS || away() || !canvas.checkVisibility() || still.matches && last && !loud && shown === (idle || "off")) return;
    const dt = Math.min(100, t - last) / 1000;
    clock += dt;
    last = t;
    const tall = Math.round(WIDE * canvas.clientHeight / Math.max(1, canvas.clientWidth));
    if (canvas.width !== WIDE || Math.abs(canvas.height - tall) > 2) {
      // The stage has opened or closed: what was drawn stays, in the middle and in its own shape
      const old = canvas.width && canvas.height ? Object.assign(document.createElement("canvas"), { width: canvas.width, height: canvas.height }) : null;
      old?.getContext("2d").drawImage(canvas, 0, 0);
      canvas.width = WIDE;
      canvas.height = tall;
      if (old) pen.drawImage(old, (WIDE - old.width) / 2, (tall - old.height) / 2);
    }
    const sound = player.wave(wave), now = moveNow(sound, dt);
    if (!sound) wave.fill(0);
    // Loudness, and the hits of the kick: sudden jumps in the lowest part of the sound
    let sum = 0, deep = 0;
    for (let i = 0; i < 1024; i += 64) { let mean = 0; for (let j = 0; j < 64; j++) { const x = wave[i + j]; sum += x * x; mean += x; } deep += Math.abs(mean / 64); }
    const level = Math.min(1, Math.sqrt(sum / 1024) * 3.2);
    loud += (level - loud) * (level > loud ? .5 : .12);
    low = deep / 16;
    struck = low > usual * 1.35 + .012 && hit < .45;
    usual += (low - usual) * .08;
    hit = struck ? 1 : hit * .84;
    shade = pen.strokeStyle = pen.fillStyle = getComputedStyle(canvas).color;
    pen.lineJoin = "round";
    MOVES[now](wave, canvas.width, canvas.height);
    if (!player.tones(tones)) tones.fill(0);
    listen(player.ctx?.sampleRate ?? 48000);
    colour();
    document.documentElement.style.setProperty("--loud", loud.toFixed(2));
  }
  requestAnimationFrame(frame);
}
