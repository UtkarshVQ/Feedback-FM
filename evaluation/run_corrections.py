"""How well are the 40 messages in corrections.py understood?

    .venv/Scripts/python evaluation/run_corrections.py rules     # the backup, instant
    .venv/Scripts/python evaluation/run_corrections.py live      # the RJs' live voice, about 3 minutes (free limit per minute)
    .venv/Scripts/python evaluation/run_corrections.py gemini    # used when the RJ is muted or off, about 3 minutes

Writes evaluation/results/<who>.json and CORRECTIONS.md, which lists every message and answer.
"""
import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402
from app.hosts import HOSTS  # noqa: E402
from app.models import Context, Interpretation, StatePatch, StationState  # noqa: E402
from app.promises import promised  # noqa: E402
from app.providers.base import ProviderError  # noqa: E402
from app.providers.gemini import Gemini, read_meaning  # noqa: E402
from app.providers.live import Live, tidy  # noqa: E402
from app.rules_parser import parse  # noqa: E402
from app.state import apply_patch, describe  # noqa: E402
from evaluation.corrections import CASES, STATIONS, failures  # noqa: E402

RESULTS = ROOT / "evaluation" / "results"
EVERY_S = {"rules": 0, "live": 4.5, "gemini": 4.5}  # between messages, to stay inside the free limits
RAKIM = HOSTS["rakim"]
CONTEXT = Context(hosts=[(RAKIM.name, RAKIM.style, RAKIM.about)], playing="Slow Week", queue=["Wrong Umbrella"], songs=["Slow Week", "Wrong Umbrella"])


async def ask(who: str, provider, text: str, state: StationState) -> tuple[Interpretation, str]:
    if who == "rules":
        m = parse(text, state, CONTEXT)
        return m, " ".join(m.notes)
    if who == "gemini":
        m = await provider.interpret(text, state, CONTEXT)
        return m, " ".join(x.text for x in m.replies)
    meaning, words = Interpretation(patch=StatePatch()), ""

    def do(name, wishes):
        nonlocal meaning
        meaning = read_meaning(wishes)
        changes = apply_patch(state, meaning.patch)[1]
        return f"Changed: {'; '.join(changes)}. It is the next song." if changes else "Done." if meaning.action else "Nothing changed."

    talk = await provider.answering(RAKIM, [], state, CONTEXT)
    try:
        await talk.send(text)
        async for kind, what in talk.events(do):
            words += what if kind == "words" else ""
    finally:
        await talk.close()
    words = tidy(words)
    if meaning == Interpretation(patch=StatePatch()) and promised(words):  # as the station does: see Station._keep_promise
        late = await Gemini().interpret(f"{text}\n(You have already answered them: {json.dumps(words)}. Fill in the changes that answer promised.)", state, CONTEXT)
        meaning = Interpretation(patch=late.patch, notes=late.notes)
    return meaning, words


async def main(who: str) -> None:
    config.load_env()
    provider = {"rules": lambda: None, "live": Live, "gemini": Gemini}[who]()
    rows, tasks = [None] * len(CASES), []

    async def one(i: int) -> None:
        kind, station, text, expect, check = CASES[i]
        before, began = STATIONS[station], time.perf_counter()
        for attempt in range(3):
            try:
                meaning, said = await ask(who, provider, text, before)
                break
            except ProviderError as e:
                meaning, said = None, str(e)
                await asyncio.sleep(45)
        if meaning is None:
            rows[i] = dict(kind=kind, station=station, message=text, expect=expect, did="no answer", said=said, wrong=["no answer"], ok=False)
            return
        after = apply_patch(before, meaning.patch)[0]
        wrong = failures(check, before, after.model_copy(update={"revision": before.revision}), meaning, said)
        did = [*describe(before, after), *([f"action: {meaning.action}"] if meaning.action else [])]
        rows[i] = dict(kind=kind, station=station, message=text, expect=expect, did="; ".join(did) or "nothing changed", said=said, wrong=wrong, ok=not wrong, took_s=round(time.perf_counter() - began, 1))
        print("ok  " if not wrong else "FAIL", ascii(text), "" if not wrong else ascii("; ".join(wrong)), flush=True)

    for i in range(len(CASES)):
        tasks.append(asyncio.create_task(one(i)))
        await asyncio.sleep(EVERY_S[who])
    await asyncio.gather(*tasks)
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{who}.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{who}: {sum(r['ok'] for r in rows)} of {len(rows)}")
    write_report()


NAMES = {"live": "Live voice", "gemini": "Gemini in writing", "rules": "Backup rules"}


def write_report() -> None:
    results = {w: json.loads((RESULTS / f"{w}.json").read_text(encoding="utf-8")) for w in NAMES if (RESULTS / f"{w}.json").exists()}
    cell = lambda text: text.replace("|", "/").replace("\n", " ")  # noqa: E731
    out = ["# 40 difficult messages", "", "Written by `run_corrections.py`. The expected answers are in `corrections.py`.", "", "| | " + " | ".join(NAMES[w] for w in results) + " |", "|---" * (len(results) + 1) + "|"]
    for kind in dict.fromkeys(c[0] for c in CASES):
        out.append(f"| {kind} | " + " | ".join(f"{sum(r['ok'] for r in rows if r['kind'] == kind)} of {sum(r['kind'] == kind for r in rows)}" for rows in results.values()) + " |")
    out.append("| **all** | " + " | ".join(f"**{sum(r['ok'] for r in rows)} of {len(rows)}**" for rows in results.values()) + " |")
    for i, (kind, station, text, expect, _) in enumerate(CASES):
        out += ["", f"**{i + 1}. \"{text}\"** (on a {STATIONS[station].genre} station)  ", f"Should: {expect}  "]
        for who, rows in results.items():
            r = rows[i]
            said = f' "{cell(r["said"])}"' if r["said"] else " (No answer.)"
            out.append(f"{NAMES[who]}: {'✓' if r['ok'] else '✗'} {cell(r['did'])}.{said}" + (f" *({cell('; '.join(r['wrong']))})*" if r["wrong"] else "") + "  ")
    (ROOT / "evaluation" / "CORRECTIONS.md").write_text("\n".join(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    who = sys.argv[1] if len(sys.argv) > 1 else "rules"
    if who not in NAMES:
        sys.exit(f"Choose one of: {', '.join(NAMES)}")
    asyncio.run(main(who))
