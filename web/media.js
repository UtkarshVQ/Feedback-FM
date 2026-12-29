// The keyboard's media keys, a headset's buttons and a phone's lock screen.
// Browsers only connect those to a page with an audio element that plays, and the radio's sound doesn't come from one. So a silent one plays along.

const session = navigator.mediaSession;
let silence = null, told = "", position = 0, since = 0;

// Ten seconds of nothing, as a WAV file
function nothing() {
  const rate = 8000, count = rate * 10, file = new DataView(new ArrayBuffer(44 + count));
  const text = (at, word) => [...word].forEach((c, i) => file.setUint8(at + i, c.charCodeAt()));
  text(0, "RIFF"); file.setUint32(4, 36 + count, true); text(8, "WAVEfmt ");
  file.setUint32(16, 16, true); file.setUint16(20, 1, true); file.setUint16(22, 1, true); file.setUint32(24, rate, true); file.setUint32(28, rate, true); file.setUint16(32, 1, true); file.setUint16(34, 8, true);
  text(36, "data"); file.setUint32(40, count, true);
  new Uint8Array(file.buffer).fill(128, 44);
  return URL.createObjectURL(new Blob([file], { type: "audio/wav" }));
}

export function setUp(actions) {
  for (const [name, act] of Object.entries(actions)) try { session?.setActionHandler(name, act); } catch { /* this browser doesn't know that button */ }
}

export function song({ title }, genre) {
  if (session) session.metadata = new MediaMetadata({ title, artist: genre, album: "Feedback FM" });
}

export function playing(yes) {
  if (!session || yes === (session.playbackState === "playing")) return;
  if (yes) {
    silence ??= Object.assign(new Audio(nothing()), { loop: true });
    silence.play().catch(() => {});  // without it the radio plays all the same
  } else silence?.pause();
  session.playbackState = yes ? "playing" : "paused";
  told = "";
}

// They count along by themselves, so they only need to hear about a new song or a jump
export function at(now, seconds) {
  if (!silence || !session.setPositionState) return;
  const going = session.playbackState === "playing", key = `${seconds} ${going}`;
  const expected = going ? position + (performance.now() - since) / 1000 : position;
  if (key === told && Math.abs(now - expected) < 1.5) return;
  [told, position, since] = [key, now, performance.now()];
  session.setPositionState({ duration: seconds, position: Math.min(now, seconds), playbackRate: 1 });
}
