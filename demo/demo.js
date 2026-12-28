// The demo: a recorded evening instead of a station. It stands in for the server inside the browser, so the
// page needs no computer behind it. Made by scripts/record_demo.py and put together by scripts/build_demo.py.

const tape = await fetch("recording.json").then(r => r.json());
const NOTE = "This is a recording, so it only knows the requests in the list. The real one makes a new song for anything you ask.";
const copy = x => structuredClone(x), wall = () => Date.now() / 1000;
const songs = new Map(tape.songs.map(s => [s.id, s]));
const s = { ...copy(tape.snapshot), recording: true, queue: [], next: null, making: null, crossfade_s: +(localStorage.demofade ?? 4), hello: tape.hello, paused: false };
const played = [], liked = new Map();
let socket = null, order = [], pausedAt = 0, timer = 0, awaiting = null;

const track = id => ({ ...copy(songs.get(id)), liked: liked.get(id) ?? null });
const position = () => s.now.in_at + Math.max(0, (s.paused ? pausedAt : wall()) - s.now.began);
const send = (kind, more = {}) => socket?.onmessage?.({ data: JSON.stringify({ kind, time: wall(), paused: s.paused, ...more }) });
function show() {
  s.now.track.liked = liked.get(s.now.track.id) ?? null;
  s.queue = order.slice(0, 3).map(track);
  s.time = s.paused ? pausedAt : wall();
  s.taste = { likes: [], dislikes: [], ratings: liked.size };
  send("snapshot", copy(s));
}

// The same songs again in another order, never the one that's on
function fill() {
  while (order.length < 4) {
    const near = [...order, s.now.track.id, ...played.slice(-4)];
    const fresh = tape.order.filter(id => !near.includes(id) && liked.get(id) !== false);
    const pool = fresh.length ? fresh : tape.order.filter(id => id !== (order.at(-1) ?? s.now.track.id));
    const after = tape.breaks.find(b => b.after === (order.at(-1) ?? s.now.track.id) && pool.includes(b.before));  // two songs with a chat recorded between them stay together
    order.push(after ? after.before : pool[Math.floor(Math.random() * pool.length)]);
  }
}
function start(id, change = null) {
  clearTimeout(timer);
  const t = track(id);
  s.now = change ?? { track: t, began: wall() + .35, in_at: t.start, cue: s.now.cue + 1, fade_s: 1.2, join: null };
  s.next = null;
  order = order.filter(x => x !== id);
  if (awaiting === id) awaiting = s.awaited = null;
  fill();
  if (s.paused) { s.paused = false; send("resumed"); }
  show();
  plan();
}
// Agree what follows, a few seconds before it does
function plan() {
  clearTimeout(timer);
  if (s.paused) return;
  const now = s.now.track, id = order[0], next = track(id);
  const talk = s.rj === "on" && tape.breaks.find(b => b.after === now.id && b.before === id);
  const change = talk ? copy(talk.change) : { out_at: Math.max(now.start + 5, now.seconds - s.crossfade_s), in_at: next.start, fade_s: Math.max(.03, s.crossfade_s), why: "crossfade" };
  if (position() > change.out_at - 1) Object.assign(change, { out_at: Math.min(now.seconds, position() + 1), fade_s: .5 });
  const at = s.now.began + change.out_at - s.now.in_at;
  timer = setTimeout(() => {
    s.next = { track: next, change, at, join: talk ? talk.join : null, voices: talk ? talk.voices : [] };
    show();
    timer = setTimeout(() => {
      played.push(now.id);
      start(id, { track: next, began: at + (talk ? talk.join.seconds : 0), in_at: change.in_at, cue: s.now.cue, fade_s: Math.max(.3, change.fade_s), join: talk ? talk.join : null });
    }, (at - wall()) * 1000);
  }, Math.max(0, (at - 6 - wall()) * 1000));
}
function pause() { if (s.paused) return; pausedAt = wall(); s.paused = true; clearTimeout(timer); s.next = null; send("paused"); show(); }
function resume() { if (!s.paused) return; s.now.began += wall() - pausedAt; s.paused = false; send("resumed"); show(); plan(); }
function skipTo(id) { played.push(s.now.track.id); start(id); }

// ---- asking ----

const words = text => text.toLowerCase().match(/[a-z]{3,}/g) ?? [];
function closest(text) {
  const asked = words(text), score = r => words(`${r.text} ${r.also ?? ""}`).filter(w => asked.includes(w)).length;
  const best = [...tape.requests].sort((a, b) => score(b) - score(a))[0];
  return tape.requests.find(r => r.text === text) ?? (score(best) >= 2 ? best : null);
}
const wait = ms => new Promise(r => setTimeout(r, ms));
async function ask(text) {
  const quick = { "undo": 1, "keep this vibe": 1, "a bit slower": 1, "a bit faster": 1, "more like this": 1 }[text];
  const id = `${wall()}`, found = quick ? null : closest(text);
  send("listener", { id, text });
  await wait(900);
  if (!found) { send("heard", { id, text, lines: [], changes: [], notes: [NOTE], arrives: null }); return show(); }
  s.state = { ...copy(found.state), revision: s.state.revision + 1 };
  order = [found.song, ...order.filter(x => x !== found.song)].slice(0, 4);
  [awaiting, s.awaited] = [found.song, text];
  const lines = s.rj === "off" ? [] : found.voices.map(v => ({ host: v.host, text: v.text })), in_s = 25;
  send("heard", { id, text, lines, changes: found.changes, notes: [], arrives: { in_s, another_first: false, after_this: false } });
  if (s.rj === "on") found.voices.forEach(v => send("voice", v));
  s.next = null;
  show();
  // The recording leaves out the minute it took to make the song
  setTimeout(() => { if (awaiting !== found.song || s.paused) return; if (s.rj === "on") found.arrival.forEach(v => send("voice", v)); setTimeout(() => { if (awaiting === found.song) skipTo(found.song); }, s.rj === "on" ? 1000 * found.arrival.reduce((a, v) => a + v.seconds + .3, 0) : 0); }, in_s * 1000);
  plan();
}

const no = () => { throw new Error(NOTE); };
const api = {
  "/api/say": ({ text }) => ask(text), "/api/talking": () => {}, "/api/hush": () => {}, "/api/listen": no, "/api/kit": () => tape.kit,
  "/api/pause": pause, "/api/resume": resume, "/api/next": () => skipTo(order[0]),
  "/api/previous": () => { const back = position() - s.now.track.start > 4 ? null : played.pop(); start(back ?? s.now.track.id); },
  "/api/seek": ({ position: p }) => { s.now = { ...s.now, began: wall() + .35, in_at: p, cue: s.now.cue + 1, fade_s: .06, join: null }; s.next = null; if (s.paused) pausedAt = s.now.began; show(); plan(); },
  "/api/crossfade": ({ seconds }) => { s.crossfade_s = localStorage.demofade = seconds; s.next = null; show(); plan(); },
  "/api/rj": ({ mode }) => { s.rj = mode; if (mode !== "on") { send("hush"); send("rj", { mode }); } s.next = null; show(); plan(); },
  "/api/like": ({ track_id, liked: yes }) => { yes === null ? liked.delete(track_id) : liked.set(track_id, yes); send("liked", { title: songs.get(track_id).title, liked: yes }); if (yes === false) { order = order.filter(x => x !== track_id); fill(); skipTo(order[0]); } else show(); },
  "/api/taste/forget": () => { liked.clear(); show(); },
  "/api/play": ({ title }) => { const t = tape.songs.find(x => x.title === title); t ? skipTo(t.id) : no(); },
  "/api/order": ({ ids }) => { order = [...ids.filter(x => order.includes(x)), ...order.filter(x => !ids.includes(x))]; s.next = null; show(); plan(); },
  "/api/remove": ({ track_id }) => { order = order.filter(x => x !== track_id); fill(); s.next = null; show(); plan(); },
  "/api/tune": ({ genre, blend }) => {
    if (blend) genre = Object.entries(blend).sort((a, b) => b[1] - a[1])[0][0];  // the nearest thing that was recorded
    if (!genre) no();
    const all = tape.order.filter(id => (genre === "for you" || songs.get(id).genre === genre) && id !== s.now.track.id);
    s.state = { ...copy(tape.states[genre] ?? s.state), revision: s.state.revision + 1 };
    const id = all[Math.floor(Math.random() * all.length)];
    show();
    if (id) skipTo(id);
  },
};

const really = window.fetch.bind(window);
window.fetch = async (url, options) => {
  if (!String(url).startsWith("/")) return really(url, options);
  const act = api[url];
  if (!act) return String(url).startsWith("/api/") ? new Response(JSON.stringify({ detail: NOTE }), { status: 422 }) : really(url.slice(1), options);
  try { return new Response(JSON.stringify(await act(typeof options?.body === "string" ? JSON.parse(options.body) : {}) ?? { ok: true })); }
  catch (e) { return new Response(JSON.stringify({ detail: e.message }), { status: 422 }); }
};
window.WebSocket = class { constructor() { socket = this; setTimeout(show); } };

// ---- what the page says differently ----

const $ = id => document.getElementById(id);
document.body.classList.add("demo");
$("tapenote").hidden = false;
// On a wide page the suggestions take the place of the station's controls, which a recording can't follow
const wide = matchMedia("(min-width: 1180px)");
const place = () => wide.matches ? document.querySelector(".station").append($("tapenote")) : $("say").before($("tapenote"));
wide.onchange = place;
place();
$("requests").replaceChildren(...tape.requests.map(r => Object.assign(document.createElement("button"), { textContent: r.text, onclick: () => { $("text").value = r.text; $("say").requestSubmit(); } })));

s.now = { track: null, began: wall() + 1, in_at: 0, cue: 0, fade_s: .3, join: null };
s.now.track = track(tape.openings[Math.floor(Math.random() * tape.openings.length)]);
s.now.in_at = s.now.track.start;
fill();
// Nothing moves until somebody presses play
s.paused = true;
pausedAt = s.now.began;
await import("./app.js");
