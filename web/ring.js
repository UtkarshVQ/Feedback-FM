// A black disc that ink runs into: one stretch of the rim for each thing in the mix. Drag a white dot on the rim to move the
// border between two of them. It only draws and reports; stations.js decides what is in the mix.

const NS = "http://www.w3.org/2000/svg", R = 100, RIM = 13, LEAST = 5;
const make = (tag, props = {}, ...children) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(props)) e.setAttribute(k, v); e.append(...children); return e; };
const point = (part, r) => { const a = part * 2 * Math.PI - Math.PI / 2; return [Math.cos(a) * r, Math.sin(a) * r]; };
let made = 0;

export class Ring {
  // onmove gets the new percentages while a dot is dragged
  constructor(box, { label, onmove }) {
    Object.assign(this, { onmove, mix: [], id: `ring${made++}` });
    const { id } = this;
    this.ink = make("g", { filter: `url(#${id}i)` });
    this.rim = make("g");
    this.dots = make("g");
    this.word = make("text", { class: "word", y: 5 });
    this.svg = make("svg", { viewBox: "-116 -116 232 232", class: "ring", role: "img", "aria-label": label },
      make("defs", {}, make("clipPath", { id: `${id}c` }, make("circle", { r: R - 1 })),
        make("filter", { id: `${id}i`, x: "-30%", y: "-30%", width: "160%", height: "160%" }, make("feGaussianBlur", { stdDeviation: 9 }),
          make("feTurbulence", { type: "fractalNoise", baseFrequency: .022, numOctaves: 3, seed: made * 7, result: "n" }), make("feDisplacementMap", { in: "SourceGraphic", in2: "n", scale: 0 }),
          make("feGaussianBlur", { stdDeviation: 8, result: "b" }), make("feDisplacementMap", { in: "b", in2: "n", scale: 58, xChannelSelector: "R", yChannelSelector: "G" }))),
      make("circle", { r: R, class: "disc" }), make("g", { "clip-path": `url(#${id}c)` }, this.ink),
      ...[30, 42, 54, 66, 78].map(r => make("circle", { r, class: "groove" })), make("circle", { r: R - RIM / 2, class: "track", "stroke-width": RIM }), this.rim, this.word, this.dots);
    box.replaceChildren(this.svg);
    this.svg.onpointermove = e => { if (this.held !== undefined) this.#drag(e); };
    this.svg.onpointerup = this.svg.onpointercancel = () => { this.held = undefined; };
  }

  // [{text, hue, share}], shares in percent. `empty` is what no mix at all means
  show(mix, empty) {
    this.mix = mix;
    this.word.textContent = mix.length ? "" : empty;
    const ink = [], rim = [], dots = [];
    let from = 0;
    mix.forEach(({ hue, share }, i) => {
      const to = from + share / 100, style = `--ink: ${hue}`, only = share >= 99.9;
      const arc = (r, a, b) => only ? `M0 ${-r}A${r} ${r} 0 1 1 -.01 ${-r}` : `M${point(a, r)}A${r} ${r} 0 ${b - a > .5 ? 1 : 0} 1 ${point(b, r)}`;
      // The bigger the share, the further its ink gets
      ink.push(make("path", { d: arc(R - 24, from, to), "stroke-width": 34 + share * .55, style }));
      const gap = mix.length > 1 ? .006 : 0;
      rim.push(make("path", { d: arc(R - RIM / 2, from + gap, to - gap), "stroke-width": RIM, style }));
      if (mix.length > 1) {
        const [cx, cy] = point(from, R - RIM / 2), dot = make("circle", { cx, cy, r: 9 });
        dot.onpointerdown = e => { e.preventDefault(); this.held = i; this.svg.setPointerCapture(e.pointerId); };
        dots.push(dot);
      }
      from = to;
    });
    this.ink.replaceChildren(...ink);
    this.rim.replaceChildren(...rim);
    this.dots.replaceChildren(...dots);
  }

  // Dot i is the border between number i and the one before it. The first dot turns with the rest standing still, so it trades with the last
  #drag(e) {
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(this.svg.getScreenCTM().inverse()), n = this.mix.length, i = this.held;
    const at = ((Math.atan2(p.y, p.x) / 2 / Math.PI + .25) % 1 + 1) % 1 * 100, start = this.mix.slice(0, i).reduce((s, m) => s + m.share, 0);
    const before = (i + n - 1) % n, both = this.mix[i].share + this.mix[before].share;
    const moved = Math.round((at - start + 150) % 100 - 50), share = Math.min(both - LEAST, Math.max(LEAST, this.mix[i].share - moved));
    if (share === this.mix[i].share) return;
    const shares = this.mix.map(m => m.share);
    [shares[i], shares[before]] = [share, both - share];
    this.onmove(shares);
  }
}
