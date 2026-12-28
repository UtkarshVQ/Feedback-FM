// The volume slider, and the speaker next to it: press that to mute, and again to bring the sound back

const $ = id => document.getElementById(id);
let muted = false, tell = () => {};

export const volume = () => muted ? 0 : +$("volume").value;

function show() {
  const off = muted || !+$("volume").value;
  $("mute").classList.toggle("off", off);
  $("mute").ariaPressed = String(off);
  $("mute").title = off ? "Unmute" : "Mute";
}

export function setUp(onchange) {
  tell = onchange;
  $("volume").value = localStorage.volume ?? .9;
  $("volume").oninput = e => { muted = false; localStorage.volume = e.target.value; show(); tell(volume()); };
  $("mute").onclick = () => {
    if (!+$("volume").value) { $("volume").value = localStorage.volume = .5; muted = false; } else muted = !muted;  // from the very bottom there is nothing to go back to
    show();
    tell(volume());
  };
  show();
}
