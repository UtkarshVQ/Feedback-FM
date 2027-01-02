// The hall outside the room. In the app, its first page opens over the station, which plays on behind the closed door until somebody goes
// to another one. That page has an address of its own, so the two can only talk in messages: what is playing goes there, and what was pressed comes back.

const READY_MS = 2500, FADE_MS = 450;
const rest = ms => new Promise(r => setTimeout(r, ms));
let frame = null, closing = false;

/** `playing()` is what to call the music, or nothing if there is none. `part` is where the first page opens. */
export async function goOut({ home, room, part = "", player, volume, playing, toggle, leaving = async () => {} }) {
  if (frame) return;
  const root = document.documentElement, { origin } = new URL(home, location.href), tell = () => frame?.contentWindow.postMessage({ hall: "playing", ...playing() }, origin);
  const go = async url => { player.fade(FADE_MS / 1000); await Promise.all([rest(FADE_MS), leaving()]); location.href = url; };
  const mine = frame = Object.assign(document.createElement("iframe"), { id: "hall", title: "The app's first page", allow: "autoplay; clipboard-write", src: `${origin}/?from=${room}${part && `#${part}`}` });
  let ticking = 0;
  const comeBack = () => {
    if (closing) return;
    closing = true;
    clearInterval(ticking);
    removeEventListener("message", heard);
    root.removeAttribute("data-away");
    others().forEach(e => { e.inert = false; });
    mine.classList.remove("open");
    player.setOutside(false);
    if (playing().title) player.setVolume(volume());  // it may have been faded for a station that never started
    setTimeout(() => { mine.remove(); frame = null; closing = false; }, FADE_MS);
  };
  const others = () => [...document.body.children].filter(e => e !== mine);
  let ready;
  const opened = new Promise(r => { ready = r; });
  function heard(e) {
    if (e.source !== mine.contentWindow || e.origin !== origin) return;
    const { hall, url } = e.data ?? {};
    if (hall === "ready") ready(true);
    else if (hall === "back") comeBack();
    else if (hall === "toggle") { toggle(); setTimeout(tell, 150); }
    else if (hall === "hush") player.fade(FADE_MS / 1000);  // another station is starting
    else if (hall === "go" && /^https?:\/\//.test(url)) go(url);
  }
  addEventListener("message", heard);
  document.body.append(mine);
  player.setOutside(true);
  if (!await Promise.race([opened, rest(READY_MS)])) return go(`${origin}/${part && `#${part}`}`);  // it can't be shown in here, so go there
  tell();
  ticking = setInterval(tell, 500);
  others().forEach(e => { e.inert = true; });
  mine.classList.add("open");
  mine.focus();
  setTimeout(() => { if (frame === mine && !closing) root.setAttribute("data-away", ""); }, FADE_MS);  // nobody sees it, so nothing needs drawing
}
