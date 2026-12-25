"""Turn output/results.json into a summary table and a side-by-side listening page.

    python step0/report.py      (any Python, no packages needed)
"""

import html
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "output" / "benchmark"
LABEL = {"lm": "0.6B LM + DiT", "dit": "DiT only"}


def label(config):
    return LABEL.get(config.split("_")[0], config)


def summary(rows):
    lines = ["| Mode | Length | Clips | Failed | Time (min-max) | Peak VRAM, process | Peak VRAM, whole GPU | Spilled to RAM |",
             "|---|---|---|---|---|---|---|---|"]
    clips = [r for r in rows if r["id"] not in ("warmup", "startup")]
    for config in dict.fromkeys(r["config"] for r in clips):
        for sec in (45, 90, 120):
            g = [r for r in clips if r["config"] == config and r["seconds"] == sec]
            if not g:
                continue
            t = [r["gen_s"] for r in g if "error" not in r]
            times = f"{min(t):.0f}-{max(t):.0f}s" if t else "none finished"

            def peak(key):
                vals = [r[key] for r in g if key in r]
                return f"{max(vals) / 1024:.1f}GB" if vals else "?"

            lines.append(f"| {label(config)} | {sec}s | {len(g)} | {sum(not r['ok'] for r in g)} | {times} | "
                         f"{peak('process_peak_mb')} | {peak('gpu_peak_mb')} | {peak('spilled_mb')} |")
    return "\n".join(lines)


def page(rows, prompts):
    configs = list(dict.fromkeys(r["config"] for r in rows if r["id"] not in ("warmup", "startup")))
    cards = []
    for p in prompts:
        players = []
        lyrics = ""
        if "lyrics_file" in p:
            text = (HERE / p["lyrics_file"]).read_text(encoding="utf-8")
            lyrics = f"<details><summary>Lyrics</summary><pre>{html.escape(text)}</pre></details>"
        for c in configs:
            r = next((r for r in rows if r["id"] == p["id"] and r["config"] == c), None)
            if r is None:
                continue
            src = f"{c}/{p['id']}.flac"
            note = f"{r.get('gen_s', '?')}s to generate"
            if not r["ok"]:
                note += " - PROBLEM: " + html.escape(r.get("error") or ", ".join(r.get("problems", [])))
            audio = f'<audio controls preload="none" src="{src}"></audio>' if (OUT / src).exists() else "<p>no audio</p>"
            players.append(f"<div><b>{html.escape(label(c))}</b>{audio}<small>{note}</small></div>")
        cards.append(f"<section><h2>{html.escape(p['id'])}</h2><p>{html.escape(p['prompt'])}</p>"
                     f"<p><small>Asked for {p['seconds']}s, {p['bpm']} BPM, {html.escape(p['key'])}</small></p>"
                     f"<div class=row>{''.join(players)}</div>{lyrics}</section>")
    return """<!DOCTYPE html><html lang=en><meta charset=utf-8><title>Step 0 clips</title><style>
body{font:16px system-ui;max-width:900px;margin:2rem auto;padding:0 1rem;background:#1c1612;color:#f1e4cf}
section{border-top:1px solid #5a4636;padding:1rem 0}h2{margin:0;font-size:1.1rem}p{margin:.4rem 0}
.row{display:flex;gap:1.5rem;flex-wrap:wrap}.row>div{flex:1;min-width:280px}audio{width:100%;margin:.4rem 0}
small{color:#c9b191}</style><h1>Step 0: generated clips</h1>""" + "".join(cards) + """<script>
document.addEventListener('play',e=>document.querySelectorAll('audio').forEach(a=>a!==e.target&&a.pause()),true)
</script></html>"""


if __name__ == "__main__":
    rows = json.loads((OUT / "results.json").read_text(encoding="utf-8"))
    prompts = json.loads((HERE / "prompts.json").read_text(encoding="utf-8"))
    (OUT / "listen.html").write_text(page(rows, prompts), encoding="utf-8")
    print(summary(rows))
    for r in rows:
        if not r["ok"]:
            print("PROBLEM", r["config"], r["id"], r.get("error") or r.get("problems"))
