// Plays what the station says, when it says. The station owns the clock and makes whatever goes
// under the RJs between songs, so this only has to join the pieces or crossfade.

const JOIN_S = 0.03, DUCK_REPLY = 0.22;
const LIVE_RATE = 24000;  // what the live voice speaks at
const THINKING_S = 9;  // after an "mm-hm", keep the music down this long for the answer
const OUTSIDE = { muffle: 430, boom: 5, level: .62, hall: .3 };  // the music as it sounds from the other side of a door
const curve = up => Float32Array.from({ length: 33 }, (_, i) => Math.sin((up ? i : 32 - i) / 32 * Math.PI / 2));

export class Player {
  constructor() {
    this.ctx = null;
    this.audio = new Map();   // id -> promise of decoded audio
    this.voices = new Map();  // id -> song or join that is playing or waiting to
    this.sounding = new Set(); // every one that has a sound, also those on their way out, so nothing can play on unnoticed
    this.jumping = null;      // a jump that waits for its song to load
    this.skew = 0;            // station clock minus this browser's clock
    this.paused = false;
    this.lines = [];          // what the RJ still has to say
    this.streams = new Map(); // id -> a line that is still arriving, piece by piece
    this.silenced = new Set();
    this.speaking = null;
    this.onspeak = () => {};
    this.onelsewhere = () => {};
    // The same radio open in two tabs would be heard twice, a moment apart. The last one switched on plays
    this.tabs = "BroadcastChannel" in globalThis ? new BroadcastChannel("feedback-fm") : null;
    if (this.tabs) this.tabs.onmessage = () => this.onelsewhere();
  }

  switchOn() {
    this.tabs?.postMessage("on");
    if (this.ctx) return Promise.all([this.paused ? null : this.ctx.resume(), this.booth.resume()]);
    // Room to breathe, so the music doesn't stutter while the computer is busy making the next song
    this.ctx = new AudioContext({ sampleRate: 48000, latencyHint: .15 });
    this.duck = new GainNode(this.ctx, { gain: 1 });
    this.master = new GainNode(this.ctx, { gain: 0.9 });
    this.limiter = new DynamicsCompressorNode(this.ctx, { threshold: -3, knee: 2, ratio: 12, attack: 0.003, release: 0.2 });
    this.scope = new AnalyserNode(this.ctx, { fftSize: 1024, smoothingTimeConstant: .45 });
    this.duck.connect(this.scope);
    this.door = this.#door(this.ctx, this.limiter);
    this.duck.connect(this.master).connect(this.door.way);
    this.limiter.connect(this.ctx.destination);
    // The RJ has a separate output, so a pause stops the music and not the conversation. It runs at the live voice's own rate:
    // converting that piece by piece would leave a seam at every join
    this.booth = new AudioContext({ sampleRate: LIVE_RATE, latencyHint: "balanced" });
    this.mic = new GainNode(this.booth, { gain: 0.9 });
    this.boothDoor = this.#door(this.booth, this.booth.destination);
    this.mic.connect(this.boothDoor.way);
    this.meter = new AnalyserNode(this.booth, { fftSize: 512 });
    this.mic.connect(this.meter);
    if (this.outside) this.setOutside(true);
    return Promise.all([this.ctx.resume(), this.booth.resume()]);
  }

  // A door between the sound and the listener. Open, it changes nothing at all: a low-pass at the very top lets everything through as it is
  #door(ctx, out) {
    const top = ctx.sampleRate / 2, far = Array.from({ length: 2 }, () => new BiquadFilterNode(ctx, { type: "lowpass", frequency: top, Q: -1 })), boom = new BiquadFilterNode(ctx, { type: "lowshelf", frequency: 110, gain: 0 }), way = new GainNode(ctx), level = new GainNode(ctx);
    way.connect(far[0]).connect(far[1]).connect(boom).connect(level).connect(out);
    return { ctx, top, far, boom, way, level, out, hall: null };
  }

  // Out of the room, or back into it. The door takes a moment to close
  setOutside(yes) {
    this.outside = yes;
    for (const door of [this.door, this.boothDoor]) {
      if (!door) continue;
      const { ctx, far, boom, level, top, out } = door, now = ctx.currentTime, slow = yes ? .22 : .12;
      if (yes && !door.hall) {  // what the walls of the hall send back: short, and dull
        const room = new AudioBuffer({ length: ctx.sampleRate * .7, numberOfChannels: 2, sampleRate: ctx.sampleRate });
        for (const side of [0, 1]) { const x = room.getChannelData(side); for (let i = 0; i < x.length; i++) x[i] = (Math.random() * 2 - 1) * Math.exp(-i / ctx.sampleRate * 8); }
        door.hall = new ConvolverNode(ctx, { buffer: room });
        door.echo = new GainNode(ctx, { gain: 0 });
        door.hall.connect(door.echo).connect(out);
      }
      clearTimeout(door.shut);
      if (yes) level.connect(door.hall); else if (door.hall) door.shut = setTimeout(() => level.disconnect(door.hall), 1200);
      door.echo?.gain.setTargetAtTime(yes ? OUTSIDE.hall : 0, now, slow);
      for (const { frequency } of far) {
        frequency.cancelScheduledValues(now);
        frequency.setValueAtTime(Math.max(20, Math.min(top, frequency.value)), now);
        frequency.exponentialRampToValueAtTime(yes ? OUTSIDE.muffle : top, now + (yes ? .7 : .45));
      }
      boom.gain.setTargetAtTime(yes ? OUTSIDE.boom : 0, now, slow);
      level.gain.setTargetAtTime(yes ? OUTSIDE.level : 1, now, slow);
    }
  }

  // Away to somewhere else: quieter until it's gone
  fade(seconds) {
    for (const [ctx, gain] of [[this.ctx, this.master?.gain], [this.booth, this.mic?.gain]]) gain?.setTargetAtTime(0, ctx.currentTime, seconds / 4);
  }

  // How loud the RJ is right now, from 0 to 1
  voiceLevel() {
    if (!this.meter || !this.speaking) return 0;
    const x = this.sample ??= new Float32Array(this.meter.fftSize);
    this.meter.getFloatTimeDomainData(x);
    return Math.min(1, Math.sqrt(x.reduce((s, v) => s + v * v, 0) / x.length) * 4 / Math.max(.1, this.mic.gain.value));
  }

  // The shape of the music at this instant, before the volume. False if there is none
  wave(into) {
    if (!this.scope || this.paused || !this.voices.size) return false;
    this.scope.getFloatTimeDomainData(into);
    return true;
  }

  // How loud each pitch is right now, 0 to 255
  tones(into) {
    if (!this.scope || this.paused || !this.voices.size) return false;
    this.scope.getByteFrequencyData(into);
    return true;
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

  // How loud a song is along its length, for drawing it: `count` numbers from 0 to 1, or null until it has loaded
  async peaks(id, count) {
    const buffer = await this.audio.get(id);
    if (!buffer) return null;
    const x = buffer.getChannelData(0), step = Math.floor(x.length / count), out = [];
    for (let i = 0; i < count; i++) {
      let sum = 0;
      for (let j = i * step; j < (i + 1) * step; j += 32) sum += x[j] * x[j];
      out.push(Math.sqrt(sum / (step / 32)));
    }
    const top = Math.max(...out) || 1;
    return out.map(v => v / top);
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
    this.sounding.add(voice);
    source.onended = () => { level.disconnect(); this.sounding.delete(voice); if (this.voices.get(id) === voice) this.voices.delete(id); };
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
  async play(now) {
    const jumps = this.jumps;
    while (this.jumping) await this.jumping.catch(() => {});  // it is starting this song already
    if (jumps === this.jumps) return this.#tuneIn(now);
  }

  async #tuneIn({ track, began, in_at, join, fade_s }) {
    if (this.voices.has(track.id)) return;
    const mine = {};  // the place kept for it. If that's gone, or somebody else's, it is no longer wanted
    this.voices.set(track.id, mine);
    try {
      const [song, bridge] = await Promise.all([this.load(track), join && this.load(join).catch(() => null)]);
      if (this.voices.get(track.id) !== mine) return;
      let when = this.#at(began);
      if (bridge && when > this.ctx.currentTime + 0.3) {
        const v = this.#start(join.id, bridge, 1, when - bridge.duration, 0, JOIN_S);
        if (v) { this.voices.set(join.id, v); this.#end(v, when, JOIN_S); }
      }
      const voice = this.#start(track.id, song, track.gain, when, in_at, bridge ? JOIN_S : fade_s);
      voice ? this.voices.set(track.id, voice) : this.voices.delete(track.id);
    } catch (e) { if (this.voices.get(track.id) === mine) this.voices.delete(track.id); throw e; }
  }

  // The listener skipped or moved within the song: everything else stops
  async jump(now) {
    const going = this.jumping = this.#jumpTo(now);
    try { return await going; } finally { if (this.jumping === going) this.jumping = null; }
  }

  async #jumpTo(now) {
    const mine = this.jumps = (this.jumps ?? 0) + 1;
    clearTimeout(this.linkTimer);
    this.lines = this.lines.filter(l => !l.link);
    if (this.speaking?.link) this.hush();
    await this.load(now.track).catch(() => {});  // the old song plays until the new one can
    if (mine !== this.jumps) return;
    const start = Math.max(this.#at(now.began), this.ctx.currentTime + 0.03);
    for (const voice of this.sounding) this.#end(voice, start, now.fade_s);
    this.voices.clear();
    return this.#tuneIn({ ...now, join: null });
  }

  // Leave `old` at exactly change.out_at, play the join, and carry on with the next song
  async change(old, { track, change, at, join, voices }) {
    if (this.voices.has(track.id)) return;
    const mine = {};
    this.voices.set(track.id, mine);
    try {
      const [song, bridge] = await Promise.all([this.load(track), join && this.load(join).catch(() => null)]);
      if (this.voices.get(track.id) !== mine) return;  // no longer wanted
      const playing = this.voices.get(old.id);
      let when = this.#at(at);
      if (playing?.source) {  // count from the song itself: far more exact than two computers' clocks
        const exact = playing.when + change.out_at - playing.offset;
        if (Math.abs(exact - when) < 3) when = exact;
      }
      if (bridge) {
        if (playing?.source) this.#end(playing, when, JOIN_S);
        const v = this.#start(join.id, bridge, 1, when, 0, JOIN_S);
        when += bridge.duration;
        if (v) { this.voices.set(join.id, v); this.#end(v, when - JOIN_S, JOIN_S); }
        if (voices?.length) this.#link(voices, when - bridge.duration);
        this.voices.set(track.id, this.#start(track.id, song, track.gain, when - JOIN_S, Math.max(0, change.in_at - JOIN_S), JOIN_S) ?? {});
      } else {
        if (playing?.source) this.#end(playing, when, change.fade_s);
        this.voices.set(track.id, this.#start(track.id, song, track.gain, when, change.in_at, change.fade_s) ?? {});
      }
    } catch (e) { if (this.voices.get(track.id) === mine) this.voices.delete(track.id); throw e; }
  }

  // After a lost connection: stop anything the station is no longer playing
  keepOnly(ids) {
    if (this.jumping) return;  // the old song plays until the new one can, and the jump ends it
    for (const [id, voice] of this.voices) {
      if (ids.includes(id) || voice.leaving) continue;
      if (voice.source) this.#end(voice, 0, 0.5);
      this.voices.delete(id);
    }
  }

  // Nothing at all, also of what was already agreed
  stop() {
    this.jumps = (this.jumps ?? 0) + 1;
    this.jumping = null;
    if (!this.ctx) return;
    this.hush();
    for (const voice of this.sounding) this.#end(voice, 0, .3);
    this.voices.clear();
  }

  // Off to another station: nothing of this one is wanted any more
  leave() {
    this.stop();
    this.audio.clear();
    this.setPaused(false);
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
  #link(voices, joinStarts) {
    const wait = Math.max(0, joinStarts - this.ctx.currentTime) * 1000 + voices[0].after * 1000, ctx = this.ctx, due = joinStarts + voices[0].after;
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
    if (line.live) { this.#pour(line); return; }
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

  // The live voice arrives in small pieces of sound, played end to end
  speech({ id, host, sound }) {
    if (!this.ctx || this.silenced.has(id)) return;
    let line = this.streams.get(id);
    if (!line) {
      line = { id, host, live: true, parts: [], sources: new Set(), at: 0 };
      this.streams.set(id, line);
      this.say(line);
    }
    const bytes = Uint8Array.from(atob(sound), c => c.charCodeAt(0));
    line.parts.push(Float32Array.from(new Int16Array(bytes.buffer, 0, bytes.length >> 1), x => x / 32768));
    if (this.speaking === line) this.#pour(line);
  }

  speechEnd(id) {
    const line = this.streams.get(id);
    this.streams.delete(id);
    if (!line) return;
    line.done = true;
    if (this.speaking === line && !line.sources.size) this.#nextLine();
  }

  #pour(line) {
    for (const part of line.parts.splice(0)) {
      const buffer = new AudioBuffer({ length: part.length, sampleRate: LIVE_RATE });
      buffer.copyToChannel(part, 0);
      const source = new AudioBufferSourceNode(this.booth, { buffer });
      source.connect(this.mic);
      // A head start, so an uneven connection isn't heard. If a piece comes late all the same, one pause is better than a string of them
      if (line.at < this.booth.currentTime + .01) line.at = this.booth.currentTime + (line.at ? .25 : .15);
      source.start(line.at);
      line.at += buffer.duration;
      line.sources.add(source);
      source.onended = () => {
        line.sources.delete(source);
        if (line.done && !line.sources.size && this.speaking === line) this.#nextLine();
      };
    }
    if (line.done && !line.sources.size) this.#nextLine();
  }

  // The listener has finished and the answer is on its way: keep the music down for it
  setThinking(on) {
    clearTimeout(this.thinkTimer);
    this.thinking = on;
    if (on) this.thinkTimer = setTimeout(() => { this.thinking = false; if (this.ctx) this.#setDuck(); }, THINKING_S * 1000);
    if (this.ctx) this.#setDuck();
  }

  // Somebody interrupted: stop talking at once
  hush() {
    clearTimeout(this.linkTimer);
    this.lines = [];
    this.thinking = false;
    const line = this.speaking;
    this.speaking = null;
    try { line?.source?.stop(); } catch { /* hadn't started */ }
    line?.sources?.forEach(s => { s.onended = null; s.stop(); });
    for (const id of this.streams.keys()) this.silenced.add(id);
    this.streams.clear();
    if (this.ctx) this.#setDuck();
    this.onspeak(null);
  }

  setListening(on) { this.listening = on; if (this.ctx) this.#setDuck(); }
}
