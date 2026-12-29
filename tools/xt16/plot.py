"""Render the XT16 overview, component and paired scan figures from the public data."""

import csv
import json
from math import log2
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "docs/data/xt16"
LAP_IMG = ROOT / "assets/mapping-calibration-ab.jpg"
INK = "#edf5fa"
MUTED = "#b2c8d6"
MUTED_SOFT = "#a9c1d1"
BASE, AFTER = "#ffbc71", "#59e2c3"
RULE = "#345060"
CARD = "#0e1f2c"
CARD_TOP = "#0b1821"
BORDER = "#253e4f"
BADGE_BG = "#163143"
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


def render_overview():
    """Compose a clean, high-legibility XT16 overview with minimal text."""
    results = json.loads((DATA / "results.json").read_text())["recordings"]
    w, h = 1080, 916
    pic = Image.new("RGB", (w * S, h * S), BG)
    draw = ImageDraw.Draw(pic)

    def font(pt, bold=False):
        return ImageFont.truetype(
            "DejaVuSans" + ("-Bold" if bold else "") + ".ttf", int(round(pt * S))
        )

    def text(x, y, s, pt=14, color=INK, bold=False, anchor="lm"):
        draw.text((x * S, y * S), s, font=font(pt, bold), fill=color, anchor=anchor)

    def line(x, y, x2, y2, c=RULE, width=1):
        draw.line((x * S, y * S, x2 * S, y2 * S), fill=c, width=int(round(width * S)))

    def card(x0, y0, x1, y1, fill=CARD):
        draw.rounded_rectangle(
            (x0 * S, y0 * S, x1 * S, y1 * S),
            radius=9 * S,
            fill=fill,
            outline=BORDER,
            width=S,
        )

    def badge(x, y, label):
        draw.rounded_rectangle(
            (x * S, (y - 11) * S, (x + 28) * S, (y + 11) * S),
            radius=4 * S,
            fill=BADGE_BG,
            outline="#2f566c",
            width=S,
        )
        text(x + 14, y, label, 12.5, AFTER, True, "mm")

    # Minimal single-row header (no repeated subtitle)
    text(20, 30, "XT16   /   LiDAR-inertial mapping", 23, INK, True)
    for x, c, label in [(662, BASE, "Before / higher"), (888, AFTER, "After / lower")]:
        line(x, 30, x + 24, 30, c, 8)
        draw.ellipse(((x + 32) * S, 25 * S, (x + 42) * S, 35 * S), fill=c)
        text(x + 51, 30, label, 14, c, True)
    line(20, 56, w - 20, 56, BORDER, 1)

    # Panel (a): Matched indoor lap (edge-to-edge crisp point clouds)
    card(20, 66, w - 20, 456, CARD_TOP)
    badge(34, 86, "a")
    text(70, 86, "Matched indoor lap  ·  1,040 s", 15, INK, True)
    line(34, 104, w - 34, 104, "#1e3443", 1)
    lap = Image.open(LAP_IMG).convert("RGB").crop((24, 174, 1534, 694))
    target_w = 1004
    target_h = round(target_w * lap.height / lap.width)
    lap_resized = lap.resize((target_w * S, target_h * S), Image.Resampling.LANCZOS)
    pic.paste(lap_resized, (((w - target_w) // 2) * S, 106 * S))

    # Panel (b): Component comparisons (large text, single header row, no footnotes)
    bx0, by0, bx1, by1 = 20, 470, 608, 898
    card(bx0, by0, bx1, by1)
    badge(bx0 + 14, by0 + 21, "b")
    text(bx0 + 50, by0 + 21, "Component comparisons", 15, INK, True)
    line(bx0 + 14, by0 + 39, bx1 - 14, by0 + 39, "#1e3443", 1)

    text(bx0 + 16, by0 + 66, "Scene", 13.5, MUTED_SOFT, True)
    spec = [
        ("Clock (ms)", "clock", "p95_ms", 2.0, 3),
        ("Deskew (mm)", "deskew", "median_mm", 10.0, 2),
        ("Z align* (mm)", "overlap", "p50_mm", 18.0, 2),
    ]
    col_x = [bx0 + 114, bx0 + 270, bx0 + 426]
    for j, (name, key, stat, scale, prec) in enumerate(spec):
        cx = col_x[j]
        line(cx - 10, by0 + 50, cx - 10, by1 - 18, "#223949", 1)
        text(cx, by0 + 66, name, 13.5, INK, True)
        for i, r in enumerate(results.values()):
            ry = by0 + 126 + i * 79
            if key not in r:
                text(cx + 2, ry, "No archive", 13, MUTED_SOFT)
                continue
            values = r[key][stat]
            line(cx, ry - 20, cx, ry + 20, RULE, 1)
            for k, (v, c) in enumerate(zip((values[0], values[-1]), (BASE, AFTER))):
                cy = ry - 10 + 20 * k
                line(cx + 1, cy, cx + 82, cy, "#152836", 10)
                bar_w = max(3, 82 * v / scale)
                line(cx + 1, cy, cx + bar_w, cy, c, 10)
                text(cx + 138, cy, f"{v:.{prec}f}", 14, c, True, "rm")
    for i, scene in enumerate(results):
        ry = by0 + 126 + i * 79
        if i:
            line(bx0 + 16, ry - 39, bx1 - 16, ry - 39, "#162936", 1)
        text(bx0 + 16, ry, scene, 14, INK, True)

    # Panel (c): 2x2 rotational deskew scatter (larger squares & major ticks)
    cx0, cy0, cx1, cy1 = 622, 470, w - 20, 898
    card(cx0, cy0, cx1, cy1)
    total_imp = sum(r["deskew"]["improved"] for r in results.values())
    total_kept = sum(r["deskew"]["kept"] for r in results.values())
    badge(cx0 + 14, cy0 + 21, "c")
    text(cx0 + 50, cy0 + 21, "Rotational deskew", 15, INK, True)
    text(
        cx1 - 14,
        cy0 + 21,
        f"{total_imp:,} / {total_kept:,}",
        13.5,
        AFTER,
        True,
        "rm",
    )
    line(cx0 + 14, cy0 + 39, cx1 - 14, cy0 + 39, "#1e3443", 1)

    size = 128
    xs = [cx0 + 62, cx0 + 254]
    ys = [cy0 + 190, cy0 + 392]
    dots = ImageDraw.Draw(pic, "RGBA")
    major_ticks = {1, 4, 16, 64}
    for idx, (scene, r) in enumerate(results.items()):
        col, row = idx % 2, idx // 2
        px, py = xs[col], ys[row]
        text(px + size / 2, py - size - 14, scene, 13.5, INK, True, "mm")
        for tick in [1, 2, 4, 8, 16, 32, 64]:
            off = size * log2(tick) / 6
            line(px + off, py - size, px + off, py, "#213645", 1)
            line(px, py - off, px + size, py - off, "#213645", 1)
            if tick in major_ticks:
                text(px + off, py + 11, str(tick), 11, MUTED_SOFT, False, "mm")
                text(px - 7, py - off, str(tick), 11, MUTED_SOFT, False, "rm")
        draw.rectangle(
            (px * S, (py - size) * S, (px + size) * S, py * S),
            outline=RULE,
            width=S,
        )
        line(px, py, px + size, py - size, INK, 1.4)
        with (DATA / r["scores"]).open() as f:
            for srow in csv.DictReader(f):
                raw, z = float(srow["raw_mm"]), float(srow["aligned_mm"])
                if not (1 <= min(raw, z) <= max(raw, z) <= 64):
                    raise ValueError("Point outside the plotted range")
                a, b = S * (px + size * log2(raw) / 6), S * (py - size * log2(z) / 6)
                dots.ellipse(
                    (a - 3.6, b - 3.6, a + 3.6, b + 3.6),
                    fill=(AFTER if z < raw else BASE) + "9e",
                )
        d = r["deskew"]
        text(
            px + size / 2,
            py + 29,
            f"{d['improved']:,} / {d['kept']:,}",
            12,
            AFTER,
            True,
            "mm",
        )

    return pic


if __name__ == "__main__":
    render().save(ROOT / "assets/xt16-components.png", optimize=True)
    render(scatter=True).save(ROOT / "assets/xt16-scans.png", optimize=True)
    render_overview().save(ROOT / "assets/xt16-overview.png", optimize=True)
