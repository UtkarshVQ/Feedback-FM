// The picture behind the lyrics, drawn by the sound. Each frame is the last one, faded and moved a little, with
// something new on top: video feedback, in a small canvas so it costs next to nothing. Every family of genres moves its own way.

import { hueOfInstrument, instrumentsIn, rangeOf } from "./colours.js";

const canvas = document.getElementById("echo"), pen = canvas.getContext("2d");
const WIDE = 520, FRAME_MS = 33, TAU = 2 * Math.PI;
const still = matchMedia("(prefers-reduced-motion: reduce)");
let last = 0, clock = 0, loud = 0, low = 0, usual = 0, hit = 0, struck = 0, move = "rings", bits = [];

const FAMILIES = {
  rings: ["trap", "chill rap", "r&b", "lo-fi hip hop"],
  shards: ["metal", "rock", "pop punk", "indie rock", "heavy drum and bass"],
  bounce: ["pop", "disco", "funk", "afrobeats", "reggaeton", "polka", "for you"],
  tunnel: ["edm", "techno", "deep house", "french house", "uk garage", "synthwave", "drum and bass"],
  strings: ["jazz", "blues", "soul", "country", "acoustic folk", "bossa nova", "reggae"],
  mist: ["ambient", "cinematic orchestral"],
};
// Splashes of ink, one colour for every instrument and one for the singer, wherever each can be heard
const PART_S = 5, SPOTS = [[.5, .3], [.13, .72], [.87, .7], [.16, .24], [.84, .26], [.34, .88], [.67, .86], [.5, .62]];
let parts = [], splashes = [], at = 0, spans = [], tones = new Uint8Array(512);
export function wearSong(track) {
  const names = [...new Set([...(track.vocals?.length ? ["vocals"] : []), ...(track.instruments ?? instrumentsIn(track.band ?? ""))])].slice(0, SPOTS.length);
  spans = track.vocals ?? [];
  parts = names.map((name, i) => {
    const heard = track.parts?.[name], most = heard ? Math.max(...heard) : 0;
    return { name, hue: hueOfInstrument(name), range: rangeOf(name), spot: SPOTS[name === "vocals" ? 0 : i || SPOTS.length - 1], heard: most >= .04 ? heard.map(v => .25 + .75 * Math.sqrt(v / most)) : null, level: 0, usual: .2, last: 0 };
  });
  document.getElementById("players").replaceChildren(...parts.map(p => {
    const e = Object.assign(document.createElement("span"), { textContent: p.name });
    e.style.setProperty("--ink", p.hue);
    return p.label = e;
  }));
}
export function follow(position) { at = position; }

function splash(p, strength) {
  const [x, y] = p.spot, spread = .13;
  splashes.push({ hue: p.hue, x: x + (Math.random() - .5) * spread * 2, y: y + (Math.random() - .5) * spread * 2, size: .07 + .13 * strength, age: 0, life: 20 + 22 * strength,
    edge: Array.from({ length: 11 }, () => .62 + Math.random() * .62), drops: Array.from({ length: 5 }, () => [Math.random() * TAU, 1.1 + Math.random() * 1.1, .07 + Math.random() * .16]) });
  if (splashes.length > 22) splashes.shift();
}
function listen(rate) {
  for (const p of parts) {
    const [a, b] = p.range.map(f => Math.min(511, Math.round(f / rate * 1024)));
    let sum = 0;
    for (let i = a; i <= b; i++) sum += tones[i];
    const playing = p.name === "vocals" ? +spans.some(([x, y]) => at >= x - .1 && at <= y) : p.heard ? p.heard[Math.min(p.heard.length - 1, Math.max(0, Math.floor(at / PART_S)))] : 1;
    const now = sum / (b - a + 1) / 255 * playing;
    // A new note: louder than this part has lately been
    if (now > .12 && now > p.usual * 1.13 + .015 && clock - p.last > .22) { p.last = clock; splash(p, Math.min(1, now * 1.3)); }
    p.usual += (now - p.usual) * (now > p.usual ? .3 : .07);
    p.level += (now - p.level) * (now > p.level ? .5 : .1);
    p.label.style.setProperty("--on", Math.min(1, p.level * 2.2).toFixed(2));
  }
}
function paint(w, h) {
  splashes = splashes.filter(s => ++s.age < s.life);
  for (const s of splashes) {
    const t = s.age / s.life, r = w * s.size * (1 - (1 - Math.min(1, t * 3)) ** 3) * (1 + .25 * t), x = s.x * w, y = s.y * h, n = s.edge.length;
    pen.globalAlpha = .55 * (1 - t) ** 1.2;
    pen.fillStyle = `oklch(.62 .23 ${s.hue})`;
    pen.beginPath();
    const p = s.edge.map((k, i) => [x + Math.cos(i / n * TAU) * r * k, y + Math.sin(i / n * TAU) * r * k * .85]), mid = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
    pen.moveTo(...mid(p[n - 1], p[0]));
    p.forEach((q, i) => pen.quadraticCurveTo(...q, ...mid(q, p[(i + 1) % n])));
    for (const [a, far, size] of s.drops) { const d = r * far; pen.moveTo(x + Math.cos(a) * d + r * size, y + Math.sin(a) * d); pen.arc(x + Math.cos(a) * d, y + Math.sin(a) * d, r * size, 0, TAU); }
    pen.fill();
  }
}

export const moveOf = genre => Object.keys(FAMILIES).find(f => FAMILIES[f].includes(genre)) ?? "rings";
export function wearMove(genre) { move = moveOf(genre); }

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

const MOVES = {
  // Slow liquid ripples from the middle
  rings(wave, w, h) {
    again(.955, 1.012 + .03 * loud);
    pen.globalAlpha = .25 + .6 * loud;
    const n = 160, r = .27 + .07 * loud, turn = clock * .13;
    line(Array.from({ length: n + 1 }, (_, i) => {
      const a = i / n * TAU, edge = Math.min(1, i / 12, (n - i) / 12), k = r + (wave[i * 6] * .22 * edge || .012 * Math.sin(a * 3 + clock));
      return [w / 2 + Math.cos(a + turn) * w * k * 1.15, h / 2 + Math.sin(a + turn) * h * k * 1.25];
    }), 1.2 + 2.6 * loud, true);
  },
  // Jagged bolts that crack outward on every hit, and shake
  shards(wave, w, h) {
    again(.86, 1.05 + .06 * hit, 0, (Math.random() - .5) * 14 * hit, (Math.random() - .5) * 10 * hit);
    pen.globalAlpha = .3 + .7 * Math.max(hit, loud * .5);
    for (let k = 0, n = 3 + Math.round(6 * hit); k < n; k++) {
      const a = Math.random() * TAU, pts = [];
      for (let d = .3; d < 1.05; d += .11) { const off = (Math.random() - .5) * .3; pts.push([w / 2 + Math.cos(a + off) * w * .5 * d, h / 2 + Math.sin(a + off) * h * .62 * d]); }
      line(pts, 1 + 2.5 * hit);
    }
  },
  // Bubbles that jump on the beat and pop
  bounce(wave, w, h) {
    again(.8, 1);
    if (struck || bits.length < 7) for (let i = 0; i < (struck ? 5 : 1) && bits.length < 46; i++) bits.push({ x: Math.random() * w, y: h + 10, up: 3.5 + Math.random() * 5.5 * (h / 220), r: 4 + Math.random() * 15, side: (Math.random() - .5) * 1.6 });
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
    const s = .1 + .03 * loud, a = clock * .25;
    line([0, 1, 2, 3].map(i => { const b = a + i * TAU / 4; return [w / 2 + Math.cos(b) * w * s, h / 2 + Math.sin(b) * w * s]; }), 1 + 3 * hit, true);
  },
  // A handful of strings, plucked
  strings(wave, w, h) {
    again(.83, 1, 0, 0, -.6);
    const n = 5;
    for (let k = 0; k < n; k++) {
      pen.globalAlpha = .28 + .5 * loud;
      const y = h * (k + .5) / n, size = h * (.12 + .3 * loud) * (k % 2 ? 1 : .7);
      line(Array.from({ length: 66 }, (_, i) => { const x = i / 65, held = Math.sin(x * Math.PI); return [x * w, y + held * (Math.sin(x * (5 + k) + clock * (1 + k * .17)) * h * .035 + (wave[(i * 7 + k * 90) % 1024] || 0) * size)]; }), 1.1 + .35 * k);
    }
  },
  // Large soft clouds, hardly moving
  mist(wave, w, h) {
    again(.9, 1.004);
    for (let k = 0; k < 4; k++) {
      const x = w * (.5 + .42 * Math.sin(clock * .13 * (k + 1) + k * 2)), y = h * (.5 + .4 * Math.cos(clock * .11 * (k + 1) + k)), r = w * (.13 + .12 * loud), g = pen.createRadialGradient(x, y, 0, x, y, r);
      g.addColorStop(0, pen.strokeStyle);
      g.addColorStop(1, "transparent");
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
    if (t - last < FRAME_MS || !canvas.checkVisibility() || still.matches && last) return;
    clock += Math.min(100, t - last) / 1000;
    last = t;
    const tall = Math.round(WIDE * canvas.clientHeight / Math.max(1, canvas.clientWidth));
    if (canvas.width !== WIDE || Math.abs(canvas.height - tall) > 2) { canvas.width = WIDE; canvas.height = tall; }
    if (!player.wave(wave)) wave.fill(0);
    // Loudness, and the hits of the kick: sudden jumps in the lowest part of the sound
    let sum = 0, deep = 0;
    for (let i = 0; i < 1024; i += 64) { let mean = 0; for (let j = 0; j < 64; j++) { const x = wave[i + j]; sum += x * x; mean += x; } deep += Math.abs(mean / 64); }
    const level = Math.min(1, Math.sqrt(sum / 1024) * 3.2);
    loud += (level - loud) * (level > loud ? .5 : .12);
    low = deep / 16;
    struck = low > usual * 1.35 + .012 && hit < .45;
    usual += (low - usual) * .08;
    hit = struck ? 1 : hit * .84;
    const ink = getComputedStyle(canvas).color;
    pen.strokeStyle = pen.fillStyle = ink;
    pen.lineJoin = "round";
    MOVES[move](wave, canvas.width, canvas.height);
    if (!player.tones(tones)) tones.fill(0);
    listen(player.ctx?.sampleRate ?? 48000);
    paint(canvas.width, canvas.height);
    document.documentElement.style.setProperty("--loud", loud.toFixed(2));
  }
  requestAnimationFrame(frame);
}
