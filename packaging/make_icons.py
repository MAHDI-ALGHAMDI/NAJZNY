"""Draw the app icon (logo A on the green tile) as .png, .ico and .icns.

    python packaging/make_icons.py [OUT_DIR]

The shapes follow `najizni/ui/logo.py` (a 64-unit SVG): the ن bowl, its dot
and two speed lines, white on the accent green. Drawn at 4× and scaled
down, so the edges are smooth. Needs Pillow (a build tool only).
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw

GREEN = (21, 128, 61, 255)  # #15803D, the default accent
WHITE = (255, 255, 255, 255)
HERE = Path(__file__).parent


def _cubic(p0, p1, p2, p3, steps=48):
    for i in range(steps + 1):
        t = i / steps
        u = 1 - t
        yield (u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0],
               u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1])


def _stroke(draw, points, width, scale, offset):
    pts = [(offset + x * scale, offset + y * scale) for x, y in points]
    w = width * scale
    draw.line(pts, fill=WHITE, width=round(w), joint="curve")
    for x, y in (pts[0], pts[-1]):  # round caps
        draw.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=WHITE)


def draw(size: int = 1024) -> Image.Image:
    big = size * 4
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # macOS-style margin, so the tile matches other icons in the Dock.
    margin = big * 0.09
    d.rounded_rectangle((margin, margin, big - margin, big - margin),
                        radius=(big - 2 * margin) * 0.23, fill=GREEN)
    # The mark fills about 66% of the tile, as in the sidebar.
    tile = big - 2 * margin
    scale = tile * 0.70 / 64
    offset = margin + (tile - 64 * scale) / 2
    # M14 30 c0 14 10 20 18 20 s18-6 18-20
    bowl = [*_cubic((14, 30), (14, 44), (24, 50), (32, 50)),
            *_cubic((32, 50), (40, 50), (50, 44), (50, 30))]
    _stroke(d, bowl, 7, scale, offset)
    cx, cy, r = offset + 28 * scale, offset + 17 * scale, 6 * scale
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=WHITE)
    _stroke(d, [(39, 13), (52, 13)], 5, scale, offset)
    _stroke(d, [(41, 21), (49, 21)], 5, scale, offset)
    return img.resize((size, size), Image.LANCZOS)


def main(out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    img = draw(1024)
    png, ico, icns = out / "najizni.png", out / "najizni.ico", out / "najizni.icns"
    img.save(png)
    img.save(ico, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128),
                         (256, 256)])
    img.save(icns)
    return [png, ico, icns]


if __name__ == "__main__":
    for path in main(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "icons"):
        print(path)
