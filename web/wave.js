// The song as a row of bars, coloured up to where it is

export function drawWave(canvas, peaks, part) {
  const pen = canvas.getContext("2d"), w = canvas.clientWidth * devicePixelRatio, h = canvas.clientHeight * devicePixelRatio, n = 110, step = w / n, style = getComputedStyle(canvas);
  const ahead = style.getPropertyValue("--ahead"), played = pen.createLinearGradient(0, 0, w, 0);
  played.addColorStop(0, style.getPropertyValue("--accent"));
  played.addColorStop(1, style.getPropertyValue("--accent2"));
  if (canvas.width !== Math.trunc(w) || canvas.height !== Math.trunc(h)) { canvas.width = w; canvas.height = h; }
  pen.clearRect(0, 0, w, h);
  for (let i = 0; i < n; i++) {
    const tall = Math.max(.06, peaks ? peaks[i] ** 1.3 : .12) * h * .94;
    pen.fillStyle = i / n < part ? played : ahead;
    pen.beginPath();
    pen.roundRect(i * step + step * .2, (h - tall) / 2, step * .6, tall, step * .3);
    pen.fill();
  }
}
