// Whether things should hold still: because this device asks for it, or because the settings do

/** Whether the station is out of sight behind the app's first page (see hall.js), so nothing needs drawing. */
export const away = () => document.documentElement.hasAttribute("data-away");

const device = matchMedia("(prefers-reduced-motion: reduce)"), told = [];
export const still = { get matches() { return device.matches || localStorage.motion === "less"; } };
export const onstill = act => told.push(act);
export const lessMotion = () => localStorage.motion === "less";
export function setLessMotion(yes) { localStorage.motion = yes ? "less" : ""; mark(); }
function mark() {
  document.documentElement.toggleAttribute("data-still", still.matches);
  told.forEach(act => act());
}
device.addEventListener("change", mark);
mark();
