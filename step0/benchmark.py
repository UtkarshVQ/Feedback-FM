"""Step 0: prove local music generation works on this GPU.

Generates the clips in prompts.json with and without the language model, then
records time, peak VRAM and failures. Run it with ACE-Step's Python:

    ..\\ACE-Step-1.5\\.venv\\Scripts\\python step0\\benchmark.py            # full run
    ..\\ACE-Step-1.5\\.venv\\Scripts\\python step0\\benchmark.py --probe    # compare memory settings
"""

import argparse
import json
import os
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import soundfile as sf

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "output" / "benchmark"
PORT = 8011
BASE = f"http://127.0.0.1:{PORT}"
JOB_LIMIT_S = 600  # generous on purpose: this run is what sets the real timeouts


def call(path, body=None, timeout=30):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


class GpuSampler:
    """Tracks whole-GPU memory, plus this server's dedicated and spilled memory."""

    def __init__(self, pid):
        self.gpu = self.dedicated = self.shared = 0.0
        flags = subprocess.CREATE_NO_WINDOW
        self.smi = subprocess.Popen(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits", "-lms", "200"],
            stdout=subprocess.PIPE, text=True, creationflags=flags)
        inst = f"\\GPU Process Memory(pid_{pid}_*)"
        self.perf = subprocess.Popen(
            ["typeperf", inst + "\\Dedicated Usage", inst + "\\Shared Usage", "-si", "1"],
            stdout=subprocess.PIPE, text=True, creationflags=flags)
        threading.Thread(target=self._read_smi, daemon=True).start()
        threading.Thread(target=self._read_perf, daemon=True).start()

    def _read_smi(self):
        for line in self.smi.stdout:
            if line.strip().isdigit():
                self.gpu = max(self.gpu, float(line))

    def _read_perf(self):
        kinds = []
        for line in self.perf.stdout:
            cells = [c.strip('"') for c in line.strip().split('","')]
            if "PDH-CSV" in line:
                kinds = ["d" if "Dedicated" in c else "s" for c in cells[1:]]
            elif kinds and len(cells) == len(kinds) + 1:
                try:
                    vals = [float(c) / 2**20 for c in cells[1:]]
                except ValueError:
                    continue
                self.dedicated = max(self.dedicated, sum(v for v, k in zip(vals, kinds) if k == "d"))
                self.shared = max(self.shared, sum(v for v, k in zip(vals, kinds) if k == "s"))

    def reset(self):
        self.gpu = self.dedicated = self.shared = 0.0

    def stop(self):
        self.smi.kill()
        self.perf.kill()


def gpu_used_mb():
    return float(subprocess.check_output(
        ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], text=True))


def private_gb(pid):
    """System memory the server has claimed. Growth from song to song means a leak."""
    out = subprocess.check_output(
        ["powershell", "-NoProfile", "-Command", f"(Get-Process -Id {pid}).PrivateMemorySize64"], text=True)
    return round(int(out) / 2**30, 1)


class Server:
    def __init__(self, mode, quant="int8", dit_offload="on"):
        self.name = f"{mode}_{quant}_offload-{dit_offload}"
        self.baseline_mb = gpu_used_mb()
        self.log = open(OUT / f"server_{self.name}.log", "w", encoding="utf-8")
        t = time.time()
        self.proc = subprocess.Popen(
            [sys.executable, str(ROOT / "music_server" / "launch.py"), "--mode", mode,
             "--quant", quant, "--dit-offload", dit_offload, "--port", str(PORT)],
            stdout=self.log, stderr=subprocess.STDOUT, env={**os.environ, "PYTHONUTF8": "1"})
        while True:
            if self.proc.poll() is not None:
                raise RuntimeError(f"server exited, see {self.log.name}")
            try:
                info = call("/radio/vram?reset=true", timeout=3)
                break
            except OSError:
                time.sleep(1)
            if time.time() - t > 3600:
                self.stop()
                raise TimeoutError("server did not start")
        self.load_s = time.time() - t
        self.info = info
        self.pid = info["pid"]
        print(f"[{self.name}] ready in {self.load_s:.0f}s: {info}", flush=True)
        if mode == "lm" and not info["llm_ready"]:
            self.stop()
            raise RuntimeError(f"language model failed to load, see {self.log.name}")
        self.sampler = GpuSampler(self.pid)

    def stop(self):
        if hasattr(self, "sampler"):
            self.sampler.stop()
        # /T also ends the real Python process behind the venv's launcher exe
        subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], capture_output=True)
        self.proc.wait()
        self.log.close()
        time.sleep(3)


def check_audio(path, wanted_s):
    audio, rate = sf.read(path, always_2d=True)
    mono = audio.mean(axis=1)
    n = rate // 2
    windows = mono[: len(mono) // n * n].reshape(-1, n)
    level = 20 * np.log10(np.sqrt((windows**2).mean(axis=1)) + 1e-9)
    problems = []
    quiet = level < -50
    tail_s = 0.0 if quiet.all() or not quiet[-1] else int(np.argmin(quiet[::-1])) / 2
    if not np.isfinite(audio).all():
        problems.append("invalid samples")
    if abs(len(mono) / rate - wanted_s) > 2:
        problems.append("wrong length")
    if (level < -50).mean() > 0.2:
        problems.append("over 20% silent")
    return {"actual_s": round(len(mono) / rate, 1), "rms_db": round(float(np.median(level)), 1),
            "silent_pct": round(100 * float((level < -50).mean())), "end_silence_s": tail_s, "problems": problems}


def generate(server, clip, thinking, dest):
    server.sampler.reset()
    lyrics = (HERE / clip["lyrics_file"]).read_text(encoding="utf-8") if "lyrics_file" in clip else clip.get("lyrics", "[Instrumental]")
    row = {"id": clip["id"], "seconds": clip["seconds"], "config": server.name, "ok": False}
    t = time.time()
    try:
        call("/radio/vram?reset=true")
        task = call("/release_task", {
            "prompt": clip["prompt"], "lyrics": lyrics, "vocal_language": "en", "audio_duration": clip["seconds"],
            "bpm": clip["bpm"], "key_scale": clip["key"], "time_signature": "4",
            "thinking": thinking,
            # Off so both modes get exactly the prompt we wrote
            "use_cot_caption": False, "use_cot_language": False,
            "inference_steps": 8, "batch_size": 1, "audio_format": "flac",
            "use_random_seed": False, "seed": clip["seed"],
        })["data"]["task_id"]
        while True:
            res = call("/query_result", {"task_id_list": [task]})["data"][0]
            if res["status"] != 0:
                break
            if time.time() - t > JOB_LIMIT_S:
                raise TimeoutError(f"no result after {JOB_LIMIT_S}s")
            time.sleep(0.25)
        row["gen_s"] = round(time.time() - t, 1)
        items = json.loads(res["result"] or "[]")
        if res["status"] == 2 or not items or not items[0].get("file"):
            raise RuntimeError(f"generation failed: {str(res)[:600]}")
        with urllib.request.urlopen(BASE + items[0]["file"], timeout=60) as r:
            dest.write_bytes(r.read())
        # The server keeps its own copy forever, so tidy up behind it
        served = urllib.parse.parse_qs(urllib.parse.urlparse(items[0]["file"]).query).get("path", [""])[0]
        timing = call("/radio/song?" + urllib.parse.urlencode({"path": served}))
        dest.with_suffix(".lyrics.json").write_text(json.dumps(timing, indent=1), encoding="utf-8")
        row["lyric_lines"], row["lyric_error"], row["lyric_s"] = len(timing["lines"]), timing["error"], timing.get("took_s")
        if "acestep" in served.lower() and Path(served).suffix == ".flac":
            Path(served).unlink(missing_ok=True)
        row.update(check_audio(dest, clip["seconds"]))
        row["generation_info"] = items[0].get("generation_info")
        row["ok"] = not row["problems"]
    except Exception as e:  # a failed clip is a result, not a reason to stop
        row.setdefault("gen_s", round(time.time() - t, 1))
        row["error"] = f"{type(e).__name__}: {e}"
    time.sleep(1.2)  # let the 1s sampler catch the tail
    try:
        info = call("/radio/vram")
        row["torch_peak_allocated_mb"] = round(info["peak_allocated_mb"])
        row["torch_peak_reserved_mb"] = round(info["peak_reserved_mb"])
        row["system_memory_gb"] = private_gb(server.pid)
    except (OSError, subprocess.CalledProcessError):
        row["error"] = row.get("error", "") + " (server stopped responding)"
    s = server.sampler
    row.update(process_peak_mb=round(s.dedicated), spilled_mb=round(s.shared),
               gpu_peak_mb=round(s.gpu), gpu_baseline_mb=round(server.baseline_mb))
    print(json.dumps({k: v for k, v in row.items() if k != "generation_info"}), flush=True)
    return row


def run(configs, clips, results_file):
    rows = []
    for mode, quant, offload in configs:
        try:
            server = Server(mode, quant, offload)
        except Exception as e:
            print(f"[{mode}/{quant}/{offload}] did not start: {e}", flush=True)
            rows.append({"id": "startup", "config": f"{mode}_{quant}_offload-{offload}",
                         "ok": False, "error": str(e)})
            continue
        try:
            folder = OUT / server.name
            folder.mkdir(exist_ok=True)
            warm = generate(server, {**clips[0], "id": "warmup", "seconds": 15}, mode == "lm",
                            folder / "warmup.flac")
            rows.append({**warm, "load_s": round(server.load_s)})
            for clip in clips:
                if server.proc.poll() is not None:
                    print(f"[{server.name}] server died, restarting", flush=True)
                    server.stop()
                    server = Server(mode, quant, offload)
                rows.append(generate(server, clip, mode == "lm", folder / f"{clip['id']}.flac"))
                results_file.write_text(json.dumps(rows, indent=1), encoding="utf-8")
        finally:
            server.stop()
    results_file.write_text(json.dumps(rows, indent=1), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", action="store_true", help="one 90s clip per memory setting")
    ap.add_argument("--quant", default="int8", choices=["int8", "none"])
    ap.add_argument("--dit-offload", default="off", choices=["on", "off"])
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    prompts = json.loads((HERE / "prompts.json").read_text(encoding="utf-8"))
    if a.probe:
        run([("lm", "int8", "on"), ("lm", "none", "on"), ("lm", "int8", "off"), ("lm", "none", "off")],
            [p for p in prompts if p["id"] == "02_funk"], OUT / "probe.json")
    else:
        run([("lm", a.quant, a.dit_offload), ("dit", a.quant, a.dit_offload)], prompts, OUT / "results.json")
