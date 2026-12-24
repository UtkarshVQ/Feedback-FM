"""Two follow-ups from the first listen. Run with ACE-Step's Python.

1. Can one server make vocal songs with the LM and instrumentals without it?
2. Which wording actually keeps the drums out?
"""
import json

from benchmark import HERE, OUT, Server, generate

BASE = {"seconds": 45, "bpm": 92, "key": "G major"}
WORDING = {
    "says_no_drums": "instrumental acoustic folk, solo fingerpicked steel string guitar, no drums, no percussion, gentle, intimate",
    "only_whats_there": "instrumental acoustic folk, solo fingerpicked steel string guitar, unaccompanied, a single guitar alone in a quiet room, gentle, intimate",
}

if __name__ == "__main__":
    folder = OUT / "followup"
    folder.mkdir(parents=True, exist_ok=True)
    vocal = next(p for p in json.loads((HERE / "prompts.json").read_text(encoding="utf-8")) if p["id"] == "13_leftovers")
    server = Server("lm", "int8", "off")
    try:
        for seed in (201, 202, 203):
            for name, prompt in WORDING.items():
                generate(server, {**BASE, "id": f"{name}_{seed}", "seed": seed, "prompt": prompt}, False,
                         folder / f"{name}_{seed}.flac")
            generate(server, {**vocal, "id": f"vocal_{seed}", "seed": seed}, True, folder / f"vocal_{seed}.flac")
    finally:
        server.stop()
