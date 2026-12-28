// A disc that ink runs into from the rim: one stretch for each thing in the mix, as wide as its share. The higher its level, the
// further its ink gets, and in the middle they make one colour. Drag the notch between two of them to move the border, or drag a
// stretch towards the middle or back out for more or less of it. It only draws and reports; stations.js decides what is in the mix.

import { blend, css } from "./colours.js";

const NS = "http://www.w3.org/2000/svg", R = 100, RIM = 13, THIN = .015, CLOSEST = .05;
const make = (tag, props = {}, ...children) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(props)) e.setAttribute(k, v); e.append(...children); return e; };
const point = (part, r) => { const a = part * 2 * Math.PI - Math.PI / 2; return [Math.cos(a) * r, Math.sin(a) * r]; };
let made = 0;

export class Ring {
  // onmove gets which one and its new level from 0 to 100. ontrade gets which one, the one before it, and the first one's part of the two
  constructor(box, { label, onmove, ontrade }) {
    Object.assign(this, { onmove, ontrade, mix: [], starts: [], turn: 0, id: `ring${made++}` });
    const { id } = this;
    this.ink = make("g", { class: "ink", filter: `url(#${id}i)` });
    this.rim = make("g");
    this.notches = make("g", { class: "notches" });
    this.heart = make("circle", { r: 74, fill: `url(#${id}h)`, class: "heart" });
    this.word = make("text", { class: "word", y: 5 });
    this.svg = make("svg", { viewBox: "-116 -116 232 232", class: "ring", role: "img", "aria-label": label },
      make("defs", {}, make("clipPath", { id: `${id}c` }, make("circle", { r: R - 1 })),
        make("radialGradient", { id: `${id}h` }, make("stop", { offset: 0, "stop-color": "currentColor" }), make("stop", { offset: .3, "stop-color": "currentColor", "stop-opacity": .85 }), make("stop", { offset: 1, "stop-color": "currentColor", "stop-opacity": 0 })),
        make("filter", { id: `${id}i`, x: "-30%", y: "-30%", width: "160%", height: "160%" }, make("feTurbulence", { type: "fractalNoise", baseFrequency: .022, numOctaves: 3, seed: made * 7, result: "n" }),
          make("feGaussianBlur", { in: "SourceGraphic", stdDeviation: 9, result: "b" }), make("feDisplacementMap", { in: "b", in2: "n", scale: 58, xChannelSelector: "R", yChannelSelector: "G" }))),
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

  // [{hue, level}], levels from 0 to 100. `empty` is what no mix at all means
  show(mix, empty) {
    const n = mix.length, whole = mix.reduce((s, m) => s + m.level, 0) || 1, wide = mix.map(m => Math.max(THIN, m.level / whole)), sum = wide.reduce((a, b) => a + b, 0);
    if (n !== this.mix.length) this.turn = 0;
    this.mix = mix;
    this.parts = wide.map(w => w / sum);
    this.starts = [];
    this.word.textContent = n ? "" : empty;
    this.svg.classList.toggle("still", n < 2);
    const ink = [], rim = [], turns = [];
    let from = this.turn;
    mix.forEach(({ hue, level }, i) => {
      const part = this.parts[i], to = from + part, style = `--ink: ${hue}`;
      const arc = (r, a, b) => n === 1 ? `M0 ${-r}A${r} ${r} 0 1 1 -.01 ${-r}` : `M${point(a, r)}A${r} ${r} 0 ${b - a > .5 ? 1 : 0} 1 ${point(b, r)}`;
      const deep = 10 + .62 * (n === 1 ? 80 : level), gap = n > 1 ? Math.min(.006, part / 4) : 0;
      ink.push(make("path", { d: arc(R + 15 - deep / 2, from, to), "stroke-width": deep + 30, style }));  // it starts outside the rim, so its rough edge doesn't show there
      rim.push(make("path", { d: arc(R - RIM / 2, from + gap, to - gap), "stroke-width": RIM, style }));
      if (n > 1) turns.push(`rotate(${from * 360})`);
      this.starts.push(from);
      from = to;
    });
    this.ink.replaceChildren(...ink);
    this.rim.replaceChildren(...rim);
    if (this.notches.children.length !== turns.length) this.notches.replaceChildren(...turns.map(() => make("g", {}, make("circle", { cy: RIM / 2 - R, r: 12 }), ...["cut", "line"].map(c => make("path", { class: c, d: `M0 ${-R}V${RIM - R}` })))));  // the circle is only there to be easy to grab
    turns.forEach((t, k) => this.notches.children[k].setAttribute("transform", t));  // the one being held has to stay the same element
    this.svg.style.color = css(blend(mix.map(m => [m.hue, m.level])), .64, .15);
    this.heart.style.opacity = Math.min(.9, (n === 1 ? 80 : whole / (n || 1)) / 70);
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
