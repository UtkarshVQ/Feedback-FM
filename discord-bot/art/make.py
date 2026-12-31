"""Draws the bot's animated picture and its button icons, from the radio's own shapes.

    uv run --no-project --with pillow --with numpy --with resvg-py python art/make.py
"""
import io
import math
from pathlib import Path

import numpy as np
import resvg_py
from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
THUMB = "M3 10.5h4V21H3zM8.5 20V10.2L12.4 3c1.5 0 2.6 1.2 2.3 2.8L14 9.5h5.2c1.3 0 2.2 1.2 1.9 2.4l-1.7 7A2.2 2.2 0 0 1 17.3 20.6H10.5z"
ICONS = {"fm_previous": "M5 5h2.5v14H5zM20 5v14L9 12z", "fm_next": "M16.5 5H19v14h-2.5zM4 5v14l11-7z", "fm_play": "M7 4v16l13-8z", "fm_pause": "M6 4h4.5v16H6zM13.5 4H18v16h-4.5z",
         "fm_stop": "M6 6h12v12H6z", "fm_like": THUMB, "fm_dislike": THUMB}
SIZE, FRAMES, MS = 512, 60, 40
NIGHT, LEFT, RIGHT = np.array([9, 6, 20.]), np.array([162, 75, 255.]), np.array([255, 79, 139.])
# The five bars of the logo: where, how tall at rest, and how each one dances. Whole numbers of turns, so the end meets the beginning
BARS = [(.26, .13, ((1, .5), (3, .3))), (.38, .32, ((2, .45), (3, .2))), (.5, .52, ((1, .2), (2, .3))), (.62, .32, ((3, .35), (1, .3))), (.74, .13, ((2, .5), (4, .25)))]


def icons() -> None:
    for name, path in ICONS.items():
        turn = ' transform="rotate(180 12 12)"' if name == "fm_dislike" else ""
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="1 1 22 22" width="128" height="128"><path{turn} fill="#fff" d="{path}"/></svg>'
        (HERE / f"{name}.png").write_bytes(bytes(resvg_py.svg_to_bytes(svg_string=svg)))


def frame(n: int, size: int = SIZE) -> Image.Image:
    across = np.clip((np.arange(size) / size - .22) / .56, 0, 1)[None, :, None]
    colours, big = LEFT * (1 - across) + RIGHT * across, size * 2
    t, mask = n / FRAMES * 2 * math.pi, Image.new("L", (big, big))
    draw, loud = ImageDraw.Draw(mask), 0
    for i, (x, rest, moves) in enumerate(BARS):
        h = rest * (1 + sum(much * math.sin(turns * t) * (1 if (i + k) % 2 else -1) for k, (turns, much) in enumerate(moves)))
        loud += h
        w = .058
        draw.rounded_rectangle([(x - w / 2) * big, (.5 - h / 2 - w / 2) * big, (x + w / 2) * big, (.5 + h / 2 + w / 2) * big], w / 2 * big, fill=255)
    small = mask.resize((size, size), Image.LANCZOS)
    sharp = np.asarray(small, float)[..., None] / 255
    glow = np.asarray(small.filter(ImageFilter.GaussianBlur(size * 26 / 512)), float)[..., None] / 255 * (.45 + .2 * loud)
    return Image.fromarray(np.clip(NIGHT * (1 - sharp) + colours * np.maximum(sharp, glow * .8), 0, 255).astype(np.uint8))


def picture() -> None:
    frames = [frame(n) for n in range(FRAMES)]
    sheet = Image.new("RGB", (SIZE * 4, SIZE * 2))  # one set of colours for all, or it flickers
    for i in range(8):
        sheet.paste(frames[i * FRAMES // 8], (i % 4 * SIZE, i // 4 * SIZE))
    palette = sheet.quantize(255, Image.Quantize.MEDIANCUT)
    small = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    out = io.BytesIO()
    small[0].save(out, "GIF", save_all=True, append_images=small[1:], duration=MS, loop=0, optimize=True, disposal=1)
    (HERE / "icon.gif").write_bytes(out.getvalue())
    print(f"icon.gif: {SIZE} by {SIZE}, {FRAMES} frames, {len(out.getvalue()) / 1e6:.1f}MB")


if __name__ == "__main__":
    icons()
    picture()
    frame(0, 1024).save(HERE / "icon.png", optimize=True)  # for places that want one that stands still
