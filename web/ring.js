// A disc that ink runs into from the rim: one stretch for each thing in the mix, as wide as its share. The higher its level, the
// further its ink gets, and in the middle they make one colour. Drag the notch between two of them to move the border, or drag a
// stretch towards the middle or back out for more or less of it. The ink is thick: the rim follows the hand at once, and the further in,
// the later the ink comes after, swirls and settles. It only draws and reports; stations.js decides what is in the mix.

import { blend, css } from "./colours.js";

const NS = "http://www.w3.org/2000/svg", R = 100, RIM = 13, THIN = .015, CLOSEST = .05;
const ROUGH = 58, BANDS = 5;  // how torn the ink's edges are at rest, and in how many steps its sides bend
// How fast each part of a stretch comes after: its edges at the rim, the same edges at its tip, and how deep it goes. Pull and drag, per second
// What goes in or comes out takes its time, and the rim opens or closes with it
const UNHURRIED = .3;
const PULLS = { rimFrom: [190, 27], rimTo: [190, 27], from: [190, 21], to: [190, 21], tipFrom: [42, 8.5], tipTo: [42, 8.5], deep: [60, 11] };
const still = matchMedia("(prefers-reduced-motion: reduce)");
const make = (tag, props = {}, ...children) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(props)) e.setAttribute(k, v); e.append(...children); return e; };
const spread = (from, to) => ({ from, to, tipFrom: from, tipTo: to, rimFrom: from, rimTo: to });
const point = (part, r) => { const a = part * 2 * Math.PI - Math.PI / 2; return [Math.cos(a) * r, Math.sin(a) * r]; };
let made = 0;

export class Ring {
  // onmove gets which one and its new level from 0 to 100. ontrade gets which one, the one before it, and the first one's part of the two
  constructor(box, { label, onmove, ontrade }) {
    Object.assign(this, { onmove, ontrade, mix: [], starts: [], turn: 0, flows: new Map(), id: `ring${made++}` });
    const { id } = this;
    this.torn = make("feDisplacementMap", { in: "b", in2: "n", scale: ROUGH, xChannelSelector: "R", yChannelSelector: "G" });
    this.ink = make("g", { class: "ink", filter: `url(#${id}i)` });
    this.rim = make("g");
    this.notches = make("g", { class: "notches" });
    this.heart = make("circle", { r: 74, fill: `url(#${id}h)`, class: "heart" });
    this.word = make("text", { class: "word", y: 5 });
    this.svg = make("svg", { viewBox: "-116 -116 232 232", class: "ring", role: "img", "aria-label": label },
      make("defs", {}, make("clipPath", { id: `${id}c` }, make("circle", { r: R - 1 })),
        make("radialGradient", { id: `${id}h` }, make("stop", { offset: 0, "stop-color": "currentColor" }), make("stop", { offset: .3, "stop-color": "currentColor", "stop-opacity": .85 }), make("stop", { offset: 1, "stop-color": "currentColor", "stop-opacity": 0 })),
        make("filter", { id: `${id}i`, x: "-30%", y: "-30%", width: "160%", height: "160%" }, make("feTurbulence", { type: "fractalNoise", baseFrequency: .022, numOctaves: 3, seed: made * 7, result: "n" }),
          make("feGaussianBlur", { in: "SourceGraphic", stdDeviation: 9, result: "b" }), this.torn)),
      make("circle", { r: R, class: "disc" }), make("g", { "clip-path": `url(#${id}c)` }, this.ink, this.heart),
      ...[30, 42, 54, 66, 78].map(r => make("circle", { r, class: "groove" })), make("circle", { r: R - RIM / 2, class: "track", "stroke-width": RIM }), this.rim, this.word, this.notches);
    box.replaceChildren(this.svg);
    this.svg.onpointerdown = e => {
      const [part, r] = this.#at(e), n = this.mix.length;
      if (n < 2 || r > R + 12) return;
      e.preventDefault();
      this.svg.setPointerCapture(e.pointerId);
      const notch = [...this.notches.children].indexOf(e.target.parentNode);
      if (notch >= 0) { this.held = { notch }; this.notches.children[notch].classList.add("held"); return; }
      const i = this.starts.findIndex((from, k) => (part - from + 2) % 1 < this.parts[k]);
      if (i >= 0) this.held = { i, r, level: this.mix[i].level };
      this.svg.classList.add("pulling");
    };
    this.svg.onpointermove = e => {
      if (!this.held) return;
      const [part, r] = this.#at(e), { i, notch } = this.held;
      if (notch === undefined) this.onmove(i, Math.min(100, Math.max(1, this.held.level + (this.held.r - r) / (R - 25) * 100)));
      else this.#border(notch, part);
    };
    this.svg.onpointerup = this.svg.onpointercancel = () => { this.held = undefined; this.svg.classList.remove("pulling"); this.notches.querySelector(".held")?.classList.remove("held"); };
  }

  // [{name, hue, level}], levels from 0 to 100. `empty` is what no mix at all means
  show(mix, empty) {
    const n = mix.length, whole = mix.reduce((s, m) => s + m.level, 0) || 1, wide = mix.map(m => Math.max(THIN, m.level / whole)), sum = wide.reduce((a, b) => a + b, 0);
    if (n !== this.mix.length) this.turn = 0;
    this.mix = mix;
    this.parts = wide.map(w => w / sum);
    this.starts = [];
    this.word.textContent = n ? "" : empty;
    this.svg.classList.toggle("still", n < 2);
    const goals = new Map();
    let from = this.turn;
    mix.forEach(({ name, hue, level }, i) => {
      const to = from + this.parts[i];
      goals.set(name ?? `${hue} ${i}`, { hue, ...spread(from, to), deep: 10 + .62 * (n === 1 ? 80 : level) });
      this.starts.push(from);
      from = to;
    });
    const turns = n > 1 ? n : 0;
    if (this.notches.children.length !== turns) this.notches.replaceChildren(...Array.from({ length: turns }, () => make("g", {}, make("circle", { cy: RIM / 2 - R, r: 12 }), ...["cut", "line"].map(c => make("path", { class: c, d: `M0 ${-R}V${RIM - R}` })))));  // the circle is only there to be easy to grab
    this.#pour(goals);
    this.svg.style.color = css(blend(mix.map(m => [m.hue, m.level])), .64, .15);
    this.heart.style.opacity = Math.min(.9, (n === 1 ? 80 : whole / (n || 1)) / 70);
  }

  // Where the ink is going. What's new opens up between its neighbours and runs in from the rim; what's taken out runs back and they close over it
  #pour(goals) {
    const word = JSON.stringify([...goals]);
    if (word === this.poured) return;  // the same mix again: let it flow
    this.poured = word;
    const flows = new Map(), there = new Map([...this.flows].filter(([, f]) => !f.leaving)), changed = [...goals.keys()].join("|") !== [...there.keys()].join("|");
    let before = null;
    for (const [key, goal] of goals) {
      let f = this.flows.get(key);
      if (!f) {
        const at = before ? before.is.to : goal.from, rim = before ? before.is.rimTo : goal.from;
        f = { is: { ...spread(at, at), rimFrom: rim, rimTo: rim, deep: 0 }, speed: Object.fromEntries(Object.keys(PULLS).map(k => [k, 0])), path: make("path"), rim: make("path", { "stroke-width": RIM }) };
      }
      f.leaving = false;
      for (const p of [f.path, f.rim]) p.style.setProperty("--ink", goal.hue);
      const round = Math.round((f.is.from + f.is.to - goal.from - goal.to) / 2);  // the short way round
      f.goal = { ...goal, ...spread(goal.from + round, goal.to + round) };
      if (!changed) for (const k of ["rimFrom", "rimTo"]) { f.is[k] = f.goal[k]; f.speed[k] = 0; }  // under somebody's hand
      flows.set(key, f);
      before = f;
    }
    let edge = goals.size ? [...goals.values()][0].from : this.turn;
    for (const [key, f] of this.flows) {
      if (goals.has(key)) { edge = goals.get(key).to; continue; }
      const round = Math.round(f.is.from - edge);
      f.goal = { ...f.goal, ...spread(edge + round, edge + round), deep: 0 };
      f.leaving = true;
      flows.set(key, f);
    }
    if (changed) this.pace = UNHURRIED; else this.pace = Math.max(this.pace ?? 1, [...flows.values()].some(f => f.leaving) ? 0 : 1);
    this.flows = flows;
    this.#line();
    if (still.matches || !this.svg.getClientRects().length) {  // nobody sees it move
      this.#settle();
    } else if (!this.frame) { this.last = performance.now(); this.frame = requestAnimationFrame(t => this.#flow(t)); }
  }

  // The ones that are drawn, in order
  #line() {
    this.ink.replaceChildren(...[...this.flows.values()].map(f => f.path));
    this.rim.replaceChildren(...[...this.flows.values()].map(f => f.rim));
  }
  #settle() {
    for (const [key, f] of [...this.flows]) { if (f.leaving) this.flows.delete(key); Object.assign(f.is, f.goal); for (const k in PULLS) f.speed[k] = 0; }
    this.pace = 1;
    this.#line();
    this.#paint(0);
  }

  // One frame of it. It stops by itself once everything has settled, so a disc nobody touches costs nothing
  #flow(t) {
    const long = Math.min(.05, Math.max(0, (t - this.last) / 1000)), steps = Math.ceil(long / .008), dt = long / (steps || 1);
    let moving = 0;
    this.last = t;
    for (const { is, goal, speed } of this.flows.values()) for (const k in PULLS) {
      const pull = PULLS[k][0] * this.pace, drag = PULLS[k][1] * Math.sqrt(this.pace), size = k === "deep" ? 60 : 1;
      for (let s = 0; s < steps; s++) { speed[k] += ((goal[k] - is[k]) * pull - speed[k] * drag) * dt; is[k] += speed[k] * dt; }
      moving = Math.max(moving, Math.abs(speed[k]) / size, Math.abs(goal[k] - is[k]) / size * 4);
    }
    const done = steps && moving < .004;
    if (done) this.#settle(); else this.#paint(moving);
    this.frame = done || !this.svg.isConnected ? 0 : requestAnimationFrame(t => this.#flow(t));
  }

  // Each stretch starts outside the rim, so its rough edge doesn't show there, and its sides bend towards where its tip has got to
  #paint(moving) {
    const alone = this.flows.size === 1, r = R - RIM / 2;
    let notch = 0;
    for (const { is, path, rim, leaving } of this.flows.values()) {
      const wide = Math.min(1, Math.max(0, is.rimTo - is.rimFrom)), gap = alone ? 0 : Math.min(.006, wide / 4), a = is.rimFrom + gap, b = is.rimFrom + wide - gap;
      rim.setAttribute("d", wide < .001 ? "" : b - a > .998 ? `M0 ${-r}A${r} ${r} 0 1 1 -.01 ${-r}` : `M${point(a, r)}A${r} ${r} 0 ${b - a > .5 ? 1 : 0} 1 ${point(b, r)}`);
      if (!leaving) this.notches.children[notch++]?.setAttribute("transform", `rotate(${is.rimFrom * 360})`);  // the one being held has to stay the same element
      const out = R + 30, tip = R - Math.max(0, is.deep), dots = [];
      const side = (a, b, k) => { const x = k / BANDS; return point(a + (b - a) * x ** 1.6, out + (tip - out) * x); };
      const sweep = (a, b, r) => { const n = Math.max(2, Math.ceil(Math.abs(b - a) * 60)); for (let k = 0; k <= n; k++) dots.push(point(a + (b - a) * k / n, r)); };
      sweep(is.from, is.to, out);
      for (let k = 1; k < BANDS; k++) dots.push(side(is.to, is.tipTo, k));
      sweep(is.tipTo, is.tipFrom, tip);
      for (let k = BANDS - 1; k > 0; k--) dots.push(side(is.from, is.tipFrom, k));
      path.setAttribute("d", `M${dots.map(p => p.map(v => v.toFixed(1))).join("L")}Z`);
    }
    this.torn.setAttribute("scale", (ROUGH + Math.min(26, moving * 45)).toFixed(1));
  }

  #at(e) {
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(this.svg.getScreenCTM().inverse());
    return [(Math.atan2(p.y, p.x) / 2 / Math.PI + 1.25) % 1, Math.hypot(p.x, p.y)];
  }
  // Notch i is the border between number i and the one before it. Everything else stays where it is, also when it's the first one
  #border(i, at) {
    const n = this.mix.length, before = (i + n - 1) % n, from = this.starts[before], both = this.parts[i] + this.parts[before];
    let moved = (at - from + 3) % 1;
    if (moved > (1 + both) / 2) moved = 0;  // past the near end rather than the far one
    const share = Math.min(both - CLOSEST, Math.max(CLOSEST, moved));
    if (both <= 2 * CLOSEST) return;
    if (i === 0) this.turn = (from + share) % 1;
    this.ontrade(i, before, 1 - share / both);
  }
}
