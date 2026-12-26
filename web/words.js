// All the lyrics over the whole window, following the singing. Tap a line to go there.

const $ = id => document.getElementById(id);
const BREATHER_S = 6, HANDS_OFF_MS = 6000;
let song = null, rows = [], current = -2, touched = 0, seek = () => {};

const clock = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const make = (tag, props) => Object.assign(document.createElement(tag), props);

export function setUp(onseek) {
  seek = onseek;
  $("closewords").onclick = () => $("words").close();
  $("follow").onclick = () => { touched = 0; centre(); };
  for (const kind of ["wheel", "touchmove", "keydown"]) $("sheet").addEventListener(kind, () => { touched = performance.now(); $("follow").hidden = !rows.length; }, { passive: true });
  $("wseek").onchange = e => seek(+e.target.value);
  $("wseek").onpointerdown = () => { $("wseek").held = true; };
  addEventListener("pointerup", () => { $("wseek").held = false; });
}

export function openWords() {
  $("words").showModal();
  $("sheet").focus();
  touched = 0;
  current = -2;
}

export function setSong(track) {
  if (song === track.id) return;
  song = track.id;
  current = -2;
  touched = 0;
  let hue = 0;
  for (const c of track.title) hue = (hue * 31 + c.codePointAt(0)) % 360;
  $("words").style.setProperty("--hue", hue);
  $("wordstitle").textContent = track.title;
  $("wordsabout").textContent = track.genre;
  $("wseek").max = track.seconds;
  $("wlength").textContent = clock(track.seconds);
  rows = [];
  const out = [];
  let last = 0;
  for (const line of track.lines) {
    if (out.length && line.start - last > BREATHER_S) out.push(make("div", { className: "gap" }));
    const row = make("button", { textContent: line.text, onclick: () => seek(Math.max(0, line.start - .3)) });
    rows.push({ ...line, row });
    out.push(row);
    last = line.end;
  }
  if (!rows.length) {  // no timings: just the words
    const words = track.lyrics.split("\n").filter(x => !x.startsWith("["));
    out.push(...(words.some(x => x.trim()) ? words.map(x => x.trim() ? make("p", { className: "plain", textContent: x }) : make("div", { className: "gap" }))
      : [make("p", { className: "plain", textContent: "Nobody sings on this one." })]));
  }
  $("sheet").replaceChildren(...out);
  $("sheet").scrollTop = 0;
}

export function follow(at) {
  if (!$("words").open) return;
  if (!$("wseek").held) $("wseek").value = at;
  $("wat").textContent = clock(at);
  const now = rows.findLastIndex(r => at >= r.start - .15);
  if (now !== current) {
    current = now;
    rows.forEach((r, i) => { r.row.className = i < now ? "past" : i === now ? "now" : ""; r.row.ariaCurrent = i === now ? "true" : null; });
    centre();
  }
  if (touched && performance.now() - touched > HANDS_OFF_MS) { touched = 0; centre(); }
}

function centre() {
  if (touched) return;
  $("follow").hidden = true;
  const row = rows[Math.max(current, 0)]?.row, sheet = $("sheet");
  if (row) sheet.scrollTo({ top: row.offsetTop - sheet.clientHeight * .36, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
}
