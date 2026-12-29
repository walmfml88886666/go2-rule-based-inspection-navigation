"""Render the XT16 component and paired scan figures from the public data."""

import csv
import json
from math import log2
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "docs/data/xt16"
INK = "#edf5fa"
MUTED = "#b2c8d6"
BASE, AFTER = "#ffbc71", "#59e2c3"
RULE = "#345060"
BG = "#0b1822"
S = 2


def render(scatter=False):
    results = json.loads((DATA / "results.json").read_text())["recordings"]
    pic = Image.new("RGB", (1080 * S, (498 if scatter else 538) * S), BG)
    draw = ImageDraw.Draw(pic)

    def text(x, y, s, pt=17, color=INK, bold=False, anchor="lm"):
        font = ImageFont.truetype(
            "DejaVuSans" + ("-Bold" if bold else "") + ".ttf", pt * S
        )
        draw.text((x * S, y * S), s, font=font, fill=color, anchor=anchor)

    def line(x, y, x2, y2, c=RULE, w=1):
        draw.line((x * S, y * S, x2 * S, y2 * S), fill=c, width=w * S)

    if scatter:
        text(28, 39, "XT16   /   Rotational deskew by scan", 28, INK, True)
        text(662, 39, "●  Lower residual", 17, AFTER, True)
        text(873, 39, "●  Higher residual", 17, BASE, True)
        text(
            28,
            81,
            "Each dot pairs the same returns before and after correction. The diagonal marks equal residuals.",
            18,
            MUTED,
        )
        line(28, 110, 1050, 110)
        text(28, 142, "Vertical axis   /   After correction (mm)", 17, INK, True)
        text(
            1050,
            142,
            "Horizontal axis   /   Raw scan (mm)     ·     Log scales",
            17,
            INK,
            True,
            "rm",
        )
        size = 214
        for idx, (scene, r) in enumerate(results.items()):
            x, y = 49 + idx * 263, 422
            text(x + size / 2, 182, scene, 20, INK, True, "mm")
            for tick in [1, 2, 4, 8, 16, 32, 64]:
                off = size * log2(tick) / 6
                line(x + off, y - size, x + off, y)
                line(x, y - off, x + size, y - off)
                text(x + off, y + 16, str(tick), 13, MUTED, False, "mm")
                if not idx:
                    text(x - 9, y - off, str(tick), 13, MUTED, False, "rm")
            line(x, y, x + size, y - size, INK)
            dots = ImageDraw.Draw(pic, "RGBA")
            with (DATA / r["scores"]).open() as f:
                for row in csv.DictReader(f):
                    raw, z = float(row["raw_mm"]), float(row["aligned_mm"])
                    if not (1 <= min(raw, z) <= max(raw, z) <= 64):
                        raise ValueError("Point outside the plotted range")
                    a, b = S * (x + size * log2(raw) / 6), S * (y - size * log2(z) / 6)
                    dots.ellipse(
                        (a - 4, b - 4, a + 4, b + 4),
                        fill=(AFTER if z < raw else BASE) + "99",
                    )
            d = r["deskew"]
            text(
                x + size / 2,
                461,
                f"{d['improved']:,} of {d['kept']:,} improved",
                16,
                AFTER,
                True,
                "mm",
            )
        return pic
    text(28, 39, "XT16   /   Component comparisons", 30, INK, True)
    for x, c, s in [(720, BASE, "Before"), (880, AFTER, "After")]:
        line(x, 39, x + 30, 39, c, 9)
        text(x + 40, 39, s, 19, c, True)
    text(
        28,
        81,
        "Recorded scans and packet times   ·   Lower residuals are better   ·   Separate scales",
        19,
        MUTED,
    )
    line(28, 110, 1050, 110)
    text(28, 144, "Recording", 17, INK, True)
    text(28, 173, "Go2 + XT16", 15, MUTED)
    spec = [
        ("Clock drift", "Packet P95 (ms)", "clock", "p95_ms", 2.0, 3),
        ("Gyro deskew", "Plane median (mm)", "deskew", "median_mm", 10.0, 2),
        ("Z alignment*", "Overlap median (mm)", "overlap", "p50_mm", 18.0, 2),
    ]
    for j, (name, unit, key, stat, scale, prec) in enumerate(spec):
        x = 171 + 303 * j
        text(x, 144, name, 20, INK, True)
        text(x, 173, unit, 16, MUTED)
        line(x - 18, 128, x - 18, 467)
        for i, r in enumerate(results.values()):
            y = 223 + i * 66
            if key not in r:
                text(x, y, "No dense frame archive", 15, MUTED)
                continue
            values = r[key][stat]
            line(x, y - 20, x, y + 20)
            for k, (v, c) in enumerate(zip((values[0], values[-1]), (BASE, AFTER))):
                cy = y - 11 + 22 * k
                line(x, cy, x + 188 * v / scale, cy, c, 10)
                text(x + 264, cy, f"{v:.{prec}f}", 17, c, True, "rm")
    for i, scene in enumerate(results):
        text(28, 223 + i * 66, scene, 17, INK, True)
    line(28, 475, 1050, 475)
    text(
        28,
        506,
        "* Experimental Z correction uses held-out map tiles. All three tests measure internal consistency.",
        16,
        MUTED,
    )
    return pic


if __name__ == "__main__":
    render().save(ROOT / "assets/xt16-components.png", optimize=True)
    render(scatter=True).save(ROOT / "assets/xt16-scans.png", optimize=True)
