#!/usr/bin/env python3
"""One Egg, One Legendary Breakfast.

Paints a 1024x1024 PNG of a plated breakfast built from a single egg and
plain kitchen ingredients: a golden folded omelette with a glistening runny
yolk, buttered toast, tomato and herbs on a ceramic plate, in soft morning
light with steam rising. Pure Python 3 stdlib only (zlib + struct PNG
encoder, no image libraries).

Writes /output/entry.png (or ./output/entry.png when /output is absent),
validating the gate: whole PNG, at most 1 MiB, at most 1024x1024 px.
Output is deterministic: fixed seed, no time or environment dependence.
"""

import math
import os
import random
import struct
import sys
import zlib

W = H = 1024
MAX_BYTES = 1_048_576
RNG = random.Random(20261205)

# ---------------------------------------------------------------- canvas
# rows[y] is a bytearray of W*3 RGB bytes.
rows = [bytearray(W * 3) for _ in range(H)]


def lerp(a, b, t):
    return a + (b - a) * t


def lerp_color(c1, c2, t):
    return (int(lerp(c1[0], c2[0], t)),
            int(lerp(c1[1], c2[1], t)),
            int(lerp(c1[2], c2[2], t)))


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def fill_span(y, x0, x1, color):
    """Fill row y, columns [x0, x1), with a solid RGB color."""
    if y < 0 or y >= H:
        return
    x0 = max(0, int(x0))
    x1 = min(W, int(x1))
    if x1 <= x0:
        return
    r = rows[y]
    r[x0 * 3:x1 * 3] = bytes(color) * (x1 - x0)


def blend_px(x, y, color, alpha):
    """Alpha-blend one pixel (alpha 0..1)."""
    if x < 0 or x >= W or y < 0 or y >= H:
        return
    r = rows[y]
    i = x * 3
    a = alpha
    r[i] = int(color[0] * a + r[i] * (1.0 - a))
    r[i + 1] = int(color[1] * a + r[i + 1] * (1.0 - a))
    r[i + 2] = int(color[2] * a + r[i + 2] * (1.0 - a))


def ellipse(cx, cy, rx, ry, color=None, color_fn=None):
    """Fill an ellipse. Fixed color, or color_fn(y, ny) -> color per row."""
    for y in range(max(0, int(cy - ry)), min(H, int(cy + ry) + 1)):
        ny = (y - cy) / ry
        if abs(ny) > 1.0:
            continue
        dx = rx * math.sqrt(1.0 - ny * ny)
        c = color if color_fn is None else color_fn(y, ny)
        fill_span(y, math.ceil(cx - dx), math.floor(cx + dx) + 1, c)


def soft_ellipse_px(cx, cy, rx, ry, color, max_alpha):
    """Soft-edged ellipse via per-pixel alpha falloff (small regions only)."""
    x0 = max(0, int(cx - rx))
    x1 = min(W, int(cx + rx) + 1)
    y0 = max(0, int(cy - ry))
    y1 = min(H, int(cy + ry) + 1)
    for y in range(y0, y1):
        ny = (y - cy) / ry
        for x in range(x0, x1):
            nx = (x - cx) / rx
            d = nx * nx + ny * ny
            if d >= 1.0:
                continue
            a = max_alpha * (1.0 - d) * (1.0 - d)
            blend_px(x, y, color, a)


def poly_fill(points, color):
    """Fill a polygon (list of (x, y)) with a solid color, scanline method."""
    ys = [p[1] for p in points]
    y0 = max(0, int(min(ys)))
    y1 = min(H - 1, int(max(ys)))
    n = len(points)
    for y in range(y0, y1 + 1):
        xs = []
        for i in range(n):
            x1, y1p = points[i]
            x2, y2p = points[(i + 1) % n]
            if (y1p <= y < y2p) or (y2p <= y < y1p):
                t = (y - y1p) / (y2p - y1p)
                xs.append(x1 + t * (x2 - x1))
        if len(xs) >= 2:
            xs.sort()
            fill_span(y, xs[0], xs[-1], color)


def thick_line(x0, y0, x1, y1, width, color, alpha=1.0):
    """Draw a thick line as a chain of small filled circles."""
    steps = int(max(abs(x1 - x0), abs(y1 - y0))) + 1
    r = width / 2.0
    for i in range(steps + 1):
        t = i / steps
        x = x0 + (x1 - x0) * t
        y = y0 + (y1 - y0) * t
        if alpha >= 1.0:
            ellipse(x, y, r, r, color=color)
        else:
            soft_ellipse_px(x, y, r, r, color, alpha)


def leaf(x, y, length, angle_deg, color):
    """A pointed parsley leaf: a small lens-shaped polygon."""
    a = math.radians(angle_deg)
    dx, dy = math.cos(a), math.sin(a)
    px, py = -dy, dx  # perpendicular
    tip = (x + dx * length, y + dy * length)
    base = (x - dx * length * 0.4, y - dy * length * 0.4)
    w = length * 0.42
    poly_fill([tip,
               (x + px * w, y + py * w),
               base,
               (x - px * w, y - py * w)], color)


def speckle(cx, cy, rx, ry, count, color, alpha, rmin=1, rmax=4):
    """Scatter small dots inside an ellipse (deterministic RNG)."""
    for _ in range(count):
        ang = RNG.uniform(0, 2 * math.pi)
        rad = math.sqrt(RNG.uniform(0, 1))
        x = cx + math.cos(ang) * rad * rx
        y = cy + math.sin(ang) * rad * ry
        r = RNG.uniform(rmin, rmax)
        soft_ellipse_px(x, y, r, r * 0.7, color, alpha)


# ---------------------------------------------------------------- scene
def paint_background():
    # Warm cream wall (top) melting into a wooden table (bottom).
    horizon = 430
    for y in range(H):
        if y < horizon:
            t = y / horizon
            c = lerp_color((248, 236, 212), (238, 214, 172), t)
        else:
            t = (y - horizon) / (H - horizon)
            c = lerp_color((176, 122, 66), (122, 78, 38), t)
        fill_span(y, 0, W, c)
    # Wood grain: faint wavy horizontal lines on the table.
    for gy in range(horizon + 18, H, 46):
        amp = RNG.uniform(2.0, 5.0)
        ph = RNG.uniform(0, 6.28)
        for x in range(0, W, 4):
            yy = gy + int(amp * math.sin(x * 0.006 + ph))
            blend_px(x, yy, (96, 60, 28), 0.10)
            blend_px(x + 1, yy, (96, 60, 28), 0.10)
    # Soft morning light from the upper left.
    soft_ellipse_px(300, 170, 620, 420, (255, 244, 214), 0.16)


def paint_plate():
    # Soft shadow under the plate.
    soft_ellipse_px(512, 640, 420, 300, (60, 35, 15), 0.20)
    # Rim, accent ring, inner well.
    ellipse(512, 590, 405, 305, color=(239, 227, 200))
    ellipse(512, 590, 378, 280, color=(158, 178, 184))
    ellipse(512, 590, 368, 272, color=(253, 248, 236))
    # Gentle shading on the well: darker toward the lower rim.
    for y in range(590, 862):
        t = (y - 590) / 272.0
        c = lerp_color((253, 248, 236), (232, 216, 188), t * 0.55)
        ny = (y - 590) / 272.0
        dx = 368 * math.sqrt(max(0.0, 1.0 - ny * ny))
        fill_span(y, math.ceil(512 - dx), math.floor(512 + dx) + 1, c)


def paint_toast():
    # Two triangles of buttered toast leaning behind the omelette.
    # Back slice (crust, then crumb).
    poly_fill([(668, 330), (892, 392), (742, 556)], (138, 90, 36))
    poly_fill([(682, 348), (872, 402), (748, 536)], (240, 193, 105))
    speckle(780, 440, 70, 55, 60, (190, 130, 55), 0.35, 1, 3)
    # Front slice.
    poly_fill([(600, 372), (790, 330), (700, 540)], (138, 90, 36))
    poly_fill([(616, 384), (772, 348), (700, 522)], (244, 200, 112))
    speckle(690, 430, 55, 55, 50, (190, 130, 55), 0.35, 1, 3)
    # Melting butter pat on the front slice.
    ellipse(700, 430, 34, 22, color=(255, 224, 102))
    ellipse(694, 424, 16, 9, color=(255, 244, 180))
    # Butter drip running down the toast.
    thick_line(716, 448, 726, 492, 7, (255, 224, 102), alpha=0.9)


def paint_omelette():
    cx, cy, rx, ry = 470, 600, 265, 150
    # Golden body, lighter toward the top (light) and the fold.
    ellipse(cx, cy, rx, ry, color_fn=lambda y, ny: lerp_color(
        (247, 201, 72), (232, 158, 42), (ny + 1.0) / 2.0))
    # Browned outer edge: a slightly larger darker ellipse peeking out
    # at the bottom.
    ellipse(cx, cy + 26, rx - 18, ry - 96, color=(214, 138, 31))
    ellipse(cx, cy + 22, rx - 26, ry - 100, color_fn=lambda y, ny: lerp_color(
        (247, 201, 72), (238, 172, 52), (ny + 1.0) / 2.0))
    # The fold: a long pale ridge across the upper half, kept close to the
    # body colour so it reads as one folded omelette, not a separate cake.
    ellipse(cx - 10, cy - 52, rx - 60, 52, color_fn=lambda y, ny: lerp_color(
        (250, 210, 110), (244, 192, 74), (ny + 1.0) / 2.0))
    # A soft shadow under the fold's lower edge gives it depth.
    soft_ellipse_px(cx - 10, cy + 4, rx - 70, 14, (150, 95, 20), 0.22)
    # Glossy highlight band along the fold.
    soft_ellipse_px(cx - 20, cy - 62, 150, 22, (255, 240, 190), 0.55)
    soft_ellipse_px(cx + 90, cy - 30, 90, 16, (255, 240, 190), 0.35)
    # Toasted speckles and browned patches.
    speckle(cx, cy, rx - 30, ry - 20, 90, (196, 122, 28), 0.45, 1, 4)
    speckle(cx, cy + 40, rx - 60, ry - 60, 40, (170, 100, 20), 0.5, 2, 5)
    # A cut in the omelette: a short dark curved slit, mostly hidden under
    # the yolk that escapes from it.
    thick_line(576, 576, 600, 592, 10, (120, 70, 15), alpha=0.9)
    thick_line(600, 592, 624, 600, 10, (120, 70, 15), alpha=0.9)


def paint_yolk():
    # Glossy runny yolk spilling out of the cut: a modest pool hugging the
    # slit, with a long drip running down toward the plate, not a whole egg.
    ellipse(618, 606, 62, 40, color_fn=lambda y, ny: lerp_color(
        (255, 186, 52), (255, 148, 32), (ny + 1.0) / 2.0))
    ellipse(668, 648, 40, 26, color_fn=lambda y, ny: lerp_color(
        (255, 190, 60), (255, 150, 36), (ny + 1.0) / 2.0))
    ellipse(700, 682, 24, 14, color=(255, 176, 48))
    # Specular gloss dots.
    ellipse(600, 588, 18, 9, color=(255, 226, 150))
    ellipse(664, 638, 11, 6, color=(255, 230, 160))
    soft_ellipse_px(618, 606, 62, 40, (255, 255, 255), 0.08)


def paint_garnish():
    # Cherry tomato halves.
    for (tx, ty) in ((330, 700), (392, 742)):
        ellipse(tx, ty, 46, 42, color=(214, 58, 42))
        ellipse(tx, ty, 36, 32, color=(232, 90, 68))
        ellipse(tx - 10, ty - 10, 12, 8, color=(246, 150, 120))
        ellipse(tx - 8, ty + 2, 12, 6, color=(242, 184, 160))
        ellipse(tx + 10, ty + 4, 12, 6, color=(242, 184, 160))
    # Parsley leaves and chive strips scattered on the omelette.
    for (lx, ly, ang, ln) in ((400, 540, -25, 16), (520, 520, 30, 14),
                              (452, 660, 10, 15), (560, 660, -40, 13),
                              (340, 620, 55, 14), (470, 560, -70, 13)):
        leaf(lx, ly, ln, ang, (63, 125, 44))
        leaf(lx + 2, ly - 2, ln * 0.6, ang + 25, (90, 154, 58))
    thick_line(430, 580, 470, 592, 4, (70, 130, 48), alpha=0.9)
    thick_line(500, 640, 540, 628, 4, (70, 130, 48), alpha=0.9)
    thick_line(600, 540, 636, 552, 4, (70, 130, 48), alpha=0.9)
    # A pinch of flaky salt / cracked pepper on the yolk.
    speckle(618, 604, 50, 28, 22, (255, 255, 255), 0.8, 1, 2)
    speckle(618, 604, 50, 28, 14, (40, 30, 20), 0.7, 1, 2)


def paint_steam():
    # Three soft wavy steam wisps rising above the hot omelette.
    for (sx, base_y, top_y, amp, ph) in (
            (420, 470, 240, 16, 0.0),
            (500, 450, 210, 20, 1.4),
            (585, 470, 250, 14, 2.8)):
        for y in range(top_y, base_y):
            t = (base_y - y) / (base_y - top_y)
            x = sx + amp * math.sin(y * 0.03 + ph) * (0.4 + 0.6 * t)
            w = 11 + 12 * t
            a = 0.30 * (1.0 - t * 0.65)
            for dx in range(-int(w), int(w) + 1):
                fall = 1.0 - abs(dx) / w
                blend_px(int(x) + dx, y, (255, 255, 255), a * fall * fall)


def paint_tableware():
    # A cup of coffee waiting at the back left, out of the plate's way.
    ellipse(150, 330, 92, 70, color=(196, 132, 84))
    ellipse(150, 322, 82, 60, color=(226, 178, 128))
    ellipse(150, 318, 66, 46, color=(92, 52, 26))  # coffee surface
    ellipse(142, 312, 30, 16, color=(120, 72, 38))
    ellipse(232, 330, 26, 34, color=(196, 132, 84))  # handle
    ellipse(232, 330, 16, 22, color=(238, 214, 172))
    ellipse(150, 396, 100, 16, color=(214, 188, 158))  # saucer
    # A fork resting on the table at the plate's right.
    thick_line(946, 560, 946, 800, 14, (168, 172, 178), alpha=1.0)
    thick_line(946, 560, 946, 800, 8, (210, 214, 220), alpha=1.0)
    for tx in (928, 940, 952, 964):
        thick_line(tx, 500, tx, 566, 7, (168, 172, 178), alpha=1.0)
    ellipse(946, 566, 24, 10, color=(168, 172, 178))


def paint_vignette():
    # Gentle darkening toward the corners so the plate stays the hero.
    for (vx, vy) in ((0, 0), (W, 0), (0, H), (W, H)):
        soft_ellipse_px(vx, vy, 560, 560, (40, 22, 8), 0.10)


def paint():
    paint_background()
    paint_tableware()
    paint_plate()
    paint_toast()
    paint_omelette()
    paint_yolk()
    paint_garnish()
    paint_steam()
    paint_vignette()


# ---------------------------------------------------------------- PNG
def _chunk(tag, data):
    out = struct.pack(">I", len(data)) + tag + data
    out += struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    return out


def encode_png():
    raw = bytearray()
    for r in rows:
        raw.append(0)  # filter: none
        raw += r
    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + _chunk(b"IHDR", ihdr)
            + _chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + _chunk(b"IEND", b""))


def validate_png(data):
    """Gate check: whole PNG, <= 1 MiB, <= 1024x1024."""
    assert len(data) <= MAX_BYTES, "over 1 MiB: %d bytes" % len(data)
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "bad PNG signature"
    w, h = struct.unpack(">II", data[16:24])
    assert (w, h) == (W, H), "unexpected dimensions %dx%d" % (w, h)
    assert data[-12:] == struct.pack(">I", 0) + b"IEND" + struct.pack(
        ">I", zlib.crc32(b"IEND") & 0xFFFFFFFF), "truncated PNG"
    return w, h


def main():
    paint()
    data = encode_png()
    w, h = validate_png(data)

    out_dir = "/output" if os.path.isdir("/output") else "output"
    os.makedirs(out_dir, exist_ok=True)
    tmp_path = os.path.join(out_dir, "entry.png.tmp")
    final_path = os.path.join(out_dir, "entry.png")

    with open(tmp_path, "wb") as f:
        f.write(data)
    os.chmod(tmp_path, 0o644)
    os.replace(tmp_path, final_path)
    os.chmod(final_path, 0o644)

    # Read back and verify byte-for-byte equality and mode 0644.
    with open(final_path, "rb") as f:
        back = f.read()
    assert back == data, "read-back mismatch"
    mode = os.stat(final_path).st_mode & 0o777
    assert mode == 0o644, "mode is %o, expected 0644" % mode
    assert not os.path.exists(tmp_path), "temp file left behind"

    print("wrote %s: %dx%d PNG, %d bytes, mode %04o"
          % (final_path, w, h, len(data), mode))
    return 0


if __name__ == "__main__":
    sys.exit(main())
