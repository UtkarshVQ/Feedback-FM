// Plays what the station says, when it says. The station owns the clock and makes whatever goes
// between songs (a blend, or music to talk over), so this only has to join the pieces or crossfade.

const JOIN_S = 0.03, DUCK_REPLY = 0.22;
const THINKING_S = 9;  // after an "mm-hm", keep the music down this long for the answer
const curve = up => Float32Array.from({ length: 33 }, (_, i) => Math.sin((up ? i : 32 - i) / 32 * Math.PI / 2));

export class Player {
  constructor() {
    this.ctx = null;
    this.audio = new Map();   // id -> promise of decoded audio
    this.voices = new Map();  // id -> song or join that is playing or waiting to
    this.skew = 0;            // station clock minus this browser's clock
    this.paused = false;
    this.lines = [];          // what the RJ still has to say
    this.speaking = null;
    this.onspeak = () => {};
  }

  switchOn() {
    this.ctx = new AudioContext({ sampleRate: 48000, latencyHint: "playback" });
    this.duck = new GainNode(this.ctx, { gain: 1 });
    this.master = new GainNode(this.ctx, { gain: 0.9 });
    this.limiter = new DynamicsCompressorNode(this.ctx, { threshold: -3, knee: 2, ratio: 12, attack: 0.003, release: 0.2 });
    this.duck.connect(this.master).connect(this.limiter).connect(this.ctx.destination);
    // The RJ has a separate output, so a pause stops the music and not the conversation
    this.booth = new AudioContext({ latencyHint: "interactive" });
    this.mic = new GainNode(this.booth, { gain: 0.9 });
    this.mic.connect(this.booth.destination);
    return Promise.all([this.ctx.resume(), this.booth.resume()]);
  }

  setVolume(v) {
    this.master?.gain.setTargetAtTime(v, this.ctx.currentTime, 0.05);
    this.mic?.gain.setTargetAtTime(v, this.booth.currentTime, 0.05);
  }
  setSkew(stationTime) { this.skew = stationTime - Date.now() / 1000; }
  #at(stationTime) { return this.ctx.currentTime + stationTime - this.skew - Date.now() / 1000; }

  async setPaused(paused) {
    if (!this.ctx || paused === this.paused) return;
    this.paused = paused;
    const g = this.duck.gain, now = this.ctx.currentTime;
    if (paused) {
      g.setTargetAtTime(0, now, 0.06);
      setTimeout(() => { if (this.paused) this.ctx.suspend(); }, 300);
    } else {
      await this.ctx.resume();
      this.#setDuck();
    }
  }

  load(item) {
    if (!this.audio.has(item.id)) {
      const loading = fetch(item.url)
        .then(r => { if (!r.ok) throw new Error(`could not load ${item.title ?? "the next part"}`); return r.arrayBuffer(); })
        .then(b => this.ctx.decodeAudioData(b));
      loading.catch(() => this.audio.delete(item.id));  // allow another try
      this.audio.set(item.id, loading);
    }
    return this.audio.get(item.id);
  }

  // Play a piece of audio from `offset`, starting at `when` on the audio clock. Joins late if it has to.
  #start(id, buffer, gain, when, offset, fadeIn) {
    const { ctx } = this, soonest = ctx.currentTime + 0.05;
    if (when < soonest) { offset += soonest - when; when = soonest; fadeIn = 0.5; }
    if (offset >= buffer.duration) return null;
    const source = new AudioBufferSourceNode(ctx, { buffer }), level = new GainNode(ctx, { gain: 0 });
    source.connect(level).connect(this.duck);
    level.gain.setValueAtTime(0, 0);
    level.gain.setValueCurveAtTime(curve(true).map(x => x * gain), when, fadeIn);
    source.start(when, offset);
    const voice = { source, level, gain, when, offset, full: when + fadeIn };
    source.onended = () => { level.disconnect(); if (this.voices.get(id) === voice) { this.voices.delete(id); } };
    return voice;
  }

  #end(voice, when, fade) {
    const at = Math.max(when, this.ctx.currentTime + 0.02);
    voice.leaving = true;
    const g = voice.level.gain;
    if (at < voice.full || voice.ends) {  // in the middle of another fade: carry on from there
      const level = this.ctx.currentTime < voice.when ? 0 : g.value;
      g.cancelScheduledValues(0);
      g.setValueAtTime(level, 0);
      g.setTargetAtTime(0, at, fade / 4);
    } else g.setValueCurveAtTime(curve(false).map(x => x * voice.gain), at, fade);
    voice.ends = at + fade;
    voice.source.stop(at + fade + 0.02);
  }

  // Tune in to whatever is on now, part-way through if need be
  async play({ track, began, in_at, glide, fade_s }) {
    if (this.voices.has(track.id)) return;
    const jumps = this.jumps;
    this.voices.set(track.id, {});
    try {
      const [song, bridge] = await Promise.all([this.load(track), glide && this.load(glide).catch(() => null)]);
      if (!this.voices.has(track.id) || jumps !== this.jumps) return;  // no longer wanted
      let when = this.#at(began);
      if (bridge && when > this.ctx.currentTime + 0.3) {
        const v = this.#start(glide.id, bridge, 1, when - bridge.duration, 0, JOIN_S);
        if (v) { this.voices.set(glide.id, v); this.#end(v, when, JOIN_S); }
      }
      const voice = this.#start(track.id, song, track.gain, when, in_at, bridge ? JOIN_S : fade_s);
      voice ? this.voices.set(track.id, voice) : this.voices.delete(track.id);
    } catch (e) { this.voices.delete(track.id); throw e; }
  }

  // The listener skipped or moved within the song: everything else stops
  async jump(now) {
    const mine = this.jumps = (this.jumps ?? 0) + 1;
    clearTimeout(this.linkTimer);
    this.lines = this.lines.filter(l => !l.link);
    if (this.speaking?.link) this.hush();
    await this.load(now.track).catch(() => {});  // the old song plays until the new one can
    if (mine !== this.jumps) return;
    const start = Math.max(this.#at(now.began), this.ctx.currentTime + 0.03);
    for (const voice of this.voices.values()) if (voice.source) this.#end(voice, start, now.fade_s);
    this.voices.clear();
    return this.play({ ...now, glide: null });
  }

  // Leave `old` at exactly change.out_at, play the glide, and carry on with the next song
  async change(old, { track, change, at, glide, crossfade_s, voices }) {
    if (this.voices.has(track.id)) return;
    const jumps = this.jumps;
    this.voices.set(track.id, {});
    try {
      const [song, bridge] = await Promise.all([this.load(track), glide && this.load(glide).catch(() => null)]);
      if (!this.voices.has(track.id) || jumps !== this.jumps) return;  // no longer wanted
      const playing = this.voices.get(old.id);
      let when = this.#at(at);
      if (playing?.source) {  // count from the song itself: far more exact than two computers' clocks
        const exact = playing.when + change.out_at - playing.offset;
        if (Math.abs(exact - when) < 3) when = exact;
      }
      if (bridge) {
        if (playing?.source) this.#end(playing, when, JOIN_S);
        const v = this.#start(glide.id, bridge, 1, when, 0, JOIN_S);
        when += bridge.duration;
        if (v) { this.voices.set(glide.id, v); this.#end(v, when - JOIN_S, JOIN_S); }
        if (voices?.length) this.#link(voices, when - bridge.duration);
        this.voices.set(track.id, this.#start(track.id, song, track.gain, when - JOIN_S, Math.max(0, change.in_at - JOIN_S), JOIN_S) ?? {});
      } else {
        if (playing?.source) this.#end(playing, when, crossfade_s);
        this.voices.set(track.id, this.#start(track.id, song, track.gain, when, change.in_at, crossfade_s) ?? {});
      }
    } catch (e) { this.voices.delete(track.id); throw e; }
  }

  // After a lost connection: stop anything the station is no longer playing
  keepOnly(ids) {
    for (const [id, voice] of this.voices) {
      if (ids.includes(id) || voice.leaving) continue;
      if (voice.source) this.#end(voice, 0, 0.5);
      this.voices.delete(id);
    }
  }

  forgetExcept(ids) {
    for (const id of this.audio.keys()) if (!ids.includes(id) && !this.voices.has(id)) this.audio.delete(id);
  }

  // ---- the RJ ----

  #setDuck() {
    if (this.paused) return;
    // The music under a talk segment is already quiet
    const level = this.listening || this.thinking || this.speaking && !this.speaking.link ? DUCK_REPLY : 1;
    this.duck.gain.setTargetAtTime(level, this.ctx.currentTime, level < 1 ? 0.08 : 0.35);
  }

  say(voice) {
    if (!this.ctx) return;
    this.lines.push(voice);
    if (!this.speaking) this.#nextLine();
  }

  // A talk segment starts once the band has stepped back
  #link(voices, glideStarts) {
    const wait = Math.max(0, glideStarts - this.ctx.currentTime) * 1000 + voices[0].after * 1000, ctx = this.ctx, due = glideStarts + voices[0].after;
    const go = () => {
      if (this.paused || ctx.currentTime < due - 0.3) { this.linkTimer = setTimeout(go, 200); return; }  // paused in the meantime
      if (!this.speaking && !this.listening) voices.forEach(v => this.say({ ...v, link: true }));
    };
    clearTimeout(this.linkTimer);
    this.linkTimer = setTimeout(go, wait);
  }

  async #nextLine() {
    const last = this.speaking, line = this.lines.shift();
    this.speaking = line ?? null;
    clearTimeout(this.thinkTimer);
    this.thinking = !line && !!last?.quick;
    if (this.thinking) this.thinkTimer = setTimeout(() => { this.thinking = false; this.#setDuck(); }, THINKING_S * 1000);
    this.#setDuck();
    this.onspeak(line ?? null);
    if (!line) return;
    try {
      const data = await fetch(line.url).then(r => { if (!r.ok) throw new Error(); return r.arrayBuffer(); });
      const buffer = await this.booth.decodeAudioData(data);
      if (this.speaking !== line) return;  // interrupted while loading
      line.source = new AudioBufferSourceNode(this.booth, { buffer });
      line.source.connect(this.mic);
      line.source.onended = () => { if (this.speaking === line) this.#nextLine(); };
      line.source.start();
    } catch { if (this.speaking === line) this.#nextLine(); }
  }

  // Somebody interrupted: stop talking at once
  hush() {
    clearTimeout(this.linkTimer);
    this.lines = [];
    this.thinking = false;
    const line = this.speaking;
    this.speaking = null;
    try { line?.source?.stop(); } catch { /* hadn't started */ }
    if (this.ctx) this.#setDuck();
    this.onspeak(null);
  }

  setListening(on) { this.listening = on; if (this.ctx) this.#setDuck(); }
}
