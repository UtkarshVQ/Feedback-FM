import { Player } from "./player.js";
import { Talk } from "./talk.js";

const $ = id => document.getElementById(id);
const player = new Player(), talk = new Talk();
let snap = null, on = false, greeted = false, holding = false, agreed = "", cue = null, dragging = false, retry = 1000, versionsShown = "";
window.radio = player;  // handy in the browser's console

function connect() {
  const ws = new WebSocket(`ws://${location.host}/ws`);
  ws.onmessage = e => { retry = 1000; handle(JSON.parse(e.data)); };
  ws.onclose = () => { $("next").textContent = "Lost the station. Trying again..."; setTimeout(connect, retry); retry = Math.min(retry * 2, 10000); };
}

function handle(e) {
  player.setSkew(e.time);
  if (e.kind === "snapshot") { snap = e; follow(); show(); }
  else if (e.kind === "heard") heard(e);
  else if (e.kind === "voice") player.say(e);
  else if (e.kind === "hush") player.hush();
  else if (e.kind === "paused" || e.kind === "resumed") player.setPaused(e.kind === "paused");
  else if (e.kind === "rj") $("rj").textContent = said(e.lines);
  else if (e.kind === "saved") note(`Saved: ${e.title}`);
  else if (e.kind === "correction_audible") note(`The change you asked for ("${e.text}") arrives ${Math.round(e.seconds)}s after you asked.`);
}

const said = lines => lines.length > 1 ? lines.map(l => `${l.host}: ${l.text}`).join("\n") : lines[0]?.text ?? "";
player.onspeak = line => { if (line?.text) { $("rj").textContent = line.text; $("who").textContent = line.host; } $("rj").classList.toggle("talking", !!line?.text); };

// Bring the sound in line with the station's latest word
function follow() {
  if (!on) return;
  const { now, next } = snap, ids = [now.track.id, now.glide?.id, next?.track.id, next?.glide?.id].filter(Boolean);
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
  ready.catch(problem);
  const upcoming = snap.queue[0];
  if (upcoming) player.load(upcoming).catch(() => {});
  player.forgetExcept([...ids, upcoming?.id]);
  if (!greeted && snap.hello.length) { greeted = true; snap.hello.forEach(v => player.say(v)); }
}

function problem(e) { $("next").textContent = e.message; agreed = ""; }

function show() {
  const t = snap.now.track, s = snap.state;
  $("title").textContent = t.title;
  $("about").textContent = `${t.genre}, measured ${Math.round(t.bpm)} BPM in ${t.key}` + (t.source === "saved" ? " (from the shelf)" : "");
  $("save").textContent = t.saved ? "Saved" : "Save this song";
  $("save").disabled = t.saved;
  showPlay();
  $("transition").value = snap.transition;
  $("seek").max = t.seconds;
  $("length").textContent = clock(t.seconds);
  $("next").textContent = snap.paused ? "Paused. New songs are still being made." : snap.next ? `Next: ${snap.next.track.title} (${snap.next.change.why})`
    : !snap.music_ready ? "The band is still setting up (about a minute and a half)" : "";
  $("who").textContent = player.speaking?.host ?? snap.hosts.map(h => h.name).join(" and ");
  showQueue();
  showSaved();
  $("host").value = snap.hosts.length > 1 ? "both" : snap.hosts[0].name.toLowerCase();
  const kind = { vocal: "songs", unhinged: "comedy songs", instrumental: "instrumentals" }[s.station_type];
  $("station").textContent = `Station: ${s.genre} ${kind}, ${s.bpm} BPM, ${s.key}, ${[...s.moods, ...s.instruments].join(", ")}`
    + (s.exclusions.length ? `. Never: ${s.exclusions.join(", ")}` : "") + (s.topics.length ? `. About: ${s.topics.join(", ")}` : "")
    + (s.sound ? `. Sound: ${s.sound}` : "") + (s.lyric_style.length ? `. Lyrics: ${s.lyric_style.join(", ")}` : "") + (s.clean_mode ? ". Clean mode is on" : "");
  $("undo").disabled = !snap.can_undo;
  const m = snap.metrics;
  $("numbers").textContent = `Songs ready ${m.buffer}, played ${m.songs_played} (${m.saved_played} from the shelf), failures ${m.failures}, rejected ${m.rejected}, `
    + `dead air ${m.dead_air_s}s, usually ${m.making_s ?? "?"}s to make a song, RJ understands in ${m.rj_reply_s ?? "?"}s and speaks after ${m.rj_voice_s ?? "?"}s, changes heard after ${m.change_audible_s ?? "?"}s`;
  showVersions();
}

const clock = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

function showPlay() {
  const going = on && !snap?.paused;
  $("playicon").setAttribute("d", going ? "M6 4h4.5v16H6zM13.5 4H18v16h-4.5z" : "M7 4v16l13-8z");
  $("play").setAttribute("aria-label", $("play").title = going ? "Pause" : "Play");
}

function button(text, label, action) {
  const b = Object.assign(document.createElement("button"), { textContent: text, onclick: action, className: "small" });
  b.setAttribute("aria-label", label);
  return b;
}

let queueShown = "", savedShown = "";
function showQueue() {
  const key = snap.queue.map(q => q.id + q.requested).join() + snap.making;
  if (key === queueShown) return;
  queueShown = key;
  const rows = snap.queue.map(q => {
    const li = document.createElement("li"), name = document.createElement("span");
    name.textContent = `${q.title}${q.requested ? " (you asked for this)" : ""}`;
    li.append(name, button("Play now", `Play ${q.title} now`, () => post("/api/play", { title: q.title }).catch(oops)),
                    button("Remove", `Remove ${q.title}`, () => post("/api/remove", { track_id: q.id }).catch(oops)));
    return li;
  });
  if (snap.making) rows.push(Object.assign(document.createElement("li"), { className: "dim", textContent: `Being made: ${snap.making}` }));
  $("queue").replaceChildren(...rows);
}

function showSaved() {
  const key = snap.saved.map(x => x.title).join("|");
  if (key === savedShown) return;
  savedShown = key;
  $("saved").replaceChildren(...snap.saved.map(x => {
    const li = document.createElement("li"), name = document.createElement("span");
    name.textContent = `${x.title}, ${x.genre}`;
    li.append(name, button("Play", `Play ${x.title}`, () => post("/api/play", { title: x.title }).catch(oops)));
    if (x.kept) li.append(button("Forget", `Remove ${x.title} from your saved songs`, () => confirm(`Delete ${x.title} from your saved songs?`) && post("/api/unsave", { title: x.title }).catch(oops)));
    return li;
  }));
}

function showVersions() {
  const pairs = snap.queue.filter(q => q.other).slice(0, 1), key = pairs.map(q => q.id).join();
  if (key === versionsShown) return;  // don't interrupt someone comparing
  versionsShown = key;
  $("versions").replaceChildren(...pairs.map(q => {
    const box = document.createElement("div");
    box.append(Object.assign(document.createElement("p"), { textContent: `Two versions of ${q.title}. Which should play?` }));
    for (const [choice, url] of [["a", q.url], ["b", q.other.url]]) {
      const row = Object.assign(document.createElement("div"), { className: "row" });
      const audio = Object.assign(document.createElement("audio"), { controls: true, preload: "none", src: url });
      audio.onplay = () => { player.setVolume(0.1); document.querySelectorAll("audio").forEach(a => a !== audio && a.pause()); };
      audio.onpause = () => player.setVolume(+$("volume").value);
      const pick = Object.assign(document.createElement("button"), { textContent: `Play version ${choice.toUpperCase()}` });
      pick.onclick = () => { audio.pause(); post("/api/rate", { track_id: q.id, choice }).then(() => { versionsShown = ""; box.remove(); player.setVolume(+$("volume").value); }); };
      row.append(audio, pick);
      box.append(row);
    }
    return box;
  }));
}

function heard(e) {
  $("rj").textContent = said(e.lines);
  note(`You: ${e.text}`, [...e.lines.map(l => `${l.host}: ${l.text}`), ...e.changes.map(c => `✓ ${c}`), ...e.notes.filter(n => !e.lines.some(l => l.text.includes(n))).map(n => `? ${n}`)]);
}

function note(text, details = []) {
  const li = document.createElement("li");
  li.append(text, ...details.map(d => Object.assign(document.createElement("div"), { className: "dim", textContent: d })));
  $("talk").prepend(li);
  while ($("talk").children.length > 30) $("talk").lastChild.remove();
}

async function post(url, body) {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? "That didn't work");
  return r.json();
}
const oops = e => note(e.message);
const say = text => { player.hush(); return post("/api/say", { text }).catch(e => note(`Couldn't send that: ${e.message}`)); };

// ---- hold to talk ----
async function startTalking() {
  if (holding) return;
  holding = true;
  player.hush();
  player.setListening(true);
  post("/api/hush", {}).catch(() => {});
  $("talkto").classList.add("live");
  $("talkto").textContent = "Listening...";
  try { await talk.start(); if (!holding) await stopTalking(true); }
  catch { doneTalking(); note("I need the microphone for that. Allow it in the browser, or type instead."); }
}
function doneTalking() {
  holding = false;
  player.setListening(false);
  $("talkto").classList.remove("live");
  $("talkto").textContent = "Hold to talk";
}
async function stopTalking(tooQuick = false) {
  if (!holding && !tooQuick) return;
  holding = false;
  $("talkto").textContent = "Thinking...";
  try {
    const sound = await talk.stop();
    if (!sound) { note("Hold the button (or the space bar) while you talk."); return; }
    const r = await fetch("/api/listen", { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: sound.buffer });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? "That didn't work");
  } catch (e) { note(e.message); }
  finally { doneTalking(); }
}
talk.onlimit = () => stopTalking();
$("talkto").onpointerdown = e => { e.preventDefault(); $("talkto").setPointerCapture(e.pointerId); startTalking(); };
$("talkto").onpointerup = $("talkto").onpointercancel = () => stopTalking();
const isSpace = e => e.code === "Space" && !e.target.closest?.("input, select, textarea, button:not(#talkto), audio, summary");
addEventListener("keydown", e => { if (isSpace(e)) { e.preventDefault(); if (!e.repeat) startTalking(); } });
addEventListener("keyup", e => { if (isSpace(e)) { e.preventDefault(); stopTalking(); } });
addEventListener("blur", () => stopTalking());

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
  if (snap?.paused) post("/api/resume", {}).catch(oops);
  else if (!first) post("/api/pause", {}).catch(oops);
};
$("skip").onclick = async () => { await switchOn(); post("/api/next", {}).catch(oops); };
$("previous").onclick = async () => { await switchOn(); post("/api/previous", {}).catch(oops); };
$("seek").oninput = e => { dragging = true; $("at").textContent = clock(+e.target.value); };
$("seek").onchange = e => {
  post("/api/seek", { track_id: snap.now.track.id, position: +e.target.value }).catch(oops).finally(() => { dragging = false; });
};
$("transition").onchange = e => post("/api/transition", { transition: e.target.value }).catch(oops);
$("save").onclick = () => post("/api/save", { track_id: snap.now.track.id }).catch(oops);
$("host").onchange = e => post("/api/hosts", { names: e.target.value === "both" ? ["rakim", "luna"] : [e.target.value] }).catch(oops);
$("volume").oninput = e => player.setVolume(+e.target.value);
$("say").onsubmit = e => { e.preventDefault(); const text = $("text").value.trim(); if (text) { say(text); $("text").value = ""; } };
document.querySelectorAll("[data-say]").forEach(b => { b.onclick = () => say(b.dataset.say); });

setInterval(() => {
  if (!snap) return;
  const { track, began, in_at } = snap.now, now = (snap.paused ? snap.time : Date.now() / 1000 + player.skew);
  const at = Math.min(track.seconds, in_at + Math.max(0, now - began));
  if (!dragging) { $("seek").value = at; $("at").textContent = clock(at); }
  $("line").textContent = track.lines.find(l => at >= l.start && at < l.end + 0.5)?.text ?? "";
}, 200);
connect();
