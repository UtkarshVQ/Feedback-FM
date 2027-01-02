// The settings, one part at a time. What belongs to this page alone is kept here. The station's own (the crossfade, its taste) is in app.js

import { flowing, setFlowing } from "./flow.js";
import { lessMotion, setLessMotion } from "./motion.js";

const $ = id => document.getElementById(id), root = document.documentElement;
const tabs = [...document.querySelectorAll("#settings [role=tab]")];
export const checking = () => localStorage.letgo === "check";  // what is said waits in the box before it's sent
export const reading = () => localStorage.reading !== "off";   // the words show up as they are said
export const keysOn = () => localStorage.keys !== "off";

export function showPart(name) {
  for (const tab of tabs) {
    const on = tab.dataset.part === name;
    tab.ariaSelected = String(on);
    tab.tabIndex = on ? 0 : -1;
    $(tab.getAttribute("aria-controls")).hidden = !on;
  }
}
export function openSettings(part) { showPart(part); $("settings").showPopover(); }
tabs.forEach((tab, i) => {
  tab.onclick = () => showPart(tab.dataset.part);
  tab.onkeydown = e => {
    const shown = tabs.filter(t => t.checkVisibility()), step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
    if (!step) return;
    e.preventDefault();
    const next = shown[(shown.indexOf(tab) + step + shown.length) % shown.length];
    next.focus();
    next.click();
  };
});
showPart("access");

// A row of choices, of which one is on
function choice(name, now, pick) {
  const all = document.querySelectorAll(`button[data-${name}]`), mark = () => all.forEach(b => { b.ariaChecked = String(b.dataset[name] === now()); });
  all.forEach(b => { b.onclick = () => { pick(b.dataset[name]); mark(); }; });
  mark();
}
function toggle(id, now, set) { $(id).checked = now(); $(id).onchange = e => set(e.target.checked); }
const keep = (name, value) => { localStorage[name] = value; root.toggleAttribute(`data-${name}`, !!value); if (value) root.dataset[name] = value; };

const daylight = matchMedia("(prefers-color-scheme: light)");
function dress() { const look = localStorage.look ?? "dark"; root.dataset.look = look === "auto" ? daylight.matches ? "light" : "dark" : look; }
daylight.onchange = dress;
choice("look", () => localStorage.look ?? "dark", look => { localStorage.look = look; dress(); });
choice("text", () => localStorage.text || "", size => keep("text", size));
choice("letgo", () => checking() ? "check" : "send", way => { localStorage.letgo = way; });
toggle("contrast", () => !!localStorage.contrast, yes => keep("contrast", yes ? "more" : ""));
toggle("lessmotion", lessMotion, yes => { setLessMotion(yes); $("flowing").disabled = yes; });
toggle("flowing", flowing, setFlowing);
$("flowing").disabled = lessMotion();
toggle("reading", reading, yes => { localStorage.reading = yes ? "on" : "off"; });
toggle("keyson", keysOn, yes => { localStorage.keys = yes ? "on" : "off"; });
