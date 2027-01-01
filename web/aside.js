// What the RJs say between songs, under the conversation. It's there while they say it, and then it goes.

const $ = id => document.getElementById(id), LINGER_MS = 1500;
let timer = 0;

export function show(host, text) {
  clearTimeout(timer);
  if (!text) return hide();  // an "mm-hm", or words that haven't arrived yet: never the last thing they said
  $("who").textContent = host;
  $("rj").textContent = text;
  document.querySelector(".host").classList.add("saying");
}
/** For somebody who reads it without the sound: gone once they've had the time to */
export function read(host, text) { show(host, text); if (text) fade(2500 + 60 * text.length); }
export function fade(after = LINGER_MS) { clearTimeout(timer); timer = setTimeout(hide, after); }
export function hide() { clearTimeout(timer); document.querySelector(".host").classList.remove("saying"); }
