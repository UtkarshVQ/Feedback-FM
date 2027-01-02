// The dial: every public station that is on the air right now, and the way from one to the next. The listening itself is listen.js.
// The app and the website both use this page. In the app, its own little server fetches the list and can ask Gemini for a mood.

import { huesOf, nameOf, tint, wearHues } from "./colours.js";
import * as echo from "./echo.js";
import { goOut } from "./hall.js";
import { listening, openTab, player, tuner, tuneTo } from "./listen.js";
import * as media from "./media.js";
import { volume } from "./volume.js";

const $ = id => document.getElementById(id);
const make = (tag, props = {}, ...children) => { const e = Object.assign(document.createElement(tag), props); e.append(...children); return e; };
const inApp = location.hostname === "127.0.0.1" && location.pathname.startsWith("/shared/"), LIST = inApp ? "/api/explore" : "/api/stations", REPORT = inApp ? "/api/explore/report" : "/api/report";
const LOW = 87.5, HIGH = 108, LOOK_S = 45, SETTLED_MS = 5000, SEARCH_MS = 1800;
let state = "search", trouble = "";  // search, none or list: what there is to say while no station is picked
let all = [], picked = null, genre = "", wish = "", order = null, ai = false, surfed = false, dead = new Map(), settle, drawn = "";

let timer;
const toast = text => { $("toast").textContent = text; $("toast").classList.add("up"); clearTimeout(timer); timer = setTimeout(() => $("toast").classList.remove("up"), 3500); };
const post = async (url, body) => { const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }); if (!r.ok) throw new Error(); return r.json(); };

// ---- finding one ----

// What people call a mood, and the genres and moods that go with it. For the website, and for the app without a key
const VIBES = [
  [/rain|late|night|drive|neon|midnight/, "synthwave lo-fi hip hop deep house r&b jazz dark dreamy"], [/study|focus|work|read|concentrat/, "lo-fi hip hop ambient jazz bossa nova calm"], [/sleep|calm|relax|peace|quiet|chill|soft|slow/, "ambient lo-fi hip hop acoustic folk bossa nova soul calm dreamy"],
  [/party|dance|club|hype/, "edm techno french house disco uk garage reggaeton afrobeats pop energetic happy"], [/gym|workout|run|energy|angry|rage|loud|heavy/, "metal heavy drum and bass drum and bass trap rock techno energetic aggressive"], [/sad|cry|heart|lonely|breakup|melanchol/, "blues soul r&b acoustic folk indie rock sad melancholic"],
  [/summer|beach|sun|holiday|island/, "reggae reggaeton afrobeats bossa nova disco pop happy"], [/coffee|cafe|dinner|cook|wine|sunday/, "jazz bossa nova soul acoustic folk calm"], [/retro|80s|eighties|old|vintage/, "synthwave disco funk soul blues"], [/game|space|epic|movie|film/, "cinematic orchestral synthwave ambient epic"], [/happy|fun|silly|funny|weird/, "polka funk disco pop pop punk happy funny"]];
const plain = s => s.toLowerCase().normalize("NFKD").replace(/\p{M}/gu, "");
function score(s, words) {
  const name = plain(s.name), rest = plain([s.about, s.title, ...s.hosts].join(" ")), sound = plain([...s.genres, ...s.moods].join(" | "));
  let sum = 0;
  for (const w of plain(words).split(/[^\p{L}\p{N}&-]+/u).filter(w => w.length > 1)) {
    sum += (name.includes(w) ? 4 : 0) + (sound.includes(w) ? 4 : 0) + (rest.includes(w) ? 2 : 0);
    for (const [about, suits] of VIBES) if (about.test(w)) sum += [...s.genres, ...s.moods].filter(x => suits.includes(plain(x))).length * 1.5;
  }
  if (/instrumental|no (singing|vocals|words)/.test(plain(words)) && !s.singing) sum += 5;
  return sum;
}
const byWords = words => all.map(s => [score(s, words), s]).filter(([n]) => n > 0).sort((a, b) => b[0] - a[0]).map(([, s]) => s.id);
const visible = () => (order ? order.map(id => all.find(s => s.id === id)).filter(Boolean) : all).filter(s => !genre || s.genres.includes(genre));

$("seek").onsubmit = async e => {
  e.preventDefault();
  const mine = wish = $("wish").value.trim();
  if (!mine) { order = null; show(); return; }
  $("wish").blur();
  let found = null;
  if (ai && all.length) {
    $("found").textContent = "Listening around for that";
    found = await post("/api/explore/find", { wish: mine }).then(r => r.ids, () => null);
  }
  if (mine !== wish) return;
  genre = "";
  order = found ?? byWords(mine);
  show();
};
$("wish").oninput = () => { if (!$("wish").value) { wish = ""; order = null; show(); } };

// ---- what's on the air ----

// With no station there is no music, and the stage says so
function showNothing() {
  const none = !picked, looking = state === "search";
  document.body.classList.toggle("nothing", none);
  $("nothing").hidden = !none;
  $("play").disabled = none;
  $("refresh").disabled = looking;
  $("refresh").classList.toggle("looking", looking);
  if (!none) return;
  echo.waiting(looking ? "search" : "off");
  wearHues(245, 195);
  $("nothinghead").textContent = looking ? "Looking for stations" : state === "list" ? "Between stations" : "No stations found";
  $("nothingwhy").textContent = looking ? "Listening up and down the dial" : state === "list" ? "Pick one from the list, or turn the dial." : trouble || "Nobody is on the air right now. Stations come and go, and new ones show up here by themselves.";
  $("again").hidden = looking || state === "list";
}

const song = s => s.paused ? "On a break" : s.title;
function show() {
  showNothing();
  const list = visible(), genres = [...new Map(all.flatMap(s => s.genres).map(g => [g, all.filter(s => s.genres.includes(g)).length]))].sort((a, b) => b[1] - a[1]).slice(0, 14).map(([g]) => g);
  const key = JSON.stringify([list.map(s => [s.id, s.name, s.about, song(s), s.listeners, s.genres, s.frequency]), all.map(s => s.id), genres, genre, wish, picked?.id, state]);
  if (key === drawn) return;
  drawn = key;
  $("found").textContent = !all.length ? state === "search" ? "Looking" : "They show up here as they come on the air." : order ? order.length ? `For “${wish}”` : `Nothing like “${wish}” is on right now.` : "";
  $("genres").replaceChildren(...(all.length > 1 ? genres.map(g => tint(make("button", { type: "button", className: "chip", textContent: nameOf(g), ariaPressed: String(g === genre), onclick: () => { genre = genre === g ? "" : g; show(); } }), g)) : []));
  $("list").replaceChildren(...list.map(s => {
    const on = s.id === picked?.id, [row] = [make("li", { className: on ? "on" : "" }, make("button", { type: "button", className: "row", ariaCurrent: on ? "true" : null, onclick: () => { pick(s); openTab("air"); } },
      make("b", { className: "where", textContent: s.frequency.toFixed(1) }), make("span", {}, make("strong", { textContent: s.name }), ...(s.about ? [make("small", { textContent: s.about })] : []),
        make("small", { className: "dim", textContent: [s.genres.map(nameOf).join(", "), song(s), s.listeners ? `${s.listeners} listening` : ""].filter(Boolean).join(" · ") }))),
      ...(on ? [make("button", { type: "button", className: "flag", textContent: "Report", onclick: () => doubt(s) })] : []))];
    return tint(row, s.genres[0] ?? "pop");
  }));
  $("marks").replaceChildren(...all.map(s => {
    const mark = tint(make("button", { type: "button", title: `${s.frequency.toFixed(1)} ${s.name}`, ariaLabel: `${s.name}, ${s.frequency.toFixed(1)}`, className: `${list.includes(s) ? "" : "other"} ${s.id === picked?.id ? "on" : ""}`, onclick: () => pick(s) }), s.genres[0] ?? "pop");
    mark.style.left = `${(s.frequency - LOW) / (HIGH - LOW) * 100}%`;
    return mark;
  }));
  $("before").disabled = $("after").disabled = list.length < 2 && list[0]?.id === picked?.id;
  document.body.classList.toggle("empty", !all.length);
  if (picked) {
    $("needle").style.left = `calc(14px + (100% - 28px) * ${(picked.frequency - LOW) / (HIGH - LOW)})`;
    $("frequency").textContent = picked.frequency.toFixed(1);
    $("tunedto").textContent = picked.name;
  } else { $("frequency").textContent = "--.-"; $("tunedto").textContent = all.length ? "Between stations" : state === "search" ? "Looking for stations" : "Nothing on the dial"; }
}

const fine = s => s && typeof s.id === "string" && typeof s.name === "string" && Number.isFinite(s.frequency) && /^https:\/\/[a-z0-9-]+\.trycloudflare\.com$/.test(s.address);
async function look(asked = false) {
  let got;
  if (asked) {
    state = "search";
    show();
    entrance.arrive();
  }
  try {
    const [r] = await Promise.all([fetch(LIST), asked && new Promise(r => setTimeout(r, SEARCH_MS))]);  // long enough to see that it looked
    got = await r.json();
    if (!r.ok) throw new Error(typeof got.detail === "string" ? got.detail : "");
  } catch (e) { trouble = `${e.message && inApp ? e.message : "The list of stations can't be reached right now"}. It looks again by itself.`; state = all.length ? "list" : "none"; show(); return; }
  trouble = "";
  ai = !!got.ai;
  all = got.stations.filter(fine).map(s => ({ about: "", title: "", song: "", listeners: 0, ...s, genres: s.genres ?? [], moods: s.moods ?? [], hosts: s.hosts ?? [] })).filter(s => !(dead.get(s.address) > Date.now())).sort((a, b) => a.frequency - b.frequency);
  const again = picked && all.find(s => s.id === picked.id), moved = again && again.address !== picked.address;
  if (again) picked = again;
  if (moved) pick(again);  // the same station, with a new link
  if (!picked && all.length) {
    const wanted = location.hash.slice(1) || localStorage.station;
    pick(all.find(s => s.id === wanted) ?? [...all].sort((a, b) => b.listeners - a.listeners)[0]);
  }
  state = all.length ? "list" : "none";
  show();
}

// ---- from one to the next ----

// The hiss between two stations. It sits behind the volume, like everything else
let hiss = null;
function static_(yes) {
  const { ctx } = player;
  if (!ctx) return;
  if (!hiss) {
    const buffer = new AudioBuffer({ length: ctx.sampleRate * 2, sampleRate: ctx.sampleRate }), x = buffer.getChannelData(0);
    let crackle = 0;
    for (let i = 0; i < x.length; i++) { if (Math.random() < .0004) crackle = 1; crackle *= .992; x[i] = (Math.random() * 2 - 1) * (.35 + crackle * .65); }
    const source = new AudioBufferSourceNode(ctx, { buffer, loop: true }), band = new BiquadFilterNode(ctx, { type: "bandpass", frequency: 1800, Q: .5 });
    hiss = { level: new GainNode(ctx, { gain: 0 }), band };
    source.connect(band).connect(hiss.level).connect(player.master);
    source.start();
  }
  const now = ctx.currentTime;
  hiss.level.gain.cancelScheduledValues(now);
  hiss.level.gain.setTargetAtTime(yes ? .13 : 0, now, yes ? .03 : .18);
  if (yes) { hiss.band.frequency.setValueAtTime(900, now); hiss.band.frequency.exponentialRampToValueAtTime(3200, now + .5); hiss.band.frequency.setTargetAtTime(1600, now + .5, .4); hiss.level.gain.setTargetAtTime(.035, now + .8, .6); }
}
const sounding = () => [...player.voices.values()].some(v => v.source && v.when <= player.ctx.currentTime);

function pick(s) {
  picked = s;
  localStorage.station = s.id;
  if (location.hash.slice(1) !== s.id) history.replaceState(null, "", `#${s.id}`);
  tuneTo(s.address);
  if (listening()) static_(true);
  clearTimeout(settle);
  settle = setTimeout(ahead, SETTLED_MS);
  show();
}
/** The station next to this one, also within a search or a genre. */
function beside(step) {
  const list = visible().length ? visible() : all;
  if (!list.length) return null;
  const at = list.findIndex(s => s.id === picked?.id);
  return at < 0 ? list[step > 0 ? 0 : list.length - 1] : list[(at + step + list.length) % list.length];
}
function go(step) {
  const s = beside(step);
  if (!s || s.id === picked?.id) return;
  surfed = true;
  pick(s);
}
// Somebody who turns the dial will probably turn it again, so have the next song ready
function ahead() {
  const s = beside(1);
  if (surfed && listening() && !document.hidden && s?.song && s.id !== picked?.id) fetch(`${s.address}/audio/${s.song}`).then(r => r.arrayBuffer()).catch(() => {});
}
setInterval(() => { if (hiss && (!listening() || sounding())) static_(false); }, 150);


tuner.lost = () => {
  const old = picked, next = beside(1);
  dead.set(old.address, Date.now() + 120000);
  all = all.filter(s => s.address !== old.address);
  toast(`${old.name} went off the air`);
  picked = null;
  state = all.length ? "list" : "none";
  if (next && next.id !== old.id) pick(next); else { tuneTo(""); static_(false); show(); }
};
tuner.full = () => { static_(false); toast(`${picked.name} has a full house. Try another one`); };

$("before").onclick = () => go(-1);
$("after").onclick = () => go(1);
addEventListener("keydown", e => {
  if (e.ctrlKey || e.altKey || e.metaKey || e.target.closest?.("input, textarea, dialog")) return;
  const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
  if (step) { e.preventDefault(); go(step); } else if (e.key === "k" || e.key === " " && !e.target.closest?.("button, a")) { e.preventDefault(); $("play").click(); } else if (e.key === "r") look(true);
});
media.setUp({ nexttrack: () => go(1), previoustrack: () => go(-1) });

// A swipe over the stage turns the dial too
let from = null;
$("stage").addEventListener("touchstart", e => { from = e.touches.length === 1 ? [e.touches[0].clientX, e.touches[0].clientY] : null; }, { passive: true });
$("stage").addEventListener("touchend", e => {
  if (!from) return;
  const [x, y] = [e.changedTouches[0].clientX - from[0], e.changedTouches[0].clientY - from[1]];
  if (Math.abs(x) > 70 && Math.abs(x) > Math.abs(y) * 2) go(x < 0 ? 1 : -1);
});

let doubted = null;
function doubt(s) { doubted = s; $("doubt").returnValue = ""; $("doubt").showModal(); }
$("doubt").onclose = () => { if ($("doubt").returnValue === "yes") post(REPORT, { id: doubted.id }).then(() => toast("Thank you. Somebody will look at it"), () => toast("That didn't get through. Try again later")); };

$("ticks").replaceChildren(...Array.from({ length: 21 }, (_, i) => { const t = make("i", { textContent: (88 + i) % 4 ? "" : 88 + i }); t.style.left = `${(88 + i - LOW) / (HIGH - LOW) * 100}%`; return t; }));
$("leave").hidden = !inApp;
$("getapp").hidden = inApp;
$("refresh").onclick = $("again").onclick = e => { e.stopPropagation(); look(true); };
$("nothing").onclick = e => e.stopPropagation();
if (inApp) {  // the way back: its button, the logo or Escape
  const home = () => goOut({ home: "/", room: "dial", player, volume, toggle: () => $("play").click(), playing: () => listening() && picked ? { title: picked.name, paused: false } : {} }), logo = document.querySelector("header h1");
  logo.classList.add("way");
  logo.title = "Back to the app's first page";
  logo.onclick = $("leave").onclick = home;
  addEventListener("keydown", e => { if (e.key === "Escape" && !document.body.classList.contains("reading") && !document.querySelector("dialog[open]") && !e.target.closest?.("input")) home(); }, true);
}
openTab("air");
look(true);
if (inApp) post("/api/explore/quiet", {}).catch(() => {});  // the radio in this app stops for it, unless somebody listens to that
setInterval(() => { if (!document.hidden || listening()) look(); }, LOOK_S * 1000);
