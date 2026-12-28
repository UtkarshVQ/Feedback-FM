// Hold to talk: records while held, and hands over plain 16kHz sound.

const RATE = 16000, LONGEST_S = 28;

export class Talk {
  async start() {
    this.stream ??= await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    this.pieces = [];
    this.recorder = new MediaRecorder(this.stream);
    this.recorder.ondataavailable = e => this.pieces.push(e.data);
    this.recorder.start();
    this.began = performance.now();
    this.limit = setTimeout(() => this.onlimit?.(), LONGEST_S * 1000);
  }

  // Resolves to 16-bit sound, or null if it was only a tap
  async stop() {
    clearTimeout(this.limit);
    const { recorder } = this;
    if (!recorder || recorder.state === "inactive") return null;
    const done = new Promise(r => { recorder.onstop = r; });
    recorder.stop();
    await done;
    // Let go of the microphone, so the browser doesn't show it as always on
    this.stream.getTracks().forEach(t => t.stop());
    this.stream = null;
    if (performance.now() - this.began < 350) return null;
    const heard = await new OfflineAudioContext(1, 1, RATE).decodeAudioData(await new Blob(this.pieces).arrayBuffer());
    const mono = new OfflineAudioContext(1, heard.length, RATE), source = new AudioBufferSourceNode(mono, { buffer: heard });
    source.connect(mono.destination);
    source.start();
    const sound = (await mono.startRendering()).getChannelData(0);
    return Int16Array.from(sound, x => Math.max(-1, Math.min(1, x)) * 32767);
  }
}
