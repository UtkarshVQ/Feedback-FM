// Plays what the station says, when it says. The station owns the clock.
// Transitions here must match app/mixdown.py.

const REVERB_S = 3.5, MUFFLED_HZ = 300, OPEN_HZ = 20000, CURVE = 64;

export class Player {
  constructor() {
    this.ctx = null;
    this.audio = new Map();   // track id -> promise of decoded audio
    this.voices = new Map();  // track id -> what is playing
    this.skew = 0;            // station clock minus this browser's clock
  }

  switchOn() {
    this.ctx = new AudioContext({ sampleRate: 48000, latencyHint: "playback" });
    this.master = new GainNode(this.ctx, { gain: 0.9 });
    this.limiter = new DynamicsCompressorNode(this.ctx, { threshold: -3, knee: 2, ratio: 12, attack: 0.003, release: 0.2 });
    this.room = new ConvolverNode(this.ctx, { buffer: this.#roomSound(), disableNormalization: true });
    this.room.connect(this.master).connect(this.limiter).connect(this.ctx.destination);
    return this.ctx.resume();
  }

  setVolume(v) { this.master?.gain.setTargetAtTime(v, this.ctx.currentTime, 0.05); }
  setSkew(stationTime) { this.skew = stationTime - Date.now() / 1000; }
  #at(stationTime) { return this.ctx.currentTime + stationTime - this.skew - Date.now() / 1000; }

  // A big soft room: decaying noise, a little different in each ear
  #roomSound() {
    const rate = this.ctx.sampleRate, n = Math.floor(REVERB_S * rate), buffer = new AudioBuffer({ length: n, numberOfChannels: 2, sampleRate: rate });
    const soften = 1 - Math.exp(-2 * Math.PI * 3500 / rate);
    for (let c = 0; c < 2; c++) {
      const out = buffer.getChannelData(c);
      let low = 0, energy = 0;
      for (let i = 0; i < n; i++) {
        const t = i / rate;
        low += soften * ((Math.random() + Math.random() + Math.random() - 1.5) * 2 - low);
        out[i] = low * Math.exp(-t * 6.9 / REVERB_S) * Math.min(1, t / 0.02);
        energy += out[i] ** 2;
      }
      const scale = 1 / Math.sqrt(energy);
      for (let i = 0; i < n; i++) out[i] *= scale;
    }
    return buffer;
  }

  load(track) {
    if (!this.audio.has(track.id)) {
      const loading = fetch(track.url)
        .then(r => { if (!r.ok) throw new Error(`could not load ${track.title}`); return r.arrayBuffer(); })
        .then(b => this.ctx.decodeAudioData(b));
      loading.catch(() => this.audio.delete(track.id));  // allow another try
      this.audio.set(track.id, loading);
    }
    return this.audio.get(track.id);
  }

  // Start `track` so that it is at `in_at` when the station clock reads `began`
  async play(track, began, in_at, speed, fadeIn = 0.3) {
    if (this.voices.has(track.id)) return;
    const voice = { track };
    this.voices.set(track.id, voice);
    let buffer;
    try { buffer = await this.load(track); } catch (e) { this.voices.delete(track.id); throw e; }
    if (voice.cancelled) return;
    const { ctx } = this;
    voice.source = new AudioBufferSourceNode(ctx, { buffer, playbackRate: speed });
    voice.level = new GainNode(ctx, { gain: 0 });
    voice.filter = new BiquadFilterNode(ctx, { type: "lowpass", frequency: OPEN_HZ, Q: 0.5 });
    voice.out = new GainNode(ctx, { gain: 1 });
    voice.send = new GainNode(ctx, { gain: 0 });
    voice.source.connect(voice.level).connect(voice.filter).connect(voice.out).connect(this.master);
    voice.level.connect(voice.send).connect(this.room);

    let when = this.#at(began), offset = in_at;
    if (when < ctx.currentTime + 0.05) {  // joining late: skip ahead
      const start = ctx.currentTime + 0.05;
      offset += (start - when) * speed;
      when = start;
      fadeIn = 0.5;
    }
    voice.level.gain.setValueCurveAtTime(curve(x => track.gain * Math.sin(x * Math.PI / 2)), when, Math.max(fadeIn, 0.02));
    voice.source.start(when, offset);
    voice.source.onended = () => this.#drop(track.id, voice);
    if (voice.leave) this.#leave(voice);
  }

  // Leave the current song the way the station planned, and bring in the next
  change(old, next, plan, at) {
    const voice = this.voices.get(old.id);
    if (voice) {
      voice.leave = { plan, at };
      if (voice.source) this.#leave(voice);
    }
    return this.play(next, at + plan.enter_after, plan.in_at, plan.speed, plan.enter_fade_s);
  }

  #leave(voice) {
    const { plan, at } = voice.leave, start = Math.max(this.#at(at), this.ctx.currentTime + 0.02), length = plan.fade_s;
    if (plan.kind === "blend") {
      voice.out.gain.setValueCurveAtTime(curve(x => Math.cos(x * Math.PI / 2)), start, length);
    } else {
      voice.filter.frequency.setValueAtTime(OPEN_HZ, start);
      voice.filter.frequency.exponentialRampToValueAtTime(MUFFLED_HZ, start + length * 0.8);
      voice.out.gain.setValueCurveAtTime(curve(x => (1 - x) ** 0.5 * Math.cos(x * Math.PI / 2)), start, length);
      voice.send.gain.setValueCurveAtTime(curve(x => 0.8 * Math.sin(x * Math.PI)), start, length);
    }
    voice.source.stop(start + length + 0.05);
  }

  #drop(id, voice) {
    if (this.voices.get(id) === voice) this.voices.delete(id);
    this.audio.delete(id);
    // Let the reverb ring out before unplugging
    setTimeout(() => { voice.out.disconnect(); voice.send.disconnect(); }, REVERB_S * 1000);
  }

  // After a lost connection: stop anything the station is no longer playing
  keepOnly(ids) {
    for (const [id, voice] of this.voices) {
      if (ids.includes(id)) continue;
      voice.cancelled = true;
      if (voice.source && !voice.leave) {
        voice.out.gain.setTargetAtTime(0, this.ctx.currentTime, 0.5);
        voice.source.stop(this.ctx.currentTime + 2);
      } else if (!voice.source) this.voices.delete(id);
    }
  }

  forgetExcept(ids) {
    for (const id of this.audio.keys()) if (!ids.includes(id) && !this.voices.has(id)) this.audio.delete(id);
  }
}

function curve(f) { return Float32Array.from({ length: CURVE }, (_, i) => f(i / (CURVE - 1))); }
