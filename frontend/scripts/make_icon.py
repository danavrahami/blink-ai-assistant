# Run: uv run --no-project --with pillow python scripts/make_icon.py [output-dir] [--preview]
"""Blinky icon: Blink's yellow rounded square with a navy upside-down smiley (like 🙃)."""
import math, sys
from pathlib import Path
from PIL import Image, ImageDraw

YELLOW, NAVY = (255, 218, 71), (20, 9, 59)
S = 1024  # draw large, downscale for smooth edges

def face(d, cx, cy, r):
    """Upside-down face centred at (cx, cy) with face radius r: smile arc on top, eyes below."""
    w = int(r * 0.24)
    # Upside-down smile: the top part of a circle (a ∩), with round ends.
    ar = r * 0.6
    acy = cy + r * 0.12
    start, end = 205, 335
    d.arc([cx - ar, acy - ar, cx + ar, acy + ar], start, end, fill=NAVY, width=w)
    for ang in (start, end):
        a = math.radians(ang)
        ex, ey = cx + (ar - w / 2) * math.cos(a), acy + (ar - w / 2) * math.sin(a)
        d.ellipse([ex - w / 2, ey - w / 2, ex + w / 2, ey + w / 2], fill=NAVY)
    # Closed eyes (a "blink"): short ∪ arcs in the lower half, like ^‿^ seen upside down.
    er, ew = r * 0.24, int(w * 0.68)
    for ex in (cx - r * 0.40, cx + r * 0.40):
        ey = cy + r * 0.22
        start, end = 25, 155  # PIL angles run clockwise from 3 o'clock, so 0-180 is the lower half
        d.arc([ex - er, ey - er, ex + er, ey + er], start, end, fill=NAVY, width=ew)
        for ang in (start, end):
            a = math.radians(ang)
            px, py = ex + (er - ew / 2) * math.cos(a), ey + (er - ew / 2) * math.sin(a)
            d.ellipse([px - ew / 2, py - ew / 2, px + ew / 2, py + ew / 2], fill=NAVY)

def icon(size, maskable=False):
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if maskable:
        d.rectangle([0, 0, S, S], fill=YELLOW)
        face(d, S / 2, S / 2 - S * 0.04, S * 0.30)
    else:
        d.rounded_rectangle([0, 0, S - 1, S - 1], radius=int(S * 0.24), fill=YELLOW)
        face(d, S / 2, S / 2 - S * 0.05, S * 0.40)
    return img.resize((size, size), Image.LANCZOS)

args = [a for a in sys.argv[1:] if a != "--preview"]
out = Path(args[0]) if args else Path(__file__).resolve().parent.parent / "public"
out.mkdir(parents=True, exist_ok=True)
icon(512).save(out / "icon-512.png")
icon(192).save(out / "icon-192.png")
icon(512, maskable=True).save(out / "icon-maskable-512.png")
icon(180).save(out / "apple-touch-icon.png")
icon(64).save(out / "favicon.png")
if "--preview" in sys.argv:
    # Preview strip at real sizes: header (42px), tab (16/32px), home screen (180px)
    strip = Image.new("RGB", (460, 200), (248, 248, 248))
    strip.paste(icon(180), (10, 10), icon(180))
    strip.paste(icon(84), (210, 58), icon(84))
    strip.paste(icon(42), (320, 79), icon(42))
    strip.paste(icon(32), (380, 84), icon(32))
    strip.paste(icon(16), (430, 92), icon(16))
    strip.save(out.parent / "icon-preview.png")
