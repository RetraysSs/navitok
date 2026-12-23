"""Regenerate the README images and the plugin icon (stdlib only).

  python docs/images/generate.py

* docs/images/statusline.svg, docs/images/panel.svg: terminal-style renders of
  real script output for the README's sample project (the same text as the
  README's code blocks). They are renders of text, not screen captures.
* assets/icon.png: the 512x512 plugin icon (a usage gauge), drawn pixel by
  pixel and written with zlib.
"""

from __future__ import annotations

import math
import struct
import zlib
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "images"

BG, FG, DIM, ACCENT, OK, MUTED = "#1e1b2e", "#e6e4f0", "#4b4766", "#2dd4bf", "#86efac", "#9a96b5"
FONT = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'DejaVu Sans Mono', monospace"
CW, LH, PAD = 8.4, 20, 18  # char width and line height at 14px

STATUSLINE = ["v0.1 ▓▓░░░ 38% · fits · week 31% · cold start"]

PANEL = """navitok · cli-todo
Session ▓▓▓▓▓▓▓▓░░░░░░░░░|░░ 38.0% used · stop at 90.0% · 52.0% left
Week    ▓▓▓▓▓▓░░░░░░░░░░░░░░ 31.0% used · external unknown
Confidence 0/100 · cold start (tasks: waiting for usage 0/5) · usage: statusline (live)

Current v0.1: 5.8–18.1% left · fits this session
Releases
  v0.1   Core todo CLI: add, list todo   0/4  5.8–18.1%    week 1 current
  v0.2   Due dates: set, show, so todo   0/4  6.5–19.5%    week 1 current
  v0.3   Tags: tag todos and filt todo   0/4  6.5–19.5%    week 1 next
  v0.4   Polish: errors, docs and todo   0/4  2.5–10.0%    week 1 next""".splitlines()


def _spans(line):
    """Colour runs: filled bar, empty bar, 'fits', the rest."""
    out, cur, kind = [], "", None
    for ch in line:
        k = "fill" if ch == "▓" else "empty" if ch in "░|" else "text"
        if k != kind and cur:
            out.append((kind, cur))
            cur = ""
        kind, cur = k, cur + ch
    if cur:
        out.append((kind, cur))
    return out


def _color(kind, text, first):
    if kind == "fill":
        return ACCENT
    if kind == "empty":
        return DIM
    return FG if first else MUTED if text.strip().startswith(("Releases", "Confidence")) else FG


def svg(lines, title):
    width = int(PAD * 2 + CW * max(len(ln) for ln in lines))
    height = int(PAD * 2 + 26 + LH * len(lines))
    rows = []
    for i, ln in enumerate(lines):
        y = PAD + 26 + 14 + i * LH
        parts = []
        for kind, text in _spans(ln):
            t = escape(text)
            for word, col in (("fits this session", OK), ("fits", OK)):
                if kind == "text" and word in text:
                    a, b = text.split(word, 1)
                    t = f'{escape(a)}<tspan fill="{col}">{word}</tspan>{escape(b)}'
                    break
            parts.append(f'<tspan fill="{_color(kind, text, i == 0)}">{t}</tspan>')
        rows.append(f'<text x="{PAD}" y="{y}" xml:space="preserve">{"".join(parts)}</text>')
    dots = "".join(f'<circle cx="{PAD + 6 + j * 18}" cy="{PAD + 4}" r="5" fill="{c}"/>'
                   for j, c in enumerate(("#f87171", "#fbbf24", "#4ade80")))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}">\n'
            f'<title>{escape(title)}</title>\n'
            f'<rect width="100%" height="100%" rx="10" fill="{BG}"/>\n{dots}\n'
            f'<g font-family="{FONT}" font-size="14">\n' + "\n".join(rows) + "\n</g>\n</svg>\n")


# --- icon -------------------------------------------------------------------------

def _hex(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def icon_pixel(x, y, n):
    """RGBA at (x, y) in an n x n icon: rounded square, 270-degree gauge, needle."""
    c, s = n / 2, n / 512
    r_corner = 110 * s
    dx, dy = abs(x - c) - (c - r_corner), abs(y - c) - (c - r_corner)
    if dx > 0 and dy > 0 and math.hypot(dx, dy) > r_corner:
        return None
    px, py = x - c, y - c
    dist = math.hypot(px, py)
    ang = (math.degrees(math.atan2(py, px)) + 360) % 360  # 0 = right, clockwise (y down)
    sweep = (ang - 135) % 360  # 0 at lower left, gauge runs 0..270
    if 150 * s <= dist <= 186 * s and sweep <= 270:
        return _hex(ACCENT) if sweep <= 190 else _hex(DIM)
    needle = math.radians(135 + 190)
    nx, ny = math.cos(needle), math.sin(needle)
    t = px * nx + py * ny
    if -10 * s <= t <= 130 * s and abs(px * ny - py * nx) <= 11 * s * (1 - max(t, 0) / (150 * s)):
        return _hex(FG)
    if dist <= 26 * s:
        return _hex(FG)
    if 186 * s < dist <= 196 * s and abs(sweep - 243) < 3 and sweep <= 270:
        return _hex("#f87171")  # the stop threshold tick (90%)
    return _hex(BG)


def png(n=512, ss=3):
    rows = []
    for y in range(n):
        row = bytearray(b"\x00")
        for x in range(n):
            acc, hits = [0, 0, 0], 0
            for j in range(ss):
                for i in range(ss):
                    p = icon_pixel(x + (i + 0.5) / ss, y + (j + 0.5) / ss, n)
                    if p:
                        hits += 1
                        for k in range(3):
                            acc[k] += p[k]
            if hits:
                row += bytes(round(a / hits) for a in acc) + bytes([round(255 * hits / ss ** 2)])
            else:
                row += b"\x00\x00\x00\x00"
        rows.append(bytes(row))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "statusline.svg").write_text(svg(STATUSLINE, "navitok statusline segment"), encoding="utf-8",
                                        newline="\n")
    (OUT / "panel.svg").write_text(svg(PANEL, "navitok terminal panel, one frame"), encoding="utf-8",
                                   newline="\n")
    (ROOT / "assets").mkdir(exist_ok=True)
    (ROOT / "assets" / "icon.png").write_bytes(png())
    print("wrote docs/images/statusline.svg, docs/images/panel.svg, assets/icon.png")


if __name__ == "__main__":
    main()
