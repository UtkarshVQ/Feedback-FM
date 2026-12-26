// A disc cut into equal pieces, one for each thing in the mix. Each fills from the middle outwards, the more there is of it,
// and the centre shows the colour they make together. Drag inside a piece to fill or empty it.
// It only draws and reports; stations.js decides what is in the mix.

import { blend, css } from "./colours.js";

const NS = "http://www.w3.org/2000/svg", R = 108, HUB = 24;
const make = (tag, props = {}, ...children) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(props)) e.setAttribute(k, v); e.append(...children); return e; };
const point = (part, r) => { const a = part * 2 * Math.PI - Math.PI / 2; return `${Math.cos(a) * r} ${Math.sin(a) * r}`; };
let made = 0;

export class Ring {
  // onmove gets which piece, and how full it is from 0 to 100
  constructor(box, { label, onmove }) {
    this.onmove = onmove;
    this.id = `ring${made++}`;
    this.defs = make("defs");
    this.pieces = make("g");
    this.cuts = make("g", { class: "cuts" });
    this.hub = make("circle", { r: HUB - 4, class: "hub" });
    this.word = make("text", { class: "word", y: 6 });
    this.svg = make("svg", { viewBox: "-112 -112 224 224", class: "ring", role: "img", "aria-label": label }, this.defs, make("circle", { r: R, class: "disc" }), this.pieces, this.cuts, this.hub, this.word);
    box.replaceChildren(this.svg);
    this.svg.onpointerdown = e => {
      const [part, r] = this.#at(e);
      if (this.count < 2 || r > R + 4) return;
      e.preventDefault();
      this.held = Math.min(this.count - 1, Math.floor(part * this.count));
      this.svg.setPointerCapture(e.pointerId);
      this.#fill(r);
    };
    this.svg.onpointermove = e => { if (this.held !== undefined) this.#fill(this.#at(e)[1]); };
    this.svg.onpointerup = this.svg.onpointercancel = () => { this.held = undefined; };
  }

  // [{hue, level}], levels from 0 to 100. `empty` is what no mix at all means
  show(mix, empty) {
    const n = this.count = mix.length, key = JSON.stringify(mix.map(m => m.hue));
    this.word.textContent = n ? "" : empty;
    this.hub.style.display = n > 1 ? "" : "none";
    this.svg.classList.toggle("still", n < 2);
    if (this.drawn !== key) {
      this.drawn = key;
      const shape = i => n === 1 ? `M0 ${-R}A${R} ${R} 0 1 1 -.01 ${-R}Z` : `M0 0L${point(i / n, R)}A${R} ${R} 0 0 1 ${point((i + 1) / n, R)}Z`;
      this.defs.replaceChildren(...mix.map(({ hue }, i) => make("radialGradient", { id: `${this.id}g${i}`, gradientUnits: "userSpaceOnUse", cx: 0, cy: 0, r: R },
        make("stop", { offset: .15, "stop-color": `oklch(.5 .2 ${hue})` }), make("stop", { offset: 1, "stop-color": `oklch(.72 .21 ${hue})` }))));
      this.pieces.replaceChildren(...mix.map(({ hue }, i) => make("g", { style: `--ink: ${hue}` }, make("path", { class: "room", d: shape(i) }), make("path", { class: "full", d: shape(i), fill: `url(#${this.id}g${i})` }))));
      this.cuts.replaceChildren(...n > 1 ? mix.map((_, i) => make("path", { d: `M0 0L${point(i / n, R + 1)}` })) : []);
    }
    [...this.pieces.children].forEach((piece, i) => { piece.lastChild.style.transform = `scale(${n === 1 ? 1 : (HUB + (R - HUB) * mix[i].level / 100) / R})`; });
    this.hub.style.fill = css(blend(mix.map(m => [m.hue, m.level])), .66);
  }

  #at(e) {
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(this.svg.getScreenCTM().inverse());
    return [(Math.atan2(p.y, p.x) / 2 / Math.PI + 1.25) % 1, Math.hypot(p.x, p.y)];
  }
  #fill(r) { this.onmove(this.held, Math.min(100, Math.max(1, (r - HUB) / (R - HUB) * 100))); }
}
