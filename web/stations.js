// The stations along the top: the listener's own, then every genre. One press tunes in.

import { nameOf, tint } from "./colours.js";

const $ = id => document.getElementById(id);
const make = (tag, props = {}, ...children) => { const e = Object.assign(document.createElement(tag), props); e.append(...children); return e; };
let facts = {}, drawn = "", tuned = null, tune = () => {};

export async function setUp(ontune) {
  tune = ontune;
  const strip = $("strip");
  strip.addEventListener("wheel", e => { if (!e.deltaX) { e.preventDefault(); strip.scrollLeft += e.deltaY; } }, { passive: false });
  new ResizeObserver(() => bring("instant")).observe(strip);
  try { facts = (await fetch("/api/kit").then(r => r.json())).genres ?? {}; drawn = ""; } catch { /* the names alone will do */ }
}

const about = genre => genre === "for you" ? "Learns from your thumbs" : facts[genre] ? `${facts[genre].bpm} BPM, ${facts[genre].moods[0]}` : "Your own idea";

function tile({ spot, name, genre, bpm, small }) {
  const b = tint(make("button", { className: "tile", title: name, onclick: () => { if ($("all").matches(":popover-open")) $("all").hidePopover(); if (spot !== tuned) { select(spot); tune(spot); } } },
    make("b", { textContent: name }), make("small", { textContent: small })), genre);
  b.append(make("i", { className: "beat", ariaHidden: "true" }, make("i"), make("i"), make("i")));
  b.style.setProperty("--beat", `${60 / bpm}s`);
  b.dataset.spot = spot;
  return b;
}

export function show(state, own, genres) {
  const mine = own.map(s => ({ spot: `my ${s.name}`, name: s.name, genre: s.genre, bpm: s.bpm, small: `Yours, ${s.genre}` }));
  const known = genres.includes(state.genre) ? genres : [genres[0], state.genre, ...genres.slice(1)];  // something typed that isn't one of ours
  const [forYou, ...rest] = known.map(g => ({ spot: g, name: nameOf(g), genre: g, bpm: facts[g]?.bpm ?? 110, small: about(g) }));
  const now = JSON.stringify([mine, known, Object.keys(facts).length]);
  if (now !== drawn) {
    drawn = now;
    $("strip").replaceChildren(...[forYou, ...mine, ...rest].map(tile));
    $("allown").replaceChildren(...mine.map(tile));
    $("allowntitle").hidden = !mine.length;
    $("allgenres").replaceChildren(...[forYou, ...rest].map(tile));
    tuned = null;
  }
  const spot = own.some(s => s.name === state.name) ? `my ${state.name}` : state.genre;
  if (spot !== tuned) select(spot);
}

function select(spot) {
  const first = tuned === null;
  tuned = spot;
  document.querySelectorAll(".tile").forEach(b => { b.ariaCurrent = b.dataset.spot === spot ? "true" : null; });
  bring(first ? "instant" : "smooth");
}
function bring(behavior) {
  const strip = $("strip"), b = strip.querySelector("[aria-current=true]");
  if (b) strip.scrollTo({ left: b.offsetLeft - strip.clientWidth / 2 + b.offsetWidth / 2, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : behavior });
}
