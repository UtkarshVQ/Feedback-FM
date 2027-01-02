// Going live: the link for others to listen along, and what they ask for

const $ = id => document.getElementById(id);
const make = (tag, props = {}, ...children) => { const e = Object.assign(document.createElement(tag), props); e.append(...children); return e; };
let post, toast, now = null, drawn = "", busy = false, naming = false, seen = new Set();

const oops = e => toast(e.message);

// The Discord bot belongs to the app, which also has its guide. Here it can be seen and switched
const LOOK_MS = 2000;
let bot = null, switching = false;
const botOff = () => !!bot?.here && bot.token && bot.state === "off";
async function lookAtBot() {
  if (switching) return;
  const found = await fetch("/api/discord").then(r => r.ok ? r.json() : null).catch(() => null);
  if (found && !switching) { bot = found; showBot(); }
}
function showBot() {
  const { here, token, state, trouble, name, playing = [], servers = [] } = bot ?? {}, live = now?.state === "live";
  $("bot").hidden = !here;
  if (!here) return;
  $("bot").className = `hostonly ${token ? state : "none"}`;
  $("botname").textContent = token && name || "Your Discord bot";
  $("botwords").textContent = !token ? "Plays your station in a voice channel, with buttons for everyone." : state === "starting" ? "Connecting to Discord." : state === "off" ? trouble || "It's off, so Discord can't play your station."
    : playing.length ? `Playing in ${playing.join(" and ")}.` : !servers.length ? "On, but not in a server yet. The guide in the app shows how." : live ? "On. Type /play in your server." : "On, and waiting for you to go live.";
  $("botswitch").textContent = !token ? "Set it up" : state === "off" ? "Switch on" : "Switch off";
  $("botswitch").disabled = switching;
}
/** Only for the owner, and only inside the app. `guide` opens the app's page about it. */
export function withBot(guide) {
  $("botswitch").onclick = async () => {
    if (!bot.token) return guide();
    const on = bot.state === "off";
    switching = true;
    bot = { ...bot, state: on ? "starting" : bot.state, trouble: "" };
    showBot();
    const after = await post(`/api/discord/${on ? "start" : "stop"}`).catch(e => { oops(e); return bot; });
    switching = false;
    bot = after;
    showBot();
  };
  lookAtBot();
  $("broadcast").addEventListener("toggle", e => { if (e.newState === "open") lookAtBot(); });
  setInterval(() => { if ($("broadcast").matches(":popover-open")) lookAtBot(); }, LOOK_MS);
}
const accept = id => post("/api/requests/accept", { id }).then(r => toast(r.changes.length ? `On its way: ${r.words}` : `That's what's playing already: ${r.words}`), oops);
const dismiss = id => post("/api/requests/dismiss", { id }).catch(oops);

export function setUp(tools) {
  ({ post, toast } = tools);
  $("golive").onclick = async () => {
    const on = now?.state === "off";
    busy = true;
    show({ ...now, state: on ? "starting" : now.state });
    await post("/api/live", { on }).catch(oops);
    busy = false;
    show(now);
  };
  document.querySelectorAll("[data-livekind]").forEach(b => { b.onclick = () => post("/api/live", { kind: b.dataset.livekind }).catch(oops); });
  $("share").onchange = e => post("/api/live", { share: e.target.checked }).catch(oops);
  const named = () => ({ name: $("stationname").value.trim(), about: $("stationabout").value.trim() });
  $("listed").onchange = e => {
    const listed = e.target.checked, { name, about } = named();
    if (listed && !name) { e.target.checked = false; naming = true; show(now); $("stationname").focus(); return; }
    post("/api/live", { listed, name, about }).then(() => { naming = false; }, x => { oops(x); show(now); });
  };
  $("naming-station").onsubmit = e => { e.preventDefault(); const said = named(); if (!said.name) return $("stationname").focus(); post("/api/live", { ...said, listed: true }).then(() => { naming = false; document.activeElement?.blur(); toast("Kept"); }, oops); };
  $("copypublic").onclick = () => navigator.clipboard.writeText(now.list_link).then(() => toast("Copied. This one stays the same every time you go live"), () => toast("That didn't work. Try once more"));
  $("copylink").onclick = () => navigator.clipboard.writeText(now.address).then(() => toast("Link copied"), () => { $("link").select(); toast("Press Ctrl+C to copy it"); });
  $("copyremote").onclick = () => navigator.clipboard.writeText(now.remote).then(async () => {
    await lookAtBot();
    toast(botOff() ? "Copied, but your bot is off. Switch it on first" : bot?.state === "starting" ? "Copied. Your bot is still connecting" : "Copied. Paste it after /play in Discord");
    if (botOff()) $("botswitch").animate([{ scale: 1 }, { scale: 1.1 }, { scale: 1 }], { duration: 420, iterations: 2 });
  }, () => toast("That didn't work. Try once more"));
  $("link").onclick = () => $("link").select();
  $("acceptall").onclick = () => accept(null);
  $("dismissall").onclick = () => dismiss(null);
  $("autorequests").onchange = e => post("/api/requests/auto", { on: e.target.checked }).catch(oops);
}

export function show(live) {
  $("live").hidden = !live;  // the demo has nobody to invite
  if (!live) return;
  now = busy && live.state === "off" ? { ...live, state: "starting" } : live;
  const { state, listeners, asks } = now, on = state === "live";
  showBot();
  const together = now.kind === "together", shared = together && now.share;
  document.querySelectorAll("[data-livekind]").forEach(b => { b.ariaChecked = String(b.dataset.livekind === now.kind); });
  $("sharing").hidden = !together;
  $("share").checked = now.share;
  $("kindabout").textContent = shared ? "For friends. They get this same page, and what they press happens on your radio: play, skip, the mixer, the queue, saving songs, talking to the RJ. Everybody sees what is typed or said to the RJ, yours too, and your saved songs. Deleting, renaming and going live stay with you."
    : together ? "For friends. Everyone sees what's coming, adds songs from your saved ones, asks for music, and can vote to skip. They see the titles of your saved songs, but not what you type."
    : "For an audience. They listen and send in requests, and you decide what gets played. They can't see your saved songs, or what you type.";
  $("listing").hidden = together;
  $("listed").checked = now.listed;
  $("naming-station").hidden = !now.listed && !naming;
  if (!$("naming-station").contains(document.activeElement)) { if (!naming) { $("stationname").value = now.name; $("stationabout").value = now.about; } }
  $("listnow").textContent = !now.listed ? naming ? "Strangers see this name, so don't use your own if you'd rather not." : "Then anybody can find it, listen and send requests. They see its name, genres, the song and how many listen."
    : !on ? "It goes on the list when you go live." : now.listing === "on" ? "It's on the list, and anybody can tune in." : now.listing ? `${now.listing}.`.replace(/\.\.$/, ".") : "Putting it on the list.";
  $("copypublic").hidden = !now.list_link;
  $("askhead").textContent = together ? "Your guests ask for" : "Listeners ask for";
  $("skipvotes").hidden = !on || !together || shared || !now.skips.have;
  $("skipvotes").textContent = `${now.skips.have} of ${now.skips.need} votes to skip this song.`;
  const people = `${listeners} ${listeners === 1 ? "listener" : "listeners"}`;
  $("live").classList.toggle("onair", on);
  $("livelabel").textContent = on ? `Live · ${listeners}` : state === "starting" ? "Going live" : "Go live";
  $("live").ariaLabel = $("live").title = on ? `Live, with ${people}${asks.length ? ` and ${asks.length} waiting ${asks.length === 1 ? "request" : "requests"}` : ""}` : "Let other people listen along";
  $("waiting").textContent = asks.length || "";
  $("livenow").textContent = on ? listeners ? together ? `Here now: ${now.names.join(", ")}.` : `${people} right now.` : "Nobody has opened the link yet." : now.trouble ? `${now.trouble}.` : "";
  $("liveabout").hidden = on;
  $("golive").disabled = state === "starting";
  $("golive").textContent = on ? "Stop" : state === "starting" ? "Getting a link, up to a minute" : "Go live";
  $("golive").classList.toggle("primary", !on);
  $("invite").hidden = $("discord").hidden = !on;
  $("requestbox").hidden = !on || shared && !asks.length;  // friends with the controls don't need to ask
  $("link").value = now.address;
  $("autorequests").checked = now.auto;
  $("wanted").textContent = now.summary || "No requests yet. They show up here, added together.";
  $("decide").hidden = !asks.length;
  const key = JSON.stringify(asks);
  if (key === drawn) return;
  drawn = key;
  $("asks").replaceChildren(...asks.map(a => make("li", {}, make("p", {}, `“${a.text}”`, make("small", { textContent: `Heard as: ${a.read_as}` })),
    make("button", { textContent: "Play", ariaLabel: `Play: ${a.read_as}`, onclick: () => accept(a.id) }), make("button", { className: "quiet", textContent: "No", ariaLabel: `Turn down: ${a.read_as}`, onclick: () => dismiss(a.id) }))));
  $("each").hidden = !asks.length;
  if (asks.some(a => !seen.has(a.id)) && !$("broadcast").matches(":popover-open") && !now.auto) toast(asks.length === 1 ? `A listener asks for ${asks[0].read_as}` : `${asks.length} requests are waiting`);
  seen = new Set(asks.map(a => a.id));
}
