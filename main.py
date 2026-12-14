#!/usr/bin/env python3
"""Loaf Achieved - a flour-dusted kitchen robot and its first sourdough.

Pure Python standard library only. Renders at 2048x2048 (2x supersampling),
box-averages down to 1024x1024 for smooth anti-aliased edges, and encodes
the PNG by hand with zlib + struct. No Pillow, no numpy, no assets.
Deterministic: the only randomness comes from a fixed seed.
"""

import math
import os
import random
import struct
import zlib

S = 2                 # supersampling factor
W = 1024 * S          # internal render width
H = 1024 * S          # internal render height
OUT = 1024            # final image size

canvas = bytearray(W * H * 3)
_alpha_tables = {}


# --------------------------------------------------------------------------
# colour helpers
# --------------------------------------------------------------------------
def mix(a, b, t):
    return (int(a[0] + (b[0] - a[0]) * t),
            int(a[1] + (b[1] - a[1]) * t),
            int(a[2] + (b[2] - a[2]) * t))


def grad_colour(grad, y):
    """grad = (top_colour, bottom_colour, y0, y1) in 1024-space."""
    top, bottom, y0, y1 = grad
    t = (y - y0) / max(1.0, (y1 - y0))
    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
    return mix(top, bottom, t)


# --------------------------------------------------------------------------
# low level span filling (coordinates already in internal pixels)
# --------------------------------------------------------------------------
def span(y, x0, x1, colour, alpha=1.0):
    if y < 0 or y >= H:
        return
    if x0 < 0:
        x0 = 0
    if x1 > W:
        x1 = W
    if x1 <= x0:
        return
    start = (y * W + x0) * 3
    end = (y * W + x1) * 3
    if alpha >= 0.999:
        canvas[start:end] = bytes(colour) * (x1 - x0)
        return
    key = (colour, round(alpha, 3))
    tables = _alpha_tables.get(key)
    if tables is None:
        keep = 1.0 - alpha
        tables = tuple(
            bytes(int(v * keep + colour[ch] * alpha) for v in range(256))
            for ch in range(3))
        _alpha_tables[key] = tables
    for ch in range(3):
        canvas[start + ch:end:3] = canvas[start + ch:end:3].translate(tables[ch])


def rows_span(y0, y1, x0, x1, colour, alpha=1.0, grad=None):
    for y in range(y0, y1):
        c = grad_colour(grad, y / S) if grad else colour
        span(y, x0, x1, c, alpha)


# --------------------------------------------------------------------------
# primitives (public coordinates are in 1024-space, scaled internally)
# --------------------------------------------------------------------------
def rect(x, y, w, h, colour, alpha=1.0, grad=None):
    rows_span(int(y * S), int((y + h) * S), int(x * S), int((x + w) * S),
              colour, alpha, grad)


def ellipse(cx, cy, rx, ry, colour, alpha=1.0, grad=None):
    y0 = int((cy - ry) * S)
    y1 = int((cy + ry) * S) + 1
    for y in range(y0, y1):
        dy = (y / S - cy) / ry
        if dy <= -1.0 or dy >= 1.0:
            continue
        half = rx * math.sqrt(1.0 - dy * dy)
        c = grad_colour(grad, y / S) if grad else colour
        span(y, int((cx - half) * S), int((cx + half) * S) + 1, c, alpha)


def circle(cx, cy, r, colour, alpha=1.0, grad=None):
    ellipse(cx, cy, r, r, colour, alpha, grad)


def rounded_rect(x, y, w, h, r, colour, alpha=1.0, grad=None):
    y0 = int(y * S)
    y1 = int((y + h) * S)
    for yy in range(y0, y1):
        fy = yy / S
        inset = 0.0
        if fy < y + r:
            d = (y + r - fy) / r
            inset = r * (1.0 - math.sqrt(max(0.0, 1.0 - d * d)))
        elif fy > y + h - r:
            d = (fy - (y + h - r)) / r
            inset = r * (1.0 - math.sqrt(max(0.0, 1.0 - d * d)))
        c = grad_colour(grad, fy) if grad else colour
        span(yy, int((x + inset) * S), int((x + w - inset) * S), c, alpha)


def polygon(points, colour, alpha=1.0, grad=None):
    ys = [p[1] for p in points]
    y0 = int(min(ys) * S)
    y1 = int(max(ys) * S) + 1
    n = len(points)
    for yy in range(y0, y1):
        fy = yy / S + 0.25
        nodes = []
        for i in range(n):
            x1, y1p = points[i]
            x2, y2p = points[(i + 1) % n]
            if (y1p <= fy < y2p) or (y2p <= fy < y1p):
                nodes.append(x1 + (fy - y1p) / (y2p - y1p) * (x2 - x1))
        nodes.sort()
        c = grad_colour(grad, fy) if grad else colour
        for i in range(0, len(nodes) - 1, 2):
            span(yy, int(nodes[i] * S), int(nodes[i + 1] * S) + 1, c, alpha)


def thick_line(p1, p2, width, colour, alpha=1.0):
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    length = math.hypot(dx, dy) or 1.0
    nx = -dy / length * width / 2.0
    ny = dx / length * width / 2.0
    polygon([(p1[0] + nx, p1[1] + ny), (p2[0] + nx, p2[1] + ny),
             (p2[0] - nx, p2[1] - ny), (p1[0] - nx, p1[1] - ny)],
            colour, alpha)
    circle(p1[0], p1[1], width / 2.0, colour, alpha)
    circle(p2[0], p2[1], width / 2.0, colour, alpha)


def polyline(points, width, colour, alpha=1.0):
    for i in range(len(points) - 1):
        thick_line(points[i], points[i + 1], width, colour, alpha)


def arc(cx, cy, rx, ry, a0, a1, width, colour, alpha=1.0):
    steps = max(8, int(abs(a1 - a0) * max(rx, ry) / max(2.0, width * 0.45)))
    pts = []
    for i in range(steps + 1):
        a = a0 + (a1 - a0) * i / steps
        pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
    polyline(pts, width, colour, alpha)


def bezier(p0, p1, p2, p3, width, colour, alpha=1.0):
    pts = []
    steps = 42
    for i in range(steps + 1):
        t = i / steps
        u = 1.0 - t
        x = u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0]
        y = u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1]
        pts.append((x, y))
    polyline(pts, width, colour, alpha)


def splat(cx, cy, r, colour, alpha=0.95):
    """Irregular flour splat: a cluster of overlapping blobs."""
    blobs = [(0.0, 0.0, 1.0), (-0.75, 0.25, 0.55), (0.8, 0.2, 0.6),
             (-0.35, -0.65, 0.5), (0.45, -0.6, 0.48), (0.1, 0.75, 0.52),
             (-1.15, -0.3, 0.32), (1.2, -0.35, 0.3)]
    for ox, oy, k in blobs:
        circle(cx + ox * r, cy + oy * r, r * k, colour, alpha)


def soft_ellipse(cx, cy, rx, ry, colour, alpha):
    """Feathered blob: many thin rings whose cumulative alpha follows a
    smooth dome profile, so no visible banding / bullseye rings."""
    rings = 20
    for i in range(rings, 0, -1):
        k = i / rings
        ellipse(cx, cy, rx * k, ry * k, colour, alpha * 2.0 * k / rings)


# --------------------------------------------------------------------------
# palette - warm film kitchen
# --------------------------------------------------------------------------
INK = (74, 44, 32)            # warm brown outline
WALL_TOP = (252, 231, 199)
WALL_BOT = (243, 196, 152)
WINDOW_GLOW = (255, 243, 205)
WOOD_DARK = (122, 76, 44)
WOOD = (166, 108, 62)
WOOD_LIGHT = (199, 142, 84)
CREAM = (255, 244, 222)
ENAMEL_TOP = (255, 248, 230)
ENAMEL_BOT = (240, 205, 164)
COPPER = (196, 110, 62)
COPPER_DARK = (150, 76, 42)
TEAL = (64, 110, 108)
APRON_TOP = (168, 205, 178)
APRON_BOT = (116, 168, 138)
RED = (205, 74, 58)
AMBER = (255, 176, 44)
PINK = (248, 150, 138)
CRUST_TOP = (232, 164, 82)
CRUST_BOT = (160, 92, 40)
CRUST_DARK = (122, 66, 30)
SCORE = (250, 222, 168)
FLOUR = (255, 252, 244)
MOUSE = (139, 143, 160)
MOUSE_DARK = (104, 108, 128)


# --------------------------------------------------------------------------
# scene
# --------------------------------------------------------------------------
def background():
    # wall gradient
    for y in range(H):
        t = y / H
        span(y, 0, W, mix(WALL_TOP, WALL_BOT, t))
    # soft warm vignette glow upper left
    soft_ellipse(210, 230, 360, 320, (255, 248, 220), 0.20)
    # window, left
    rounded_rect(48, 78, 224, 372, 26, WOOD_DARK)
    rounded_rect(62, 92, 196, 344, 18, WINDOW_GLOW,
                 grad=((255, 250, 224), (252, 224, 168), 92, 436))
    # window panes: distant rooftops / hills silhouette, very pale
    polygon([(62, 360), (130, 300), (190, 344), (258, 292), (258, 436),
             (62, 436)], (238, 196, 142), 0.55)
    circle(112, 152, 30, (255, 214, 120), 0.9)
    rect(152, 92, 12, 344, WOOD_DARK)
    rect(62, 252, 196, 12, WOOD_DARK)
    rounded_rect(38, 438, 244, 20, 8, WOOD)
    # small plant on the sill
    polygon([(196, 438), (206, 404), (238, 404), (248, 438)], (190, 96, 64))
    for dx, dy, r in [(-16, -34, 17), (4, -46, 20), (24, -32, 16), (2, -24, 15)]:
        circle(222 + dx, 404 + dy, r, (104, 158, 96))
    # light rays slanting in from the window
    polygon([(272, 130), (620, 300), (620, 430), (272, 330)],
            (255, 246, 210), 0.16)
    polygon([(272, 360), (560, 540), (470, 620), (272, 460)],
            (255, 246, 210), 0.12)
    # shelf with jars, right wall (muted silhouette)
    for sx, sy in [(806, 512), (806, 640)]:
        rounded_rect(sx, sy, 186, 14, 6, (146, 96, 62), 0.85)
    jar_cols = [(206, 140, 96), (178, 122, 88), (196, 158, 110)]
    for i, (jx, jw, jh) in enumerate([(824, 42, 62), (878, 52, 78), (942, 40, 56)]):
        rounded_rect(jx, 512 - jh, jw, jh, 10, jar_cols[i], 0.8)
        rounded_rect(jx + 4, 512 - jh - 12, jw - 8, 14, 6, WOOD_DARK, 0.8)
    for i, (jx, jw, jh) in enumerate([(830, 48, 70), (892, 40, 54), (944, 44, 66)]):
        rounded_rect(jx, 640 - jh, jw, jh, 10, jar_cols[(i + 1) % 3], 0.75)
        rounded_rect(jx + 4, 640 - jh - 12, jw - 8, 14, 6, WOOD_DARK, 0.75)
    # hanging ladle + whisk silhouettes beside the shelf
    thick_line((782, 470), (782, 540), 7, (146, 96, 62), 0.8)
    ellipse(782, 562, 20, 26, (146, 96, 62), 0.8)


def table():
    # tabletop surface with perspective planks
    rect(0, 838, 1024, 128, WOOD,
         grad=((206, 148, 90), (164, 104, 58), 838, 966))
    rect(0, 966, 1024, 58, WOOD_DARK,
         grad=((140, 88, 50), (108, 64, 38), 966, 1024))
    rect(0, 838, 1024, 6, (226, 172, 112))
    for i, x in enumerate(range(-120, 1150, 210)):
        thick_line((x, 966), (x + 90, 844), 4, (138, 86, 48), 0.55)
    for gy in (884, 922):
        thick_line((0, gy), (1024, gy - 6), 3, (150, 96, 54), 0.35)


def flour_sack():
    # tipped-over sack, left foreground, spilling flour
    soft_ellipse(196, 936, 150, 26, (90, 52, 30), 0.35)
    # spill: overlapping flattened blobs, not a sheet of paper
    for sx, sy, srx, sry in [(252, 928, 74, 20), (306, 920, 52, 15),
                             (214, 938, 56, 16), (342, 932, 34, 11)]:
        ellipse(sx, sy, srx, sry, FLOUR, 0.92)
    circle(282, 910, 13, FLOUR, 0.9)
    circle(322, 916, 9, FLOUR, 0.85)
    # sack body, leaning
    polygon([(88, 946), (74, 856), (104, 798), (168, 778), (226, 806),
             (238, 884), (214, 946)], (214, 178, 128),
            grad=((228, 196, 148), (196, 154, 102), 778, 946))
    polygon([(88, 946), (74, 856), (104, 798), (168, 778), (226, 806),
             (238, 884), (214, 946)], INK, 0.0)  # (kept flat; outline below)
    arc(160, 862, 84, 88, math.pi * 0.55, math.pi * 1.45, 6, (168, 128, 80), 0.7)
    # folded cuff + dark opening with flour heaped inside
    polygon([(104, 798), (168, 778), (226, 806), (214, 842), (150, 824),
             (104, 838)], (196, 154, 102))
    ellipse(162, 812, 56, 20, (120, 88, 56))
    ellipse(162, 806, 48, 17, FLOUR)
    circle(140, 796, 16, FLOUR)
    circle(182, 794, 13, FLOUR)
    # wheat emblem stitched on the sack (no text, just the stalk)
    thick_line((158, 936), (158, 862), 6, (150, 104, 54))
    for i in range(4):
        gy = 922 - i * 17
        thick_line((158, gy), (132, gy - 20), 7, (178, 128, 64))
        thick_line((158, gy), (184, gy - 20), 7, (178, 128, 64))
    thick_line((158, 862), (158, 838), 7, (178, 128, 64))
    splat(116, 900, 20, FLOUR, 0.85)


def mouse():
    # tiny mouse in a chef scarf, front-facing, both paws up mid-clap
    soft_ellipse(862, 952, 92, 19, (90, 52, 30), 0.35)
    # tail curling out behind
    bezier((916, 928), (976, 924), (988, 868), (950, 850), 9, PINK, 0.95)
    # body + belly + feet
    ellipse(862, 902, 62, 54, INK)
    ellipse(862, 898, 56, 49, MOUSE, grad=((162, 166, 184), (124, 128, 148), 849, 947))
    ellipse(862, 914, 33, 31, (218, 220, 232))
    ellipse(822, 950, 23, 11, MOUSE_DARK)
    ellipse(902, 950, 23, 11, MOUSE_DARK)
    # ears behind the head
    for ex, ey in [(820, 782), (904, 782)]:
        circle(ex, ey, 27, INK)
        circle(ex, ey, 22, MOUSE)
        circle(ex, ey, 12, PINK)
    # head, tilted up in awe
    circle(862, 828, 52, INK)
    circle(862, 824, 47, MOUSE, grad=((172, 176, 194), (132, 136, 156), 777, 871))
    ellipse(862, 848, 30, 21, (208, 210, 224))       # muzzle
    circle(862, 836, 9, (232, 110, 120))             # nose
    for side in (-1, 1):                             # whiskers
        for dy in (-7, 1, 9):
            thick_line((862 + side * 22, 846 + dy // 2),
                       (862 + side * 66, 840 + dy * 2), 3,
                       (242, 240, 234), 0.85)
    # blissful closed eyes + open awed mouth + blush
    arc(838, 820, 14, 11, math.pi * 1.08, math.pi * 1.92, 6, INK)
    arc(886, 820, 14, 11, math.pi * 1.08, math.pi * 1.92, 6, INK)
    ellipse(862, 862, 10, 12, (110, 52, 48))
    ellipse(862, 867, 6, 6, PINK)
    circle(822, 844, 12, PINK, 0.6)
    circle(902, 844, 12, PINK, 0.6)
    # red chef scarf knot under the chin
    polygon([(836, 876), (888, 876), (862, 912)], RED)
    circle(862, 878, 12, (178, 56, 44))
    # arms raised beside the head, paws mid-clap, motion arcs outside
    thick_line((816, 896), (788, 830), 19, INK)
    thick_line((908, 896), (936, 830), 19, INK)
    thick_line((816, 896), (788, 830), 13, MOUSE_DARK)
    thick_line((908, 896), (936, 830), 13, MOUSE_DARK)
    circle(786, 822, 16, INK)
    circle(786, 822, 12, (208, 210, 224))
    circle(938, 822, 16, INK)
    circle(938, 822, 12, (208, 210, 224))
    arc(768, 818, 22, 34, math.pi * 0.68, math.pi * 1.32, 6, INK, 0.7)
    arc(956, 818, 22, 34, math.pi * -0.32, math.pi * 0.32, 6, INK, 0.7)


def robot():
    # contact shadow + flour footprints trailing in
    soft_ellipse(520, 924, 240, 34, (90, 52, 30), 0.42)
    for fx, fy, k in [(300, 946, 1.0), (348, 928, 0.9), (392, 948, 0.95)]:
        ellipse(fx, fy, 20 * k, 10 * k, FLOUR, 0.75)
        ellipse(fx + 16 * k, fy - 14 * k, 15 * k, 8 * k, FLOUR, 0.65)

    # ---- legs: one planted, one kicked up counterbalancing the loaf ----
    thick_line((468, 806), (444, 888), 36, INK)
    thick_line((468, 806), (444, 888), 27, TEAL)
    thick_line((584, 806), (662, 820), 36, INK)      # lifted leg, bent out
    thick_line((584, 806), (662, 820), 27, TEAL)
    thick_line((662, 820), (694, 866), 34, INK)
    thick_line((662, 820), (694, 866), 25, TEAL)
    # shoes: left planted flat, right dangling clear of the table
    ellipse(434, 906, 54, 25, INK)
    ellipse(434, 900, 49, 21, COPPER, grad=((214, 128, 76), (164, 86, 48), 879, 921))
    ellipse(706, 874, 50, 23, INK)
    ellipse(706, 868, 45, 19, COPPER, grad=((214, 128, 76), (164, 86, 48), 849, 891))
    splat(416, 896, 13, FLOUR, 0.9)
    circle(700, 916, 17, FLOUR, 0.5)                  # puff where the toe
    circle(726, 924, 12, FLOUR, 0.45)                 # just left the table

    # ---- arms reaching up to the board (behind the body) ----
    for shoulder, elbow, hand in [((368, 646), (290, 514), (316, 368)),
                                  ((662, 646), (752, 528), (706, 402))]:
        thick_line(shoulder, elbow, 42, INK)
        thick_line(elbow, hand, 40, INK)
        thick_line(shoulder, elbow, 32, ENAMEL_BOT)
        thick_line(elbow, hand, 30, ENAMEL_BOT)
        circle(elbow[0], elbow[1], 24, INK)
        circle(elbow[0], elbow[1], 19, COPPER)
        circle(elbow[0], elbow[1], 8, COPPER_DARK)

    # ---- body: round enamel belly ----
    ellipse(515, 718, 182, 156, INK)
    ellipse(515, 714, 175, 150, CREAM,
            grad=(ENAMEL_TOP, ENAMEL_BOT, 564, 864))
    ellipse(432, 650, 58, 92, (255, 255, 246), 0.5)   # sheen
    # side vents + little robot indicator lights on the belly edge
    for i in range(3):
        arc(662, 700 + i * 26, 26, 12, -0.5, 0.9, 6, COPPER_DARK, 0.65)
    for i, lamp in enumerate([(232, 92, 72), AMBER, (110, 190, 120)]):
        circle(376, 688 + i * 34, 10, INK)
        circle(376, 688 + i * 34, 7, lamp)

    # ---- apron ----
    polygon([(442, 648), (588, 648), (620, 828), (410, 828)], INK)
    polygon([(450, 654), (580, 654), (610, 820), (420, 820)], APRON_TOP,
             grad=(APRON_TOP, APRON_BOT, 654, 820))
    thick_line((452, 654), (486, 592), 15, APRON_BOT)   # straps
    thick_line((578, 654), (544, 592), 15, APRON_BOT)
    # pocket with a wooden spoon
    thick_line((566, 806), (592, 742), 13, WOOD)
    ellipse(596, 730, 17, 24, WOOD_LIGHT)
    ellipse(596, 730, 10, 16, WOOD)
    rounded_rect(466, 786, 104, 62, 14, INK)
    rounded_rect(472, 792, 92, 52, 11, (96, 148, 118))
    thick_line((472, 806), (564, 806), 5, (76, 122, 96))
    # flour warfare on the apron: big splat + handprint-ish blobs
    splat(472, 716, 34, FLOUR, 0.96)
    splat(586, 688, 20, FLOUR, 0.9)
    splat(520, 828, 16, FLOUR, 0.85)
    circle(452, 780, 9, FLOUR, 0.9)
    circle(606, 770, 8, FLOUR, 0.9)

    # ---- head: big dome ----
    ellipse(515, 530, 176, 158, INK)
    ellipse(515, 526, 169, 152, CREAM,
             grad=(ENAMEL_TOP, ENAMEL_BOT, 374, 678))
    ellipse(428, 462, 56, 78, (255, 255, 246), 0.55)  # dome sheen
    # ear caps, tucked at the sides of the dome
    for ex in (338, 692):
        circle(ex, 548, 27, INK)
        circle(ex, 548, 22, COPPER)
        circle(ex, 548, 11, COPPER_DARK)
        circle(ex, 548, 5, AMBER)
    # forehead seam + rivets
    arc(515, 526, 150, 132, math.pi * 1.18, math.pi * 1.82, 5, COPPER_DARK, 0.55)
    for rx in (430, 515, 600):
        circle(rx, 412 if rx == 515 else 432, 6, COPPER_DARK, 0.8)
    # neckerchief over the apron top, under the chin
    polygon([(448, 652), (582, 652), (515, 734)], INK)
    polygon([(457, 656), (573, 656), (515, 722)], RED)
    circle(515, 662, 15, (178, 56, 44))


def face():
    # flour dusting on the face first (features sit on top, still readable)
    splat(624, 462, 18, FLOUR, 0.9)
    splat(404, 600, 17, FLOUR, 0.9)
    circle(560, 428, 10, FLOUR, 0.9)
    circle(382, 500, 8, FLOUR, 0.9)

    # raised proud brows
    arc(452, 478, 44, 26, math.pi * 1.12, math.pi * 1.88, 9, INK)
    arc(588, 486, 32, 20, math.pi * 1.12, math.pi * 1.88, 8, INK)

    # BIG amber eye squinted into a thin happy crescent, glowing: the
    # eyelid (face-toned) covers most of the amber disc, leaving a bright
    # smiling sliver along the bottom, edged with a dark lash line
    soft_ellipse(452, 532, 72, 56, AMBER, 0.34)
    ellipse(452, 530, 48, 42, INK)
    ellipse(452, 530, 42, 36, AMBER,
             grad=((255, 210, 96), (244, 142, 32), 494, 566))
    ellipse(452, 503, 44, 37, (253, 240, 214))        # eyelid cuts deep
    arc(452, 530, 45, 39, math.pi * 0.10, math.pi * 0.90, 9, INK)
    arc(452, 516, 40, 30, math.pi * 1.10, math.pi * 1.90, 7, INK, 0.85)
    circle(476, 552, 6, (255, 250, 230))              # sparkle in the crescent

    # smaller eye, squeezed shut with joy
    arc(588, 532, 30, 24, math.pi * 1.05, math.pi * 1.95, 10, INK)
    arc(588, 544, 30, 24, math.pi * 1.15, math.pi * 1.85, 5, COPPER_DARK, 0.6)

    # cheeks, nose, proud open grin
    soft_ellipse(398, 582, 40, 26, PINK, 0.55)
    soft_ellipse(632, 582, 40, 26, PINK, 0.55)
    ellipse(520, 562, 17, 13, COPPER)
    circle(514, 557, 5, (255, 220, 180))
    # wide proud grin: open smile crescent with tongue
    ellipse(522, 604, 40, 30, INK)
    ellipse(522, 602, 35, 26, (110, 52, 48))
    ellipse(522, 616, 21, 12, PINK)                   # tongue
    ellipse(522, 588, 38, 16, (249, 229, 193))        # flatten the top edge


def board_and_loaf():
    # ---- thick wooden board held high above the head, tilting down to
    # the right under the weight; the front face stays visible as a band
    # between loaf and hat, and both tips stick out past the loaf ----
    polygon([(232, 302), (856, 342), (848, 398), (240, 358)], INK)
    polygon([(240, 308), (848, 348), (841, 391), (248, 351)], WOOD_LIGHT,
             grad=((224, 172, 108), (180, 124, 68), 308, 398))
    thick_line((258, 330), (832, 370), 4, (150, 100, 56), 0.6)
    thick_line((262, 344), (804, 382), 3, (150, 100, 56), 0.4)
    # handle hole on the left end
    ellipse(278, 328, 13, 8, WOOD_DARK)

    # ---- the giant sourdough, sagging hard to the right ----
    grad = (CRUST_TOP, CRUST_BOT, 84, 362)
    # dark outline pass (slightly larger union of blobs)
    ellipse(548, 214, 266, 130, CRUST_DARK)
    ellipse(758, 280, 100, 94, CRUST_DARK)
    polygon([(302, 260), (798, 300), (792, 352), (308, 314)], CRUST_DARK)
    # crust body
    ellipse(548, 212, 258, 124, CRUST_TOP, grad=grad)
    ellipse(758, 278, 93, 88, CRUST_TOP, grad=grad)
    polygon([(308, 258), (792, 298), (786, 346), (314, 310)], CRUST_BOT,
            grad=grad)
    # droop fold: the right side melting down over the board edge
    ellipse(812, 344, 42, 58, CRUST_TOP, grad=grad)
    arc(764, 288, 58, 62, math.pi * 0.15, math.pi * 0.85, 7, CRUST_DARK, 0.55)
    arc(718, 262, 76, 80, math.pi * 0.2, math.pi * 0.8, 6, CRUST_DARK, 0.4)
    # golden highlight sweeping the dome
    ellipse(448, 154, 146, 52, (255, 214, 138), 0.38)
    ellipse(418, 142, 80, 28, (255, 232, 176), 0.42)
    # flour dusting baked onto the crust
    splat(606, 132, 25, FLOUR, 0.42)
    splat(386, 202, 19, FLOUR, 0.38)
    circle(694, 172, 12, FLOUR, 0.32)
    # three scoring slashes: flat diagonal cuts opening along the dome
    for sx, sy, ln in [(420, 192, 128), (548, 160, 140), (672, 178, 124)]:
        bezier((sx - ln // 2, sy + 20), (sx - ln // 6, sy - 14),
               (sx + ln // 6, sy - 18), (sx + ln // 2, sy - 22),
               19, SCORE)
        bezier((sx - ln // 2, sy + 20), (sx - ln // 6, sy - 14),
               (sx + ln // 6, sy - 18), (sx + ln // 2, sy - 22),
               7, (255, 242, 204))
    # motion lines clear of the silhouette: it is THIS close to sliding off
    for i, (mx, my) in enumerate([(902, 268), (914, 322), (898, 376)]):
        arc(mx, my, 24, 36, math.pi * 0.74, math.pi * 1.26, 8, INK, 0.8 - i * 0.15)


def hands():
    # little hands gripping the front edge of the board (drawn after the
    # hat so the left hand is not swallowed by it)
    for hx, hy in [(316, 360), (706, 394)]:
        circle(hx, hy, 28, INK)
        circle(hx, hy, 23, ENAMEL_BOT)
        for f in (-14, 0, 14):
            thick_line((hx + f, hy - 17), (hx + f, hy + 3), 9, ENAMEL_BOT)
            arc(hx + f, hy - 9, 7, 9, math.pi, math.pi * 2, 4, INK, 0.7)


def chef_hat():
    # tilted, flour-dusted, worn with pride (drawn over the board corner)
    puffs = [(330, 368, 50), (384, 330, 60), (446, 348, 52), (478, 386, 40),
             (310, 412, 38)]
    for px, py, pr in puffs:
        circle(px, py, pr + 6, INK)
    for px, py, pr in puffs:
        circle(px, py, pr, FLOUR, grad=((255, 254, 248), (238, 222, 196), 270, 460))
    # band, slanted, clear of the brow
    polygon([(298, 418), (492, 388), (500, 436), (308, 466)], INK)
    polygon([(306, 422), (486, 394), (493, 430), (314, 458)], (250, 240, 222))
    splat(408, 322, 18, (240, 226, 200), 0.9)         # flour on the hat
    circle(352, 388, 11, (240, 226, 200), 0.9)


def steam_and_flour():
    # steam wisps curling off the loaf
    bezier((430, 132), (402, 88), (458, 68), (436, 26), 11, FLOUR, 0.7)
    bezier((560, 112), (536, 70), (588, 52), (568, 16), 10, FLOUR, 0.65)
    bezier((668, 146), (646, 104), (696, 90), (682, 50), 10, FLOUR, 0.6)
    # ...and one wisp resolves into a little heart
    pts = []
    for i in range(61):
        t = i / 60.0 * math.tau
        x = 16 * math.sin(t) ** 3
        y = (13 * math.cos(t) - 5 * math.cos(2 * t)
             - 2 * math.cos(3 * t) - math.cos(4 * t))
        pts.append((800 + x * 3.1, 118 - y * 3.1))
    soft_ellipse(800, 118, 78, 70, (255, 214, 170), 0.35)
    polyline(pts + [pts[0]], 15, (255, 248, 232), 0.95)
    polyline(pts + [pts[0]], 7, (248, 170, 140), 0.9)

    # flour explosion: soft clouds hugging the robot
    for cx, cy, rx, ry in [(292, 700, 92, 130), (742, 712, 88, 124),
                           (330, 884, 120, 52), (706, 892, 112, 50),
                           (300, 470, 66, 92), (736, 486, 62, 86)]:
        soft_ellipse(cx, cy, rx, ry, FLOUR, 0.30)
    for cx, cy, r in [(282, 806, 40), (752, 820, 38), (356, 906, 32),
                      (668, 912, 30), (272, 600, 28), (764, 612, 26)]:
        soft_ellipse(cx, cy, r, r * 0.82, FLOUR, 0.5)
    # airborne flour motes, fixed seed = deterministic
    rng = random.Random(20261214)
    for _ in range(230):
        x = rng.gauss(515, 300)
        y = rng.gauss(600, 300)
        if not (16 < x < 1008 and 16 < y < 1008):
            continue
        r = rng.uniform(1.6, 5.2)
        circle(x, y, r, FLOUR, rng.uniform(0.35, 0.9))
    # a few sparkles of triumph
    for sx, sy, k in [(214, 560, 1.0), (826, 262, 0.8), (664, 96, 0.7),
                      (252, 250, 0.65)]:
        thick_line((sx - 16 * k, sy), (sx + 16 * k, sy), 6, (255, 214, 110), 0.95)
        thick_line((sx, sy - 16 * k), (sx, sy + 16 * k), 6, (255, 214, 110), 0.95)
        circle(sx, sy, 5 * k, (255, 236, 170))


def render():
    background()
    table()
    flour_sack()
    robot()
    board_and_loaf()
    chef_hat()
    hands()
    face()
    mouse()
    steam_and_flour()


# --------------------------------------------------------------------------
# downsample 2048 -> 1024 (2x2 box average) and encode PNG by hand
# --------------------------------------------------------------------------
def downsample():
    src = bytes(canvas)
    out = bytearray(OUT * OUT * 3)
    row = W * 3
    for y in range(OUT):
        base = (2 * y) * row
        obase = y * OUT * 3
        for x in range(OUT):
            i = base + x * 6
            j = i + row
            o = obase + x * 3
            out[o] = (src[i] + src[i + 3] + src[j] + src[j + 3] + 2) >> 2
            out[o + 1] = (src[i + 1] + src[i + 4] + src[j + 1] + src[j + 4] + 2) >> 2
            out[o + 2] = (src[i + 2] + src[i + 5] + src[j + 2] + src[j + 5] + 2) >> 2
    return bytes(out)


def encode_png(rgb):
    stride = OUT * 3
    raw = bytearray()
    for y in range(OUT):
        raw.append(0)  # filter: none
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", OUT, OUT, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def main():
    render()
    png = encode_png(downsample())
    here = os.path.dirname(os.path.abspath(__file__))
    targets = [os.path.join("/output", "entry.png"),
               os.path.join(here, "entry.png")]
    last_err = None
    for path in targets:
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as fh:
                fh.write(png)
            return 0
        except OSError as err:  # /output unavailable -> fall back beside program
            last_err = err
    raise last_err


if __name__ == "__main__":
    raise SystemExit(main())
