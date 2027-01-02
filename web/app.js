import * as ask from "./ask.js";
import * as aside from "./aside.js";
import { nameOf, tint, wear } from "./colours.js";
import * as design from "./design.js";
import { dragging as sorting, grip, sortable } from "./drag.js";
import * as guest from "./guest.js";
import * as live from "./live.js";
import * as echo from "./echo.js";
import * as media from "./media.js";
import { Player } from "./player.js";
import { goOut } from "./hall.js";
import { away, still as calm } from "./motion.js";
import { keysOn, openSettings } from "./settings.js";
import * as speak from "./speak.js";
import { mute, setUp as setUpVolume, volume } from "./volume.js";
import { drawWave } from "./wave.js";
import * as stations from "./stations.js";
import * as words from "./words.js";

const $ = id => document.getElementById(id);
const player = new Player();
const { friend } = guest;
let ws, snap = null, on = false, greeted = false, waiting = false, agreed = "", cue = null, dragging = false, retry = 1000;
const small = matchMedia("(max-width: 899px)");
window.radio = player;  // handy in the browser's console

// ---- the station's side ----

function connect() {
  ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/${friend ? "friends" : "ws"}`);
  const mine = ws;
  setTimeout(() => { if (mine.readyState === WebSocket.CONNECTING) mine.close(); }, 12000);  // a phone can wait for minutes on a connection that got lost
  guest.reconnected();
  ws.onmessage = e => { retry = 1000; handle(JSON.parse(e.data)); };
  ws.onclose = () => { if (!snap) $("title").textContent = "Still connecting"; $("status").textContent = "Lost the station. Trying again..."; setTimeout(connect, retry); retry = Math.min(retry * 2, 10000); };
}

const events = {
  snapshot: e => { snap = e; echo.waiting(""); if (friend) guest.show(e); follow(); show(); inApp.finally(entrance.arrive); },
  voice: e => { if (!e.quick) answered(); if (on) player.say(e); },
  speech: e => { answered(); if (on) player.speech(e); },
  speech_end: e => player.speechEnd(e.id),
  caption: e => spoken(e),
  hush: () => { player.hush(); if (waiting) player.setThinking(answersAloud()); },
  paused: () => player.setPaused(true),
  resumed: () => player.setPaused(false),
  listener: e => { speak.heard(); entry(e); },
  understood: e => entry(e),
  tuned: e => entry({ id: e.time, text: "", ...e }),
  heard: e => { answered(); entry(e); },
  saved: e => toast(`Saved ${e.title}`),
  unsaved: e => toast(`${e.title} is off your saved songs`),
  liked: e => { if (e.liked !== null) toast(e.liked ? `Noted. More like ${e.title} will turn up` : `Noted. Less like ${e.title} from now on`); },
  renamed: e => toast(`Renamed to ${e.title}`),
  rj: e => { if (e.mode !== "on") player.hush(); },
  did: e => { if (e.by !== me()) toast(`${e.by || "The host"} ${e.what}`); },
  // For friends only
  ask: e => { if (e.state === "name") guest.nameTaken(); },
  moved: () => location.reload(),
  full: () => { $("status").textContent = "Full house. Try again later."; ws.onclose = null; },
};
const me = () => friend ? snap?.you : "";
const signature = by => by === me() ? "" : by || "The host";  // whose it was, if it wasn't theirs
function handle(e) {
  if (e.time) player.setSkew(e.time);
  events[e.kind]?.(e);
}

// Bring the sound in line with the station's latest word
function follow() {
  if (!on) return;
  const { now, next } = snap, ids = [now.track.id, now.join?.id, next?.track.id, next?.join?.id].filter(Boolean);
  const jumped = cue !== null && cue !== now.cue;
  cue = now.cue;
  if (!jumped) player.keepOnly(ids);
  player.setPaused(snap.paused);
  const ready = jumped ? player.jump(now) : player.play(now);
  const plan = next ? `${next.track.id} ${now.cue}` : "";
  if (next && agreed !== plan) {
    agreed = plan;
    ready.then(() => cue === now.cue && player.change(now.track, next)).catch(problem);  // unless they have skipped since
  }
  ready.then(drawSong).catch(problem);
  const upcoming = snap.queue[0];
  if (upcoming) player.load(upcoming).catch(() => {});
  player.forgetExcept([...ids, upcoming?.id]);
  if (!greeted && snap.rj === "on" && snap.hello.length) { greeted = true; snap.hello.forEach(v => player.say(v)); }
}
function problem(e) { toast(e.message); agreed = ""; }

// ---- drawing the page ----

const clock = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const make = (tag, props = {}, ...children) => { const e = Object.assign(document.createElement(tag), props); e.append(...children); return e; };
const drawn = {};
const EASE = "cubic-bezier(.22, .9, .24, 1)";
// A new song's name comes in from the side the music is going to
const rollIn = (...parts) => calm.matches || parts.forEach((e, i) => e.animate([{ opacity: 0, translate: "14px 0" }, { opacity: 1, translate: "0 0" }], { duration: 420, delay: i * 70, easing: EASE, fill: "backwards" }));
// Songs that move up or down in the list glide to their new place
const places = () => new Map([...$("queue").children].filter(li => li.dataset.key).map(li => [li.dataset.key, li.offsetTop]));
function glide(before) {
  if (calm.matches) return;
  for (const li of $("queue").children) {
    const moved = (before.get(li.dataset.key) ?? li.offsetTop) - li.offsetTop;
    if (moved) li.animate([{ translate: `0 ${moved}px` }, { translate: "0 0" }], { duration: 420, easing: EASE });
  }
}
// Redraw a part only when what it shows has changed, so nothing moves under the pointer
function redraw(id, key, build) {
  key = JSON.stringify(key);
  if (drawn[id] === key) return;
  drawn[id] = key;
  $(id).replaceChildren(...build());
}
const iconButton = (label, path, action, also = "") => make("button", { className: `round ${also}`, title: label, onclick: action, ariaLabel: label, innerHTML: `<svg viewBox="0 0 24 24"><path d="${path}"/></svg>` });
// A song's cover, which plays it
const cover = ({ title, genre }) => tint(make("button", { className: "swatch", title: `Play ${title} now`, ariaLabel: `Play ${title} now`, innerHTML: `<svg viewBox="0 0 24 24"><path d="${PLAY}"/></svg>`, onclick: () => { switchOn(); post("/api/play", { title }).catch(oops); } }), genre);
const CROSS = "M6.4 5 5 6.4 10.6 12 5 17.6 6.4 19 12 13.4 17.6 19 19 17.6 13.4 12 19 6.4 17.6 5 12 10.600z", PLAY = "M7 4v16l13-8z", PLUS = "M11 5h2v6h6v2h-6v6h-2v-6H5v-2h6z", DOTS = "M12 4a2 2 0 1 1 0 4 2 2 0 0 1 0-4zM12 10a2 2 0 1 1 0 4 2 2 0 0 1 0-4zM12 16a2 2 0 1 1 0 4 2 2 0 0 1 0-4z", PAUSE = "M6 4h4.500v16H6zM13.5 4H18v16h-4.500z";

function show() {
  const t = snap.now.track, s = snap.state;
  if (drawn.title !== t.id) {
    if (drawn.title) rollIn($("title"), $("about"));
    drawn.title = t.id;
    $("title").textContent = t.title;
    document.title = `${t.title} · Feedback FM`;
    media.song(t, nameOf(t.genre));
    $("seek").max = t.seconds;
    $("length").textContent = clock(t.seconds);
    document.querySelector(".host").classList.toggle("wordless", !t.lines.length && !t.lyrics);
    words.setSong(t);
    $("covertitle").textContent = t.title;
    $("expand").hidden = !t.lines.length && !t.lyrics;
    wear(t.genre, t.blend?.[1]);
    echo.wearMove(t.genre);
    echo.wearSong(t);
    peaks = null;
    drawSong();
  }
  $("about").textContent = `${t.blend?.length ? t.blend.map(nameOf).join(" + ") : nameOf(t.genre)} · ${Math.round(t.bpm)} BPM · ${t.key}`;
  $("band").textContent = t.band ? `The band on this song: ${t.band}` : "";
  document.querySelectorAll("[data-like]").forEach(b => { b.ariaPressed = String(t.liked === (b.dataset.like === "yes")); });
  $("title").textContent = t.title;
  $("save").classList.toggle("on", t.saved);
  $("save").lastChild.textContent = t.saved ? "Saved" : "Save song";
  $("save").ariaLabel = $("save").title = t.saved ? friend ? "Saved" : "Saved: rename, download or delete it" : "Save song";
  $("ready").hidden = !snap.ready || !on;
  if (snap.ready) $("ready").children[1].textContent = `${snap.ready.title} is ready`;
  $("twotakes").checked = !!snap.two_takes;
  showPlay();
  if (document.activeElement !== $("crossfade") && snap.crossfade_s) $("crossfade").value = snap.crossfade_s;
  showFade();
  showHosts();
  showQueue();
  showStation(s);
  live.show(snap.broadcast);
  showCompany();
  $("undo").disabled = !snap.can_undo;
  $("keep").classList.toggle("on", snap.holding);
  showStatus();
  if (friend) return;
  const m = snap.metrics;
  $("livenote").textContent = snap.live ? "The RJs are speaking live." : snap.gemini === false ? NO_KEY : "The live voice isn't available right now, so the RJs are using the voices on this computer.";
  redraw("numbers", m, () => Object.entries({
    "RJ starts to answer after": secs(m.rj_voice_s), "Changes are heard after": secs(m.change_audible_s), "Making a song takes": secs(m.making_s), "Songs played": m.songs_played,
    "From the shelf": m.saved_played, "Silence so far": secs(m.dead_air_s), "Things that went wrong": m.failures, "Songs rejected": m.rejected,
  }).flatMap(([k, v]) => [make("dt", { textContent: k }), make("dd", { textContent: v })]));
  const { likes, dislikes, ratings } = snap.taste;
  $("taste").textContent = !ratings ? "Nothing yet. Use the thumbs next to the play button, and songs lean your way." :
    [likes.length && `Likes ${likes.join(", ")}.`, dislikes.length && `Doesn't like ${dislikes.join(", ")}.`].filter(Boolean).join(" ") || `${ratings} ${ratings === 1 ? "thumb" : "thumbs"} so far, and no clear pattern yet.`;
  $("forget").hidden = !ratings;
}
// Who else is here, when everybody shares the controls
function showCompany() {
  const others = friend ? ["the host", ...snap.names.filter(n => n !== snap.you)] : [];
  $("here").hidden = !friend;
  $("here").lastChild.textContent = `${others.length + 1} here`;
  $("here").title = `Here with you: ${others.join(", ")}`;
  document.body.classList.toggle("company", friend || !!snap.broadcast?.listeners && snap.broadcast.kind === "together" && snap.broadcast.share);
}
const NO_KEY = "There is no Gemini key, so the RJ understands simple requests only and there are few lyrics. Add a free one to the .env file, and start the radio again.";
const secs = v => v == null ? "not known yet" : `${v}s`;

function showPlay() {
  const going = on && !snap?.paused;
  $("playicon").setAttribute("d", going ? PAUSE : PLAY);
  document.body.classList.toggle("playing", going);
  $("play").ariaLabel = $("play").title = going ? "Pause" : "Play";
  media.playing(going);
}

function showStatus() {
  const late = due && due.at - Date.now() / 1000;
  $("status").textContent = !snap.music_ready ? "The band is setting up. Saved songs till then."
    : snap.paused && on ? snap.recording ? "Paused" : "Paused. Still making songs."
    : snap.ready ? "Your change is ready, and plays next" : snap.awaited && due ? (due.after && late < 5 ? "Your change comes with the next song" : late > 5 ? `Your change arrives in about ${Math.round(late / 5) * 5}s` : "Your change arrives any moment")
    : snap.next ? `Next: ${snap.next.track.title}` : "";
}

function showFade() {
  const going = snap.crossfade_s > 0;
  $("fadeon").ariaChecked = String(going);
  $("crossfade").disabled = !going;
  $("fadefor").textContent = going ? `${$("crossfade").value}s` : "Off";
}

function showHosts() {
  const names = snap.hosts.map(h => h.name);
  const together = names.join(small.matches ? " & " : " and ");
  $("onair").replaceChildren(...(snap.rj === "off" ? ["No RJ"] : [together, make("span", { className: "wide", textContent: snap.rj === "on" ? " on air" : ", in writing" })]));
  for (const mode of ["off", "muted"]) document.querySelector(".host").classList.toggle(`rj${mode}`, snap.rj === mode);
  document.querySelectorAll("[data-rj]").forEach(b => { b.ariaChecked = b.dataset.rj === snap.rj; });
  speak.hint();
  $("cast").classList.toggle("quietly", snap.rj !== "on");
  $("rjnote").textContent = { on: "Talks between songs and answers out loud.", muted: "Answers in writing. Nobody talks over the music.", off: "Nobody answers. Ask for something and the station just changes." }[snap.rj] + (snap.gemini === false ? ` ${NO_KEY}` : "");
  redraw("faces", names, () => names.map(n => make("span", { className: `face ${n.toLowerCase()}`, textContent: n[0] })));
  const chosen = names.length > 1 ? "both" : names[0].toLowerCase();
  document.querySelectorAll("button[data-host]").forEach(b => { b.ariaChecked = b.dataset.host === chosen; });
  $("whotitle").hidden = document.querySelector("#hosts .switch[aria-label=\"Who's on air\"]").hidden = snap.rj === "off";
  document.querySelector("#hosts").classList.toggle("duo", names.length > 1 && snap.rj !== "off");
  redraw("casting", [snap.hosts, snap.rj], () => snap.rj === "off" ? [] : snap.hosts.map(h => {
    const key = h.name.toLowerCase();
    const group = (label, className, role, ...buttons) => [make("h4", { textContent: label }), make("div", { className, role, ariaLabel: `${h.name}'s ${label.toLowerCase()}` }, ...buttons)];
    return make("section", { className: "rj", ariaLabel: h.name }, make("h3", { textContent: h.name }),
      ...group("Manner", "switch", "radiogroup", ...["dry", "lively"].map(style => make("button", { textContent: style === "dry" ? "Dry" : "Lively", ariaChecked: h.style === style, role: "radio",
        onclick: () => post("/api/hosts", { names: snap.hosts.map(x => x.name.toLowerCase()), styles: { [key]: style } }).catch(oops) }))),
      ...(snap.rj === "muted" ? [] : [
        ...group("Voice", "switch", "radiogroup", ...snap.voices[key].map(v => make("button", { textContent: v.about, ariaChecked: v.id === h.tone, role: "radio", onclick: () => recast(key, { tone: v.id }, v.samples[h.accent]) }))),
        ...group("Accent", "chips", "group", ...Object.entries(snap.accents).map(([id, name]) => make("button", { textContent: name, ariaPressed: String(id === h.accent),
          onclick: () => recast(key, { accent: id }, snap.voices[key].find(v => v.id === h.tone).samples[id]) })))]));
  }));
}
const demo = new Audio();
demo.onended = demo.onpause = () => player.setVolume(volume());
function recast(host, change, voice) { post("/api/voice", { host, ...change }).then(() => sample(voice), oops); }  // and hear them say something
function sample(id) { demo.src = `/assets/voice/${id}`; demo.volume = volume(); player.setVolume(.08); demo.play(); }

const known = new Set();  // songs already on the list, so only new ones slide in
function showQueue() {
  if (sorting()) return;  // not under their finger
  const before = places(), coming = [...(snap.next ? [{ ...snap.next.track, agreed: true }] : []), ...snap.queue];
  redraw("queue", [coming.map(q => [q.id, q.title, q.requested, q.by, q.agreed]), snap.making], () => {
    const rows = coming.map(q => row(q, make("li", { className: known.has(q.id) ? "" : "fresh" }, ...(q.agreed ? [] : [grip(q.title)]), q.agreed ? tint(make("i", { className: "swatch" }), q.genre) : cover(q),
      make("p", {}, q.title, make("br"), make("small", { textContent: `${clock(q.seconds)} · ${q.agreed ? "Up next" : !q.requested ? nameOf(q.genre) : signature(q.by) ? `Added by ${q.by || "the host"}` : "You added this"}` })),
      ...(q.agreed ? [] : [iconButton(`Remove ${q.title}`, CROSS, () => post("/api/remove", { track_id: q.id }).catch(oops))]))));
    coming.forEach(q => known.add(q.id));
    if (snap.making) rows.push(make("li", { className: "making" }, make("i", { className: "swatch" }), make("p", {}, snap.making, make("br"), make("small", { textContent: "Being made" }))));
    return rows.length ? rows : [make("li", { className: "making dim" }, make("p", { textContent: "Writing the next one" }))];
  });
  glide(before);
  $("clearqueue").hidden = !snap.queue.some(q => q.requested) || document.body.classList.contains("demo");
  $("savedcount").textContent = snap.saved.length || "";
  const find = $("findsaved").value.trim().toLowerCase(), kept = snap.saved.filter(x => !find || `${x.title} ${nameOf(x.genre)}`.toLowerCase().includes(find));
  $("findsaved").hidden = snap.saved.length < 8;
  redraw("saved", [find, kept.map(x => [x.title, x.kept])], () => !kept.length ? [make("li", {}, make("p", { className: "dim", textContent: find ? "Nothing by that name. Ask the RJ for it instead" : "Press the heart to keep a song" }))] : kept.map(x => make("li", {}, cover(x), make("p", {}, x.title, make("br"), make("small", { textContent: nameOf(x.genre) })),
    iconButton(`Add ${x.title} to the queue`, PLUS, () => add(x.title), "add-song"),
    iconButton(`More for ${x.title}`, DOTS, e => songMenu(e.currentTarget, x)))));
  const pair = snap.queue.find(q => q.other);
  redraw("versions", pair?.id ?? "", () => !pair ? [] : [make("div", {}, make("p", { textContent: `Two takes of ${pair.title}. Which should play?` }),
    ...[["a", pair.url], ["b", pair.other.url]].map(([choice, url]) => {
      const audio = make("audio", { controls: true, preload: "none", src: url });
      audio.onplay = () => { player.setVolume(.08); document.querySelectorAll("audio").forEach(a => a !== audio && a.pause()); };
      audio.onpause = () => player.setVolume(volume());
      return make("div", { className: "version" }, audio, make("button", { textContent: "Pick this", onclick: () => { audio.pause(); post("/api/rate", { track_id: pair.id, choice }).then(() => toast("Noted"), oops); } }));
    }))]);
}

$("findsaved").oninput = showQueue;
const row = (q, li) => { li.dataset.key = q.id; if (!q.agreed) li.dataset.id = q.id; return li; };
const add = (title, first = false) => post("/api/queue", { title, first }).then(() => toast(first ? `${title} plays next` : `${title} is in the queue`), oops);
sortable($("queue"), async (ids, focus) => {
  if (ids) await post("/api/order", { ids }).catch(oops);
  if (snap) { delete drawn.queue; showQueue(); }
  if (focus) setTimeout(() => $("queue").querySelector(`[data-id="${CSS.escape(focus)}"] .grip`)?.focus(), 80);
});
$("clearqueue").onclick = () => post("/api/queue/clear").catch(oops);

// The song that's playing, by the name it was saved under: one of ours can have the same title
const asSaved = t => snap.saved.find(x => x.title === (t.kept ?? t.title)) ?? { title: t.kept ?? t.title, kept: !!t.kept };
// Everything else that can be done with a song. The button that opened it closes it again: pressing it already closes the menu, as
// pressing anywhere else does, so what counts is what was open before the press
let menuOf = "", menuWas = "";
for (const press of ["pointerdown", "keydown"]) addEventListener(press, () => { menuWas = $("songmenu").matches(":popover-open") ? menuOf : ""; }, true);
function songMenu(button, { title, kept }) {
  const key = `${button.id} ${title}`;
  if (menuWas === key) { menuWas = ""; $("songmenu").hidePopover(); return; }
  menuOf = key;
  const menu = $("songmenu"), done = act => () => { menu.hidePopover(); act(); };
  $("menutitle").textContent = title;
  $("menuqueue").hidden = $("menunext").hidden = title === (snap.now.track.kept ?? snap.now.track.title);
  $("menurename").hidden = $("menudelete").hidden = !kept;
  $("menuqueue").onclick = done(() => add(title));
  $("menunext").onclick = done(() => add(title, true));
  $("menualike").onclick = done(() => post("/api/alike", { title }).then(() => toast(`The next songs take after ${title}`), oops));
  $("menudownload").href = guest.signed(`/api/download?title=${encodeURIComponent(title)}`);
  $("menudownload").download = `${title.replace(/[<>:"/\\|?*]/g, " ").replace(/\s+/g, " ").trim()}.mp3`;
  $("menudownload").onclick = () => { menu.hidePopover(); toast("Getting the file ready"); };
  $("menurename").onclick = done(async () => { const name = await ask.name("A new name for this song", title, "Rename"); if (name && name !== title) post("/api/rename", { title, new: name }).catch(oops); });
  $("menudelete").onclick = done(async () => await ask.sure(`Delete ${title} from your saved songs?`, "Delete") && post("/api/unsave", { title }).catch(oops));
  menu.showPopover();
  const b = button.getBoundingClientRect(), m = menu.getBoundingClientRect();
  menu.style.left = `${Math.max(8, Math.min(innerWidth - m.width - 8, b.right - m.width))}px`;
  menu.style.top = `${b.bottom + m.height + 12 < innerHeight ? b.bottom + 4 : Math.max(8, b.top - m.height - 4)}px`;
}

function showStation(s) {
  document.querySelectorAll("[data-kind]").forEach(b => { b.ariaChecked = b.dataset.kind === s.station_type; });
  $("clean").checked = s.clean_mode;
  redraw("topics", s.topics, () => s.topics.map(t => make("button", { textContent: `${t}  ×`, ariaLabel: `Stop singing about ${t}`, onclick: () => tune({ remove_topics: [t] }) })));
  $("topic").placeholder = s.topics.length ? "Something else" : "A wedding you were late for";
  $("station").textContent = stations.title(s);
  const list = s.blend?.length ? [`${s.blend.map(([g, share]) => `${Math.round(share * 100)}% ${nameOf(g)}`).join(", ")}: ${s.bpm} BPM in ${s.key}`] : s.genre === "for you" ? ["A bit of everything, leaning towards what you like", ...(s.bpm !== 116 ? [`About ${s.bpm} BPM`] : [])] : [`${s.name ? `${nameOf(s.genre)}, ` : ""}${s.bpm} BPM in ${s.key}`];
  if (s.moods.length) list.push(`Mood: ${s.moods.join(", ")}`);
  if (s.instruments.length) list.push(`Playing: ${s.instruments.join(", ")}`);
  if (s.lead) list.push(`In front: ${s.lead}`);
  if (s.singer !== "any" && s.station_type !== "instrumental") list.push(`Sung by ${{ woman: "a woman", man: "a man", duet: "a man and a woman", choir: "a choir", rap: "a rapper" }[s.singer]}`);
  if (s.language && s.station_type !== "instrumental") list.push(`Sung in ${s.language}`);
  if (s.sound) list.push(s.sound);
  if (s.lyric_style.length) list.push(`Lyrics: ${s.lyric_style.join(", ")}`);
  if (s.exclusions.length) list.push(`Never: ${s.exclusions.join(", ")}`);
  $("sound").textContent = list.join(". ") + ".";
  const { revision, ...mine } = s, saved = snap.stations.find(x => x.name === s.name);
  $("edited").hidden = !saved || JSON.stringify(saved) === JSON.stringify(mine);
  $("opendesign").textContent = saved ? "Edit station" : "Fine-tune";
  stations.show(s, snap.stations);
}

// The song as a row of bars. Quiet and even until it has loaded.
let peaks = null;
async function drawSong() {
  const id = snap.now.track.id;
  if (on && !peaks) { const found = await player.peaks(id, 110).catch(() => null); if (snap.now.track.id === id) peaks = found; }
}
setInterval(() => {
  if (!snap) return;
  const { track, began, in_at } = snap.now, now = (snap.paused ? snap.time : Date.now() / 1000 + player.skew);
  const at = Math.min(track.seconds, in_at + Math.max(0, now - began));
  if (!dragging) { $("seek").value = at; $("at").textContent = clock(at); }
  drawWave($("wave"), peaks, (dragging ? +$("seek").value : at) / track.seconds);
  media.at(at, track.seconds);
  words.follow(at);
  echo.follow(at);
  showStatus();
}, 200);

// ---- the conversation ----

const entries = new Map();
let due = null;  // when the last change asked for should be heard
// An answer belongs in the conversation, so it isn't shown a second time below it
const inTalk = line => line.live ? entries.has(line.id.split("_")[0]) : [...entries.values()].slice(-3).some(e => e.lines?.some(l => l.host === line.host && l.text.includes(line.text)));
player.onspeak = line => {
  document.querySelector(".host").classList.toggle("live", !!line);
  document.querySelectorAll(".face").forEach(f => f.classList.toggle("speaking", f.classList.contains(line?.host.toLowerCase())));
  if (!line) aside.fade();
  else if (inTalk(line)) aside.hide();
  else aside.show(line.host, line.text);
};

// Whoever is speaking has a ring that moves with their voice
let swing = 0;
(function sway() {
  const level = away() ? 0 : player.voiceLevel();
  if (level > 0 || swing > .002) {
    swing += (level - swing) * (level > swing ? .3 : .08);
    $("faces").style.setProperty("--voice", swing.toFixed(3));
  }
  requestAnimationFrame(sway);
})();

function entry({ id, text, lines = [], changes = [], notes = [], arrives, by = "" }) {
  const whose = document.body.classList.contains("company") || by ? signature(by) : "";
  let e = entries.get(id);
  if (!e) {  // if the live voice gave up halfway, the same message comes again by another route
    e = [...entries.values()].find(x => text && x.text === text && !x.answered) ?? { li: make("li") };
    entries.set(id, e);
    if (!e.li.isConnected) $("talk").append(e.li);
    while ($("talk").children.length > 40) $("talk").firstChild.remove();
  }
  e.text = text || e.text;
  e.answered ||= !!lines.length;
  if (lines.length) e.lines = lines;
  if (arrives) due = { at: Date.now() / 1000 + arrives.in_s, after: arrives.after_this };
  const whole = changes.find(c => c.startsWith("station: "));  // a station of their own: they know what is in it
  const chips = [...(whole ? [whole] : changes).map(c => make("span", { textContent: c })), ...notes.filter(n => !lines.some(l => l.text.includes(n))).map(n => make("span", { className: "no", textContent: n }))];
  if (arrives) chips.push(make("span", { className: "when", textContent: arrives.after_this ? "from the next song" : arrives.another_first ? `one song first, then this (about ${arrives.in_s}s)` : `in about ${arrives.in_s}s` }));
  e.li.classList.toggle("theirs", !!whose);
  e.li.replaceChildren(...(e.text ? [make("p", { className: "you" }, ...(whose ? [make("b", { textContent: whose })] : []), e.text)] : [make("p", { className: "dim", textContent: `${whose || "You"} changed the station` })]),
    ...(e.lines ? e.lines.map(bubble) : [...e.live?.values() ?? []].map(l => l.p)), ...(chips.length ? [make("div", { className: "took" }, ...chips)] : []));
  $("talk").scrollTop = $("talk").scrollHeight;
}
const bubble = l => make("p", { className: "line" }, make("b", { textContent: l.host }), l.text);
// The live voice's words, as they come. The id is that of the message it answers, and whose turn it is
function spoken({ id, host, text }) {
  const e = entries.get(id.split("_")[0]);
  if (!e || e.lines) return;
  const now = bubble({ host, text }), last = (e.live ??= new Map()).get(id);
  if (last?.p.isConnected) last.p.replaceWith(now);
  else { const before = [...e.li.querySelectorAll(".line")].at(-1) ?? e.li.firstChild; before ? before.after(now) : e.li.append(now); }
  e.live.set(id, { host, text, p: now });
  $("talk").scrollTop = $("talk").scrollHeight;
}

let toastTimer;
function toast(text) { $("toast").textContent = text; $("toast").classList.add("up"); clearTimeout(toastTimer); toastTimer = setTimeout(() => $("toast").classList.remove("up"), 3500); }
const oops = e => { answered(); toast(e.message); };

async function post(url, body) {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json", ...guest.pass() }, body: JSON.stringify(body ?? {}) });
  if (!r.ok) throw new Error([(await r.json().catch(() => ({}))).detail].find(d => typeof d === "string") ?? "That didn't work");
  return r.json();
}
const tune = changes => post("/api/tune", changes).catch(oops);

// With the RJ off or only writing there is nothing to listen for, so the music stays up
const answersAloud = () => snap?.rj === "on";
function thinking() { waiting = true; $("talkto").classList.add("thinking"); player.setThinking(answersAloud()); }
function answered() { if (!waiting) return; waiting = false; $("talkto").classList.remove("thinking"); player.setThinking(false); }
function say(text) { player.hush(); thinking(); return post("/api/say", { text }).catch(oops); }

// ---- talking ----

speak.setUp({ far: friend, pass: guest.pass, toast, oops, thinking,
  hint: () => document.body.classList.contains("demo") ? "Try one of the suggestions" : small.matches ? "Slower, more sax..." : "Ask for anything, or hold T and say it",
  began: () => { answered(); player.hush(); player.setListening(true); post("/api/talking").catch(() => {}); $("talkto").classList.add("live"); },
  ended: () => { player.setListening(false); $("talkto").classList.remove("live"); } });

// ---- the buttons ----

const offHere = () => { player.stop(); player.setVolume(0); on = false; showPlay(); };
player.onelsewhere = () => { if (on) { offHere(); toast("Playing in your other tab now"); } };

// Browsers only allow sound after a click, so the first press of any of these switches the radio on
async function switchOn() {
  if (on) return false;
  on = true;
  agreed = "";
  document.querySelector(".host").classList.remove("off");
  await player.switchOn();
  player.setVolume(volume());
  if (snap) { follow(); showPlay(); }
  speak.prepare();
  return true;
}
$("play").onclick = async () => {
  const first = await switchOn();
  if (snap?.paused) post("/api/resume").catch(oops);
  else if (!first) post("/api/pause").then(() => friend ? toast("Paused for everybody. To silence only this device, turn its volume down") : snap?.broadcast?.listeners && toast("Paused for everyone listening, Discord too. To silence only this computer, turn the volume down"), oops);
};
document.querySelectorAll("[data-like]").forEach(b => { b.onclick = () => {
  const yes = b.dataset.like === "yes", { id, liked } = snap.now.track;
  post("/api/like", { track_id: id, liked: liked === yes ? null : yes }).catch(oops);
}; });
$("forget").onclick = async () => await ask.sure("Forget everything the thumbs have taught it?", "Forget it") && post("/api/taste/forget").catch(oops);

// ---- the shape of the page ----

// On a phone the page is one screen with three tabs, and the less used sliders move into the settings
function fit() { $("collection").open = !small.matches; (small.matches ? $("levelslot") : $("player")).append($("levels")); }
small.onchange = fit;
fit();
function openTab(name) {
  document.body.dataset.tab = name;
  document.querySelectorAll("#tabs button").forEach(b => { b.ariaCurrent = b.dataset.tab === name ? "page" : null; });
  if (name === "air") $("talk").scrollTop = $("talk").scrollHeight;
}
document.querySelectorAll("#tabs button").forEach(b => { b.onclick = () => openTab(b.dataset.tab); });
openTab("air");

$("begin").onclick = e => { e.stopPropagation(); $("play").click(); };
echo.start(player);
stations.setUp({ post, tune: async change => { await switchOn(); return tune(change); }, pick: name => { switchOn(); post("/api/station", { name }).catch(oops); }, toast }).then(() => { if (snap) show(); });
words.setUp(position => post("/api/seek", { track_id: snap.now.track.id, position }).catch(oops));
design.setUp({ post, toast, switchOn });
live.setUp({ post, toast });
$("opendesign").onclick = () => design.openDesign(snap.state, snap.stations);
$("newstation").onclick = () => design.openDesign({ ...snap.state, name: snap.state.name || snap.state.genre === "for you" ? "" : stations.title(snap.state) }, snap.stations);
$("keepedits").onclick = () => post("/api/design", { ...snap.state, save: true }).then(() => toast(`Saved ${snap.state.name}`), oops);
const seekTo = position => post("/api/seek", { track_id: snap.now.track.id, position: Math.max(0, Math.min(snap.now.track.seconds - 1, position)) }).catch(oops);
$("skip").onclick = async () => { await switchOn(); post("/api/next").catch(oops); };
$("previous").onclick = async () => { await switchOn(); post("/api/previous").catch(oops); };
$("seek").oninput = e => { dragging = true; $("at").textContent = clock(+e.target.value); };
$("seek").onchange = e => post("/api/seek", { track_id: snap.now.track.id, position: +e.target.value }).catch(oops).finally(() => { dragging = false; });
$("crossfade").oninput = showFade;
const setFade = seconds => { if (seconds) localStorage.fade = seconds; snap.crossfade_s = seconds; if (seconds) $("crossfade").value = seconds; showFade(); post("/api/crossfade", { seconds }).catch(oops); };
$("crossfade").onchange = e => { e.target.blur(); setFade(+e.target.value); };
$("fadeon").onclick = () => setFade(snap.crossfade_s > 0 ? 0 : Math.min(12, Math.max(1, +localStorage.fade || 4)));  // on again: as long as it was
$("save").onclick = e => {
  const t = snap.now.track;
  t.saved && !document.body.classList.contains("demo") ? songMenu(e.currentTarget, asSaved(t)) : post("/api/save", { track_id: t.id }).catch(oops);
};
$("more").onclick = e => { const t = snap.now.track; songMenu(e.currentTarget, asSaved(t)); };
$("ready").onclick = e => { e.stopPropagation(); post("/api/play", { title: snap.ready.title }).catch(oops); };
$("twotakes").onchange = e => post("/api/calibrate", { two_takes: e.target.checked }).catch(oops);
const playing = () => on && !snap?.paused;
media.setUp({ play: () => playing() || $("play").click(), pause: () => playing() && $("play").click(), nexttrack: () => $("skip").click(), previoustrack: () => $("previous").click(), seekto: e => seekTo(e.seekTime) });

// Single keys, for when nothing is being typed or chosen
const KEYS = {
  k: () => $("play").click(), n: () => $("skip").click(), p: () => $("previous").click(), m: mute,
  l: () => document.querySelector("[data-like=yes]").click(), s: () => snap.now.track.saved || $("save").click(),
  arrowleft: () => on && seekTo(+$("seek").value - 10), arrowright: () => on && seekTo(+$("seek").value + 10),
  "/": () => { if (small.matches) openTab("air"); $("text").focus(); }, "?": () => openSettings("keys"),
};
const WRITING = "input:not([type=range], [type=checkbox]), textarea, select, audio, [popover], dialog", PRESSABLE = "button, a, summary, input[type=checkbox]";
const busy = (e, where) => !snap || e.ctrlKey || e.altKey || e.metaKey || e.target.closest?.(where) || document.querySelector("dialog[open]");
addEventListener("keydown", e => {
  const key = e.key.toLowerCase(), act = KEYS[key];
  if (key === "t" && keysOn() && !document.body.classList.contains("demo") && !busy(e, WRITING)) { e.preventDefault(); if (!e.repeat) speak.press(); return; }
  if (!act || !keysOn() || e.repeat || busy(e, `input${key.startsWith("arrow") ? "" : ":not([type=range])"}, textarea, select, audio, [popover], dialog`)) return;
  e.preventDefault();
  act();
});
addEventListener("keyup", e => { if (e.key.toLowerCase() === "t") speak.release(); });
// The space bar plays and pauses, as it does everywhere. A button that was reached with the keyboard is pressed by it, but one that was clicked isn't pressed again
let clicked = false, spaced = false;
addEventListener("pointerdown", () => { clicked = true; }, true);
addEventListener("keydown", e => {
  if (e.key === "Tab") clicked = false;
  if (e.code !== "Space" || busy(e, WRITING) || !clicked && e.target.closest?.(PRESSABLE)) return;
  e.preventDefault();
  spaced = true;
  if (!e.repeat) $("play").click();
}, true);
addEventListener("keyup", e => { if (e.code === "Space" && spaced) { spaced = false; e.preventDefault(); } }, true);
$("shortcuts").onclick = () => { $("guide").hidePopover(); openSettings("keys"); };
$("castmore").onclick = () => { $("settings").hidePopover(); $("hosts").showPopover(); };
setUpVolume(v => player.setVolume(v));
$("say").onsubmit = e => { e.preventDefault(); if (speak.talking()) return speak.sendNow(); if ($("text").readOnly) return; const text = $("text").value.trim(); if (text) { say(text); $("text").value = ""; } };
$("addtopic").onsubmit = e => { e.preventDefault(); const text = $("topic").value.trim(); if (text) { tune({ add_topics: [text] }); $("topic").value = ""; } };
$("clean").onchange = e => tune({ clean_mode: e.target.checked });
document.querySelectorAll("[data-say]").forEach(b => { b.onclick = () => say(b.dataset.say); });
document.querySelectorAll("[data-kind]").forEach(b => { b.onclick = () => tune({ station_type: b.dataset.kind }); });
document.querySelectorAll("[data-rj]").forEach(b => { b.onclick = () => post("/api/rj", { mode: b.dataset.rj }).catch(oops); });
document.querySelectorAll("button[data-host]").forEach(b => { b.onclick = () => post("/api/hosts", { names: b.dataset.host === "both" ? ["rakim", "luna"] : [b.dataset.host] }).catch(oops); });

// In the app there is a way back to its first page. What was playing plays on behind the door; a station nobody hears waits
if (friend) guest.setUp({ send: what => { if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(what)); }, quiet: offHere, fade: s => player.fade(s) });
const inApp = friend ? Promise.resolve() : fetch("/api/app").then(r => r.ok ? r.json() : {}).then(({ home }) => {
  if (!home) return;
  $("home").hidden = $("appsettings").hidden = false;
  const rest = async () => { if (snap && !snap.paused && !snap.broadcast?.listeners) await post("/api/pause").catch(() => {}); };
  const out = part => {
    if (!on) rest();
    $("settings").hidePopover();
    goOut({ home, part, room: "mine", player, volume, leaving: rest, toggle: () => $("play").click(), playing: () => on && snap ? { title: snap.now.track.title, paused: !!snap.paused } : {} });
  };
  $("home").onclick = () => out("");
  live.withBot(() => { $("broadcast").hidePopover(); out("discord"); });
  $("appsettings").onclick = () => out("settings");
}, () => {});

connect();
