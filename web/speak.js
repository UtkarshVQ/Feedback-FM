// Talking to the RJ. Hold the button and it is sent when you let go. Press it once and it listens until you press again, and then the words
// wait in the box, to be changed or sent. Either way they show up there while you talk.

import { checking, reading } from "./settings.js";
import { RATE, Talk } from "./talk.js";

const $ = id => document.getElementById(id), sleep = ms => new Promise(r => setTimeout(r, ms));
const talk = new Talk(), TAP_MS = 350, LEAST_S = .7;
let how = "", turn = 0, pressed = 0, kept = "", sending = false, gap = 250, does;  // how: "held", "free" or not at all
export const talking = () => !!how;

const join = words => [kept, words].filter(Boolean).join(" ");
function fill(words) { $("text").value = join(words); $("text").scrollLeft = $("text").scrollWidth; }
function open(words = "") { sending = false; $("say").classList.remove("listening", "working"); $("text").readOnly = false; $("text").value = join(words); }

async function send(what, sound) {
  const r = await fetch(`/api/${what}`, { method: "POST", headers: { "Content-Type": "application/octet-stream", ...does.pass() }, body: sound.buffer });
  if (!r.ok) throw Object.assign(new Error([(await r.json().catch(() => ({}))).detail].find(d => typeof d === "string") ?? "That didn't work"), { busy: r.status === 429 });
  return r.json();
}

async function start(way) {
  const mine = ++turn;
  if (!sending) kept = $("text").value.trim();
  open();
  how = way;
  pressed = performance.now();
  $("say").classList.add("listening");
  $("text").readOnly = true;
  does.began();
  hint();
  try { await talk.start(); }
  catch {
    if (mine === turn && how) { how = ""; does.ended(); open(); hint(); }
    return does.toast("I need the microphone for that. Allow it in the browser, or type instead.");
  }
  if (mine !== turn || !how) return void talk.stop();
  if (reading()) read(mine);
}

// Writes along. Each look is at everything said so far, so what it got wrong at first puts itself right
async function read(mine) {
  for (let missed = 0; mine === turn && how && missed < 3;) {
    await sleep(gap);
    const sound = await talk.soFar();
    if (!sound || sound.length < LEAST_S * RATE) continue;
    try {
      const { text } = await send("hearing", sound);
      if (mine === turn && how && text) fill(text.replace(/[.?!\u2026]+$/, ""));
    } catch (e) { if (!e.busy) missed++; }
  }
}

async function finish(check) {
  const mine = turn, words = kept ? $("text").value.slice(kept.length).trim() : $("text").value.trim();
  how = "";
  does.ended();
  $("say").classList.replace("listening", "working");
  $("text").placeholder = check ? "Writing down what you said" : "";
  const sound = await talk.stop();
  if (mine !== turn) return;
  if (!sound) { open(); hint(); return does.toast("I didn't hear anything. Hold it while you talk, or press it once and talk."); }
  try {
    if (check) {
      let heard;
      for (let i = 0; heard === undefined; i++) heard = await send("hearing", sound).catch(async e => { if (!e.busy || i > 8) throw e; await sleep(400); });
      if (mine !== turn) return;
      open(heard.text);
      if (!heard.text) does.toast("I didn't catch that");
      $("text").focus();
      $("text").setSelectionRange(1e4, 1e4);
    } else {
      sending = true;
      does.thinking();
      await send("listen", sound);
      if (mine === turn) heard();
    }
  } catch (e) {
    does.oops(e);
    if (mine === turn) open(words);  // what was understood of it, to send as it is or put right
  }
  hint();
}
/** The station has it, so the box is free again. */
export function heard() { if (sending) open(); }

function cancel() {
  how = "";
  turn++;
  talk.stop();
  does.ended();
  open();
  hint();
}
export const hint = () => { $("text").placeholder = how ? how === "free" ? "Listening. Press again when you're done" : "Listening. Let go when you're done" : does.hint(); };
export function press() { if (how === "free") finish(true); else if (!how) start("held"); }
export function release() {
  if (how !== "held") return;
  if (performance.now() - pressed < TAP_MS) { how = "free"; hint(); } else finish(checking());
}
/** Writing along takes some loading, so that is done while nobody is talking yet. */
export function prepare() { if (reading() && !document.body.classList.contains("demo")) fetch("/api/hearing", { method: "POST", headers: { "Content-Type": "application/octet-stream", ...does.pass() } }).catch(() => {}); }
/** Send was pressed while it was still listening. */
export const sendNow = () => finish(false);

export function setUp(given) {
  does = given;
  gap = does.far ? 1500 : 250;  // a friend's voice has to travel to the host's computer first
  const button = $("talkto");
  button.onpointerdown = e => { e.preventDefault(); button.setPointerCapture(e.pointerId); press(); };
  button.onpointerup = button.onpointercancel = release;
  button.onclick = e => { if (!e.detail) how ? finish(true) : start("free"); };  // from the keyboard, or a screen reader
  talk.onlimit = () => how && finish(how === "free" || checking());
  addEventListener("blur", () => how && finish(how === "free" || checking()));
  addEventListener("keydown", e => { if (e.key === "Escape" && how) { e.preventDefault(); e.stopPropagation(); cancel(); } }, true);
}
