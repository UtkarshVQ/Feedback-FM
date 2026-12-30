// The logo waits in the middle while a page loads, then glides to its place as the rest comes in. Loaded right after the header,
// so nothing is drawn in the wrong place first. Without this file, or with less motion asked for, everything is simply there.
{
  const body = document.body, logo = document.querySelector("header h1"), born = performance.now();
  const PIECES = "body > header > :not(h1), #stage, .chat, main > .card, main > section[data-for] > :not(.doors), .doors > *, #player, #tabs";
  const GLIDE = { duration: 900, easing: "cubic-bezier(.3, .9, .25, 1)" }, LEAST_MS = 650, LONGEST_MS = 6000;
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches, opening = location.hash === "#opening", first = !sessionStorage.entered;
  let middle = false, hold;

  const at = (x, y, scale) => `translate(${x}px, ${y}px) scale(${scale})`;
  function move(to, glide = true) {
    const from = logo.getBoundingClientRect();
    logo.getAnimations().forEach(a => a.cancel());
    logo.style.transform = "none";
    const home = logo.getBoundingClientRect(), scale = Math.min(1.5, innerWidth * .86 / home.width);
    logo.style.transform = to ? at((innerWidth - home.width * scale) / 2 - home.left, innerHeight * .26 - home.height * scale / 2 - home.top, scale) : "";
    middle = to;
    if (glide) logo.animate([{ transform: at(from.left - home.left, from.top - home.top, from.width / home.width) }, { transform: logo.style.transform || "none" }], GLIDE);
  }

  /** Everything is there: the logo goes home, and the rest follows. */
  function arrive() {
    if (!middle) return;
    clearTimeout(hold);
    const wait = body.classList.contains("loading") && !opening ? born + LEAST_MS - performance.now() : 0;
    if (wait > 0) { hold = setTimeout(arrive, wait); return; }
    body.classList.remove("loading");
    move(false);
    [...document.querySelectorAll(PIECES)].filter(e => e.getClientRects().length).forEach((e, i) =>
      e.animate([{ opacity: 0, transform: `translateY(${e.id === "player" ? 60 : 22}px)` }, { opacity: 1, transform: "none" }], { duration: 650, delay: 120 + i * 65, easing: GLIDE.easing, fill: "backwards" }));
  }

  /** Something is starting: the logo comes back to the middle. */
  function gather() {
    clearTimeout(hold);
    body.classList.remove("loading");
    if (!middle && !still) move(true);
  }

  window.entrance = { arrive, gather };
  if (opening) history.replaceState(null, "", location.pathname);
  sessionStorage.entered = "yes";
  if (!still && (first || opening)) {
    body.classList.add("loading");
    move(true, false);
    if (!opening) logo.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 400 });
    hold = setTimeout(arrive, LONGEST_MS);
    addEventListener("resize", () => middle && move(true, false));
  }
}
