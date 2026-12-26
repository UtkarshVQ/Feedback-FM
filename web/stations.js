// The tuner: a mixer for genres, another for the instruments in front, and the listener's own stations.

import { huesOf, nameOf, tint } from "./colours.js";
import { Pad } from "./pad.js";

const $ = id => document.getElementById(id);
const make = (tag, props = {}, ...children) => { const e = Object.assign(document.createElement(tag), props); e.append(...children); return e; };
const FEWEST = 3, MOST = 12;
const SHORT = { "drum and bass": "DnB", "heavy drum and bass": "Heavy DnB", "cinematic orchestral": "Orchestral", "lo-fi hip hop": "Lo-fi", "acoustic folk": "Folk", "afrobeats": "Afrobeats",
  "electric guitar": "E-guitar", "acoustic guitar": "Guitar", "electric piano": "E-piano", "saxophone": "Sax" };
// Neighbours on the shape are the easiest to mix, so these go round in an order that makes sense
const mixes = {
  genres: { corners: ["pop", "edm", "drum and bass", "trap", "chill rap", "r&b", "jazz", "country", "rock", "metal"], hue: name => huesOf(name)[0], middle: "Anything" },
  instruments: { corners: ["synth", "electric guitar", "banjo", "acoustic guitar", "piano", "saxophone", "trumpet", "strings"], hue: (name, i) => (i * 137 + 20) % 360, middle: "Whole band" },
};
let kit = null, state = null, drawn = "", kind = "genres", act = {};

const text = name => SHORT[name] ?? nameOf(name);
const known = which => which === "genres" ? Object.keys(kit?.genres ?? {}) : Object.values(kit?.instruments ?? {}).flat();
const mixOf = (which, s = state) => which === "genres" ? s.blend?.length ? s.blend : s.genre === "for you" ? [] : [[s.genre, 1]] : s.balance?.length ? s.balance : s.lead ? [[s.lead, 1]] : [];

// tune: change the station; pick: go to one of the listener's own
export async function setUp(actions) {
  act = actions;
  for (const [which, m] of Object.entries(mixes)) {
    try { const mine = JSON.parse(localStorage[`corners_${which}`]); if (mine.length >= FEWEST) m.corners = mine; } catch { /* never changed */ }
    m.pad = new Pad($(which === "genres" ? "genrepad" : "bandpad"), { middle: m.middle, label: which === "genres" ? "Mix of genres" : "Instruments in front",
      onmove: mix => say(which, Object.entries(mix)),
      onpick: mix => act.tune(which === "genres" ? { blend: Object.keys(mix).length ? mix : { "for you": 1 } } : { balance: mix }) });
  }
  document.querySelectorAll("[data-mix]").forEach(b => { b.onclick = () => choose(b.dataset.mix); });
  $("corners").addEventListener("beforetoggle", e => { if (e.newState === "open") drawPicker(); });
  choose("genres");
  try { kit = await fetch("/api/kit").then(r => r.json()); } catch { /* the usual corners will do */ }
  // The demo can only mix what was recorded for it
  if (kit?.recorded) mixes.genres.corners = Object.keys(kit.genres).slice(0, MOST);
  else if (kit?.genres) mixes.genres.corners = mixes.genres.corners.filter(g => kit.genres[g]);
  corner("genres");
  corner("instruments");
}

function corner(which) {
  const m = mixes[which];
  // Something asked for in words has no corner yet: it takes the place of one that isn't in use
  if (state) for (const [name] of mixOf(which)) if (!m.corners.includes(name)) {
    const used = mixOf(which).map(x => x[0]);
    if (m.corners.length >= MOST) m.corners = m.corners.toSpliced(m.corners.findLastIndex(c => !used.includes(c)), 1);
    m.corners = [...m.corners, name];
  }
  const now = m.corners.join();
  if (m.shown !== now) { m.shown = now; m.pad.setCorners(m.corners.map((name, i) => ({ name, text: text(name), hue: m.hue(name, i) }))); }
  if (state) m.pad.show(mixOf(which));
}

function choose(which) {
  kind = which;
  document.querySelectorAll("[data-mix]").forEach(b => { b.ariaChecked = String(b.dataset.mix === which); });
  $("genrepad").hidden = which !== "genres";
  $("bandpad").hidden = which === "genres";
  if (state) say(which, mixOf(which));
}

function say(which, mix) {
  if (which !== kind) return;
  const none = which === "genres" ? "A bit of everything, led by your thumbs" : "Nobody in particular in front";
  $("shares").replaceChildren(...(mix.length ? [...mix].sort((a, b) => b[1] - a[1]).map(([name, share], i) => {
    const e = make("span", {}, make("b", { textContent: `${Math.round(share * 100)}%` }), ` ${nameOf(name)}`);
    e.style.setProperty("--h", mixes[which].hue(name, Math.max(0, mixes[which].corners.indexOf(name))));
    return e;
  }) : [none]));
}

// Which corners the shape has
function drawPicker() {
  const m = mixes[kind], all = known(kind);
  $("cornerstitle").textContent = kind === "genres" ? "Genres on the mixer" : "Instruments on the mixer";
  $("cornerlist").replaceChildren(...all.map(name => make("button", { textContent: nameOf(name), ariaPressed: String(m.corners.includes(name)), onclick: () => {
    if (m.corners.includes(name)) { if (m.corners.length <= FEWEST) return act.toast(`At least ${FEWEST}, or there is nothing to mix`); m.corners = m.corners.filter(c => c !== name); }
    else { if (m.corners.length >= MOST) return act.toast(`Up to ${MOST}. Take one off first`); m.corners = [...m.corners, name]; }
    localStorage[`corners_${kind}`] = JSON.stringify(m.corners);
    m.shown = "";
    corner(kind);
    drawPicker();
  } })));
}

export function show(now, own) {
  state = now;
  corner("genres");
  corner("instruments");
  if (!mixes[kind].pad.dragging) say(kind, mixOf(kind));
  const key = JSON.stringify([own.map(s => [s.name, s.genre]), now.name]);
  if (key === drawn) return;
  drawn = key;
  $("mine").replaceChildren(...own.map(s => tint(make("button", { textContent: s.name, ariaPressed: String(s.name === now.name), onclick: () => act.pick(s.name) }), s.genre)));
}

export const title = s => s.name || (s.blend?.length ? s.blend.map(([g]) => nameOf(g)).join(" + ") : s.genre === "for you" ? "For you" : nameOf(s.genre));
