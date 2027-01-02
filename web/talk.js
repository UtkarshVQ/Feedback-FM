// The microphone: records, and hands over plain 16kHz sound, also of what has been said so far.

export const RATE = 16000;
const LONGEST_S = 28, LEAST_S = .35, PIECE_MS = 250;

async function plain(pieces) {
  const heard = await new OfflineAudioContext(1, 1, RATE).decodeAudioData(await new Blob(pieces).arrayBuffer());
  const mono = new OfflineAudioContext(1, heard.length, RATE), source = new AudioBufferSourceNode(mono, { buffer: heard });
  source.connect(mono.destination);
  source.start();
  const sound = (await mono.startRendering()).getChannelData(0);
  return Int16Array.from(sound, x => Math.max(-1, Math.min(1, x)) * 32767);
}

export class Talk {
  async start() {
    this.stream ??= await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    this.pieces = [];
    this.recorder = new MediaRecorder(this.stream);
    this.recorder.ondataavailable = e => this.pieces.push(e.data);
    this.recorder.start(PIECE_MS);
    this.limit = setTimeout(() => this.onlimit?.(), LONGEST_S * 1000);
  }

  // What has been said up to now, or null if that can't be told before the end in this browser
  async soFar() { return this.pieces?.length ? plain([...this.pieces]).catch(() => null) : null; }

  // Resolves to 16-bit sound, or null if there was next to nothing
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
    const sound = await plain(this.pieces).catch(() => null);
    return sound?.length > LEAST_S * RATE ? sound : null;
  }
}
