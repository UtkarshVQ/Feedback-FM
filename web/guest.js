// What only people with the link need: their name, a way out, and the same link in the app. Both of their pages use it.

const $ = id => document.getElementById(id);

// Listening together, friends get the host's own page. There, this is true, and what they press happens on the host's radio
export const friend = document.body.classList.contains("friend");
let key = "", offered = false, send = () => {};
export const pass = () => friend ? { "X-Guest": key } : {};
export const signed = url => friend ? `${url}&guest=${encodeURIComponent(key)}` : url;

export function setUp(tools) {
  send = tools.send;
  $("me").onclick = () => { $("name").value = $("me").firstChild.textContent; $("nameno").textContent = ""; $("naming").showModal(); };
  $("later").onclick = () => $("naming").close();
  $("naming").querySelector("form").onsubmit = () => { const name = $("name").value.trim(); if (name) { localStorage.guest = name; $("nameno").textContent = ""; send({ name }); } };

  // The same link opens in the app. There, the address ends in #app and there's a way out; here, Windows is asked for the app once,
  // and nothing happens if it isn't installed. (Firefox and other systems would complain, so they only get the button, or nothing.)
  const inApp = location.hash === "#app", station = location.hostname.match(/^([a-z0-9-]+)\.trycloudflare\.com$/)?.[1];
  $("leave").hidden = !inApp;
  $("leave").onclick = () => { tools.fade?.(.35); setTimeout(() => history.back(), 350); };  // a friend's page never gets to show the app's own inside it, so here the music fades away
  if (inApp || !station || !/Windows/.test(navigator.userAgent)) return;
  const openApp = () => { location.href = `feedbackfm://join/${station}`; };
  $("openapp").hidden = false;
  $("openapp").onclick = () => { tools.quiet(); openApp(); };
  if (!/Firefox/.test(navigator.userAgent) && !sessionStorage.offered) { sessionStorage.offered = "yes"; setTimeout(openApp, 600); }
}

/** Who they are, from the station's latest word. The first time, ask; after that, it's remembered. */
export function show(snap) {
  key = snap.key ?? "";
  $("me").hidden = false;
  $("me").firstChild.textContent = snap.you;
  $("me").ariaLabel = `You are ${snap.you}. Change your name`;
  if (offered) return;
  offered = true;
  if (localStorage.guest) send({ name: localStorage.guest }); else { $("name").value = ""; $("naming").showModal(); }
}

/** A new connection has a new name until it's told again. */
export const reconnected = () => { offered = false; };

export function nameTaken() {
  localStorage.removeItem("guest");
  $("nameno").textContent = "That name is taken, or it won't do. Try another.";
  if (!$("naming").open) $("naming").showModal();
}
