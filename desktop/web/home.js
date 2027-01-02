// The app's first page: set up, start the station, or join somebody else's

import { hush, play, setSounding, sounding } from "./sounds.js";

const $ = id => document.getElementById(id);
// A station may be playing on behind this page, which is then shown over it: "mine" is the one in this app, "dial" a public one (web/hall.js)
const behind = window === parent ? null : parent, where = behind && location.ancestorOrigins?.[0];
let from = where ? new URLSearchParams(location.search).get("from") : null, next = {};
const tell = (hall, more) => behind.postMessage({ hall, ...more }, where);
const travel = url => { leaving = true; if (from) tell("go", { url: new URL(url, location.href).href }); else location.href = url; };
let now = null, view = "wait", skipKey = sessionStorage.nokey === "yes", editKey = false, leaving = false, wantsToStart = false, bot = null;

async function post(url, body = {}) {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).catch(() => { throw new Error("The app isn't answering. Close it and open it again."); });
  const out = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof out.detail === "string" ? out.detail : "That didn't work");
  return out;
}
let timer;
const toast = text => { $("toast").textContent = text; $("toast").classList.add("up"); clearTimeout(timer); timer = setTimeout(() => $("toast").classList.remove("up"), 3500); };
const oops = e => toast(e.message);
const say = (id, text) => { $(id).textContent = text; $(id).hidden = !text; };
const still = () => document.documentElement.hasAttribute("data-still") || matchMedia("(prefers-reduced-motion: reduce)").matches;
const look = what => () => post("/api/look", { what }).catch(oops);

function open(name) {
  if (name === view) return;
  entrance.change(() => {
    view = document.body.dataset.view = name;
    $("back").hidden = !["setup", "settings", "discord"].includes(name);
    $("gear").hidden = $("discord").hidden = name !== "home";
    scrollTo(0, 0);
    if (now) show();
  }, ["starting", "joining"].includes(name));
}

const gb = bytes => (bytes / 1e9).toFixed(1);
const time = s => s > 5400 ? `about ${Math.round(s / 3600)} hours` : s > 90 ? `about ${Math.round(s / 60)} minutes` : "a minute or so";

function show() {
  const { card, setup, radio } = now, working = setup.state === "working";
  // Your station
  $("go").dataset.sound = radio.state !== "on" && setup.complete ? "start" : "go";
  $("mine").textContent = radio.state === "on" ? from === "mine" && next.title && !next.paused ? "It's playing next door. Go back in, or leave it on while you look around." : "It's on. Your songs and the RJ are waiting where you left them." : setup.complete ? "Press start, and it plays saved songs while the first new one is made."
    : working ? `Setting up: ${Math.floor(setup.done / setup.total * 100)}% downloaded. You can leave this page.` : card?.good ? "It needs a few things first. Setting up is one download, and you only do it once." : `Making songs takes ${now.wants}. You can still look around, or join a friend.`;
  if (from === "mine" && radio.state !== "on" && next.title) { next = {}; showNext(); }
  $("tuneabout").textContent = from === "dial" && next.title ? "Back to the dial" : "Turn the dial";
  $("go").textContent = radio.state === "on" ? "Back to the station" : setup.complete ? "Start" : working ? "See how it's going" : "Set up";
  $("stop").hidden = radio.state !== "on";
  say("trouble", radio.state === "off" ? radio.trouble : "");
  $("discord").querySelector(".dot").hidden = now.discord !== "on";
  // Setting up
  const enough = now.room >= Math.min(now.needs_room, setup.total / 1e9 * 1.2 + 1) || setup.complete || working;
  $("stepcard").className = `card ${card?.good && enough ? "done" : "no"}`;
  $("cardwords").textContent = !card ? `There's no NVIDIA graphics card here, or its driver isn't installed. Making songs takes ${now.wants}.` : !card.good ? `The ${card.name} has ${card.gb}GB of memory. Making songs takes ${now.wants}. ${now.smaller}`
    : enough ? `${card.name}, ${card.gb}GB. That will do nicely.` : `${card.name}, ${card.gb}GB. But there's only ${now.room}GB free on the disk, and it takes ${now.needs_room}GB.`;
  const keyed = now.key && !editKey;
  $("stepkey").classList.toggle("done", keyed || skipKey);
  $("keyform").hidden = keyed || skipKey;
  $("keywords").textContent = keyed ? "Your key works." : skipKey ? "Without a key. You can add one later in the settings." : "Google's Gemini is the voice and the pen: it talks as the RJ and writes the lyrics. A key is free and takes a minute. Leave billing off.";
  $("stepfiles").classList.toggle("done", setup.complete);
  const some = setup.done > 0 && !setup.complete;
  $("filewords").textContent = setup.complete ? "Everything is here." : setup.last ? working ? `${setup.words}.` : "Downloaded. One last part is left to install."
    : working ? `${gb(setup.done)} of ${gb(setup.total)}GB${setup.left_s ? `, ${time(setup.left_s)} left` : ""}. You can close the app: it goes on where it stopped.`
    : `${some ? `${gb(setup.done)} of ` : ""}${gb(setup.total)}GB, once. After that, songs are made on this computer.`;
  $("bar").hidden = setup.complete || !working && !some;
  $("bar").classList.toggle("busy", setup.last && working);
  $("bar").firstChild.style.width = `${setup.done / setup.total * 100}%`;
  $("bar").ariaValueNow = Math.floor(setup.done / setup.total * 100);
  say("fileno", setup.trouble);
  $("fetch").hidden = setup.complete;
  $("bring").hidden = setup.complete || working;
  $("fetch").textContent = working ? "Pause" : some || setup.last ? "Go on" : "Download";
  $("fetch").classList.toggle("primary", !working);
  $("fetch").disabled = !working && !enough;
  $("startit").disabled = !setup.complete || !(keyed || skipKey);
  $("mock").hidden = setup.complete;
  // Settings
  $("setkeywords").textContent = now.key ? "There is one, and it stays on this computer." : "There isn't one, so the RJ only knows simple requests.";
  $("changekey").textContent = now.key ? "Change" : "Add";
  $("livevoice").checked = now.live;
  $("livevoice").disabled = !now.key;
  $("speeds").hidden = !now.speeds;
  if (document.activeElement !== $("speed")) $("speed").value = now.speed;
  $("version").textContent = `${now.name} ${now.version}.`;
  document.title = now.name;
  $("startnote").textContent = radio.mock ? "" : now.settles;
}

// The Discord bot
function showBot() {
  const { token, state, trouble, name, link, servers, playing, live, radio } = bot, on = state === "on";
  $("botguide").hidden = token;
  $("botcard").hidden = $("botother").hidden = !token;
  $("botadd").hidden = $("botplay").hidden = !on;
  $("botcard").className = `card set ${state}`;
  $("botname").textContent = name || "Your bot";
  $("botwords").textContent = state === "starting" ? "Connecting to Discord." : !on ? "It's off." : playing.length ? `Playing in ${playing.join(" and ")}.` : servers.length ? "It's online, and waiting for /play." : "It's online. Now it needs a server.";
  say("bottrouble", on ? "" : trouble);
  $("botswitch").textContent = state === "off" ? "Switch it on" : "Switch it off";
  $("botswitch").classList.toggle("primary", state === "off");
  $("botservers").textContent = servers.length ? `It's in ${servers.join(", ")}. The same link adds it to another one.` : "Open the link, choose your server and press Authorize.";
  if ($("botlink").value !== link) $("botlink").value = link;
  $("openinvite").classList.toggle("primary", !servers.length);
  $("botlive").textContent = live ? "Your station is live." : radio === "on" ? "Go back to your station and press Go live." : "Start your station and press Go live.";
  $("botlive").classList.toggle("yes", live);
}
async function refreshBot() {
  try { bot = await fetch("/api/discord").then(r => r.json()); showBot(); } catch { /* it's being closed */ }
}
const botDoes = what => post(`/api/discord/${what}`).then(refreshBot, oops);

async function refresh() {
  if (view === "discord") refreshBot();
  try {
    const was = now?.radio.state;
    now = await fetch("/api/status").then(r => r.json());
    if (wantsToStart && now.radio.state === "on") { wantsToStart = false; travel(`${now.radio.url.replace(/\/$/, "")}/#opening`); return; }
    if (view === "starting" && now.radio.state === "off" && was) { wantsToStart = false; open("home"); }
    show();
  } catch { /* it's being closed */ }
}

async function start(mock = false) {
  wantsToStart = true;
  if (from) tell("hush");
  open("starting");
  await post("/api/start", { mock }).catch(e => { wantsToStart = false; open("home"); oops(e); });
}
async function join(link) {
  say("joinno", "");
  open("joining");
  try { const { url } = await post("/api/join", { link }); travel(url); }
  catch (e) { open("home"); $("link").value = link; say("joinno", e.message); }
}
// Some choices only count from the next start
async function choose(name, value) {
  await post("/api/choice", { name, value }).catch(oops);
  if (now.radio.state === "on") toast("That counts from the next time you start the station");
  refresh();
}
async function bring() {
  say("broughtwords", "");
  toast("Looking through it. That can take a minute");
  try { const { words } = await post("/api/bring"); if (words) { toast(words); say("broughtwords", words); } } catch (e) { oops(e); }
  refresh();
}

// A moment for the sound of the button, which ends with the page
const leaveFor = url => { leaving = true; setTimeout(travel, 180, url); };
const isBehind = url => from === "mine" && new URL(url).origin === where;
$("go").onclick = () => now.radio.state === "on" ? isBehind(now.radio.url) ? tell("back") : leaveFor(now.radio.url) : now.setup.complete ? start() : open("setup");
$("stop").onclick = async () => {
  $("stop").disabled = true;
  if (from === "mine") tell("hush");
  await post("/api/stop").catch(oops);
  if (from === "mine") return travel("/");  // the page behind this one has lost its station
  $("stop").disabled = false;
  refresh();
};
$("join").onsubmit = e => { e.preventDefault(); const link = $("link").value.trim(); if (link) join(link); };
$("tuneabout").onclick = () => from === "dial" ? tell("back") : leaveFor("/shared/tuner.html");
$("back").onclick = () => open("home");
$("gear").onclick = () => { $("gear").classList.add("turned"); setTimeout(() => { open("settings"); $("gear").classList.remove("turned"); }, still() ? 0 : 240); };

// What is playing next door, and the way back to it
const PLAY = "M7 4v16l13-8z", HOLD = "M6 4h4v16H6zM14 4h4v16h-4z", STOP = "M6 6h12v12H6z";
function showNext() {
  const { title, paused } = next;
  $("nextdoor").hidden = !title;
  hush(!!title && !paused);
  if (!title) return;
  $("nextdoor").classList.toggle("paused", paused);
  $("nextdoor").querySelector("b").textContent = title;
  $("nextdoor").querySelector("small").textContent = paused ? "Paused next door" : "Playing next door";
  $("hold").ariaLabel = $("hold").title = from === "dial" ? "Stop" : paused ? "Play" : "Pause";
  $("hold").querySelector("path").setAttribute("d", from === "dial" ? STOP : paused ? PLAY : HOLD);
}
if (from) {
  addEventListener("message", e => {
    if (e.source !== behind || e.origin !== where || e.data?.hall !== "playing" || from === "mine" && now.radio.state !== "on") return;
    next = { title: String(e.data.title ?? "").slice(0, 200), paused: !!e.data.paused };
    showNext();
    show();
  });
  $("comeback").onclick = () => tell("back");
  $("hold").onclick = () => tell("toggle");
  addEventListener("keydown", e => {
    if (e.ctrlKey || e.altKey || e.metaKey || e.repeat || e.target.closest?.("input, select")) return;
    if (e.key === "Escape") { e.preventDefault(); if (view === "home") tell("back"); else if (["setup", "settings", "discord"].includes(view)) open("home"); }
    else if (e.key === " " && next.title && !e.target.closest?.("button, a")) { e.preventDefault(); tell("toggle"); }
  });
}
$("discord").onclick = async () => { await refreshBot(); open("discord"); };
$("openbots").onclick = look("bots");
$("openinvite").onclick = look("invitation");
$("copybot").onclick = () => navigator.clipboard.writeText($("botlink").value).then(() => toast("Link copied"), () => { $("botlink").select(); toast("Press Ctrl+C to copy it"); });
$("botlink").onclick = () => $("botlink").select();
$("botswitch").onclick = () => botDoes(bot.state === "off" ? "start" : "stop");
$("forgetbot").onclick = () => botDoes("forget");
$("tokenform").onsubmit = async e => {
  e.preventDefault();
  const button = e.submitter ?? e.target.querySelector("button"), token = $("token").value;
  if (!token.trim()) return;
  say("tokenno", "");
  button.disabled = true;
  try { await post("/api/discord/token", { token }); $("token").value = ""; await refreshBot(); } catch (x) { say("tokenno", x.message); }
  button.disabled = false;
};
$("getkey").onclick = look("key");
$("terms").onclick = look("terms");
$("licences").onclick = look("licences");
$("openfolder").onclick = look("folder");
$("opensaved").onclick = look("saved");
$("keyform").querySelector("form").onsubmit = async e => {
  e.preventDefault();
  const button = e.submitter, key = $("key").value;
  if (!key.trim()) return;
  say("keyno", "");
  button.disabled = true;
  try { await post("/api/key", { key }); $("key").value = ""; editKey = skipKey = false; await refresh(); toast("The key works"); } catch (x) { say("keyno", x.message); }
  button.disabled = false;
};
$("nokey").onclick = () => { skipKey = true; sessionStorage.nokey = "yes"; show(); };
$("changekey").onclick = () => { editKey = true; skipKey = false; sessionStorage.nokey = "no"; open("setup"); $("key").focus(); };
$("fetch").onclick = () => post(now.setup.state === "working" ? "/api/setup/pause" : "/api/setup").then(refresh, oops);
$("bring").onclick = $("bring2").onclick = bring;
$("startit").onclick = () => start();
$("mock").onclick = () => start(true);
$("sounds").checked = sounding();
$("sounds").onchange = e => { setSounding(e.target.checked); if (e.target.checked) play("on"); };
$("livevoice").onchange = e => choose("LIVE", e.target.checked ? "" : "off");
$("speed").onchange = e => choose("ENGINE_SPEED", e.target.value);
document.documentElement.dataset.look = "dark";

await refresh();
function arrive() {
  const link = new URLSearchParams(location.hash.slice(1)).get("join");
  if (!link) return false;
  history.replaceState(null, "", "/");
  join(link);
  return true;
}
onhashchange = arrive;
const part = location.hash.slice(1);
if (part === "discord") await refreshBot();
if (!arrive()) open(["settings", "discord"].includes(part) ? part : "home");
if (["settings", "discord"].includes(part)) history.replaceState(null, "", "/");
if (from) tell("ready");
if (!sessionStorage.greeted) { sessionStorage.greeted = "yes"; play("hello"); }  // when the app opens, not on the way back from a station
addEventListener("pageshow", e => { if (e.persisted) { leaving = false; open("home"); refresh(); } });  // back from a station
setInterval(() => leaving || refresh(), 1000);
