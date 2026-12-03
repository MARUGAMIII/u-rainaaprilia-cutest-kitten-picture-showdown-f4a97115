#!/usr/bin/env python3
"""Cutest Kitten Picture Showdown -- procedural kitten illustration.

Draws ONE endearing kitten picture (kitten curled in a basket with a ball
of yarn, warm morning light) entirely with the Python standard library and
writes it to /output/entry.png (or argv[1]).

- 1024x1024 PNG, deterministic (fixed seed, no time/random-without-seed).
- Rendered at 2x supersampling, box-downsampled to 1024.
- PNG encoded by hand with zlib + struct (no Pillow/numpy in this file).
"""

import math
import os
import random
import struct
import sys
import zlib

SEED = 20261202
W, H = 1024, 1024
SS = 2                      # supersampling factor
SW, SH = W * SS, H * SS     # supersampled buffer size
OUT = sys.argv[1] if len(sys.argv) > 1 else "/output/entry.png"

rng = random.Random(SEED)
buf = bytearray(SW * SH * 3)


# ---------------------------------------------------------------- helpers
def _clip(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def _span(y, x0, x1, col):
    """Fill a horizontal run of supersampled pixels on row y (floats ok)."""
    if y < 0 or y >= SH:
        return
    x0 = int(math.floor(x0))
    x1 = int(math.ceil(x1))
    x0 = _clip(x0, 0, SW)
    x1 = _clip(x1, 0, SW)
    if x1 <= x0:
        return
    i0 = (y * SW + x0) * 3
    n = x1 - x0
    buf[i0:i0 + n * 3] = bytes(col) * n


def _px(x, y, col):
    if 0 <= x < SW and 0 <= y < SH:
        i = (y * SW + x) * 3
        buf[i:i + 3] = bytes(col)


def _lerp(a, b, t):
    return int(a + (b - a) * t + 0.5)


def lerp_col(c1, c2, t):
    return (_lerp(c1[0], c2[0], t), _lerp(c1[1], c2[1], t),
            _lerp(c1[2], c2[2], t))


def ellipse(cx, cy, rx, ry, col, y0=None, y1=None):
    """Filled ellipse, coords in 1024-space, solid colour."""
    cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
    lo = 0 if y0 is None else int(y0 * SS)
    hi = SH if y1 is None else int(y1 * SS)
    lo = max(lo, int(cy - ry))
    hi = min(hi, int(cy + ry) + 1)
    for y in range(lo, hi):
        dy = (y + 0.5 - cy) / ry
        d2 = 1.0 - dy * dy
        if d2 <= 0:
            continue
        dx = rx * math.sqrt(d2)
        _span(y, cx - dx, cx + dx, col)


def ellipse_grad(cx, cy, rx, ry, c_top, c_bot, y0=None, y1=None):
    """Filled ellipse with a vertical colour gradient."""
    cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
    lo = 0 if y0 is None else int(y0 * SS)
    hi = SH if y1 is None else int(y1 * SS)
    lo = max(lo, int(cy - ry))
    hi = min(hi, int(cy + ry) + 1)
    for y in range(lo, hi):
        dy = (y + 0.5 - cy) / ry
        d2 = 1.0 - dy * dy
        if d2 <= 0:
            continue
        t = _clip((y + 0.5 - (cy - ry)) / (2 * ry), 0.0, 1.0)
        dx = rx * math.sqrt(d2)
        _span(y, cx - dx, cx + dx, lerp_col(c_top, c_bot, t))


def circle(cx, cy, r, col):
    ellipse(cx, cy, r, r, col)


def poly(points, col):
    """Filled polygon (1024-space coords), scanline fill."""
    pts = [(x * SS, y * SS) for x, y in points]
    if len(pts) < 3:
        return
    ys = [p[1] for p in pts]
    ylo, yhi = int(max(0, min(ys))), int(min(SH, max(ys))) + 1
    n = len(pts)
    for y in range(ylo, yhi):
        yc = y + 0.5
        xs = []
        for i in range(n):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % n]
            if (y1 <= yc < y2) or (y2 <= yc < y1):
                t = (yc - y1) / (y2 - y1)
                xs.append(x1 + t * (x2 - x1))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            _span(y, xs[i], xs[i + 1], col)


def rot_ellipse(cx, cy, rx, ry, ang, col):
    """Filled ellipse rotated by ang radians (1024-space)."""
    pts = []
    for i in range(49):
        t = 2 * math.pi * i / 48
        x = rx * math.cos(t)
        y = ry * math.sin(t)
        pts.append((cx + x * math.cos(ang) - y * math.sin(ang),
                    cy + x * math.sin(ang) + y * math.cos(ang)))
    poly(pts, col)


def disc(x, y, r, col):
    """Small filled disc, coords in supersampled pixels (ints)."""
    r = int(r)
    for yy in range(int(y) - r, int(y) + r + 1):
        dy = yy - y
        d2 = r * r - dy * dy
        if d2 < 0:
            continue
        dx = int(math.sqrt(d2))
        _span(yy, x - dx, x + dx + 1, col)


def line(x0, y0, x1, y1, col, w=1.0):
    """Line in 1024-space, width in 1024 px, round caps."""
    x0, y0, x1, y1 = x0 * SS, y0 * SS, x1 * SS, y1 * SS
    steps = int(max(abs(x1 - x0), abs(y1 - y0))) + 1
    r = max(1.0, w * SS / 2.0)
    for i in range(steps + 1):
        t = i / steps
        disc(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, r, col)


def curve(points, col, w=1.0):
    """Polyline through points (1024-space)."""
    for a, b in zip(points, points[1:]):
        line(a[0], a[1], b[0], b[1], col, w)


def arc(cx, cy, r, a0, a1, col, w=1.0, steps=40):
    pts = []
    for i in range(steps + 1):
        a = a0 + (a1 - a0) * i / steps
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    curve(pts, col, w)


def soft_disc(cx, cy, r, col, bg, steps=14):
    """Disc fading to bg colour at the edge (opaque nested discs)."""
    for i in range(steps, 0, -1):
        t = i / steps
        rr = r * t
        cc = lerp_col(bg, col, 1.0 - (1.0 - t) ** 2 * 0.85)
        circle(cx, cy, rr, cc)


# ---------------------------------------------------------------- palette
BG_TOP = (255, 236, 205)
BG_MID = (255, 216, 172)
BG_BOT = (250, 196, 140)
SUN = (255, 250, 228)
FUR = (243, 168, 92)        # ginger
FUR_DARK = (216, 132, 56)
FUR_LIGHT = (252, 196, 130)
CREAM = (255, 243, 222)
CREAM2 = (255, 250, 238)
PINK = (244, 141, 150)
PINK_SOFT = (250, 175, 180)
BASKET = (198, 144, 86)
BASKET_DARK = (164, 112, 62)
BASKET_LIGHT = (226, 176, 114)
YARN = (228, 92, 92)
YARN_DARK = (196, 62, 62)
BLANKET = (233, 168, 152)
BLANKET_DARK = (214, 140, 128)
OUTLINE = (122, 74, 38)


# ---------------------------------------------------------------- scene
def background():
    # vertical warm gradient
    for y in range(SH):
        t = y / SH
        if t < 0.55:
            c = lerp_col(BG_TOP, BG_MID, t / 0.55)
        else:
            c = lerp_col(BG_MID, BG_BOT, (t - 0.55) / 0.45)
        _span(y, 0, SW, c)
    # sun glow, top-left
    for i in range(26, 0, -1):
        t = i / 26
        r = 700 * (1 - t * 0.55)
        c = lerp_col(BG_TOP, SUN, t * 0.9)
        circle(150, 110, r, c)
    # soft bokeh dots
    bokeh = [(860, 150, 46, (255, 224, 178)), (930, 300, 30, (255, 210, 160)),
             (120, 420, 34, (255, 228, 190)), (880, 470, 26, (255, 214, 168)),
             (60, 250, 22, (255, 232, 200)), (760, 90, 20, (255, 226, 186)),
             (950, 620, 36, (255, 218, 172)), (80, 640, 28, (255, 226, 186))]
    for (x, y, r, c) in bokeh:
        soft_disc(x, y, r, c, BG_MID, steps=10)
    # light beams from the window (top-left), drawn as soft polygons
    for i, alpha in enumerate((0.10, 0.07, 0.05)):
        pass  # beams folded into the glow; keep the scene clean
    # blanket at the bottom: soft gradient transition from the wall
    for y in range(int(0.76 * SH), SH):
        t = (y / SH - 0.76) / 0.24
        if t < 0.16:
            c = lerp_col(BG_BOT, BLANKET, t / 0.16)
        else:
            c = lerp_col(BLANKET, BLANKET_DARK, (t - 0.16) / 0.84)
        _span(y, 0, SW, c)
    # blanket stripes (knit bands)
    for yy, cc in ((812, (240, 196, 176)), (850, (226, 158, 142)),
                   (888, (240, 196, 176))):
        ellipse(512, yy, 560, 12, cc)
    # knit stitches: small seeded dashes across the blanket
    for _ in range(420):
        x = rng.uniform(20, 1004)
        y = rng.uniform(800, 1010)
        shade = rng.choice([(222, 152, 138), (240, 188, 168), (206, 134, 122)])
        line(x, y, x + 10, y + 3, shade, 2.2)


def basket():
    # shadow under basket
    soft_disc(512, 985, 330, (196, 120, 100), BLANKET_DARK, steps=12)
    # body: rounded trapezoid
    poly([(150, 830), (874, 830), (830, 1024), (194, 1024)], BASKET)
    # weave: horizontal bands
    for yy in range(856, 1024, 34):
        ellipse(512, yy, 380 - (yy - 856) * 0.18, 13, BASKET_DARK)
        ellipse(512, yy + 17, 375 - (yy - 856) * 0.18, 6, BASKET_LIGHT)
    # vertical weave strands
    for x in range(190, 850, 46):
        line(x, 840, x - 14, 1024, BASKET_DARK, 5)
    # rim
    ellipse(512, 838, 392, 66, BASKET_LIGHT)
    ellipse(512, 842, 356, 50, (150, 100, 56))   # dark interior
    ellipse(512, 840, 340, 42, (172, 118, 68))


def tail():
    # tail curling up beside the basket and hooking over at the tip
    ctrl = [(880, 978), (928, 905), (948, 832), (922, 776), (878, 788)]
    pts = []
    # Catmull-Rom through the control points
    ext = [ctrl[0]] + ctrl + [ctrl[-1]]
    for s in range(len(ctrl) - 1):
        p0, p1, p2, p3 = ext[s], ext[s + 1], ext[s + 2], ext[s + 3]
        for i in range(11):
            t = i / 10
            t2, t3 = t * t, t * t * t
            x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t
                       + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                       + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t
                       + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                       + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            pts.append((x, y))
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        wdt = 32 - 18 * (i / (len(pts) - 1))
        line(x0, y0, x1, y1, FUR, wdt)
    # tail stripes (short cross strokes)
    for t in (0.25, 0.45, 0.65):
        i = int(t * (len(pts) - 1))
        x, y = pts[i]
        x2, y2 = pts[min(i + 2, len(pts) - 1)]
        dx, dy = x2 - x, y2 - y
        ln = math.hypot(dx, dy) or 1
        px, py = -dy / ln, dx / ln
        line(x - px * 13, y - py * 13, x + px * 13, y + py * 13,
             FUR_DARK, 7)
    # cream tip, tapered (no ball)
    rot_ellipse(pts[-1][0], pts[-1][1], 12, 16, -0.7, CREAM)


def yarn_ball():
    cx, cy, r = 822, 892, 82
    circle(cx, cy, r, YARN_DARK)
    circle(cx - 4, cy - 6, r - 6, YARN)
    # wound strands: arcs across the ball
    for k in range(9):
        a0 = -1.2 + k * 0.28
        arc(cx, cy, r - 8 - (k % 3) * 12, a0, a0 + 1.5,
            YARN_DARK if k % 2 else (240, 120, 120), 4.5, steps=26)
    for k in range(6):
        a0 = 0.4 + k * 0.5
        arc(cx, cy, r - 20 - (k % 2) * 14, a0, a0 + 1.1,
            (240, 130, 130), 3.5, steps=22)
    circle(cx - 26, cy - 30, 16, (244, 140, 140))  # highlight
    # loose thread curling to the kitten's paw
    pts = []
    for i in range(41):
        t = i / 40
        x = 770 - 140 * t
        y = 928 - 40 * math.sin(t * 3.4) - 18 * t
        pts.append((x, y))
    curve(pts, YARN_DARK, 4.5)


def kitten():
    # ---- ears (behind head): soft rounded triangles ----
    rot_ellipse(372, 238, 74, 118, -0.42, FUR_DARK)
    rot_ellipse(372, 252, 46, 82, -0.42, PINK_SOFT)
    rot_ellipse(652, 238, 74, 118, 0.42, FUR_DARK)
    rot_ellipse(652, 252, 46, 82, 0.42, PINK_SOFT)

    # ---- head ----
    ellipse_grad(512, 500, 296, 272, FUR_LIGHT, FUR, 220, 780)
    # cheek fluff
    ellipse(258, 560, 62, 96, FUR)
    ellipse(766, 560, 62, 96, FUR)
    ellipse(262, 600, 46, 66, FUR_LIGHT)
    ellipse(762, 600, 46, 66, FUR_LIGHT)

    # forehead tabby stripes
    for (x, y, wdt, ln) in ((452, 268, 26, 62), (512, 250, 30, 74),
                            (572, 268, 26, 62)):
        line(x - wdt / 2, y, x + wdt / 2, y + ln, FUR_DARK, 13)
    # cheek stripes
    line(300, 470, 348, 500, FUR_DARK, 8)
    line(296, 520, 344, 544, FUR_DARK, 8)
    line(724, 470, 676, 500, FUR_DARK, 8)
    line(728, 520, 680, 544, FUR_DARK, 8)

    # ---- muzzle + nose + mouth ----
    ellipse(512, 640, 158, 100, CREAM)
    ellipse(512, 668, 120, 66, CREAM2)
    # nose: rounded pink triangle
    poly([(486, 596), (538, 596), (512, 624)], PINK)
    circle(512, 598, 12, PINK)
    circle(512, 622, 7, PINK)
    circle(503, 601, 4, (250, 172, 178))  # nose shine
    # philtrum + mouth
    line(512, 626, 512, 656, (150, 90, 70), 4)
    arc(478, 648, 34, 0.15, 1.85, (150, 90, 70), 4.5, steps=20)
    arc(546, 648, 34, 1.29, 2.99, (150, 90, 70), 4.5, steps=20)

    # ---- blush ----
    soft_disc(330, 596, 44, (248, 166, 166), FUR, steps=16)
    soft_disc(694, 596, 44, (248, 166, 166), FUR, steps=16)

    # ---- eyes ----
    for cx in (398, 626):
        # eye white / socket shading
        circle(cx, 470, 74, (255, 246, 228))
        # iris: layered amber-green
        circle(cx, 470, 62, (146, 106, 40))
        circle(cx, 470, 54, (176, 138, 52))
        circle(cx, 470, 44, (196, 158, 62))
        circle(cx, 470, 34, (150, 158, 70))
        # pupil
        ellipse(cx, 472, 19, 34, (28, 20, 16))
        # highlights: big sparkle + small dot
        circle(cx - 18, 446, 15, (255, 255, 255))
        circle(cx + 16, 494, 7, (255, 255, 255))
        # upper lid line
        arc(cx, 470, 74, math.pi * 1.08, math.pi * 1.92, OUTLINE, 5, steps=26)
        # eyelashes
        for da in (0.12, 0.30, 0.48):
            a = math.pi * (1.15 + da)
            x0 = cx + 74 * math.cos(a)
            y0 = 470 + 74 * math.sin(a)
            line(x0, y0, x0 + 16 * math.cos(a), y0 + 16 * math.sin(a),
                 OUTLINE, 4)

    # ---- whiskers ----
    for side in (-1, 1):
        bx = 512 + side * 96
        for dy, ln, droop in ((-14, 150, -26), (6, 165, 2), (26, 150, 30)):
            pts = []
            for i in range(9):
                t = i / 8
                pts.append((bx + side * ln * t,
                            640 + dy + droop * t * t))
            curve(pts, (240, 225, 205), 3.2)

    # ---- fur texture strokes on head edges ----
    fur_cols = [FUR_DARK, FUR_LIGHT, (230, 150, 78), (250, 186, 120)]
    for _ in range(900):
        ang = rng.uniform(0, 2 * math.pi)
        # keep strokes near the head outline (ellipse ring)
        rr = rng.uniform(0.86, 1.0)
        x = 512 + 296 * rr * math.cos(ang)
        y = 500 + 272 * rr * math.sin(ang)
        if y < 250 or y > 800:
            continue
        ln = rng.uniform(7, 16)
        a2 = ang + rng.uniform(-0.5, 0.5)
        col = rng.choice(fur_cols)
        line(x, y, x + ln * math.cos(a2), y + ln * math.sin(a2), col, 2.4)
    # a few strokes on the forehead
    for _ in range(120):
        x = rng.uniform(380, 644)
        y = rng.uniform(300, 420)
        ln = rng.uniform(6, 13)
        a2 = rng.uniform(-0.4, 0.4) + math.pi / 2
        line(x, y, x + ln * math.cos(a2), y + ln * math.sin(a2),
             rng.choice(fur_cols), 2.2)


def paws():
    # two front paws draped over the basket rim
    for cx in (372, 652):
        ellipse_grad(cx, 856, 96, 58, FUR_LIGHT, FUR, 800, 916)
        # toe lines
        for dx in (-34, 0, 34):
            line(cx + dx, 872, cx + dx, 902, FUR_DARK, 4)
        # pink toe beans
        for dx in (-34, 0, 34):
            ellipse(cx + dx, 906, 13, 9, PINK_SOFT)


def butterfly():
    cx, cy = 838, 208
    # wings
    ellipse(cx - 26, cy - 12, 26, 34, (244, 160, 90))
    ellipse(cx + 26, cy - 12, 26, 34, (244, 160, 90))
    ellipse(cx - 22, cy + 18, 18, 22, (250, 196, 120))
    ellipse(cx + 22, cy + 18, 18, 22, (250, 196, 120))
    # wing dots
    circle(cx - 26, cy - 14, 8, (255, 240, 210))
    circle(cx + 26, cy - 14, 8, (255, 240, 210))
    # body + antennae
    line(cx, cy - 22, cx, cy + 30, (90, 60, 40), 5)
    arc(cx - 4, cy - 22, 12, math.pi * 1.1, math.pi * 1.5, (90, 60, 40), 3)
    arc(cx + 4, cy - 22, 12, math.pi * 1.5, math.pi * 1.9, (90, 60, 40), 3)


def sparkles():
    for (x, y, r) in ((180, 180, 14), (920, 420, 11), (120, 520, 10),
                      (700, 130, 12), (250, 700, 9)):
        line(x - r, y, x + r, y, (255, 250, 230), 2.6)
        line(x, y - r, x, y + r, (255, 250, 230), 2.6)


def vignette():
    # gentle warm darkening at the corners (nested rounded frames)
    for i in range(18, 0, -1):
        t = i / 18
        col = lerp_col((238, 178, 120), BG_BOT, t)
        # draw a frame: four edge strips of increasing inset
        inset = (18 - i) * 6
        # top/bottom strips
        for y in range(int(inset * SS), int((inset + 6) * SS)):
            _span(y, inset * SS, SW - inset * SS, col)
        for y in range(int((H - inset - 6) * SS), int((H - inset) * SS)):
            _span(y, inset * SS, SW - inset * SS, col)


# ---------------------------------------------------------------- output
def downsample():
    """Box-average the 2x buffer into a 1024x1024 RGB byte string."""
    out = bytearray(W * H * 3)
    for oy in range(H):
        src_y0 = oy * SS
        for ox in range(W):
            sx = ox * SS
            s = 0
            r = g = b = 0
            for dy in range(SS):
                base = ((src_y0 + dy) * SW + sx) * 3
                for dx in range(SS):
                    i = base + dx * 3
                    r += buf[i]
                    g += buf[i + 1]
                    b += buf[i + 2]
            o = (oy * W + ox) * 3
            out[o] = (r + 2) // 4
            out[o + 1] = (g + 2) // 4
            out[o + 2] = (b + 2) // 4
    return bytes(out)


def write_png(path, rgb, w, h):
    raw = bytearray()
    for y in range(h):
        raw.append(0)  # filter: none
        raw += rgb[y * w * 3:(y + 1) * w * 3]
    comp = zlib.compress(bytes(raw), 9)

    def chunk(typ, data):
        c = struct.pack(">I", len(data)) + typ + data
        c += struct.pack(">I", zlib.crc32(typ + data) & 0xFFFFFFFF)
        return c

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", comp)
    png += chunk(b"IEND", b"")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    background()
    basket()
    tail()
    yarn_ball()
    kitten()
    paws()
    butterfly()
    sparkles()
    rgb = downsample()
    n = write_png(OUT, rgb, W, H)
    print(f"wrote {OUT} ({W}x{H}, {n} bytes)")


if __name__ == "__main__":
    main()
