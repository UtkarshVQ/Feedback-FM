import * as design from "./design.js";
import { Player } from "./player.js";
import { Talk } from "./talk.js";
import * as words from "./words.js";

const $ = id => document.getElementById(id);
const player = new Player(), talk = new Talk();
let snap = null, on = false, greeted = false, holding = false, waiting = false, agreed = "", cue = null, dragging = false, retry = 1000;
window.radio = player;  // handy in the browser's console

// ---- the station's side ----

function connect() {
  const ws = new WebSocket(`ws://${location.host}/ws`);
  ws.onmessage = e => { retry = 1000; handle(JSON.parse(e.data)); };
  ws.onclose = () => { $("status").textContent = "Lost the station. Trying again..."; setTimeout(connect, retry); retry = Math.min(retry * 2, 10000); };
}

const events = {
  snapshot: e => { snap = e; follow(); show(); },
  voice: e => { if (!e.quick) answered(); player.say(e); },
  speech: e => { answered(); player.speech(e); },
  speech_end: e => player.speechEnd(e.id),
  caption: e => { captions.set(e.id, e.text); if (player.speaking?.id === e.id || !on) speaking(e.host, e.text); },
  hush: () => { player.hush(); if (waiting) player.setThinking(answersAloud()); },
  paused: () => player.setPaused(true),
  resumed: () => player.setPaused(false),
  listener: e => entry(e),
  understood: e => entry(e),
  tuned: e => entry({ id: e.time, text: "", ...e }),
  heard: e => { answered(); entry(e); if (!on) speaking(e.lines.at(-1)?.host, said(e.lines)); },
  saved: e => toast(`Saved ${e.title}`),
  liked: e => { if (e.liked !== null) toast(e.liked ? `Noted. More like ${e.title} will turn up` : `Noted. Less like ${e.title} from now on`); },
  rj: e => { if (e.mode !== "on") player.hush(); },
};
function handle(e) {
  player.setSkew(e.time);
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
    ready.then(() => player.change(now.track, next)).catch(problem);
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
// Redraw a part only when what it shows has changed, so nothing moves under the pointer
function redraw(id, key, build) {
  key = JSON.stringify(key);
  if (drawn[id] === key) return;
  drawn[id] = key;
  $(id).replaceChildren(...build());
}
const iconButton = (label, path, action) => make("button", { className: "round", title: label, onclick: action, ariaLabel: label, innerHTML: `<svg viewBox="0 0 24 24"><path d="${path}"/></svg>` });
const CROSS = "M6.4 5 5 6.4 10.6 12 5 17.6 6.4 19 12 13.4 17.6 19 19 17.6 13.4 12 19 6.4 17.6 5 12 10.600z", PLAY = "M7 4v16l13-8z", PAUSE = "M6 4h4.500v16H6zM13.5 4H18v16h-4.500z";

function show() {
  const t = snap.now.track, s = snap.state;
  if (drawn.title !== t.id) {
    drawn.title = t.id;
    $("title").textContent = $("dtitle").textContent = t.title;
    document.title = `${t.title} · AI Radio`;
    $("seek").max = $("dseek").max = t.seconds;
    $("length").textContent = clock(t.seconds);
    document.querySelector(".player").classList.toggle("wordless", !t.lines.length && !t.lyrics);
    words.setSong(t);
    drawn.line = null;
    peaks = null;
    drawSong();
  }
  $("about").textContent = `${t.genre[0].toUpperCase()}${t.genre.slice(1)} · ${Math.round(t.bpm)} BPM · ${t.key}`;
  $("dabout").textContent = $("about").textContent;
  $("band").textContent = t.band ? `Tonight's band: ${t.band}` : "";
  document.querySelectorAll("[data-like]").forEach(b => { b.ariaPressed = String(t.liked === (b.dataset.like === "yes")); });
  $("save").disabled = t.saved;
  $("save").lastChild.textContent = t.saved ? "Saved" : "Save song";
  showPlay();
  if (document.activeElement !== $("crossfade")) $("crossfade").value = snap.crossfade_s;
  showFade();
  showHosts();
  showQueue();
  showStation(s);
  $("undo").disabled = !snap.can_undo;
  $("keep").classList.toggle("on", snap.holding);
  showStatus();
  const m = snap.metrics;
  $("livenote").textContent = snap.live ? "The RJs are speaking live." : "The live voice isn't available right now, so the RJs are using the voices on this computer.";
  redraw("numbers", m, () => Object.entries({
    "RJ starts to answer after": secs(m.rj_voice_s), "Changes are heard after": secs(m.change_audible_s), "Making a song takes": secs(m.making_s), "Songs played": m.songs_played,
    "From the shelf": m.saved_played, "Silence so far": secs(m.dead_air_s), "Things that went wrong": m.failures, "Songs rejected": m.rejected,
  }).flatMap(([k, v]) => [make("dt", { textContent: k }), make("dd", { textContent: v })]));
  const { likes, dislikes, ratings } = snap.taste;
  $("taste").textContent = !ratings ? "Nothing yet. Use the thumbs next to the play button, and songs lean your way." :
    [likes.length && `Likes ${likes.join(", ")}.`, dislikes.length && `Doesn't like ${dislikes.join(", ")}.`].filter(Boolean).join(" ") || `${ratings} ${ratings === 1 ? "thumb" : "thumbs"} so far, and no clear pattern yet.`;
  $("forget").hidden = !ratings;
}
const secs = v => v == null ? "not known yet" : `${v}s`;

function showPlay() {
  const going = on && !snap?.paused;
  for (const id of ["playicon", "wplayicon", "dplayicon"]) $(id).setAttribute("d", going ? PAUSE : PLAY);
  for (const id of ["play", "wplay", "dockplay"]) $(id).ariaLabel = $(id).title = going ? "Pause" : "Play";
}

function showStatus() {
  const late = due && due.at - Date.now() / 1000;
  $("status").textContent = !snap.music_ready ? "The band is setting up. Saved songs till then."
    : snap.paused && on ? snap.recording ? "Paused" : "Paused. Still making songs."
    : snap.awaited && due ? (due.after ? "Your change comes with the next song" : late > 5 ? `Your change arrives in about ${Math.round(late / 5) * 5}s` : "Your change arrives any moment")
    : snap.next ? `Next: ${snap.next.track.title}` : "";
}

function showFade() { const v = +$("crossfade").value; $("fadefor").textContent = v ? `${v}s` : "Off"; }

function showHosts() {
  const names = snap.hosts.map(h => h.name);
  $("onair").textContent = { on: `${names.join(" and ")} on air`, muted: `${names.join(" and ")}, in writing`, off: "No RJ" }[snap.rj];
  for (const mode of ["off", "muted"]) document.querySelector(".host").classList.toggle(`rj${mode}`, snap.rj === mode);
  document.querySelectorAll("[data-rj]").forEach(b => { b.ariaChecked = b.dataset.rj === snap.rj; });
  if (!holding) $("hint").textContent = HINT();
  $("cast").classList.toggle("quietly", snap.rj !== "on");
  $("rjnote").textContent = { on: "Talks between songs and answers out loud.", muted: "Answers in writing. Nobody talks over the music.", off: "Nobody answers. Ask for something and the station just changes." }[snap.rj];
  if (!player.speaking) $("who").textContent = names.join(" and ");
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
demo.onended = demo.onpause = () => player.setVolume(+$("volume").value);
function recast(host, change, voice) { post("/api/voice", { host, ...change }).then(() => sample(voice), oops); }  // and hear them say something
function sample(id) { demo.src = `/assets/voice/${id}`; demo.volume = +$("volume").value; player.setVolume(.08); demo.play(); }

function showQueue() {
  const coming = [...(snap.next ? [{ ...snap.next.track, agreed: true }] : []), ...snap.queue];
  redraw("queue", [coming.map(q => [q.id, q.requested, q.agreed]), snap.making], () => {
    const rows = coming.map(q => make("li", {},
      make("p", {}, q.title, make("br"), make("small", { textContent: `${clock(q.seconds)} · ${q.agreed ? "Up next" : q.requested ? "You asked for this" : q.genre}` })),
      ...(q.agreed ? [] : [iconButton(`Play ${q.title} now`, PLAY, () => { switchOn(); post("/api/play", { title: q.title }).catch(oops); }),
                           iconButton(`Remove ${q.title}`, CROSS, () => post("/api/remove", { track_id: q.id }).catch(oops))])));
    if (snap.making) rows.push(make("li", { className: "making" }, make("p", {}, snap.making, make("br"), make("small", { textContent: "Being made" }))));
    return rows.length ? rows : [make("li", { className: "making dim" }, make("p", { textContent: "Writing the next one" }))];
  });
  redraw("saved", snap.saved.map(x => x.title), () => snap.saved.map(x => make("li", {}, make("p", {}, x.title, make("br"), make("small", { textContent: x.genre })),
    iconButton(`Play ${x.title}`, PLAY, () => { switchOn(); post("/api/play", { title: x.title }).catch(oops); }),
    ...(x.kept ? [iconButton(`Delete ${x.title} from your saved songs`, CROSS, () => confirm(`Delete ${x.title} from your saved songs?`) && post("/api/unsave", { title: x.title }).catch(oops))] : []))));
  const pair = snap.queue.find(q => q.other);
  redraw("versions", pair?.id ?? "", () => !pair ? [] : [make("div", {}, make("p", { textContent: `Two takes of ${pair.title}. Which should play?` }),
    ...[["a", pair.url], ["b", pair.other.url]].map(([choice, url]) => {
      const audio = make("audio", { controls: true, preload: "none", src: url });
      audio.onplay = () => { player.setVolume(.08); document.querySelectorAll("audio").forEach(a => a !== audio && a.pause()); };
      audio.onpause = () => player.setVolume(+$("volume").value);
      return make("div", { className: "version" }, audio, make("button", { textContent: "Pick this", onclick: () => { audio.pause(); post("/api/rate", { track_id: pair.id, choice }).then(() => toast("Noted"), oops); } }));
    }))]);
}

function showStation(s) {
  document.querySelectorAll("[data-kind]").forEach(b => { b.ariaChecked = b.dataset.kind === s.station_type; });
  $("clean").checked = s.clean_mode;
  redraw("topics", s.topics, () => s.topics.map(t => make("button", { textContent: `${t}  ×`, ariaLabel: `Stop singing about ${t}`, onclick: () => tune({ remove_topics: [t] }) })));
  $("topic").placeholder = s.topics.length ? "Something else" : "A wedding you were late for";
  $("station").textContent = s.name || s.genre[0].toUpperCase() + s.genre.slice(1);
  const list = s.genre === "for you" ? ["A bit of everything, leaning towards what you like", ...(s.bpm !== 116 ? [`About ${s.bpm} BPM`] : [])] : [`${s.name ? `${s.genre[0].toUpperCase()}${s.genre.slice(1)}, ` : ""}${s.bpm} BPM in ${s.key}`];
  if (s.moods.length) list.push(`Mood: ${s.moods.join(", ")}`);
  if (s.instruments.length) list.push(`Playing: ${s.instruments.join(", ")}`);
  if (s.lead) list.push(`In front: ${s.lead}`);
  if (s.singer !== "any" && s.station_type !== "instrumental") list.push(`Sung by ${{ woman: "a woman", man: "a man", duet: "a man and a woman", choir: "a choir", rap: "a rapper" }[s.singer]}`);
  if (s.sound) list.push(s.sound);
  if (s.lyric_style.length) list.push(`Lyrics: ${s.lyric_style.join(", ")}`);
  if (s.exclusions.length) list.push(`Never: ${s.exclusions.join(", ")}`);
  $("sound").textContent = list.join(". ") + ".";
  const { revision, ...mine } = s, saved = snap.stations.find(x => x.name === s.name);
  $("edited").hidden = !saved || JSON.stringify(saved) === JSON.stringify(mine);
  $("opendesign").textContent = saved ? "Edit station" : "Design a station";
  showDial(saved ? `my ${s.name}` : s.genre);
}

// The song as a row of bars. Quiet and even until it has loaded.
let peaks = null;
const canvas = $("wave"), pen = canvas.getContext("2d");
async function drawSong() {
  const id = snap.now.track.id;
  if (on && !peaks) { const found = await player.peaks(id, 110).catch(() => null); if (snap.now.track.id === id) peaks = found; }
}
function drawWave(part) {
  const w = canvas.clientWidth * devicePixelRatio, h = canvas.clientHeight * devicePixelRatio, n = 110, step = w / n;
  if (canvas.width !== Math.round(w)) { canvas.width = w; canvas.height = h; }
  pen.clearRect(0, 0, w, h);
  for (let i = 0; i < n; i++) {
    const tall = Math.max(.06, peaks ? peaks[i] ** 1.3 : .12) * h * .94;
    pen.fillStyle = i / n < part ? "#f2a33a" : "#54432f";
    pen.beginPath();
    pen.roundRect(i * step + step * .2, (h - tall) / 2, step * .6, tall, step * .3);
    pen.fill();
  }
}

setInterval(() => {
  if (!snap) return;
  const { track, began, in_at } = snap.now, now = (snap.paused ? snap.time : Date.now() / 1000 + player.skew);
  const at = Math.min(track.seconds, in_at + Math.max(0, now - began));
  if (!dragging) { $("seek").value = $("dseek").value = at; $("dseek").style.setProperty("--part", `${100 * at / track.seconds}%`); $("at").textContent = clock(at); }
  drawWave((dragging ? +$("seek").value : at) / track.seconds);
  let i = track.lines.findIndex(l => at < l.end + .3);
  if (i < 0) i = track.lines.length;
  words.follow(at);
  if (drawn.line !== i) {
    drawn.line = i;
    $("lyrics").replaceChildren(...[-1, 0, 1].map(d => make("span", { className: d ? "" : "now", textContent: track.lines.length ? track.lines[i + d]?.text ?? "" : d ? "" : "Show the lyrics" })));
  }
  showStatus();
}, 200);

// ---- the dial ----

const scale = $("scale");
let turning = false, settle = 0, tunedTo = "";
function showDial(genre) {
  const mine = snap.stations.map(s => s.name), names = JSON.stringify(mine);
  if (drawn.dial !== names && !turning) {  // the listener's own stations come first
    if (drawn.dial === undefined) addEventListener("resize", () => centre(tunedTo));
    drawn.dial = names;
    tunedTo = "";
    const stop = (text, spot, className = "") => {
      const b = make("button", { textContent: text, title: text, className, tabIndex: -1, role: "option", onclick: e => { if (!moved) { turn(); e.currentTarget.scrollIntoView({ behavior: "smooth", inline: "center", block: "nearest" }); } } });
      b.dataset.spot = spot;
      return b;
    };
    const [forYou, ...genres] = snap.genres;
    scale.replaceChildren(stop("For you", forYou, "foryou"), ...mine.map(n => stop(n, `my ${n}`, "mine")), ...genres.map(g => stop(g, g)));
  }
  if (genre === tunedTo || turning) return;
  centre(genre, tunedTo ? "smooth" : "instant");
  tunedTo = genre;
}
function centre(genre, behavior = "instant") {
  const b = [...scale.children].find(x => x.dataset.spot === genre);
  [...scale.children].forEach(x => { x.ariaSelected = x === b; });
  if (b) scale.scrollTo({ left: b.offsetLeft + b.offsetWidth / 2 - scale.clientWidth / 2, behavior });
}
const underNeedle = () => [...scale.children].reduce((best, b) => {
  const off = Math.abs(b.offsetLeft + b.offsetWidth / 2 - scale.scrollLeft - scale.clientWidth / 2);
  return off < best[1] ? [b, off] : best;
}, [null, Infinity])[0];
function turn() {  // called for the listener's own movements only
  turning = true;
  player.static(true);
  clearTimeout(settle);
  settle = setTimeout(landed, 650);
}
function landed() {
  if (grip) { settle = setTimeout(landed, 300); return; }
  turning = false;
  player.static(false);
  const spot = underNeedle(), genre = spot.dataset.spot;
  centre(genre, "smooth");
  if (genre === tunedTo) return;
  tunedTo = genre;
  genre.startsWith("my ") ? post("/api/station", { name: spot.textContent }).catch(oops) : tune({ genre });
}
let grip = null, moved = false;
scale.onpointerdown = e => { if (e.pointerType === "mouse") { grip = { x: e.clientX, left: scale.scrollLeft }; } moved = false; };
addEventListener("pointermove", e => {
  if (!grip) return;
  if (!moved && Math.abs(e.clientX - grip.x) < 4) return;
  moved = true;
  scale.classList.add("turning");
  scale.scrollLeft = grip.left - (e.clientX - grip.x);
  turn();
});
addEventListener("pointerup", () => { grip = null; scale.classList.remove("turning"); });
scale.addEventListener("scroll", () => { if (turning) turn(); });
scale.addEventListener("touchmove", turn, { passive: true });
scale.addEventListener("wheel", e => { e.preventDefault(); scale.scrollLeft += e.deltaY || e.deltaX; turn(); }, { passive: false });
scale.onkeydown = e => {
  const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
  if (!step) return;
  e.preventDefault();
  turn();
  scale.scrollLeft += step * 150;
};

// ---- the conversation ----

const captions = new Map(), entries = new Map();
let due = null;  // when the last change asked for should be heard
const said = lines => lines.length > 1 ? lines.map(l => `${l.host}: ${l.text}`).join("\n") : lines[0]?.text ?? "";
function speaking(host, text) { if (host) $("who").textContent = host; if (text) $("rj").textContent = text; }
player.onspeak = line => {
  document.querySelector(".host").classList.toggle("live", !!line);
  if (line) speaking(line.host, line.live ? captions.get(line.id) : line.text);
};

// The needle swings up quickly and falls back slowly, like a real one
let swing = 0;
(function sway() {
  const level = player.voiceLevel();
  if (level > 0 || swing > .002) {
    swing += (level - swing) * (level > swing ? .3 : .08);
    $("vuneedle").style.transform = `rotate(${-46 + 92 * swing}deg)`;
  }
  requestAnimationFrame(sway);
})();

function entry({ id, text, lines = [], changes = [], notes = [], arrives }) {
  let e = entries.get(id);
  if (!e) {  // if the live voice gave up halfway, the same message comes again by another route
    e = [...entries.values()].find(x => text && x.text === text && !x.answered) ?? { li: make("li") };
    entries.set(id, e);
    if (!e.li.isConnected) $("talk").append(e.li);
    while ($("talk").children.length > 40) $("talk").firstChild.remove();
  }
  e.text = text || e.text;
  e.answered ||= !!lines.length;
  if (arrives) due = { at: Date.now() / 1000 + arrives.in_s, after: arrives.after_this };
  const whole = changes.find(c => c.startsWith("station: "));  // a station of their own: they know what is in it
  const chips = [...(whole ? [whole] : changes).map(c => make("span", { textContent: c })), ...notes.filter(n => !lines.some(l => l.text.includes(n))).map(n => make("span", { className: "no", textContent: n }))];
  if (arrives) chips.push(make("span", { className: "when", textContent: arrives.after_this ? "from the next song" : arrives.another_first ? `one song first, then this (about ${arrives.in_s}s)` : `in about ${arrives.in_s}s` }));
  e.li.replaceChildren(...(e.text ? [make("p", { className: "you", textContent: `You: ${e.text}` })] : [make("p", { className: "dim", textContent: "You changed the station" })]),
    ...lines.map(l => make("p", { textContent: `${l.host}: ${l.text}` })), ...(chips.length ? [make("div", { className: "took" }, ...chips)] : []));
  $("talk").scrollTop = $("talk").scrollHeight;
}

let toastTimer;
function toast(text) { $("toast").textContent = text; $("toast").classList.add("up"); clearTimeout(toastTimer); toastTimer = setTimeout(() => $("toast").classList.remove("up"), 3500); }
const oops = e => { answered(); toast(e.message); };

async function post(url, body) {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}) });
  if (!r.ok) throw new Error([(await r.json().catch(() => ({}))).detail].find(d => typeof d === "string") ?? "That didn't work");
  return r.json();
}
const tune = changes => post("/api/tune", changes).catch(oops);

// With the RJ off or only writing there is nothing to listen for, so the music stays up
const answersAloud = () => snap?.rj === "on";
function thinking() { waiting = true; $("talkto").classList.add("thinking"); player.setThinking(answersAloud()); }
function answered() { if (!waiting) return; waiting = false; $("talkto").classList.remove("thinking"); player.setThinking(false); }
function say(text) { player.hush(); thinking(); return post("/api/say", { text }).catch(oops); }

// ---- hold to talk ----
const HINT = () => snap?.rj === "off" ? "Hold the space bar or the microphone to talk." : "Hold the space bar or the microphone to talk. Interrupt whenever you like.";
async function startTalking() {
  if (holding) return;
  holding = true;
  answered();
  player.hush();
  player.setListening(true);
  post("/api/talking").catch(() => {});
  $("talkto").classList.add("live");
  $("hint").textContent = "Listening. Let go when you're done.";
  try { await talk.start(); if (!holding) await stopTalking(true); }
  catch { letGo(); toast("I need the microphone for that. Allow it in the browser, or type instead."); }
}
function letGo() {
  holding = false;
  player.setListening(false);
  $("talkto").classList.remove("live");
  $("hint").textContent = HINT();
}
async function stopTalking(tooQuick = false) {
  if (!holding && !tooQuick) return;
  thinking();
  letGo();
  try {
    const sound = await talk.stop();
    if (!sound) throw new Error("Hold it down while you talk");
    const r = await fetch("/api/listen", { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: sound.buffer });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? "That didn't work");
  } catch (e) { oops(e); }
}
talk.onlimit = () => stopTalking();
$("talkto").onpointerdown = e => { e.preventDefault(); $("talkto").setPointerCapture(e.pointerId); startTalking(); };
$("talkto").onpointerup = $("talkto").onpointercancel = () => stopTalking();
const isSpace = e => e.code === "Space" && !e.target.closest?.("input:not([type=range]), textarea, select, button:not(#talkto), audio, summary, [popover], #design");
addEventListener("keydown", e => { if (isSpace(e)) { e.preventDefault(); if (!e.repeat) startTalking(); } });
addEventListener("keyup", e => { if (isSpace(e)) { e.preventDefault(); stopTalking(); } });
addEventListener("blur", () => stopTalking());

// ---- the buttons ----

// Browsers only allow sound after a click, so the first press of any of these switches the radio on
async function switchOn() {
  if (on) return false;
  on = true;
  await player.switchOn();
  player.setVolume(+$("volume").value);
  if (snap) { follow(); showPlay(); }
  return true;
}
$("play").onclick = async () => {
  const first = await switchOn();
  if (snap?.paused) post("/api/resume").catch(oops);
  else if (!first) post("/api/pause").catch(oops);
};
$("wplay").onclick = () => $("play").click();
$("wskip").onclick = () => $("skip").click();
$("wprevious").onclick = () => $("previous").click();
$("dockplay").onclick = () => $("play").click();
$("dskip").onclick = () => $("skip").click();
$("dprevious").onclick = () => $("previous").click();
document.querySelectorAll("[data-like]").forEach(b => { b.onclick = () => {
  const yes = b.dataset.like === "yes", { id, liked } = snap.now.track;
  post("/api/like", { track_id: id, liked: liked === yes ? null : yes }).catch(oops);
}; });
$("forget").onclick = () => confirm("Forget everything the thumbs have taught it?") && post("/api/taste/forget").catch(oops);

// ---- the bar at the bottom, for when the player has scrolled away ----

const dock = $("dock"), host = document.querySelector(".host"), gap = make("div");
let playerSeen = true, hostSeen = false;
function showDock() {
  const open = !$("panel").hidden, up = open || !playerSeen;
  dock.classList.toggle("up", up);
  dock.inert = !up;
  document.body.classList.toggle("docked", up);
  $("ask").classList.toggle("unneeded", !open && hostSeen);  // the real one is on the screen already
}
// The same card moves into the bar and back, so the conversation and half-typed words stay as they are
function openAsk(open) {
  if (open === !$("panel").hidden) return;
  if (open) { gap.style.height = `${host.offsetHeight}px`; host.replaceWith(gap); $("panel").append(host); } else gap.replaceWith(host);
  $("panel").hidden = !open;
  $("ask").ariaExpanded = String(open);
  $("ask").firstChild.textContent = open ? "Close" : "Ask for anything";
  $("talk").scrollTop = $("talk").scrollHeight;
  open ? $("text").focus() : $("ask").focus();
  showDock();
}
$("ask").onclick = () => openAsk($("panel").hidden);
addEventListener("keydown", e => { if (e.key === "Escape" && !document.querySelector("dialog[open], :popover-open")) openAsk(false); });
addEventListener("pointerdown", e => { if (!$("panel").hidden && !dock.contains(e.target) && !e.target.closest("dialog, [popover]")) openAsk(false); });
new IntersectionObserver(([e]) => { playerSeen = e.isIntersecting; showDock(); }).observe(document.querySelector(".deck"));
new IntersectionObserver(([e]) => { if ($("panel").hidden) { hostSeen = e.isIntersecting; showDock(); } }, { threshold: .4 }).observe($("say"));

$("lyrics").onclick = () => { words.openWords(); };
words.setUp(position => post("/api/seek", { track_id: snap.now.track.id, position }).catch(oops));
design.setUp({ post, toast, switchOn });
$("opendesign").onclick = () => design.openDesign(snap.state, snap.stations);
$("keepedits").onclick = () => post("/api/design", { ...snap.state, save: true }).then(() => toast(`Saved ${snap.state.name}`), oops);
$("skip").onclick = async () => { await switchOn(); post("/api/next").catch(oops); };
$("previous").onclick = async () => { await switchOn(); post("/api/previous").catch(oops); };
$("seek").oninput = e => { dragging = true; $("at").textContent = clock(+e.target.value); };
$("seek").onchange = e => post("/api/seek", { track_id: snap.now.track.id, position: +e.target.value }).catch(oops).finally(() => { dragging = false; });
$("dseek").oninput = () => { dragging = true; };
$("dseek").onchange = e => post("/api/seek", { track_id: snap.now.track.id, position: +e.target.value }).catch(oops).finally(() => { dragging = false; });
$("crossfade").oninput = showFade;
$("crossfade").onchange = e => { e.target.blur(); post("/api/crossfade", { seconds: +e.target.value }).catch(oops); };
$("save").onclick = () => post("/api/save", { track_id: snap.now.track.id }).catch(oops);
$("volume").value = localStorage.volume ?? .9;
$("volume").oninput = e => { player.setVolume(+e.target.value); localStorage.volume = e.target.value; };
$("say").onsubmit = e => { e.preventDefault(); const text = $("text").value.trim(); if (text) { say(text); $("text").value = ""; } };
$("addtopic").onsubmit = e => { e.preventDefault(); const text = $("topic").value.trim(); if (text) { tune({ add_topics: [text] }); $("topic").value = ""; } };
$("clean").onchange = e => tune({ clean_mode: e.target.checked });
document.querySelectorAll("[data-say]").forEach(b => { b.onclick = () => say(b.dataset.say); });
document.querySelectorAll("[data-kind]").forEach(b => { b.onclick = () => tune({ station_type: b.dataset.kind }); });
document.querySelectorAll("[data-rj]").forEach(b => { b.onclick = () => post("/api/rj", { mode: b.dataset.rj }).catch(oops); });
document.querySelectorAll("button[data-host]").forEach(b => { b.onclick = () => post("/api/hosts", { names: b.dataset.host === "both" ? ["rakim", "luna"] : [b.dataset.host] }).catch(oops); });

connect();
