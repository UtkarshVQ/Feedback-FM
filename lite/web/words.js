// The lyrics on the stage. They follow the singing; opened, the stage fills its side of the page and a tap on a line goes there.

const $ = id => document.getElementById(id);
const BREATHER_S = 6, HANDS_OFF_MS = 6000;
let song = null, rows = [], current = -2, touched = 0, seek = () => {};

const make = (tag, props) => Object.assign(document.createElement(tag), props);
const reading = () => document.body.classList.contains("reading");

export function setUp(onseek) {
  seek = onseek;
  $("expand").onclick = e => { e.stopPropagation(); open(!reading()); };
  // Anywhere on the stage opens it, and anywhere but a line of the lyrics closes it again
  $("stage").onclick = e => { if (!$("expand").hidden && !e.target.closest("#follow, #begin, #ready") && !(reading() && e.target.closest("#sheet button"))) open(!reading()); };
  $("follow").onclick = () => { touched = 0; centre(); };
  for (const kind of ["wheel", "touchmove", "keydown"]) $("sheet").addEventListener(kind, () => { if (!reading()) return; touched = performance.now(); $("follow").hidden = !rows.length; }, { passive: true });
  addEventListener("keydown", e => { if (e.key === "Escape") open(false); });
  // The player still works while reading. Anywhere else closes the lyrics
  addEventListener("click", e => { if (reading() && !e.target.closest("#stage, #player, #songmenu")) open(false); }, true);
  new ResizeObserver(() => { if (!touched) centre("instant"); }).observe($("stage"));
  open(false);
}

function open(yes) {
  const was = reading();
  document.body.classList.toggle("reading", yes);
  $("sheet").inert = !yes;
  $("expand").ariaExpanded = String(yes);
  $("expand").lastChild.textContent = yes ? "Close" : "All lyrics";
  touched = 0;
  $("follow").hidden = true;
  if (yes) $("sheet").focus({ preventScroll: true });
  else if (was && document.activeElement === document.body) $("expand").focus({ preventScroll: true });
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
  if (!rows.length) out.push(...track.lyrics.split("\n").filter(x => !x.startsWith("[")).map(x => x.trim() ? make("p", { textContent: x }) : make("div", { className: "gap" })));  // no timings: just the words
  $("sheet").classList.toggle("untimed", !rows.length);
  $("sheet").replaceChildren(...out);
  $("sheet").scrollTop = 0;
}

export function follow(at) {
  const now = rows.findLastIndex(r => at >= r.start - .15);
  if (now !== current) {
    current = now;
    rows.forEach((r, i) => { r.row.className = i < now ? "past" : i === Math.max(now, 0) ? "now" : ""; r.row.ariaCurrent = i === now ? "true" : null; });
    centre();
  }
  if (touched && performance.now() - touched > HANDS_OFF_MS) { touched = 0; centre(); }
}

function centre(behavior = matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth") {
  if (touched) return;
  $("follow").hidden = true;
  const row = rows[Math.max(current, 0)]?.row, sheet = $("sheet");
  if (row) sheet.scrollTo({ top: row.offsetTop + row.offsetHeight / 2 - sheet.clientHeight / 2, behavior });
}
