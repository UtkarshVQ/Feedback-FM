// The dialog for putting a station together from its parts.

import * as ask from "./ask.js";
import { nameOf } from "./colours.js";

const $ = id => document.getElementById(id);
const NOTES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"], SAME = { Db: "C#", "D#": "Eb", Gb: "F#", "G#": "Ab", "A#": "Bb" };
const KINDS = { vocal: "Songs", unhinged: "Comedy", instrumental: "Instrumental" };
const SINGERS = { any: "Whoever suits it", woman: "A woman", man: "A man", duet: "A duet", choir: "A choir", rap: "A rapper" };
const make = (tag, props = {}, ...children) => { const e = Object.assign(document.createElement(tag), props); e.append(...children); return e; };
let kit = null, d = null, page = null, stations = [], own = null;  // own: the saved station being changed

export function setUp(tools) {
  page = tools;
  $("closedesign").onclick = () => $("design").close();
  $("plan").onsubmit = e => e.preventDefault();
  $("dgenre").onchange = e => { read(); startFrom(e.target.value); draw(); };
  $("dbpm").oninput = e => { d.bpm = +e.target.value; $("dbpmout").textContent = `${d.bpm} BPM`; };
  $("dnote").onchange = $("dmode").onchange = () => { d.key = `${$("dnote").value} ${$("dmode").value}`; };
  $("daddtopic").onclick = () => add("dtopic", "topics", 5, "songs' subjects");
  $("daddextra").onclick = () => add("dextra", "instruments", kit.most.instruments, "instruments", x => x.toLowerCase());
  for (const [box, button] of [["dtopic", "daddtopic"], ["dextra", "daddextra"]]) $(box).onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); $(button).click(); } };
  $("dname").onkeydown = $("dsound").onkeydown = $("dlyrics").onkeydown = e => { if (e.key === "Enter") e.preventDefault(); };
  $("dplay").onclick = () => send(false);
  $("dsave").onclick = () => send(true);
  $("ddelete").onclick = async () => {
    if (!await ask.sure(`Delete the station ${own}?`, "Delete")) return;
    try { await page.post("/api/station/delete", { name: own }); page.toast(`Deleted ${own}`); $("design").close(); } catch (e) { page.toast(e.message); }
  };
}

export async function openDesign(state, saved) {
  try { kit = await fetch("/api/kit").then(r => { if (!r.ok) throw new Error(); return r.json(); }); }
  catch { page.toast("The station isn't answering. Try again in a moment."); return; }
  d = structuredClone(state);
  stations = saved;
  own = saved.some(s => s.name === d.name) ? d.name : null;
  for (const box of ["dtopic", "dextra"]) $(box).value = "";
  draw();
  $("design").showModal();
  document.querySelector(".columns").scrollTop = 0;
}

function startFrom(genre) {
  const g = kit.genres[genre];
  d.genre = genre;
  d.blend = [];
  d.balance = [];
  if (g) Object.assign(d, { bpm: g.bpm, key: g.key, moods: [...g.moods], instruments: g.instruments.filter(i => !d.exclusions.includes(i)), lead: "", singer: "any", sound: "" });
}

function add(box, list, most, what, tidy = x => x) {
  const text = tidy($(box).value.trim().replace(/\s+/g, " "));
  if (!text || d[list].includes(text)) return;
  if (d[list].length >= most) return page.toast(`Up to ${most} ${what}`);
  d[list].push(text);
  if (list === "instruments") d.exclusions = d.exclusions.filter(x => x !== text);
  $(box).value = "";
  read();
  draw();
}

// What is typed into the plain boxes, before anything is drawn again
function read() { d.name = $("dname").value.trim(); d.sound = $("dsound").value.trim(); d.lyric_style = $("dlyrics").value.split(";").map(x => x.trim()).filter(Boolean).slice(0, 3); d.language = $("dlanguage").value; d.clean_mode = $("dclean").checked; }

const chip = (text, on, act, extra = {}) => make("button", { type: "button", textContent: text, ariaPressed: String(on), onclick: () => { read(); act(); draw(); }, ...extra });
const choice = (text, on, act) => make("button", { type: "button", textContent: text, role: "radio", ariaChecked: String(on), onclick: () => { read(); act(); draw(); } });

function tap(name) {
  if (d.instruments.includes(name)) {
    d.instruments = d.instruments.filter(x => x !== name);
    if (d.lead === name) d.lead = "";
    if (!kit.always_around.includes(name) && Object.values(kit.instruments).flat().includes(name)) d.exclusions.push(name);
    d.balance = [];
  } else if (d.exclusions.includes(name)) d.exclusions = d.exclusions.filter(x => x !== name);
  else if (d.instruments.length >= kit.most.instruments) page.toast(`Up to ${kit.most.instruments} instruments`);
  else d.instruments.push(name);
}

function draw() {
  const focus = document.activeElement?.textContent, group = document.activeElement?.closest?.(".chips, .switch")?.id || document.activeElement?.closest?.(".kit")?.dataset.group;
  $("dname").value = d.name;
  $("dgenre").replaceChildren(...(d.blend?.length ? [new Option(`Your mix: ${d.blend.map(([g]) => nameOf(g)).join(" + ")}`, "", false, true)] : []), ...[...new Set([d.genre, ...Object.keys(kit.genres)])].sort().map(g => new Option(g === "for you" ? "A bit of everything" : nameOf(g), g, false, g === d.genre && !d.blend?.length)));
  Object.assign($("dbpm"), { min: kit.bpm[0], max: kit.bpm[1], value: d.bpm });
  $("dbpmout").textContent = `${d.bpm} BPM`;
  const [note, mode] = d.key.split(" ");
  $("dnote").replaceChildren(...NOTES.map(n => new Option(n, n, false, n === (SAME[note] ?? note))));
  $("dmode").value = mode;
  $("dkind").replaceChildren(...Object.entries(KINDS).map(([k, label]) => choice(label, d.station_type === k, () => { d.station_type = k; })));
  $("dsingers").hidden = $("dwriting").hidden = d.station_type === "instrumental";
  $("dsinger").replaceChildren(...Object.entries(SINGERS).map(([k, label]) => choice(label, d.singer === k, () => { d.singer = k; })));
  $("dmoodcount").textContent = `${d.moods.length} of ${kit.most.moods}`;
  $("dmoods").replaceChildren(...[...new Set([...kit.moods, ...d.moods])].map(m => chip(m, d.moods.includes(m), () => {
    if (d.moods.includes(m)) d.moods = d.moods.filter(x => x !== m);
    else if (d.moods.length >= kit.most.moods) page.toast(`Up to ${kit.most.moods} moods`);
    else d.moods.push(m);
  })));
  $("dtopics").replaceChildren(...d.topics.map(t => make("button", { type: "button", textContent: `${t}  ×`, ariaLabel: `Remove ${t}`, onclick: () => { read(); d.topics = d.topics.filter(x => x !== t); draw(); } })));
  $("dcount").textContent = `${d.instruments.length} of ${kit.most.instruments}`;
  const known = Object.values(kit.instruments).flat(), others = [...d.instruments, ...d.exclusions].filter(x => !known.includes(x));
  $("dinstruments").replaceChildren(...Object.entries({ ...kit.instruments, ...(others.length ? { Yours: others } : {}) }).map(([name, all]) => {
    const row = make("div", { className: "kit" }, make("span", { textContent: name }), make("div", { className: "chips" }, ...all.map(i => {
      const banned = d.exclusions.includes(i), shaky = kit.hit_or_miss.includes(i);
      return chip(i, d.instruments.includes(i), () => tap(i), { className: `${banned ? "banned" : ""} ${shaky ? "shaky" : ""}`, title: banned ? "Never play this" : shaky ? "Hit or miss" : "", ariaLabel: `${i}${banned ? ", banned" : ""}` });
    })));
    row.dataset.group = name;
    return row;
  }));
  $("dlead").replaceChildren(choice("Nobody in particular", !d.lead, () => { d.lead = ""; d.balance = []; }), ...d.instruments.map(i => choice(i, d.lead === i, () => { d.lead = i; d.balance = []; })));
  $("dsound").value = d.sound;
  $("dlyrics").value = d.lyric_style.join("; ");
  $("dlanguage").replaceChildren(new Option("English", ""), ...[...new Set([...kit.languages ?? [], ...(d.language ? [d.language] : [])])].map(l => new Option(l, l, false, l === d.language)));
  $("dclean").checked = d.clean_mode;
  $("ddelete").hidden = !own;
  // The buttons are new ones: put the keyboard back where it was
  const place = group && (document.getElementById(group) ?? document.querySelector(`[data-group="${group}"]`));
  if (place) [...place.querySelectorAll("button")].find(b => b.textContent === focus)?.focus();
}

async function send(save) {
  read();
  if (save && !d.name) { $("dname").focus(); return page.toast("Give it a name first"); }
  if (save && d.name !== own && stations.some(s => s.name.toLowerCase() === d.name.toLowerCase()) && !await ask.sure(`Replace your station ${d.name}?`, "Replace")) return;
  try {
    await page.switchOn();
    const { notes, changes } = await page.post("/api/design", { ...d, name: save || d.name === own ? d.name : "", save });
    $("design").close();
    page.toast(notes[0] ?? (save ? `Saved ${d.name}` : changes.length ? "Tuning to it now" : "That's what's playing already"));
  } catch (e) { page.toast(e.message); }
}
