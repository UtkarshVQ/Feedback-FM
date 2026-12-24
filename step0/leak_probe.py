"""Measure how much system memory the music server gains per song.

    ..\\ACE-Step-1.5\\.venv\\Scripts\\python step0\\leak_probe.py dit:int8:on lm:int8:on
"""
import subprocess
import sys

from benchmark import OUT, Server, generate

SONGS = 6
STOP_AT_GB = 40  # end early rather than exhaust the PC's memory


def private_gb(pid):
    out = subprocess.check_output(
        ["powershell", "-NoProfile", "-Command",
         f"$p=Get-Process -Id {pid}; \"$($p.PrivateMemorySize64) $($p.WorkingSet64)\""], text=True)
    return [int(x) / 2**30 for x in out.split()]


if __name__ == "__main__":
    folder = OUT / "leak_probe"
    folder.mkdir(parents=True, exist_ok=True)
    clip = {"id": "leak", "seconds": 45, "bpm": 100, "key": "C major", "seed": 1,
            "prompt": "instrumental funk, bass guitar, drums"}
    for spec in sys.argv[1:]:
        mode, quant, offload = spec.split(":")
        server = Server(mode, quant, offload)
        try:
            print(spec, "after load  private %.1f GB, in RAM %.1f GB" % tuple(private_gb(server.pid)), flush=True)
            for i in range(SONGS):
                row = generate(server, clip, mode == "lm", folder / "clip.flac")
                priv, ram = private_gb(server.pid)
                print(spec, f"song {i + 1} ok={row['ok']} {row['gen_s']}s  private {priv:.1f} GB, in RAM {ram:.1f} GB", flush=True)
                if priv > STOP_AT_GB:
                    print(spec, "stopped early", flush=True)
                    break
        finally:
            server.stop()
