// The page for people who listen along through the link. It plays what the station plays, and can send a request. There is nothing else it could do.

import { nameOf, nearest, wear } from "./colours.js";
import * as echo from "./echo.js";
import { Player } from "./player.js";
import { drawWave } from "./wave.js";
import * as words from "./words.js";

const $ = id => document.getElementById(id);
const player = new Player(), captions = new Map();
const PLAY = "M7 4v16l13-8z", STOP = "M6 6h12v12H6z";
let ws, snap = null, on = false, turning = false, cue = null, agreed = "", peaks = null, shown = "", retry = 1500, gone = false;

function connect() {
  ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onmessage = e => { retry = 1500; const m = JSON.parse(e.data); if (m.time) player.setSkew(m.time); events[m.kind]?.(m); };
  ws.onclose = () => { if (gone) return; label("Off air. Looking for the station", true); setTimeout(connect, retry * (.7 + Math.random() * .6)); retry = Math.min(retry * 2, 30000); };
}

const events = {
  snapshot: e => { snap = e; Object.assign(nearest, e.nearest); follow(); show(); },
  voice: e => { if (on) player.say(e); else speaking(e.host, e.text); },
  speech: e => { if (on) player.speech(e); },
  speech_end: e => player.speechEnd(e.id),
  caption: e => { captions.set(e.id, e.text); for (const old of [...captions.keys()].slice(0, -20)) captions.delete(old); if (!on || player.speaking?.id === e.id) speaking(e.host, e.text); },
  hush: () => player.hush(),
  full: () => { gone = true; label("Full house. Try again later", true); },
  ask: e => answer(e),
};

function answer({ state, words, seconds }) {
  $("answer").textContent = { waiting: `Sent: ${words}. You'll see here if it gets picked.`, coming: `Picked: ${words}. It comes on in a song or two.`, playing: `That's what's on already: ${words}.`, no: `Not this time: ${words}. Try another one.`,
    unclear: "That didn't sound like a music request. Try a genre, a mood, an instrument or something to sing about.", wait: `One at a time. You can send another in ${seconds}s.`, full: "There are enough requests from where you are. Try again later." }[state] ?? "";
  $("answer").classList.toggle("good", state === "coming" || state === "waiting");
}

// Bring the sound in line with the station
function follow() {
  if (!on || !snap) return;
  const { now, next, soon } = snap, ids = [now.track.id, now.join?.id, next?.track.id, next?.join?.id].filter(Boolean), jumped = cue !== null && cue !== now.cue;
  cue = now.cue;
  if (!jumped) player.keepOnly(ids);
  player.setPaused(snap.paused);
  const ready = jumped ? player.jump(now) : player.play(now), plan = next ? `${next.track.id} ${now.cue}` : "";
  if (next && agreed !== plan) { agreed = plan; ready.then(() => player.change(now.track, next)).catch(() => { agreed = ""; }); }
  ready.then(drawSong).catch(() => {});
  if (soon) player.load(soon).catch(() => {});  // a head start: their connection may be slow
  player.forgetExcept([...ids, soon?.id]);
}

const clock = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
function label(text, quiet) { $("count").lastChild.textContent = text; $("count").classList.toggle("quietly", !!quiet); }
async function drawSong() {
  const id = snap.now.track.id;
  if (on && !peaks) { const found = await player.peaks(id, 110).catch(() => null); if (snap.now.track.id === id) peaks = found; }
}

function show() {
  const t = snap.now.track;
  if (shown !== t.id) {
    shown = t.id;
    $("title").textContent = $("covertitle").textContent = t.title;
    document.title = `${t.title} · Feedback FM`;
    $("length").textContent = clock(t.seconds);
    $("about").textContent = `${t.blend.length ? t.blend.map(nameOf).join(" + ") : nameOf(t.genre)} · ${Math.round(t.bpm)} BPM · ${t.key}`;
    document.querySelector(".host").classList.toggle("wordless", !t.lines.length && !t.lyrics);
    $("expand").hidden = !t.lines.length && !t.lyrics;
    words.setSong(t);
    wear(t.genre, t.blend[1]);
    echo.wearMove(t.genre);
    echo.wearSong(t);
    peaks = null;
    drawSong();
  }
  label(snap.paused ? "On a break" : `Live · ${snap.listeners} listening`, snap.paused);
  const host = document.querySelector(".host");
  for (const mode of ["off", "muted"]) host.classList.toggle(`rj${mode}`, snap.rj === mode);
  if ($("faces").textContent !== snap.hosts.map(n => n[0]).join("")) $("faces").replaceChildren(...snap.hosts.map(n => Object.assign(document.createElement("span"), { className: `face ${n.toLowerCase()}`, textContent: n[0] })));
  if (!player.speaking) $("who").textContent = snap.hosts.join(" and ");
  document.body.classList.toggle("playing", on && !snap.paused);
}

function speaking(host, text) { if (host) $("who").textContent = host; if (text) $("rj").textContent = text; }
player.onspeak = line => {
  document.querySelector(".host").classList.toggle("live", !!line);
  document.querySelectorAll(".face").forEach(f => f.classList.toggle("speaking", f.classList.contains(line?.host.toLowerCase())));
  if (line) speaking(line.host, line.live ? captions.get(line.id) : line.text);
};

setInterval(() => {
  if (!snap) return;
  const { track, began, in_at } = snap.now, now = snap.paused ? snap.time : Date.now() / 1000 + player.skew, at = Math.min(track.seconds, in_at + Math.max(0, now - began));
  $("at").textContent = clock(at);
  drawWave($("wave"), peaks, at / track.seconds);
  words.follow(at);
  echo.follow(at);
}, 200);

// It's a radio: there is no pause, only on and off. Switched on again, it is wherever the station is by then
$("play").onclick = async () => {
  if (turning) return;
  turning = true;
  on = !on;
  document.querySelector(".host").classList.remove("off");
  $("playicon").setAttribute("d", on ? STOP : PLAY);
  $("play").ariaLabel = $("play").title = on ? "Stop" : "Listen";
  if (on) {
    if (!player.ctx) await player.switchOn();
    player.setVolume(+$("volume").value);
    agreed = "";
    follow();
  } else { player.hush(); player.setVolume(0); player.keepOnly([]); }
  if (snap) show();
  turning = false;
};
$("begin").onclick = e => { e.stopPropagation(); $("play").click(); };
$("volume").value = localStorage.volume ?? .9;
$("volume").oninput = e => { if (on) player.setVolume(+e.target.value); localStorage.volume = e.target.value; };
$("say").onsubmit = e => {
  e.preventDefault();
  const ask = $("text").value.trim();
  if (!ask || ws.readyState !== WebSocket.OPEN) return;
  ws.send(JSON.stringify({ ask }));
  $("text").value = "";
  $("answer").textContent = "Sending";
};
echo.start(player);
words.setUp(() => {});
connect();
