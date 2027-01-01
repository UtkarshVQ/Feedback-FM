// The light behind the page: two slow currents in the song's colours that run into each other, a little quicker when the music is loud.
// A few thousand dots, a couple of dozen times a second, which the browser stretches and smooths, so it costs next to nothing.
// Without it, or with less motion asked for, the page has the same colours standing still.

const WIDE = 80, FRAME_MS = 42, root = document.documentElement;
const still = matchMedia("(prefers-reduced-motion: reduce)");
const canvas = document.createElement("canvas"), pen = canvas.getContext("2d");
const drop = Object.assign(document.createElement("canvas"), { width: 1, height: 1 }).getContext("2d", { willReadFrequently: true });
canvas.id = "flow";
canvas.ariaHidden = "true";
document.body.prepend(canvas);

let on = localStorage.flow !== "off", sheet = null, last = 0, clock = Math.random() * 200, pace = .5, looked = -1e4, goal = [], ink = null, wash = .5;
export const flowing = () => on;
export function setFlowing(yes) { on = yes; localStorage.flow = yes ? "on" : "off"; fit(); }
function fit() { document.body.classList.toggle("flowing", on && !still.matches); }
still.onchange = fit;

// What a colour from the stylesheet is in red, green and blue
function seen(colour) {
  drop.fillStyle = "#000";
  drop.fillStyle = colour;
  drop.fillRect(0, 0, 1, 1);
  return [...drop.getImageData(0, 0, 1, 1).data].slice(0, 3);
}
function look() {
  const style = getComputedStyle(root), of = (...names) => names.map(n => style.getPropertyValue(n).trim()).find(Boolean);
  goal = [...seen(of("--mood", "--stage")), ...seen(of("--mood2", "--stage2"))];
  wash = parseFloat(of("--wash")) || .5;
  ink ??= [...goal];
}

const { sin, max, min } = Math;
function paint() {
  const tall = max(24, min(160, Math.round(WIDE * innerHeight / max(1, innerWidth))));
  if (!sheet || canvas.height !== tall) { canvas.width = WIDE; canvas.height = tall; sheet = pen.createImageData(WIDE, tall); }
  const out = sheet.data, t = clock, size = 2 / Math.sqrt(WIDE * tall), [r1, g1, b1, r2, g2, b2] = ink;
  for (let j = 0, o = 0; j < tall; j++) {
    const y = j * size;
    for (let i = 0; i < WIDE; i++, o += 4) {
      const x = i * size;
      const u = x + .42 * sin(y * 1.7 + t * .23) + .2 * sin(y * 3.1 - t * .31 + x * .9), v = y + .38 * sin(x * 1.5 - t * .19) + .18 * sin(x * 2.7 + t * .27 + y);
      const a = .5 + .5 * sin(u * 1.9 + v * 1.3 + t * .11), b = .5 + .5 * sin(v * 2.3 - u * 1.4 - t * .13 + 2), fold = max(0, 1 - Math.abs(sin(u * 1.6 + v * 2.1 + t * .17)) * 2.2);
      const one = a * a * (1 + .5 * fold), two = b * b * .8 * (1 + .5 * fold), sum = one + two + .001;
      const p = one ** 3 / (one ** 3 + two ** 3 + 1e-6), q = 1 - p, grey = 1.6 * p * q;  // opposite colours would go grey where they meet, so that stretch is narrow and dimmer
      out[o] = r1 * p + r2 * q;
      out[o + 1] = g1 * p + g2 * q;
      out[o + 2] = b1 * p + b2 * q;
      out[o + 3] = 255 * wash * min(1, (.08 + .78 * sum) * (1 - grey));
    }
  }
  pen.putImageData(sheet, 0, 0);
}

requestAnimationFrame(function frame(t) {
  requestAnimationFrame(frame);
  if (!on || still.matches || t - last < FRAME_MS) return;
  const dt = min(.1, (t - last) / 1000);
  last = t;
  if (t - looked > 250) { looked = t; look(); }
  // Loudness comes from the picture behind the lyrics. It eases in over seconds, so a beat never makes the whole page jump
  const loud = parseFloat(root.style.getPropertyValue("--loud")) || 0;
  pace += (.55 + 1.5 * loud - pace) * min(1, dt * .8);
  clock += dt * pace;
  ink = ink.map((v, i) => v + (goal[i] - v) * min(1, dt * 1.2));
  paint();
});
fit();
