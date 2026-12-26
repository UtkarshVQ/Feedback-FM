// The mixer: any genres together in any amounts, and the same for the instruments in front. Nothing changes on air until "Tune in".

import { hueOfInstrument, huesOf, nameOf, tint } from "./colours.js";
import { Ring } from "./ring.js";

const $ = id => document.getElementById(id);
const make = (tag, props = {}, ...children) => { const e = Object.assign(document.createElement(tag), props); e.append(...children); return e; };
const MOST = 5, LEAST = 4;  // things in a mix, and the smallest share in percent that counts. The same limits as app/blend.py
const USUAL = 70;  // how full a new one starts
const SHORT = { "drum and bass": "DnB", "heavy drum and bass": "Heavy DnB", "cinematic orchestral": "Orchestral", "lo-fi hip hop": "Lo-fi", "acoustic folk": "Folk" };
const EMPTY = { genres: "Anything", instruments: "Whole band" };
const NOTE = { genres: "Pick up to five. With none, it's a bit of everything, led by your thumbs.", instruments: "Pick up to five to bring forward. With none, each genre brings its own band." };
let kit = null, state = null, kind = "genres", act = {}, ring = null, drawn = "", rowsOf = "";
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
  ring = new Ring($("ring"), { label: "The mix", onmove: (i, level) => give(mix()[i][0], level) });
  document.querySelectorAll("[data-mix]").forEach(b => { b.onclick = () => choose(b.dataset.mix); });
  $("tunein").onclick = tuneIn;
  $("putback").onclick = () => { for (const k in drafts) delete drafts[k]; draw(); };
  choose("genres");
  try { kit = await fetch("/api/kit").then(r => r.json()); } catch { /* the names come with the next visit */ }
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
  ring.show(m.map(([, level], i) => ({ hue: ink[i], level })), EMPTY[kind]);
  $("mixnote").textContent = NOTE[kind];
  $("mixnote").hidden = !!m.length;
  // The rows stay in place while a slider is being dragged
  const key = JSON.stringify([kind, names]);
  if (rowsOf !== key) {
    rowsOf = key;
    $("faders").replaceChildren(...m.map(([n], i) => {
      const slider = make("input", { type: "range", min: 1, max: 100, step: "any", ariaLabel: `${nameOf(n)}, how much`, oninput: e => give(n, +e.target.value) });
      const exact = make("input", { type: "number", min: LEAST, max: 100, inputMode: "numeric", ariaLabel: `${nameOf(n)}, exact percent`, onchange: e => { giveExactly(n, +e.target.value); e.target.value = percents(mix()).find(x => x[0] === n)[1]; }, onfocus: e => e.target.select() });
      const row = make("li", {}, make("span", { textContent: text(n), title: nameOf(n) }), make("label", {}, exact, "%"), slider);
      row.style.setProperty("--ink", ink[i]);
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
  const options = [...names.filter(n => !all().includes(n)), ...all()], list = JSON.stringify([kind, options.length]);
  if ($("choices").dataset.of !== list) {
    $("choices").dataset.of = list;
    $("choices").replaceChildren(...options.map(n => make("button", { textContent: text(n), title: kit?.hit_or_miss?.includes(n) ? `${nameOf(n)}: the band often leaves this one out` : nameOf(n), className: kit?.hit_or_miss?.includes(n) ? "shaky" : "", onclick: () => toggle(n) })));
  }
  [...$("choices").children].forEach((b, i) => {
    const at = names.indexOf(options[i]);
    b.ariaPressed = String(at >= 0);
    at >= 0 ? b.style.setProperty("--ink", ink[at]) : b.style.removeProperty("--ink");
  });
  const waiting = dirty("genres") || dirty("instruments");
  $("lock").hidden = !waiting;
  document.querySelector(".own").hidden = !!waiting;
}

export function show(now, own) {
  state = now;
  for (const k in drafts) if (!dirty(k)) keep(k);
  draw();
  const key = JSON.stringify([own.map(s => [s.name, s.genre]), now.name]);
  if (key === drawn) return;
  drawn = key;
  $("mine").replaceChildren(...own.map(s => tint(make("button", { textContent: s.name, ariaPressed: String(s.name === now.name), onclick: () => { for (const k in drafts) delete drafts[k]; act.pick(s.name); } }), s.genre)));
}

export const title = s => s.name || (s.blend?.length > 3 ? `${s.blend.slice(0, 2).map(([g]) => text(g)).join(" + ")} + ${s.blend.length - 2} more` : s.blend?.length ? s.blend.map(([g]) => s.blend.length > 2 ? text(g) : nameOf(g)).join(" + ") : s.genre === "for you" ? "For you" : nameOf(s.genre));
