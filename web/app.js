import { Player } from "./player.js";

const $ = id => document.getElementById(id);
const player = new Player();
let snap = null, on = false, playing = null, retry = 1000, versionsShown = "";
window.radio = player;  // handy in the browser's console

function connect() {
  const ws = new WebSocket(`ws://${location.host}/ws`);
  ws.onmessage = e => { retry = 1000; handle(JSON.parse(e.data)); };
  ws.onclose = () => { $("next").textContent = "Lost the station. Trying again..."; setTimeout(connect, retry); retry = Math.min(retry * 2, 10000); };
}

function handle(e) {
  player.setSkew(e.time);
  if (e.kind === "snapshot") { snap = e; follow(); show(); }
  else if (e.kind === "heard") { heard(e); }
  else if (e.kind === "rj") $("rj").textContent = e.text;
  else if (e.kind === "correction_audible") note(`The change you asked for ("${e.text}") arrives ${e.seconds}s after you asked.`);
}

// Bring the sound in line with the station's latest word
function follow() {
  if (!on) return;
  const { now, next } = snap, ids = [now.track.id, next?.track.id].filter(Boolean);
  player.keepOnly(ids);
  const ready = player.play(now.track, now.began, now.in_at, now.speed);
  if (next && playing !== next.track.id) {
    playing = next.track.id;
    player.change(now.track, next.track, next.change, next.at).catch(problem);
  }
  ready.catch(problem);
  const upcoming = snap.queue[0];
  if (upcoming) player.load(upcoming).catch(() => {});
  player.forgetExcept([...ids, upcoming?.id]);
}

function problem(e) { $("next").textContent = e.message; playing = null; }

function show() {
  const t = snap.now.track, s = snap.state;
  $("title").textContent = t.title;
  $("about").textContent = `${t.genre}, measured ${Math.round(t.bpm)} BPM in ${t.key}` + (t.source === "saved" ? " (from the shelf)" : "");
  $("next").textContent = snap.next ? `Next: ${snap.next.track.title} (${snap.next.change.kind}: ${snap.next.change.why})`
    : snap.queue.length ? `Up next: ${snap.queue.map(q => q.title).join(", then ")}`
    : !snap.music_ready ? "The band is still setting up (about a minute and a half)" : snap.making ? `Making: ${snap.making}` : "";
  const kind = { vocal: "songs", unhinged: "comedy songs", instrumental: "instrumentals" }[s.station_type];
  $("station").textContent = `Station: ${s.genre} ${kind}, ${s.bpm} BPM, ${s.key}, ${[...s.moods, ...s.instruments].join(", ")}`
    + (s.exclusions.length ? `. Never: ${s.exclusions.join(", ")}` : "") + (s.topics.length ? `. About: ${s.topics.join(", ")}` : "");
  $("undo").disabled = !snap.can_undo;
  const m = snap.metrics;
  $("numbers").textContent = `Songs ready ${m.buffer}, played ${m.songs_played} (${m.saved_played} from the shelf), failures ${m.failures}, rejected ${m.rejected}, `
    + `dead air ${m.dead_air_s}s, usually ${m.making_s ?? "?"}s to make a song, RJ replies in ${m.rj_reply_s ?? "?"}s, changes heard after ${m.change_audible_s ?? "?"}s`;
  showVersions();
}

function showVersions() {
  const pairs = snap.queue.filter(q => q.other), key = pairs.map(q => q.id).join();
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
  $("rj").textContent = e.rj;
  note(`You: ${e.text}`, [...e.changes.map(c => `✓ ${c}`), ...e.notes.map(n => `? ${n}`)]);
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
const say = text => post("/api/say", { text }).catch(e => note(`Couldn't send that: ${e.message}`));

$("on").onclick = async () => {
  if (on) return;
  await player.switchOn();
  player.setVolume(+$("volume").value);
  on = true;
  $("on").textContent = "On air";
  $("on").disabled = true;
  if (snap) follow();
};
$("volume").oninput = e => player.setVolume(+e.target.value);
$("say").onsubmit = e => { e.preventDefault(); const text = $("text").value.trim(); if (text) { say(text); $("text").value = ""; } };
document.querySelectorAll("[data-say]").forEach(b => { b.onclick = () => say(b.dataset.say); });

setInterval(() => {
  if (!snap) return;
  const { track, began, in_at, speed } = snap.now, at = in_at + Math.max(0, Date.now() / 1000 + player.skew - began) * speed;
  $("progress").value = Math.min(1, at / track.seconds);
  $("line").textContent = track.lines.find(l => at >= l.start && at < l.end + 0.5)?.text ?? "";
}, 200);
connect();
