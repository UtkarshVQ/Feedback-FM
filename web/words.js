// All the lyrics, in a panel over the page that follows the singing. Tap a line to go there, or anywhere outside to close it.

const $ = id => document.getElementById(id);
const BREATHER_S = 6, HANDS_OFF_MS = 6000;
let song = null, rows = [], current = -2, touched = 0, seek = () => {};

const make = (tag, props) => Object.assign(document.createElement(tag), props);

export function setUp(onseek) {
  seek = onseek;
  $("closewords").onclick = closeWords;
  $("follow").onclick = () => { touched = 0; centre(); };
  for (const kind of ["wheel", "touchmove", "keydown"]) $("sheet").addEventListener(kind, () => { touched = performance.now(); $("follow").hidden = !rows.length; }, { passive: true });
  addEventListener("keydown", e => { if (e.key === "Escape") closeWords(); });
  // The player still works while reading. A click anywhere else only closes the lyrics
  addEventListener("click", e => {
    if ($("words").hidden || e.target.closest("#words, #player")) return;
    e.preventDefault();
    e.stopPropagation();
    closeWords();
  }, true);
}

export function openWords() {
  $("words").hidden = false;
  document.body.classList.add("reading");
  $("lyrics").ariaExpanded = "true";
  $("sheet").focus();
  touched = 0;
  current = -2;
}

function closeWords() {
  if ($("words").hidden) return;
  $("words").hidden = true;
  document.body.classList.remove("reading");
  $("lyrics").ariaExpanded = "false";
  $("lyrics").focus({ preventScroll: true });
}

export function setSong(track) {
  if (song === track.id) return;
  song = track.id;
  current = -2;
  touched = 0;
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
  if ($("words").hidden) return;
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
  if (row) sheet.scrollTo({ top: row.offsetTop + row.offsetHeight / 2 - sheet.clientHeight * .4, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
}
