// The mixer: any genres together in any amounts, and the same for the instruments in front. Nothing changes on air until "Tune in".

import { hueOfInstrument, huesOf, nameOf, nearest } from "./colours.js";
import { Ring } from "./ring.js";

const $ = id => document.getElementById(id);
const make = (tag, props = {}, ...children) => { const e = Object.assign(document.createElement(tag), props); e.append(...children); return e; };
const MOST = 5, LEAST = 4;  // things in a mix, and the smallest share in percent that counts. The same limits as app/blend.py
const USUAL = 70;  // how full a new one starts
const SHORT = { "drum and bass": "DnB", "heavy drum and bass": "Heavy DnB", "cinematic orchestral": "Orchestral", "lo-fi hip hop": "Lo-fi", "acoustic folk": "Folk" };
const EMPTY = { genres: "Anything", instruments: "Whole band" };
const NOTE = { genres: "Pick up to five. With none, it's a bit of everything, led by your thumbs.", instruments: "Pick up to five to bring forward. With none, each genre brings its own band." };
let kit = null, state = null, kind = "genres", act = {}, ring = null, drawn = "", rowsOf = "", adding = "";
// By kind, [[name, level]]. Levels go from 0 to 100 and don't move each other; what counts is how they compare
const drafts = {}, tuned = {};  // what the listener is putting together, and what they last tuned in to

const text = name => SHORT[name] ?? nameOf(name);
const all = () => kind === "genres" ? Object.keys(kit?.genres ?? {}) : Object.values(kit?.instruments ?? {}).flat();
const onAir = which => percents((which === "genres" ? state.blend?.length ? state.blend : state.genre === "for you" ? [] : [[state.genre, 1]] : state.balance?.length ? state.balance : state.lead ? [[state.lead, 1]] : []).map(([n, w]) => [n, w * 100]));
const same = (a, b) => a.length === b.length && a.every(([n, w]) => b.some(([m, v]) => m === n && Math.abs(v - w) <= 1));
const heard = m => percents(m).filter(x => x[1]);
function mix() {
  if (drafts[kind]) return drafts[kind];
  const now = onAir(kind), top = Math.max(...now.map(x => x[1]));
  return tuned[kind] && same(heard(tuned[kind]), now) ? tuned[kind] : now.map(([n, w]) => [n, w / top * USUAL]);
}
const dirty = which => drafts[which] && !same(heard(drafts[which]), onAir(which));

// What the levels come to, in whole percentages that add up to 100. Too little to hear is nothing
function percents(m) {
  const all = m.reduce((s, x) => s + x[1], 0) || 1, counts = m.map(([n, w]) => [n, w / all * 100 >= LEAST ? w : 0]), sum = counts.reduce((s, x) => s + x[1], 0) || 1;
  const out = counts.map(([n, w]) => [n, Math.floor(w / sum * 100)]), rest = counts.map(([, w], i) => [w / sum * 100 % 1, i]).sort((a, b) => b[0] - a[0]);
  for (let i = 0, left = m.length ? 100 - out.reduce((s, x) => s + x[1], 0) : 0; i < left; i++) out[rest[i % rest.length][1]][1]++;
  return out;
}

const give = (name, level) => change(mix().map(([n, w]) => [n, n === name ? Math.min(100, Math.max(1, level)) : w]));
// An exact percentage: the level that comes to it with the others as they are. If that is off the scale, all of them shrink together
function giveExactly(name, percent) {
  const p = Math.min(100 - LEAST, Math.max(LEAST, Math.round(percent) || LEAST)), others = mix().reduce((s, [n, w]) => s + (n === name ? 0 : w), 0), level = p / (100 - p) * others, k = Math.min(1, 100 / level);
  change(mix().map(([n, w]) => [n, (n === name ? level : w) * k]));
}

// The border between two of them has moved: what they have together stays the same, unless one would go off the scale
function trade(i, before, part) {
  const m = mix(), both = m[i][1] + m[before][1], now = [both * part, both * (1 - part)], k = Math.min(1, 100 / Math.max(...now));
  change(m.map(([n, w], j) => [n, (j === i ? now[0] : j === before ? now[1] : w) * k]));
}

function toggle(name) {
  let m = mix();
  if (m.some(x => x[0] === name)) return change(m.filter(x => x[0] !== name));
  m = m.filter(x => all().includes(x[0]));  // a style somebody described in words can't be mixed with anything
  if (m.length >= MOST) return act.toast(`Up to ${MOST}. Take one out first`);
  change([...m, [name, m.length ? m.reduce((s, x) => s + x[1], 0) / m.length : USUAL]]);
}

function change(m) { drafts[kind] = m; draw(); }

// tune: change the station; pick: go to one of the listener's own
export async function setUp(actions) {
  act = actions;
  ring = new Ring($("ring"), { label: "The mix", onmove: (i, level) => give(mix()[i][0], level), ontrade: trade });
  document.querySelectorAll("[data-mix]").forEach(b => { b.onclick = () => choose(b.dataset.mix); });
  $("tunein").onclick = tuneIn;
  $("putback").onclick = () => { for (const k in drafts) delete drafts[k]; draw(); };
  choose("genres");
  $("findtext").oninput = draw;
  $("findtext").onkeydown = e => { if (e.key === "Escape" && e.target.value) { e.stopPropagation(); e.target.value = ""; draw(); } };
  $("find").onsubmit = e => { e.preventDefault(); if ($("findtext").value.trim() && $("findnote").hidden) $("choices").querySelector("button")?.click(); };
  // Above its button, or below where there's no room
  $("presets").addEventListener("toggle", e => {
    if (e.newState !== "open") return;
    const b = $("openpresets").getBoundingClientRect(), m = $("presets").getBoundingClientRect();
    $("presets").style.left = `${Math.max(8, Math.min(innerWidth - m.width - 8, b.right - m.width))}px`;
    $("presets").style.top = `${Math.max(8, b.top - m.height - 6)}px`;
  });
  try { await load(); } catch { /* the names come with the next visit */ }
  draw();
}

function tuneIn() {
  const shares = m => Object.fromEntries(heard(m).map(([n, w]) => [n, w / 100])), wish = {};
  if (dirty("genres")) wish.blend = drafts.genres.length ? shares(drafts.genres) : { "for you": 1 };
  if (dirty("instruments")) wish.balance = shares(drafts.instruments);
  const sent = { ...drafts };
  Promise.resolve(act.tune(wish)).then(ok => { if (ok) for (const k in sent) if (drafts[k] === sent[k]) keep(k); draw(); });
}

function keep(k) { tuned[k] = drafts[k]; delete drafts[k]; }

function choose(which) {
  if (kind !== which) $("findtext").value = "";
  kind = which;
  document.querySelectorAll("[data-mix]").forEach(b => { b.ariaChecked = String(b.dataset.mix === which); });
  draw();
}

const hue = name => kind === "genres" ? huesOf(name)[0] : hueOfInstrument(name);
// Two reds next to each other can't be told apart: the second one takes its other colour
function hues(m) {
  const used = [];
  return m.map(([name]) => {
    const clash = h => used.some(u => Math.abs((h - u + 540) % 360 - 180) < 24), options = [hue(name), ...(kind === "genres" ? [huesOf(name)[1]] : []), hue(name) + 60, hue(name) + 120, hue(name) + 200];
    const h = options.find(x => !clash(x)) ?? hue(name);
    used.push(h);
    return h;
  });
}

function draw() {
  if (!state) return;
  const m = mix(), share = percents(m), ink = hues(m), names = m.map(x => x[0]);
  ring.show(m.map(([, level], i) => ({ name: `${kind} ${m[i][0]}`, hue: ink[i], level })), EMPTY[kind]);
  $("mixnote").textContent = NOTE[kind];
  $("mixnote").hidden = !!m.length;
  // The rows stay in place while a slider is being dragged
  const key = JSON.stringify([kind, names]);
  if (rowsOf !== key) {
    const before = rowsOf ? JSON.parse(rowsOf) : [kind, names];
    rowsOf = key;
    $("faders").replaceChildren(...m.map(([n], i) => {
      const slider = make("input", { type: "range", min: 1, max: 100, step: "any", ariaLabel: `${nameOf(n)}, how much`, oninput: e => give(n, +e.target.value) });
      const exact = make("input", { type: "number", min: LEAST, max: 100, inputMode: "numeric", ariaLabel: `${nameOf(n)}, exact percent`, onchange: e => { giveExactly(n, +e.target.value); e.target.value = percents(mix()).find(x => x[0] === n)[1]; }, onfocus: e => e.target.select() });
      const row = make("li", {}, make("span", { textContent: text(n), title: nameOf(n) }), make("label", {}, exact, "%"), slider);
      row.style.setProperty("--ink", ink[i]);
      if (before[0] === kind && !before[1].includes(n)) row.className = "fresh";
      return row;
    }));
  }
  [...$("faders").children].forEach((row, i) => {
    const [exact, slider] = [row.querySelector("[type=number]"), row.querySelector("[type=range]")];
    const level = m.length < 2 ? 100 : m[i][1];
    if (document.activeElement !== slider || Math.abs(slider.value - level) > .5) slider.value = level;
    row.classList.toggle("none", !share[i][1]);
    slider.disabled = exact.disabled = m.length < 2;
    slider.style.setProperty("--full", `${level}%`);
    if (document.activeElement !== exact) exact.value = share[i][1];
  });
  drawChoices(names, ink);
  const waiting = dirty("genres") || dirty("instruments");
  $("lock").hidden = !waiting;
  document.querySelector(".own").hidden = !!waiting;
}

// ---- what there is to choose from, and finding more ----

const plain = x => x.toLowerCase().normalize("NFKD").replace(/[^\p{L}\p{N}&]/gu, "");
// How many letters differ. Only for short words, so the simple way will do
function apart(a, b) {
  let row = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) row = row.reduce((next, up, j) => (next.push(j ? Math.min(up + 1, next[j - 1] + 1, row[j - 1] + (a[i - 1] !== b[j - 1])) : i), next), []);
  return row[b.length];
}
// What fits what was typed: ours first, then what can be added. If nothing does, the nearest spellings
function search(typed) {
  const q = plain(typed), ours = all(), more = (kit.more?.[kind] ?? []).filter(n => !ours.includes(n));
  if (!q) return { found: ours, exact: true };
  const names = n => [n, SHORT[n] ?? n, ...(kit.also?.[n] ?? [])];
  const rank = n => Math.min(...names(n).map(x => plain(x) === q ? 0 : plain(x).startsWith(q) ? 1 : x.split(/[ -]/).some(w => plain(w).startsWith(q)) ? 2 : q.length > 3 && plain(x).includes(q) ? 3 : 9));
  const found = [...ours.map(n => [n, rank(n), 0]), ...more.map(n => [n, rank(n), .5])].filter(x => x[1] < 9).map(([n, a, b]) => [n, a + b]).sort((a, b) => a[1] - b[1]).map(x => x[0]);
  if (found.length || q.length < 3) return { found: found.slice(0, 16), exact: true };
  const near = [...ours, ...more].map(n => [n, Math.min(...names(n).map(x => apart(q, plain(x))))]).filter(([, d]) => d <= Math.max(1, Math.floor(q.length / 3))).sort((a, b) => a[1] - b[1]);
  return { found: near.slice(0, 5).map(x => x[0]), exact: false };
}

function drawChoices(names, ink) {
  const typed = $("findtext").value.trim(), ours = all(), { found, exact } = typed && kit ? search(typed) : { found: [...names.filter(n => !ours.includes(n)), ...ours], exact: true };
  $("find").hidden = !kit?.more;
  $("findtext").placeholder = kind === "genres" ? "Find or add: shoegaze, afro-house" : "Find or add: sitar, harp, cello";
  $("findtext").ariaLabel = kind === "genres" ? "Find or add a genre" : "Find or add an instrument";
  $("findnote").hidden = !typed || exact && found.length > 0;
  $("findnote").textContent = found.length ? `The band doesn't know "${typed}". Did you mean:` : `The band doesn't know "${typed}". Try another name for it.`;
  const mine = kit?.own?.[kind] ?? [], list = JSON.stringify([kind, found, mine, adding, ours.length]);
  if ($("choices").dataset.of !== list) {
    $("choices").dataset.of = list;
    $("choices").replaceChildren(...found.map(n => {
      const known = ours.includes(n) || names.includes(n), shaky = kit?.hit_or_miss?.includes(n);
      const b = make("button", { textContent: adding === n ? `Adding ${text(n)}` : text(n), className: shaky ? "shaky" : known ? "" : "new", title: shaky ? `${nameOf(n)}: the band often leaves this one out` : known ? nameOf(n) : `Add ${nameOf(n)}`, disabled: adding === n, onclick: () => known ? toggle(n) : add(n) });
      if (!mine.includes(n)) return b;
      return make("span", { className: "added" }, b, make("button", { textContent: "×", className: "away hostonly", ariaLabel: `Take ${nameOf(n)} off the mixer`, title: "Take it off the mixer", onclick: () => putAway(n) }));
    }));
  }
  [...$("choices").children].forEach((e, i) => {
    const b = e.matches("button") ? e : e.firstChild, at = names.indexOf(found[i]);
    b.ariaPressed = String(at >= 0);
    e.classList.toggle("in", at >= 0);
    at >= 0 ? b.style.setProperty("--ink", ink[at]) : b.style.removeProperty("--ink");
  });
}

async function load() {
  kit = await fetch("/api/kit").then(r => { if (!r.ok) throw new Error(); return r.json(); });
  Object.assign(nearest, kit.nearest);
}
async function add(name) {
  if (adding) return;
  const which = kind;
  adding = name;
  draw();
  try {
    await act.post("/api/add", { kind: which, name });
    await load();
    $("findtext").value = "";
    if (kind === which && !mix().some(x => x[0] === name)) toggle(name);
  } catch (e) { act.toast(e.message); }
  adding = "";
  draw();
}
async function putAway(name) {
  try { await act.post("/api/put-away", { kind, name }); await load(); } catch (e) { act.toast(e.message); }
  draw();
}

// ---- presets: the listener's own, and some to start from ----

const READY = [
  ["Night drive", { "synthwave": .6, "chill rap": .4 }], ["Sunday morning", { "bossa nova": .5, "soul": .5 }], ["Rain on the window", { "lo-fi hip hop": .6, "jazz": .4 }, { "piano": 1 }],
  ["Smoky bar", { "jazz": .5, "blues": .5 }, { "saxophone": .6, "piano": .4 }], ["House party", { "disco": .4, "french house": .35, "funk": .25 }], ["Festival field", { "edm": .6, "pop": .4 }], ["Warehouse", { "techno": .6, "uk garage": .4 }],
  ["Beach bar", { "reggae": .4, "afrobeats": .35, "reggaeton": .25 }], ["Campfire", { "acoustic folk": .6, "country": .4 }, { "acoustic guitar": .6, "harmonica": .4 }], ["Garage band", { "indie rock": .5, "pop punk": .5 }],
  ["Heavy lifting", { "metal": .6, "trap": .4 }], ["End credits", { "cinematic orchestral": .6, "synthwave": .4 }, { "strings": .6, "synth": .4 }],
];
const listed = shares => Object.entries(shares ?? {}).map(([n, w]) => [n, Math.round(w * 100)]);
const isOn = ([, blend, balance]) => !state.name && same(listed(blend), onAir("genres")) && same(listed(balance), onAir("instruments"));

function drawPresets(own) {
  const on = state.name ? own.find(s => s.name === state.name)?.name : READY.find(isOn)?.[0], key = JSON.stringify([own.map(s => [s.name, s.genre, s.blend]), on]);
  if (key === drawn) return;
  drawn = key;
  const item = (name, genres, go) => {
    const [a, b] = genres.length > 1 ? genres.map(g => huesOf(g)[0]) : huesOf(genres[0]);
    const button = make("button", { ariaPressed: String(name === on), onclick: () => { $("presets").hidePopover(); for (const k in drafts) delete drafts[k]; go(); } }, make("i"), make("b", { textContent: name }), make("small", { textContent: genres.map(g => g === "for you" ? "Anything" : text(g)).join(", ") }));
    button.style.setProperty("--a", a);
    button.style.setProperty("--b", b);
    return make("li", {}, button);
  };
  $("yours").hidden = !own.length;
  $("mine").replaceChildren(...own.map(s => item(s.name, s.blend?.length ? s.blend.map(x => x[0]) : [s.genre], () => act.pick(s.name))));
  $("readymade").replaceChildren(...READY.map(([name, blend, balance]) => item(name, Object.keys(blend), () => act.tune({ blend, balance: balance ?? {} }))));
  $("openpresets").firstChild.textContent = on ?? "Presets";
}

export function show(now, own) {
  state = now;
  for (const k in drafts) if (!dirty(k)) keep(k);
  draw();
  drawPresets(own);
}

export const title = s => s.name || (s.blend?.length > 3 ? `${s.blend.slice(0, 2).map(([g]) => text(g)).join(" + ")} + ${s.blend.length - 2} more` : s.blend?.length ? s.blend.map(([g]) => s.blend.length > 2 ? text(g) : nameOf(g)).join(" + ") : s.genre === "for you" ? "For you" : nameOf(s.genre));
