"""Ask a running music server to re-make part of a recording. Shared by the experiments here."""

import json
import time
import urllib.parse

import httpx

BASE = "http://127.0.0.1:8001"


def repaint(source, dest, start, end, prompt, lyrics, seed, bpm, key, mode="balanced", strength=0.5, total=None, base=BASE):
    """Everything outside start-end stays as it is. Higher strength follows the source less."""
    t = time.time()
    with httpx.Client(base_url=base, timeout=90) as http:
        with open(source, "rb") as f:
            task = http.post("/release_task", files={"src_audio": ("source.flac", f, "audio/flac")}, data={
                "task_type": "repaint", "repainting_start": str(start), "repainting_end": str(end), "chunk_mask_mode": "explicit",
                "repaint_mode": mode, "repaint_strength": str(strength), "prompt": prompt, "lyrics": lyrics, "vocal_language": "en",
                "audio_duration": str(total or end), "bpm": str(bpm), "key_scale": key, "time_signature": "4", "thinking": "false",
                "use_cot_caption": "false", "use_cot_language": "false", "inference_steps": "8", "batch_size": "1",
                "audio_format": "flac", "use_random_seed": "false", "seed": str(seed)}).raise_for_status().json()["data"]["task_id"]
        while True:
            job = http.post("/query_result", json={"task_id_list": [task]}).json()["data"][0]
            if job["status"] != 0:
                break
            if time.time() - t > 240:
                raise TimeoutError("no result")
            time.sleep(0.3)
        items = json.loads(job["result"] or "[]")
        if job["status"] != 1 or not items or not items[0].get("file"):
            raise RuntimeError(str(job)[:400])
        dest.write_bytes(http.get(items[0]["file"]).content)
        served = urllib.parse.parse_qs(urllib.parse.urlparse(items[0]["file"]).query)["path"][0]
        details = http.get("/radio/song", params={"path": served}).json()
        http.delete("/radio/song", params={"path": served})
    return details, round(time.time() - t, 1)
