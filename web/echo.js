// The picture behind the lyrics: a ring drawn by the sound, and its own echoes. Each frame is the last one,
// a little bigger and fainter, with a new ring on top. Video feedback, in a small canvas so it costs next to nothing.

const canvas = document.getElementById("echo"), pen = canvas.getContext("2d");
const WIDE = 520, FRAME_MS = 33, POINTS = 160;
const still = matchMedia("(prefers-reduced-motion: reduce)");
let last = 0, turn = 0, loud = 0;

export function start(player) {
  const wave = new Float32Array(1024);
  function frame(t) {
    requestAnimationFrame(frame);
    if (t - last < FRAME_MS || !canvas.checkVisibility()) return;
    last = t;
    const tall = Math.round(WIDE * canvas.clientHeight / Math.max(1, canvas.clientWidth));
    if (canvas.width !== WIDE || Math.abs(canvas.height - tall) > 2) { canvas.width = WIDE; canvas.height = tall; }
    const playing = player.wave(wave), w = canvas.width, h = canvas.height;
    let sum = 0;
    if (playing) for (const x of wave) sum += x * x;
    const level = Math.min(1, Math.sqrt(sum / wave.length) * 3.2);
    loud += (level - loud) * (level > loud ? .5 : .12);
    if (still.matches) pen.clearRect(0, 0, w, h);
    else {
      const grow = 1.012 + .03 * loud;
      pen.globalCompositeOperation = "copy";
      pen.globalAlpha = .955;
      pen.drawImage(canvas, (w - w * grow) / 2, (h - h * grow) / 2, w * grow, h * grow);
    }
    pen.globalCompositeOperation = "source-over";
    pen.globalAlpha = .25 + .6 * loud;
    pen.strokeStyle = getComputedStyle(canvas).color;
    pen.lineWidth = 1.2 + 2.6 * loud;
    turn += .004;
    pen.beginPath();
    for (let i = 0; i <= POINTS; i++) {
      const a = i / POINTS * 2 * Math.PI, edge = Math.min(1, i / 12, (POINTS - i) / 12);  // both ends meet
      const push = playing && !still.matches ? wave[Math.min(1023, i * 6)] * edge * .55 : .03 * Math.sin(a * 3 + turn * 6);
      const r = .27 + .07 * loud + push * .4;
      pen.lineTo(w / 2 + Math.cos(a + turn) * w * r * 1.15, h / 2 + Math.sin(a + turn) * h * r * 1.25);
    }
    pen.closePath();
    pen.stroke();
  }
  requestAnimationFrame(frame);
}
