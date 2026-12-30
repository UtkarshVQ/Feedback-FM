// The page for people who listen along through the link. It plays what the station plays, and can send a request. There is nothing else it could do.

import { nameOf, nearest, tint, wear } from "./colours.js";
import * as echo from "./echo.js";
import * as media from "./media.js";
import { Player } from "./player.js";
import { setUp as setUpVolume, volume } from "./volume.js";
import { drawWave } from "./wave.js";
import * as words from "./words.js";

const $ = id => document.getElementById(id);
const player = new Player(), captions = new Map();
const PLAY = "M7 4v16l13-8z", STOP = "M6 6h12v12H6z";
let offered = false, ws, snap = null, on = false, turning = false, cue = null, agreed = "", peaks = null, shown = "", retry = 1500, gone = false;

function connect() {
  ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onmessage = e => { retry = 1500; const m = JSON.parse(e.data); if (m.time) player.setSkew(m.time); events[m.kind]?.(m); };
  offered = false;
  ws.onclose = () => { if (gone) return; label("Off air. Looking for the station", true); setTimeout(connect, retry * (.7 + Math.random() * .6)); retry = Math.min(retry * 2, 30000); };
}

const events = {
  snapshot: e => { snap = e; Object.assign(nearest, e.nearest); follow(); show(); entrance.arrive(); },
  voice: e => { if (on) player.say(e); else speaking(e.host, e.text); },
  speech: e => { if (on) player.speech(e); },
  speech_end: e => player.speechEnd(e.id),
  caption: e => { captions.set(e.id, e.text); for (const old of [...captions.keys()].slice(0, -20)) captions.delete(old); if (!on || player.speaking?.id === e.id) speaking(e.host, e.text); },
  hush: () => player.hush(),
  full: () => { gone = true; label("Full house. Try again later", true); },
  ask: e => answer(e),
};

function answer({ state, words, seconds }) {
  if (state === "name") { localStorage.removeItem("guest"); $("nameno").textContent = "That name is taken, or it won't do. Try another."; if (!$("naming").open) $("naming").showModal(); return; }
  $("answer").textContent = { waiting: `Sent: ${words}. You'll see here if it gets picked.`, coming: `Picked: ${words}. It comes on in a song or two.`, playing: `That's what's on already: ${words}.`, no: `Not this time: ${words}. Try another one.`,
    unclear: "That didn't sound like a music request. Try a genre, a mood, an instrument or something to sing about.", added: `${words} is in the queue.`, there: `${words} is in the queue already.`, on: `${words} is on right now.`, plenty: `You can have ${words} songs waiting. Take one out, or let one play first.`, wait: `One at a time. You can send another in ${seconds}s.`, full: "There are enough requests from where you are. Try again later." }[state] ?? "";
  $("answer").classList.toggle("good", ["coming", "waiting", "added"].includes(state));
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
    media.song(t, nameOf(t.genre));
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
  showShared();
}

// ---- listening together: everyone sees the queue, adds songs and can vote to skip ----

const make = (tag, props = {}, ...children) => { const e = Object.assign(document.createElement(tag), props); e.append(...children); return e; };
const send = what => { if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(what)); };
const icon = (label, path, action) => make("button", { className: "round", type: "button", title: label, ariaLabel: label, onclick: action, innerHTML: `<svg viewBox="0 0 24 24"><path d="${path}"/></svg>` });
const PLUS = "M11 5h2v6h6v2h-6v6h-2v-6H5v-2h6z", CROSS = "M6.4 5 5 6.4 10.6 12 5 17.6 6.4 19 12 13.4 17.6 19 19 17.6 13.4 12 19 6.4 17.6 5 12 10.6z";
let drawnQueue = "", drawnSongs = "";

function showShared() {
  const { together } = snap;
  document.body.classList.toggle("together", together);
  $("shared").hidden = $("tabs").hidden = $("skip").hidden = $("me").hidden = !together;
  if (!together) { openTab("air"); return; }
  $("me").firstChild.textContent = snap.you;
  $("me").ariaLabel = `You are ${snap.you}. Change your name`;
  $("count").title = `Here now: ${["the host", ...snap.names].join(", ")}`;
  label(snap.paused ? "On a break" : `Together · ${snap.listeners + 1} here`, snap.paused);
  $("skip").disabled = snap.skips.mine || snap.paused;
  $("skip").lastChild.textContent = snap.skips.have ? `Skip: ${snap.skips.have} of ${snap.skips.need}` : "Vote to skip";
  const coming = [...(snap.next ? [{ ...snap.next.track, agreed: true }] : []), ...snap.queue], key = JSON.stringify(coming.map(q => [q.id, q.by, q.mine, q.agreed]));
  if (key !== drawnQueue) {
    drawnQueue = key;
    $("queue").replaceChildren(...(coming.length ? coming.map(q => make("li", {}, tint(make("i", { className: "swatch" }), q.genre),
      make("p", {}, q.title, make("br"), make("small", { textContent: `${clock(q.seconds)} · ${q.agreed ? "Up next" : q.mine ? "You added this" : q.by ? `Added by ${q.by}` : nameOf(q.genre)}` })),
      ...(q.mine ? [icon(`Take ${q.title} out`, CROSS, () => send({ drop: q.id }))] : []))) : [make("li", {}, make("p", { className: "dim", textContent: "The next one is being made" }))]));
  }
  showSongs();
  if (!offered) {
    offered = true;
    if (localStorage.guest) send({ name: localStorage.guest }); else { $("name").value = ""; $("naming").showModal(); }
  }
}
function showSongs() {
  const find = $("findsong").value.trim().toLowerCase(), list = snap.songs.filter(x => !find || `${x.title} ${x.genre}`.toLowerCase().includes(find)), key = JSON.stringify([find, list.map(x => x.key + x.title)]);
  if (key === drawnSongs) return;
  drawnSongs = key;
  $("songs").replaceChildren(...(list.length ? list.map(x => make("li", {}, tint(make("i", { className: "swatch" }), x.genre), make("p", {}, x.title, make("br"), make("small", { textContent: nameOf(x.genre) })),
    icon(`Add ${x.title}`, PLUS, () => { send({ add: x.key }); }))) : [make("li", {}, make("p", { className: "dim", textContent: "Nothing by that name. Ask for it instead." }))]));
}
function openTab(name) {
  document.body.dataset.tab = name;
  document.querySelectorAll("#tabs button").forEach(b => { b.ariaCurrent = b.dataset.tab === name ? "page" : null; });
}
document.querySelectorAll("#tabs button").forEach(b => { b.onclick = () => openTab(b.dataset.tab); });
$("findsong").oninput = showSongs;
$("skip").onclick = () => send({ skip: true });
$("me").onclick = () => { $("name").value = snap.you; $("nameno").textContent = ""; $("naming").showModal(); };
$("later").onclick = () => $("naming").close();
$("naming").querySelector("form").onsubmit = () => { const name = $("name").value.trim(); if (name) { localStorage.guest = name; $("nameno").textContent = ""; send({ name }); } };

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
  media.at(at, track.seconds);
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
  media.playing(on);
  if (on) {
    if (!player.ctx) await player.switchOn();
    player.setVolume(volume());
    agreed = "";
    follow();
  } else { player.hush(); player.setVolume(0); player.keepOnly([]); }
  if (snap) show();
  turning = false;
};
$("begin").onclick = e => { e.stopPropagation(); $("play").click(); };
media.setUp({ play: () => on || $("play").click(), pause: () => on && $("play").click(), stop: () => on && $("play").click() });
setUpVolume(v => { if (on) player.setVolume(v); });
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

// The same link opens in the app. There, the address ends in #app and there's a way out; here, Windows is asked for the app once,
// and nothing happens if it isn't installed. (Firefox and other systems would complain, so they only get the button, or nothing.)
const inApp = location.hash === "#app", name = location.hostname.match(/^([a-z0-9-]+)\.trycloudflare\.com$/)?.[1];
$("leave").hidden = !inApp;
$("leave").onclick = () => history.back();
if (!inApp && name && /Windows/.test(navigator.userAgent)) {
  const openApp = () => { location.href = `feedbackfm://join/${name}`; };
  $("openapp").hidden = false;
  $("openapp").onclick = () => { if (on) $("play").click(); openApp(); };
  if (!/Firefox/.test(navigator.userAgent) && !sessionStorage.offered) { sessionStorage.offered = "yes"; setTimeout(openApp, 600); }
}
