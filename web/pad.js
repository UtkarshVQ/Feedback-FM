// A shape with something at every corner and a dot to drag between them. The nearer a corner, the more of it.
// Used twice: for genres and for instruments. Knows nothing about either.

const NS = "http://www.w3.org/2000/svg", W = 340, H = 280, R = 112, CX = W / 2, CY = H / 2;
const MOST = 3, LEAST = .15, CORNER = .84, MIDDLE = .16;  // the same limits as app/blend.py
const make = (tag, props = {}, ...children) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(props)) e.setAttribute(k, v); e.append(...children); return e; };
let made = 0;

export class Pad {
  // middle: what the centre means. onpick gets {name: share}, or {} for the middle. onmove gets the same while dragging
  constructor(box, { middle, label, onpick, onmove }) {
    Object.assign(this, { box, middle, onpick, onmove, corners: [], dot: [0, 0], id: `pad${made++}` });
    this.svg = make("svg", { viewBox: `0 0 ${W} ${H}`, class: "pad", tabindex: 0, role: "application", "aria-label": `${label}. Drag the dot, or use the arrow keys` });
    box.replaceChildren(this.svg);
    this.svg.onpointerdown = e => {
      const corner = e.target.closest("[data-corner]");
      if (corner) return this.go(this.corners[+corner.dataset.corner].at);
      if (Math.hypot(...this.#where(e)) > 1.12) return;
      this.dragging = true;
      this.svg.setPointerCapture(e.pointerId);
      this.#move(this.#where(e));
    };
    this.svg.onpointermove = e => { if (this.dragging) this.#move(this.#where(e)); };
    this.svg.onpointerup = () => { if (this.dragging) { this.dragging = false; this.#settle(); } };
    this.svg.onpointercancel = () => { this.dragging = false; };
    this.svg.onkeydown = e => {
      const step = { ArrowLeft: [-.08, 0], ArrowRight: [.08, 0], ArrowUp: [0, -.08], ArrowDown: [0, .08] }[e.key];
      if (!step) return;
      e.preventDefault();
      this.#move([this.dot[0] + step[0], this.dot[1] + step[1]]);
      clearTimeout(this.typing);
      this.typing = setTimeout(() => this.#settle(), 700);
    };
  }

  // [{name, text, hue}]
  setCorners(list) {
    const n = list.length;
    this.corners = list.map((c, i) => { const a = i / n * 2 * Math.PI - Math.PI / 2; return { ...c, at: [Math.cos(a), Math.sin(a)] }; });
    const xy = ([x, y], far = 1) => [CX + x * R * far, CY + y * R * far], shape = far => this.corners.map(c => xy(c.at, far).join()).join(" ");
    const glow = this.corners.map((c, i) => make("radialGradient", { id: `${this.id}g${i}` }, make("stop", { offset: 0, style: `stop-color: oklch(.62 .22 ${c.hue})` }), make("stop", { offset: 1, style: `stop-color: oklch(.62 .22 ${c.hue} / 0)` })));
    this.links = make("g", { class: "links" });
    this.knob = make("g", { class: "knob" }, make("circle", { r: 17, class: "halo" }), make("circle", { r: 9 }));
    this.names = this.corners.map((c, i) => {
      const [x, y] = xy(c.at, 1.13), side = Math.abs(c.at[0]) < .2 ? "middle" : c.at[0] > 0 ? "start" : "end";
      return make("text", { x, y: y + (Math.abs(c.at[0]) < .2 ? c.at[1] > 0 ? 10 : -1 : 4), "text-anchor": side, "data-corner": i, style: `--h: ${c.hue}` }, c.text);
    });
    this.svg.replaceChildren(make("defs", {}, make("clipPath", { id: `${this.id}c` }, make("polygon", { points: shape(1) })), ...glow),
      make("g", { "clip-path": `url(#${this.id}c)` }, make("polygon", { points: shape(1), class: "ground" }), ...this.corners.map((c, i) => { const [cx, cy] = xy(c.at, .95); return make("circle", { cx, cy, r: R * (n > 7 ? .85 : 1.05), fill: `url(#${this.id}g${i})` }); })),
      ...[.33, .66].map(f => make("polygon", { points: shape(f), class: "ring" })), make("polygon", { points: shape(1), class: "edge" }),
      make("text", { x: CX, y: CY + 4, class: "middle" }, this.middle), this.links, ...this.names,
      ...this.corners.map((c, i) => { const [cx, cy] = xy(c.at); return make("circle", { cx, cy, r: 6, class: "corner", "data-corner": i, style: `--h: ${c.hue}` }); }), this.knob);
    this.#draw();
  }

  // Put the dot where a mix belongs, unless a hand is on it
  show(mix) {
    if (this.dragging) return;
    const at = [0, 0];
    for (const [name, share] of mix) { const c = this.corners.find(c => c.name === name); if (c) { at[0] += c.at[0] * share; at[1] += c.at[1] * share; } }
    const now = this.shares(), same = Object.keys(now).length === mix.length && mix.every(([name, share]) => Math.abs((now[name] ?? 0) - share) < .06);
    if (!same) { this.dot = at; this.#draw(); }
  }

  go(at) { this.#move(at); this.#settle(); }

  // Closeness counts by the cube, so a corner takes over well before the dot is on it
  shares() {
    const [x, y] = this.dot;
    if (Math.hypot(x, y) < MIDDLE || !this.corners.length) return {};
    const near = this.corners.map(c => [c.name, 1 / Math.max(.02, Math.hypot(x - c.at[0], y - c.at[1])) ** 3, x * c.at[0] + y * c.at[1]]).sort((a, b) => b[1] - a[1]);
    if (near[0][2] > CORNER && 1 / Math.cbrt(near[0][1]) < .2) return { [near[0][0]]: 1 };
    const total = list => list.reduce((s, n) => s + n[1], 0), top = near.slice(0, MOST), some = top.filter(n => n[1] >= LEAST * total(top)), all = total(some);
    return Object.fromEntries(some.map(([name, w]) => [name, Math.round(w / all * 100) / 100]));
  }

  #where(e) {
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(this.svg.getScreenCTM().inverse());
    return [(p.x - CX) / R, (p.y - CY) / R];
  }
  #move([x, y]) {
    const n = this.corners.length, far = Math.hypot(x, y);
    // the edge of the shape in this direction
    const slice = 2 * Math.PI / n, a = ((Math.atan2(y, x) + Math.PI / 2) % slice + slice) % slice - slice / 2, edge = Math.cos(slice / 2) / Math.cos(a), k = far > edge ? edge / far : 1;
    this.dot = [x * k, y * k];
    this.#draw();
    this.onmove(this.shares());
  }
  #settle() { this.onpick(this.shares()); }
  #draw() {
    if (!this.knob) return;
    const [x, y] = this.dot, mix = this.shares();
    this.knob.style.transform = `translate(${CX + x * R}px, ${CY + y * R}px)`;
    this.links.replaceChildren(...this.corners.filter(c => mix[c.name]).map(c => make("line", { x1: CX + x * R, y1: CY + y * R, x2: CX + c.at[0] * R, y2: CY + c.at[1] * R, "stroke-width": 1 + 6 * mix[c.name] })));
    this.names.forEach((t, i) => t.classList.toggle("on", !!mix[this.corners[i].name]));
    this.svg.classList.toggle("centred", !Object.keys(mix).length);
  }
}
