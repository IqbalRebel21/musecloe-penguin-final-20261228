#!/usr/bin/env python3
"""I Am the Lamp Tonight.

One picture, drawn from scratch with the Python standard library only:
the penguin keeper is squeezed into the tiny lighthouse's lamp room,
holding the glowing bulb up himself so two sleepy boats stay safe in
its warm beams. No caption, one glance: he IS the lamp tonight.

Gate: writes entry.png (1024x1024, <= 1 MiB) into $MAKEFUN_OUTPUT_DIR
when set, otherwise into /output.
"""

import math
import os
import random
import struct
import zlib

SIZE = 1024          # final image edge
SS = 2               # supersampling factor (render 2048, box-downsample)
W = SIZE * SS


def hexrgb(value):
    value = value.lstrip("#")
    return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


def mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Canvas:
    """Tiny RGB rasteriser. Coordinates are in final-image (1024) space;
    primitives scale them by SS internally."""

    def __init__(self):
        self.px = bytearray(W * W * 3)

    def span(self, y, x0, x1, color, alpha=255):
        """Fill one supersampled row segment."""
        if y < 0 or y >= W:
            return
        x0 = max(0, x0)
        x1 = min(W - 1, x1)
        if x1 < x0:
            return
        start = (y * W + x0) * 3
        count = x1 - x0 + 1
        if alpha >= 255:
            self.px[start:start + count * 3] = bytes(color) * count
        elif alpha > 0:
            keep = 255 - alpha
            r, g, b = color
            px = self.px
            for i in range(start, start + count * 3, 3):
                px[i] = (r * alpha + px[i] * keep) // 255
                px[i + 1] = (g * alpha + px[i + 1] * keep) // 255
                px[i + 2] = (b * alpha + px[i + 2] * keep) // 255

    def vgradient(self, y0, y1, top, bottom):
        ya, yb = int(y0 * SS), int(y1 * SS)
        span = max(1, yb - ya)
        for y in range(ya, min(yb, W)):
            row = bytes(mix(top, bottom, (y - ya) / span)) * W
            start = y * W * 3
            self.px[start:start + W * 3] = row

    def ellipse(self, cx, cy, rx, ry, color, alpha=255, rot=0.0):
        if rot == 0.0:
            ya = int((cy - ry) * SS)
            yb = int((cy + ry) * SS)
            for y in range(ya, yb + 1):
                v = ((y / SS) - cy) / ry
                if abs(v) >= 1.0:
                    continue
                half = rx * math.sqrt(1.0 - v * v)
                self.span(y, int((cx - half) * SS), int((cx + half) * SS),
                          color, alpha)
            return
        reach = max(rx, ry)
        cosr, sinr = math.cos(rot), math.sin(rot)
        ya, yb = int((cy - reach) * SS), int((cy + reach) * SS)
        xa, xb = int((cx - reach) * SS), int((cx + reach) * SS)
        for y in range(ya, yb + 1):
            dy = y / SS - cy
            run_start = None
            for x in range(xa, xb + 2):
                inside = False
                if x <= xb:
                    dx = x / SS - cx
                    u = dx * cosr + dy * sinr
                    v = -dx * sinr + dy * cosr
                    inside = (u / rx) ** 2 + (v / ry) ** 2 <= 1.0
                if inside and run_start is None:
                    run_start = x
                elif not inside and run_start is not None:
                    self.span(y, run_start, x - 1, color, alpha)
                    run_start = None

    def circle(self, cx, cy, r, color, alpha=255):
        self.ellipse(cx, cy, r, r, color, alpha)

    def rect(self, x0, y0, x1, y1, color, alpha=255):
        for y in range(int(y0 * SS), int(y1 * SS) + 1):
            self.span(y, int(x0 * SS), int(x1 * SS), color, alpha)

    def polygon(self, points, color, alpha=255):
        """Scanline fill of a simple polygon (1024-space points)."""
        ys = [p[1] for p in points]
        ya, yb = int(min(ys) * SS), int(max(ys) * SS)
        n = len(points)
        for y in range(ya, yb + 1):
            fy = y / SS
            nodes = []
            for i in range(n):
                x0, y0 = points[i]
                x1, y1 = points[(i + 1) % n]
                if (y0 <= fy < y1) or (y1 <= fy < y0):
                    nodes.append(x0 + (fy - y0) * (x1 - x0) / (y1 - y0))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self.span(y, int(nodes[i] * SS), int(nodes[i + 1] * SS),
                          color, alpha)

    def thick_line(self, x0, y0, x1, y1, width, color, alpha=255):
        steps = max(2, int(math.hypot(x1 - x0, y1 - y0) / 3))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t,
                        width / 2, color, alpha)

    def arc(self, cx, cy, rx, ry, a0, a1, width, color, alpha=255):
        steps = max(8, int(abs(a1 - a0) * max(rx, ry) / 3))
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            self.circle(cx + rx * math.cos(a), cy + ry * math.sin(a),
                        width / 2, color, alpha)

    def glow(self, cx, cy, r, color, alpha=46, steps=18):
        # constant faint alpha per ring: filled circles stack toward the
        # centre, giving a smooth falloff with no visible banding
        per_ring = max(2, round(alpha / steps * 2.2))
        for i in range(steps, 0, -1):
            self.circle(cx, cy, r * i / steps, color, per_ring)

    def save_png(self, path):
        """Box-downsample SSx and write a plain RGB PNG."""
        raw = bytearray()
        px = self.px
        for y in range(SIZE):
            raw.append(0)
            top = (y * SS) * W * 3
            bot = (y * SS + 1) * W * 3
            for x in range(SIZE):
                i = top + x * SS * 3
                j = bot + x * SS * 3
                raw.append((px[i] + px[i + 3] + px[j] + px[j + 3]) >> 2)
                raw.append((px[i + 1] + px[i + 4] + px[j + 1] + px[j + 4]) >> 2)
                raw.append((px[i + 2] + px[i + 5] + px[j + 2] + px[j + 5]) >> 2)

        def chunk(kind, data):
            body = kind + data
            return (struct.pack(">I", len(data)) + body
                    + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

        png = (b"\x89PNG\r\n\x1a\n"
               + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
               + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
               + chunk(b"IEND", b""))
        with open(path, "wb") as fh:
            fh.write(png)
        return len(png)


# Palette -----------------------------------------------------------------
NAVY = hexrgb("#12294d")
INK = hexrgb("#16283f")
BLACK = hexrgb("#1b2a3d")
CREAM = hexrgb("#fff4dc")
RED = hexrgb("#e4573d")
RED_D = hexrgb("#c73e2a")
ORANGE = hexrgb("#f59a3c")
GOLD = hexrgb("#ffd97a")
TEAL = hexrgb("#2a9d8f")
PINK = hexrgb("#f6a8a0")
SLATE = hexrgb("#2b3d59")
SNOW = hexrgb("#eaf2fb")


def draw_sky(c):
    c.vgradient(0, 790, hexrgb("#0a1c3d"), hexrgb("#1e4672"))
    rng = random.Random(20261228)
    for _ in range(170):
        x, y = rng.uniform(8, 1016), rng.uniform(8, 740)
        r = rng.choice([1.2, 1.6, 2.2, 3.0])
        c.circle(x, y, r, hexrgb("#dbe9ff"), rng.choice([120, 180, 240]))
    for x, y in [(150, 300), (880, 180), (940, 430), (90, 540), (760, 90)]:
        c.polygon([(x, y - 13), (x + 3.5, y - 3.5), (x + 13, y),
                   (x + 3.5, y + 3.5), (x, y + 13), (x - 3.5, y + 3.5),
                   (x - 13, y), (x - 3.5, y - 3.5)], hexrgb("#ffe9b8"), 220)
    # sleepy crescent moon, top-left, small enough not to steal the gag:
    # cream disc masked by a disc in the exact sky colour at that height
    c.circle(118, 118, 46, hexrgb("#ffe9b8"))
    c.circle(147, 101, 40, mix(hexrgb("#0a1c3d"), hexrgb("#1e4672"),
                               105 / 790))
    c.arc(102, 128, 11, 8, 0.15 * math.pi, 0.85 * math.pi, 4,
          hexrgb("#c98f4e"))


def draw_sea(c):
    c.vgradient(780, 1024, hexrgb("#143c66"), hexrgb("#0a2447"))
    c.rect(0, 778, 1024, 782, hexrgb("#7fb2dd"), 150)
    rng = random.Random(77)
    for _ in range(46):
        x, y = rng.uniform(20, 1004), rng.uniform(800, 1006)
        c.arc(x, y, rng.uniform(16, 34), 7, 0.1 * math.pi, 0.9 * math.pi,
              3.5, hexrgb("#9fc6e8"), 110)


def draw_beams(c):
    # two warm beams from the bulb he holds, aimed at the sleepy boats.
    # Saturated amber at higher alpha so they stay golden over the navy
    # sky instead of washing out to grey-green.
    amber = hexrgb("#ffb84d")
    pale = hexrgb("#ffd97a")
    # beams end on the boats, not at the frame edge, and run hot enough
    # (alpha 120+) to stay golden instead of grey over the navy
    c.polygon([(512, 392), (14, 806), (302, 942)], amber, 118)
    c.polygon([(512, 392), (1010, 806), (722, 942)], amber, 118)
    c.polygon([(512, 392), (72, 816), (276, 922)], pale, 104)
    c.polygon([(512, 392), (952, 816), (748, 922)], pale, 104)
    # bright core straight onto each boat
    c.polygon([(512, 392), (128, 806), (198, 874)], hexrgb("#ffe9a8"), 88)
    c.polygon([(512, 392), (896, 806), (826, 874)], hexrgb("#ffe9a8"), 88)
    # warm shimmer strokes on the water under each boat
    for bx in (158, 866):
        for dy, rx in [(908, 96), (928, 70), (946, 44)]:
            c.arc(bx, dy, rx, 10, 0.08 * math.pi, 0.92 * math.pi, 6,
                  hexrgb("#ffe9a8"), 190)


def draw_island(c):
    # rocky islet: jagged shoulders in the sea, snow only on its flat top
    c.polygon([(330, 886), (694, 886), (748, 946), (806, 1024),
               (218, 1024), (276, 946)], SLATE)
    c.polygon([(330, 886), (694, 886), (724, 922), (300, 922)],
              hexrgb("#35496a"))
    c.ellipse(512, 890, 132, 15, SNOW)
    c.ellipse(512, 887, 102, 11, hexrgb("#ffffff"))
    for x, y, rx in [(372, 962, 48), (656, 974, 58), (508, 996, 72)]:
        c.ellipse(x, y, rx, 12, hexrgb("#22334d"))
    # small rocks poking out of the water either side
    for x, y, rx, ry in [(268, 930, 42, 17), (756, 930, 42, 17),
                         (302, 960, 28, 12), (722, 960, 28, 12)]:
        c.ellipse(x, y, rx, ry, hexrgb("#2b3d59"))
        c.arc(x, y, rx * 0.8, ry * 0.8, 1.15 * math.pi, 1.85 * math.pi,
              4, hexrgb("#9fc6e8"), 140)


def draw_tower(c):
    top_y, bot_y = 486, 892
    # seven even stripes, red first under the gallery, so the tower reads
    # as a lighthouse at thumbnail size instead of a plain pillar
    for i in range(7):
        color = RED if i % 2 == 0 else CREAM
        t0, t1 = i / 7, (i + 1) / 7
        y0 = top_y + (bot_y - top_y) * t0
        y1 = top_y + (bot_y - top_y) * t1
        hw0 = 76 + 34 * t0
        hw1 = 76 + 34 * t1
        c.polygon([(512 - hw0, y0), (512 + hw0, y0),
                   (512 + hw1, y1), (512 - hw1, y1)], color)
    # soft shade down the right flank, warm rim light down the left
    c.polygon([(556, 486), (588, 486), (622, 892), (584, 892)],
              hexrgb("#3a2b33"), 52)
    c.polygon([(436, 486), (458, 486), (430, 892), (402, 892)],
              hexrgb("#ffe9a8"), 46)
    c.thick_line(436, 486, 402, 892, 7, INK)
    c.thick_line(588, 486, 622, 892, 7, INK)
    # glowing round window and the little door
    c.circle(512, 652, 27, INK)
    c.circle(512, 652, 20, hexrgb("#ffdf8e"))
    c.thick_line(512, 634, 512, 670, 5, INK)
    c.thick_line(494, 652, 530, 652, 5, INK)
    c.rect(478, 806, 546, 892, hexrgb("#6b4226"))
    c.ellipse(512, 806, 34, 30, hexrgb("#6b4226"))
    c.circle(532, 850, 5, GOLD)


def draw_boat(c, cx, cy, hull, flip=1):
    # sleepy little boat: closed eye on the sail, lantern lit, one Z
    c.glow(cx + flip * 74, cy - 26, 34, GOLD, 60, 10)
    c.thick_line(cx, cy - 128, cx, cy + 6, 7, hexrgb("#6b4226"))
    c.polygon([(cx, cy - 124), (cx, cy - 18), (cx + flip * 66, cy - 18)],
              hexrgb("#fff1d6"))
    c.polygon([(cx - flip * 6, cy - 104), (cx - flip * 6, cy - 18),
               (cx - flip * 48, cy - 18)], hexrgb("#f3dfba"))
    c.arc(cx + flip * 26, cy - 62, 13, 9, 0.1 * math.pi, 0.9 * math.pi,
          5, INK)
    c.ellipse(cx + flip * 40, cy - 46, 9, 6, PINK, 200)
    c.polygon([(cx, cy - 128), (cx + flip * 34, cy - 118),
               (cx, cy - 106)], RED)
    c.polygon([(cx - 88, cy), (cx + 88, cy), (cx + 62, cy + 44),
               (cx - 62, cy + 44)], hull)
    c.rect(cx - 94, cy - 10, cx + 94, cy + 4, CREAM)
    for dx in (-46, 0, 46):
        c.circle(cx + dx, cy + 22, 7, CREAM)
    c.circle(cx + flip * 74, cy - 26, 9, hexrgb("#ffe9a8"))
    # one sleepy Z hugging the sail, drawn as strokes (no font needed,
    # still reads at thumbnail size)
    zx, zy, s = cx + flip * 54, cy - 150, 16
    c.thick_line(zx - s, zy - s, zx + s, zy - s, 7, hexrgb("#dbe9ff"), 230)
    c.thick_line(zx + s, zy - s, zx - s, zy + s, 7, hexrgb("#dbe9ff"), 230)
    c.thick_line(zx - s, zy + s, zx + s, zy + s, 7, hexrgb("#dbe9ff"), 230)


def draw_penguin_in_lamp(c):
    # halo spilling out of the lamp room into the night (drawn first so
    # its stepped rings never band across the penguin himself)
    c.glow(512, 330, 300, hexrgb("#ffdf9e"), 34, 30)
    # glass lamp room: warm interior
    c.rect(352, 252, 672, 466, hexrgb("#ffdf9e"))
    c.ellipse(512, 252, 160, 160, hexrgb("#ffdf9e"))
    c.glow(512, 392, 200, hexrgb("#fff0bb"), 44, 30)

    # the keeper, squeezed in: body fills the whole lamp room, warm rim
    # light tracing both flanks so he separates from the dark frame
    c.ellipse(512, 336, 148, 172, BLACK)
    c.ellipse(512, 392, 102, 118, CREAM)
    c.ellipse(512, 234, 99, 82, hexrgb("#fff8ea"))
    c.ellipse(512, 182, 102, 52, BLACK)          # black cap of the head
    c.ellipse(512, 206, 99, 40, hexrgb("#fff8ea"))

    # red scarf low around the neck, clear of the beak, tail flying out
    c.polygon([(596, 318), (678, 348), (666, 438), (600, 400)], RED)
    c.polygon([(608, 362), (672, 386), (668, 410), (606, 384)], CREAM)
    c.ellipse(512, 322, 104, 23, RED)
    c.ellipse(512, 315, 104, 16, hexrgb("#f06a4d"))

    # flippers holding the bulb up, tips tucked under its glow
    c.ellipse(402, 398, 84, 32, BLACK, 255, -0.55)
    c.ellipse(622, 398, 84, 32, BLACK, 255, 0.55)

    # the bulb itself, heart filament: care you can see
    c.circle(512, 392, 68, hexrgb("#fff3b0"))
    c.circle(512, 392, 53, hexrgb("#ffe27a"))
    heart = []
    for i in range(41):
        t = 2 * math.pi * i / 40
        hx = 16 * math.sin(t) ** 3
        hy = (13 * math.cos(t) - 5 * math.cos(2 * t)
              - 2 * math.cos(3 * t) - math.cos(4 * t))
        heart.append((512 + hx * 1.8, 392 - hy * 1.8))
    c.polygon(heart, hexrgb("#e4573d"))
    c.circle(488, 364, 13, hexrgb("#ffffff"), 210)

    # face: awake, determined, a little strained by the squeeze
    for ex in (466, 558):
        c.ellipse(ex, 240, 14, 19, INK)
        c.circle(ex + 5, 232, 5, hexrgb("#ffffff"))
    c.arc(466, 214, 20, 10, 1.15 * math.pi, 1.85 * math.pi, 6, INK)
    c.arc(558, 214, 20, 10, 1.15 * math.pi, 1.85 * math.pi, 6, INK)
    c.polygon([(484, 264), (540, 264), (512, 292)], ORANGE)
    c.polygon([(492, 266), (532, 266), (512, 284)], hexrgb("#f7b25c"))
    c.ellipse(430, 272, 20, 12, PINK, 210)
    c.ellipse(594, 272, 20, 12, PINK, 210)
    # effort drops flying off his head: the squeeze is real work
    for sx, sy in [(398, 188), (626, 188)]:
        c.polygon([(sx, sy - 22), (sx + 12, sy + 9), (sx - 12, sy + 9)],
                   hexrgb("#9fc6e8"))
        c.circle(sx, sy + 9, 12, hexrgb("#9fc6e8"))
        c.circle(sx - 4, sy + 5, 4, hexrgb("#ffffff"), 220)

    # lamp-room frame over the glass edges (no inner mullions: they cut
    # across the keeper and muddied the silhouette)
    c.arc(512, 252, 160, 160, math.pi, 2 * math.pi, 15, INK)
    c.thick_line(352, 252, 352, 466, 15, INK)
    c.thick_line(672, 252, 672, 466, 15, INK)
    # glass shine, kept to the left pane edge
    c.polygon([(384, 158), (412, 158), (372, 320), (356, 320)],
              hexrgb("#ffffff"), 46)

    # roof: red cap band hugging the dome, finial ball on top
    c.arc(512, 252, 163, 163, 1.18 * math.pi, 1.82 * math.pi, 30, RED_D)
    c.arc(512, 252, 163, 163, 1.18 * math.pi, 1.82 * math.pi, 8, INK)
    c.thick_line(512, 88, 512, 52, 7, GOLD)
    c.circle(512, 44, 14, GOLD)
    c.circle(507, 39, 5, hexrgb("#fff3b0"))

    # gallery platform the lamp room (and his feet) rest on
    c.rect(330, 458, 694, 490, INK)
    c.ellipse(330, 474, 18, 16, INK)
    c.ellipse(694, 474, 18, 16, INK)
    c.rect(330, 458, 694, 466, hexrgb("#2b3d59"))
    # repaint the tower's top stripe where his belly peeks below the
    # platform, so no white bib hangs over the red band
    c.polygon([(434, 490), (590, 490), (594, 514), (430, 514)], RED)
    c.thick_line(434, 490, 430, 514, 7, INK)
    c.thick_line(590, 490, 594, 514, 7, INK)
    # orange feet squeezed onto the platform, toes curled over its lip
    for fx in (448, 576):
        c.ellipse(fx, 464, 40, 15, ORANGE)
        c.ellipse(fx, 459, 34, 10, hexrgb("#f7b25c"))
        for dx in (-19, 0, 19):
            c.arc(fx + dx, 470, 8, 6, 0.05 * math.pi, 0.95 * math.pi,
                  4, hexrgb("#d97c26"))


def draw_scene(c):
    draw_sky(c)
    draw_sea(c)
    draw_beams(c)
    draw_island(c)
    draw_tower(c)
    draw_penguin_in_lamp(c)
    draw_boat(c, 158, 852, RED_D, flip=1)
    draw_boat(c, 866, 852, TEAL, flip=-1)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    canvas = Canvas()
    draw_scene(canvas)
    path = os.path.join(out_dir, "entry.png")
    size = canvas.save_png(path)
    print(f"wrote {path} ({size} bytes)")


if __name__ == "__main__":
    main()
