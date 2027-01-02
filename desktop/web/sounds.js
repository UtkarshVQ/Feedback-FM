// What the app's own pages sound like: a hello when it opens, and something small under the buttons. Made here, note by note, so there
// are no files. Only for these pages: once the radio is open, the music has the room to itself.

const D2 = 73.42, A2 = 110, FS3 = 185, A3 = 220, CS4 = 277.18, D4 = 293.66, E4 = 329.63, FS4 = 369.99, A4 = 440;

function noise(ctx, seconds) {
  const buffer = new AudioBuffer({ length: Math.ceil(ctx.sampleRate * seconds), sampleRate: ctx.sampleRate }), x = buffer.getChannelData(0);
  for (let i = 0; i < x.length; i++) x[i] = Math.random() * 2 - 1;
  return new AudioBufferSourceNode(ctx, { buffer });
}
// A soft, low pluck, like a finger on an electric piano with the lid closed
function pluck(ctx, out, t, pitch, loud = .16, long = .5) {
  const tone = new OscillatorNode(ctx, { type: "triangle", frequency: pitch }), dark = new BiquadFilterNode(ctx, { type: "lowpass", frequency: pitch * 3.5, Q: .4 }), level = new GainNode(ctx, { gain: 0 });
  dark.frequency.setTargetAtTime(pitch * 1.2, t, .08);
  level.gain.setValueAtTime(0, t);
  level.gain.linearRampToValueAtTime(loud, t + .012);
  level.gain.setTargetAtTime(0, t + .012, long / 4);
  tone.connect(dark).connect(level).connect(out);
  tone.start(t);
  tone.stop(t + long * 2);
}
// The click of a knob on an old radio
function knob(ctx, out, t, loud = .2) {
  const click = noise(ctx, .03), band = new BiquadFilterNode(ctx, { type: "bandpass", frequency: 1500, Q: .9 }), edge = new GainNode(ctx, { gain: loud });
  edge.gain.setTargetAtTime(0, t, .006);
  click.connect(band).connect(edge).connect(out);
  click.start(t);
  const body = new OscillatorNode(ctx, { frequency: 210 }), level = new GainNode(ctx, { gain: loud * .9 });
  body.frequency.exponentialRampToValueAtTime(105, t + .05);
  level.gain.setTargetAtTime(0, t, .018);
  body.connect(level).connect(out);
  body.start(t);
  body.stop(t + .15);
}
// Wide, slow notes that open up and close again
function pad(ctx, out, t, pitches, { rise = .8, hold = .5, fall = .7, loud = .05 } = {}) {
  const veil = new BiquadFilterNode(ctx, { type: "lowpass", frequency: 260, Q: .6 }), level = new GainNode(ctx, { gain: 0 }), end = t + rise + hold;
  veil.frequency.setValueAtTime(260, t);
  veil.frequency.exponentialRampToValueAtTime(1900, t + rise + hold * .5);
  veil.frequency.setTargetAtTime(300, end, fall);
  level.gain.setValueAtTime(0, t);
  level.gain.linearRampToValueAtTime(loud, t + rise);
  level.gain.setTargetAtTime(0, end, fall);
  veil.connect(level).connect(out);
  pitches.forEach((frequency, i) => [-6, 6].forEach((detune, side) => {
    const tone = new OscillatorNode(ctx, { type: "sawtooth", frequency, detune: detune + i }), place = new StereoPannerNode(ctx, { pan: (side ? 1 : -1) * (.2 + i * .12) });
    tone.connect(place).connect(veil);
    tone.start(t);
    tone.stop(end + fall * 6);
  }));
}

export const SOUNDS = {
  // Somebody turns the dial through the static and finds the station
  hello(ctx, out, t) {
    const hiss = noise(ctx, 1.5), band = new BiquadFilterNode(ctx, { type: "bandpass", frequency: 700, Q: 1.1 }), level = new GainNode(ctx, { gain: 0 });
    band.frequency.setValueAtTime(700, t);
    band.frequency.exponentialRampToValueAtTime(2800, t + .5);
    band.frequency.exponentialRampToValueAtTime(900, t + 1.1);
    level.gain.setValueAtTime(0, t);
    level.gain.linearRampToValueAtTime(.085, t + .12);
    level.gain.setTargetAtTime(0, t + .55, .2);
    hiss.connect(band).connect(level).connect(out);
    hiss.start(t);
    knob(ctx, out, t, .12);
    pad(ctx, out, t + .35, [D2, A2, FS3, CS4, E4], { rise: .9, hold: .5, fall: .6 });
    [[A3, .85], [D4, 1.03], [FS4, 1.21]].forEach(([pitch, at]) => pluck(ctx, out, t + at, pitch, .11, .9));
  },
  tap: (ctx, out, t) => knob(ctx, out, t),
  go(ctx, out, t) { knob(ctx, out, t); pluck(ctx, out, t + .01, D4); pluck(ctx, out, t + .09, A4, .12); },
  back(ctx, out, t) { knob(ctx, out, t, .14); pluck(ctx, out, t + .01, A3, .14); pluck(ctx, out, t + .09, FS3, .12); },
  on(ctx, out, t) { knob(ctx, out, t, .14); pluck(ctx, out, t + .01, FS4, .1, .3); },
  off(ctx, out, t) { knob(ctx, out, t, .14); pluck(ctx, out, t + .01, A3, .1, .3); },
  // The station is on its way
  start(ctx, out, t) { knob(ctx, out, t); [D4, FS4, A4].forEach((pitch, i) => pluck(ctx, out, t + .02 + i * .1, pitch, .13, .8)); pad(ctx, out, t + .1, [D2, A2, A3, E4], { rise: .7, hold: .3, fall: .5 }); },
};

let ctx = null, out = null, rest = 0;
let hushed = false;
/** While music comes through the wall, the buttons keep quiet. */
export const hush = yes => { hushed = yes; };
export const sounding = () => localStorage.sounds !== "off";
export const setSounding = yes => { localStorage.sounds = yes ? "on" : "off"; };

export async function play(name) {
  if (!sounding() || hushed) return;
  if (!ctx) {
    ctx = new AudioContext({ latencyHint: "interactive" });
    out = new GainNode(ctx, { gain: .8 });
    out.connect(new DynamicsCompressorNode(ctx, { threshold: -12, ratio: 4 })).connect(ctx.destination);
  }
  clearTimeout(rest);
  rest = setTimeout(() => ctx.suspend(), 6000);  // nothing to play: let go of the speakers
  // A browser that wants a click first would play it at that click, too late
  if (ctx.state !== "running" && !await Promise.race([ctx.resume().then(() => true), new Promise(r => setTimeout(r, 250))])) return;
  SOUNDS[name](ctx, out, ctx.currentTime + .01);
}

// Every button, by what it does
addEventListener("click", e => {
  const b = e.target.closest?.("button, input[type=checkbox]");
  if (!b || b.disabled) return;
  play(b.type === "checkbox" ? b.checked ? "on" : "off" : b.dataset.sound ?? (b.id === "back" ? "back" : b.classList.contains("primary") ? "go" : "tap"));
}, true);
