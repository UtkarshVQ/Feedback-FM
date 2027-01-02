// How things come in. The logo waits in the middle while a page loads, then glides to its place as the rest rises after it. Going from
// one part to another works the same way, without the wait. Loaded right after the header, so nothing is drawn in the wrong place first.
// Without this file, or with less motion asked for, everything is simply there.
{
  // A part of the page that can't be fetched stops all of it, without a word. So say so, and try again: usually it was the connection, or the host's radio changing
  let broken = false;
  addEventListener("load", () => broken || sessionStorage.removeItem("tried"));
  addEventListener("error", e => {
    if (e.target?.tagName !== "SCRIPT") return;
    broken = true;
    const tried = +sessionStorage.tried || 0, title = document.getElementById("title"), about = document.getElementById("about");
    document.body.classList.remove("loading");
    if (title) title.textContent = "This page didn't load completely";
    if (about) about.textContent = tried < 3 ? "Trying again in a moment" : "Reload it, or ask for a new link";
    if (tried < 3) { sessionStorage.tried = tried + 1; setTimeout(() => location.reload(), 2000 * (tried + 1)); }
  }, true);

  const body = document.body, logo = document.querySelector("header h1"), born = performance.now();
  const PIECES = "body > header > :not(h1), #stage, .chat, main > .card, main > section[data-for] > :not(.doors, .steps), .doors > *, .steps > *, #player, #tabs";
  const EASE = "cubic-bezier(.22, .9, .24, 1)", LEAST_MS = 650, LONGEST_MS = 6000, AGAIN_MS = 1200, WIDE = 440;
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches || localStorage.motion === "less", opening = location.hash === "#opening", first = !sessionStorage.entered;
  let middle = false, hold, turn = 0, calming = false;

  const at = (x, y, scale) => `translate(${x}px, ${y}px) scale(${scale})`;
  /** The logo to the middle, or home. It glides there from where it was drawn last. */
  function move(to, from = logo.getBoundingClientRect(), glide = true) {
    logo.getAnimations().forEach(a => a.cancel());
    logo.style.transform = "none";
    const home = logo.getBoundingClientRect(), scale = Math.min(WIDE, innerWidth * .86) / home.width;
    logo.style.transform = to ? at((innerWidth - home.width * scale) / 2 - home.left, innerHeight * .3 - home.height * scale / 2 - home.top, scale) : "";
    middle = to;
    if (glide && home.width) logo.animate([{ transform: at(from.left - home.left, from.top - home.top, from.width / home.width) }, { transform: logo.style.transform || "none" }], { duration: 900, easing: EASE });
  }

  /** The rest, one after the other. */
  function rise(wait = 0) {
    [...document.querySelectorAll(PIECES)].filter(e => e.getClientRects().length).forEach((e, i) =>
      e.animate([{ opacity: 0, translate: `0 ${e.id === "player" ? 48 : 20}px`, scale: .985 }, { opacity: 1, translate: "0 0", scale: 1 }], { duration: 700, delay: wait + Math.min(i, 9) * 60, easing: EASE, fill: "backwards" }));
  }

  /** The first drawing of a whole page can take a second. It happens unseen while the logo waits, or everything would just appear. */
  function calm(then) {
    const mine = ++turn, since = performance.now();
    let last = since, good = 0;
    calming = true;
    getComputedStyle(document.documentElement).getPropertyValue("--h");  // the song's colours count from now, not faded in
    requestAnimationFrame(function look(t) {
      if (mine !== turn) return;
      good = t - last < 70 ? good + 1 : 0;
      last = t;
      if (good < 3 && t - since < 1500) return void requestAnimationFrame(look);
      calming = false;
      then();
    });
    setTimeout(() => { if (mine === turn && calming) { turn++; calming = false; then(); } }, 2500);  // a hidden window draws nothing
  }

  /** Everything is there. */
  function arrive() {
    const loading = body.classList.contains("loading");
    if (!middle && !loading || calming) return;
    clearTimeout(hold);
    const wait = loading && middle && !opening ? born + LEAST_MS - performance.now() : 0;
    if (wait > 0) { hold = setTimeout(arrive, wait); return; }
    if (loading) calm(enter); else enter();
  }
  function enter() {
    body.classList.remove("loading");
    if (middle) move(false);
    rise(120);
  }

  /** Another part of the page: `swap` shows it. When something is `starting`, the logo waits in the middle again. */
  function change(swap, starting = false) {
    const from = logo.getBoundingClientRect(), loading = body.classList.contains("loading");
    swap();
    if (still) return;
    if (starting) { clearTimeout(hold); turn++; calming = false; body.classList.remove("loading"); move(true, from); return; }
    if (loading) { if (middle) move(true, from, false); arrive(); return; }
    move(false, from);
    rise();
  }

  window.entrance = { arrive, change };
  if (opening) history.replaceState(null, "", location.pathname);
  sessionStorage.entered = "yes";
  if (!still) {
    body.classList.add("loading");
    hold = setTimeout(arrive, first || opening ? LONGEST_MS : AGAIN_MS);  // loaded again there is no logo in the middle, only an empty page
    if (first || opening) {
      move(true, undefined, false);
      if (!opening) logo.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 400 });
      addEventListener("resize", () => middle && move(true, undefined, false));
    }
  }
}
