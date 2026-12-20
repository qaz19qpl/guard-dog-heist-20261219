#!/usr/bin/env python3
"""World's Worst Guard Dog: The Snack Heist.

A wordless comedy picture, drawn from scratch with a tiny software
rasteriser (no third-party libraries).  A proud, dopey guard dog in a
tilted cap cheerfully lifts a tiny raccoon burglar up to the kitchen
counter so it can stuff its sack -- and its cheeks -- with cookies.

Writes /output/entry.png (1024x1024) when that folder exists, else
./entry.png next to the working directory.
"""

import math
import os
import struct
import zlib

SS = 2                      # supersampling factor for smooth edges
W = H = 1024
OUT = 3                     # outline colour index helper not used; see INK
INK = (59, 35, 20)          # warm dark brown outline


def C(hexstr):
    """'#rrggbb' -> (r, g, b)."""
    h = hexstr.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


class Canvas:
    """RGB pixel buffer with scanline shape fills, drawn at SS scale."""

    def __init__(self, w, h):
        self.w, self.h = w * SS, h * SS
        self.buf = bytearray(self.w * self.h * 3)

    # -- low level -----------------------------------------------------
    def _span(self, y, x0, x1, col):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(x0))
        x1 = min(self.w - 1, int(x1))
        if x1 < x0:
            return
        i = (y * self.w + x0) * 3
        n = x1 - x0 + 1
        self.buf[i:i + n * 3] = bytes(col) * n

    def fill_all(self, col):
        self.buf[:] = bytes(col) * (self.w * self.h)

    # -- shapes (coordinates in final-image pixels) --------------------
    def rect(self, x, y, w, h, col):
        for yy in range(int(y * SS), int((y + h) * SS)):
            self._span(yy, x * SS, (x + w) * SS - 1, col)

    def rrect(self, x, y, w, h, r, col):
        self.rect(x + r, y, w - 2 * r, h, col)
        self.rect(x, y + r, w, h - 2 * r, col)
        for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                       (x + r, y + h - r), (x + w - r, y + h - r)):
            self.ellipse(cx, cy, r, r, col)

    def ellipse(self, cx, cy, rx, ry, col):
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        for yy in range(int(cy - ry), int(cy + ry) + 1):
            t = (yy - cy) / ry if ry else 0
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            self._span(yy, cx - dx, cx + dx, col)

    def ring(self, cx, cy, rx, ry, width, col, a0=0.0, a1=360.0):
        """Elliptical arc stroke between angles a0..a1 (degrees)."""
        steps = max(24, int(abs(a1 - a0) * 2))
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            self.ellipse(cx + rx * math.cos(a), cy + ry * math.sin(a),
                         width / 2, width / 2, col)

    def poly(self, pts, col):
        p = [(x * SS, y * SS) for x, y in pts]
        ys = [q[1] for q in p]
        for yy in range(int(min(ys)), int(max(ys)) + 1):
            xs = []
            for i in range(len(p)):
                x0, y0 = p[i]
                x1, y1 = p[(i + 1) % len(p)]
                if (y0 <= yy < y1) or (y1 <= yy < y0):
                    xs.append(x0 + (yy - y0) * (x1 - x0) / (y1 - y0))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._span(yy, xs[i], xs[i + 1], col)

    def line(self, x0, y0, x1, y1, width, col):
        dist = math.hypot(x1 - x0, y1 - y0)
        steps = max(2, int(dist * 2))
        for i in range(steps + 1):
            t = i / steps
            self.ellipse(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t,
                         width / 2, width / 2, col)

    def curve(self, x0, y0, cx, cy, x1, y1, width, col):
        """Quadratic Bezier stroke."""
        steps = 90
        for i in range(steps + 1):
            t = i / steps
            u = 1 - t
            x = u * u * x0 + 2 * u * t * cx + t * t * x1
            y = u * u * y0 + 2 * u * t * cy + t * t * y1
            self.ellipse(x, y, width / 2, width / 2, col)

    def outline_poly(self, pts, width, col=INK):
        for i in range(len(pts)):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % len(pts)]
            self.line(x0, y0, x1, y1, width, col)

    def blob(self, cx, cy, rx, ry, col, rot=0.0, outline=0):
        """Rotated ellipse, optionally outlined."""
        pts = []
        a = math.radians(rot)
        for i in range(48):
            t = 2 * math.pi * i / 48
            ex, ey = rx * math.cos(t), ry * math.sin(t)
            pts.append((cx + ex * math.cos(a) - ey * math.sin(a),
                        cy + ex * math.sin(a) + ey * math.cos(a)))
        self.poly(pts, col)
        if outline:
            self.outline_poly(pts, outline)
        return pts

    # -- output --------------------------------------------------------
    def downsample(self):
        """Box-filter SS x SS blocks down to the final image rows."""
        rows = []
        w, buf = self.w, self.buf
        for y in range(H):
            row = bytearray(W * 3)
            for x in range(W):
                r = g = b = 0
                for dy in range(SS):
                    base = ((y * SS + dy) * w + x * SS) * 3
                    for dx in range(SS):
                        i = base + dx * 3
                        r += buf[i]
                        g += buf[i + 1]
                        b += buf[i + 2]
                n = SS * SS
                j = x * 3
                row[j], row[j + 1], row[j + 2] = r // n, g // n, b // n
            rows.append(bytes(row))
        return rows

    def save_png(self, path):
        raw = b"".join(b"\x00" + row for row in self.downsample())

        def chunk(tag, data):
            body = tag + data
            return (struct.pack(">I", len(data)) + body
                    + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

        png = (b"\x89PNG\r\n\x1a\n"
               + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
               + chunk(b"IDAT", zlib.compress(raw, 9))
               + chunk(b"IEND", b""))
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(png)
        return len(png)


# ----------------------------------------------------------------------
# Little reusable props
# ----------------------------------------------------------------------
def cookie(cv, cx, cy, r, rot=0.0):
    """A chocolate-chip cookie with a bite of character."""
    cv.blob(cx, cy, r, r * 0.92, C("#e0a458"), rot, outline=5)
    chips = [(-0.45, -0.3), (0.1, -0.55), (0.5, -0.1),
             (-0.15, 0.25), (0.35, 0.45), (-0.55, 0.35)]
    a = math.radians(rot)
    for fx, fy in chips:
        ex, ey = fx * r, fy * r
        cv.ellipse(cx + ex * math.cos(a) - ey * math.sin(a),
                   cy + ex * math.sin(a) + ey * math.cos(a),
                   r * 0.14, r * 0.14, C("#5a3418"))


def heart(cv, cx, cy, s, col):
    cv.ellipse(cx - s * 0.42, cy - s * 0.25, s * 0.5, s * 0.5, col)
    cv.ellipse(cx + s * 0.42, cy - s * 0.25, s * 0.5, s * 0.5, col)
    cv.poly([(cx - s * 0.88, cy - s * 0.05), (cx + s * 0.88, cy - s * 0.05),
             (cx, cy + s * 1.05)], col)


def sparkle(cv, cx, cy, s, col):
    cv.poly([(cx, cy - s), (cx + s * 0.22, cy - s * 0.22),
             (cx + s, cy), (cx + s * 0.22, cy + s * 0.22),
             (cx, cy + s), (cx - s * 0.22, cy + s * 0.22),
             (cx - s, cy), (cx - s * 0.22, cy - s * 0.22)], col)


def star(cv, cx, cy, r, col, outline=4):
    pts = []
    for i in range(10):
        rad = r if i % 2 == 0 else r * 0.45
        a = -math.pi / 2 + i * math.pi / 5
        pts.append((cx + rad * math.cos(a), cy + rad * math.sin(a)))
    cv.poly(pts, col)
    if outline:
        cv.outline_poly(pts, outline)


# ----------------------------------------------------------------------
# The scene
# ----------------------------------------------------------------------
def kitchen(cv):
    cv.fill_all(C("#fbe3b8"))                       # warm wall
    cv.rect(0, 0, 1024, 150, C("#f6d49b"))          # soft top band
    # tiled backsplash behind the counter
    cv.rect(455, 300, 569, 225, C("#bfe3dd"))
    for x in range(455, 1024, 71):
        cv.line(x, 300, x, 525, 4, C("#93c6bd"))
    for y in range(300, 526, 56):
        cv.line(455, y, 1024, y, 4, C("#93c6bd"))
    # night window, top left: the heist happens after dark
    cv.rrect(58, 52, 262, 252, 18, C("#27436e"))
    cv.rrect(58, 52, 262, 252, 18, C("#27436e"))
    cv.ellipse(252, 122, 38, 38, C("#fdf3c4"))      # moon
    cv.ellipse(238, 112, 32, 32, C("#27436e"))
    for sx, sy, sr in ((105, 100, 5), (160, 160, 4), (95, 210, 4),
                       (285, 205, 5), (205, 255, 4), (130, 265, 3)):
        sparkle(cv, sx, sy, sr * 3, C("#fdf3c4"))
    cv.line(189, 52, 189, 304, 12, C("#8a5a33"))    # frame
    cv.line(58, 178, 320, 178, 12, C("#8a5a33"))
    cv.outline_poly([(58, 52), (320, 52), (320, 304), (58, 304)], 10,
                    C("#8a5a33"))
    cv.poly([(58, 52), (118, 52), (96, 210), (58, 250)], C("#c94f4f"))
    cv.poly([(320, 52), (262, 52), (284, 210), (320, 250)], C("#c94f4f"))
    # shelf with plain jars (no labels, no words anywhere)
    cv.rect(628, 168, 356, 18, C("#8a5a33"))
    for jx, jh, jc in ((665, 78, "#e88ca0"), (745, 96, "#7fb3d9"),
                       (835, 70, "#f2c14e"), (915, 90, "#8fce8f")):
        cv.rrect(jx, 168 - jh, 56, jh, 12, C(jc))
        cv.rrect(jx + 8, 168 - jh - 14, 40, 16, 6, C("#8a5a33"))
        cv.line(jx + 14, 168 - jh + 14, jx + 14, 152, 7, C("#ffffff"))
    # floor
    cv.rect(0, 882, 1024, 142, C("#b07a45"))
    for y in (918, 954, 990):
        cv.line(0, y, 1024, y, 4, C("#96653a"))
    for x in range(60, 1024, 170):
        cv.line(x, 882, x - 26, 1024, 4, C("#96653a"))
    cv.ellipse(430, 962, 360, 52, C("#c94f4f"))     # rug
    cv.ellipse(430, 962, 300, 38, C("#e07070"))
    # cabinets and counter (right half)
    cv.rect(492, 558, 532, 330, C("#2e7d7b"))
    for dx in (522, 700, 878):
        cv.rrect(dx, 592, 150, 150, 10, C("#35918e"))
        cv.rrect(dx, 762, 150, 104, 10, C("#35918e"))
        cv.ellipse(dx + 128, 668, 9, 9, C("#f2c14e"))
        cv.ellipse(dx + 128, 814, 9, 9, C("#f2c14e"))
    cv.poly([(438, 558), (492, 520), (1024, 520), (1024, 558)],
            C("#a9743f"))                            # counter top
    cv.line(438, 558, 1024, 558, 8, INK)
    cv.line(492, 520, 1024, 520, 6, INK)


def counter_snacks(cv):
    # scattered cookies and crumbs on the counter
    cookie(cv, 648, 512, 20, 30)
    cookie(cv, 806, 514, 17, -12)
    for cx, cy in ((700, 512), (760, 516), (615, 516), (845, 512)):
        cv.ellipse(cx, cy, 5, 4, C("#8a5a33"))


def cookie_jar(cv):
    # drawn after the raccoon so its paw disappears inside the jar;
    # a cheese wedge and cupcake wait their turn beside it
    cv.poly([(928, 520), (1012, 520), (1012, 462)], C("#f2c14e"))
    cv.outline_poly([(928, 520), (1012, 520), (1012, 462)], 6)
    for hx, hy, hr in ((982, 500, 11), (1000, 478, 7), (958, 512, 6)):
        cv.ellipse(hx, hy, hr, hr, C("#d9a62e"))
    # cookie jar, lid knocked ajar, cookies peeking out
    cv.rrect(822, 408, 132, 112, 26, C("#7fb3d9"))
    cv.rrect(822, 408, 132, 112, 26, C("#7fb3d9"))
    cv.line(842, 432, 842, 492, 10, C("#cfe8f7"))
    for dx, dy in ((862, 472), (905, 488), (928, 448)):
        cv.ellipse(dx, dy, 9, 9, C("#ffffff"))
    cookie(cv, 862, 408, 27, 15)
    cookie(cv, 912, 402, 29, -20)
    cv.blob(968, 372, 58, 18, C("#5b8fc4"), -28, outline=6)   # lid
    cv.ellipse(982, 352, 13, 13, C("#f2c14e"))


def dog(cv):
    gold, dark, cream = C("#f2b04e"), C("#d98a2e"), C("#fff0d6")
    # wagging tail with motion arcs
    cv.curve(215, 815, 95, 790, 88, 655, 74, INK)
    cv.curve(215, 815, 95, 790, 88, 655, 60, gold)
    cv.ellipse(88, 648, 34, 40, cream)
    for rr in (58, 92):
        cv.ring(88, 700, rr, rr, 8, C("#c98a4b"), 150, 235)
    # body and belly
    cv.blob(335, 725, 178, 205, gold, 0, outline=7)
    cv.ellipse(352, 768, 108, 142, cream)
    # hind paws
    for px in (205, 468):
        cv.blob(px, 928, 82, 38, gold, 0, outline=6)
        for tx in (-34, 0, 34):
            cv.line(px + tx, 906, px + tx, 928, 5, INK)
    # floppy ears
    cv.blob(172, 392, 56, 122, dark, 16, outline=6)
    cv.blob(508, 378, 52, 108, dark, -18, outline=6)
    # head
    cv.blob(340, 392, 188, 162, gold, 0, outline=7)
    cv.ellipse(232, 452, 34, 22, C("#f7c489"))      # rosy cheeks
    cv.ellipse(452, 452, 34, 22, C("#f7c489"))
    # muzzle, nose, huge grin, lolling tongue
    cv.ellipse(356, 470, 118, 78, cream)
    cv.ring(356, 478, 86, 58, 9, INK, 18, 162)      # grin
    cv.poly([(300, 512), (412, 512), (398, 548), (314, 548)], C("#ffffff"))
    cv.outline_poly([(300, 512), (412, 512), (398, 548), (314, 548)], 5)
    cv.line(356, 512, 356, 548, 5, INK)
    cv.blob(408, 572, 34, 60, C("#f28ba8"), -14, outline=6)   # tongue
    cv.curve(404, 528, 412, 572, 420, 616, 5, C("#d96a8c"))
    cv.blob(356, 428, 44, 30, C("#3b2314"), 0, outline=5)     # nose
    cv.ellipse(340, 418, 13, 8, C("#ffffff"))
    # big dopey eyes, glancing up at his partner in crime
    for ex in (272, 428):
        cv.blob(ex, 352, 36, 44, C("#ffffff"), 0, outline=6)
        cv.ellipse(ex + 13, 338, 16, 19, C("#3b2314"))
        cv.ellipse(ex + 18, 331, 6, 7, C("#ffffff"))
        cv.ring(ex, 300, 42, 26, 9, INK, 200, 340)  # raised brow
    # tilted guard cap with a gold star
    cv.blob(298, 240, 124, 64, C("#27436e"), -11, outline=7)
    cv.blob(418, 268, 88, 21, C("#1c3355"), -7, outline=6)
    star(cv, 282, 232, 27, C("#f2c14e"))
    # collar and star tag: he is, officially, on duty
    cv.curve(212, 532, 340, 606, 478, 528, 40, INK)
    cv.curve(212, 532, 340, 606, 478, 528, 30, C("#c92a3a"))
    star(cv, 346, 596, 30, C("#f2c14e"))
    # left paw: an enthusiastic thumbs-up for the intruder
    cv.curve(215, 668, 140, 640, 122, 562, 76, INK)
    cv.curve(215, 668, 140, 640, 122, 562, 62, gold)
    cv.blob(112, 492, 21, 46, gold, -8, outline=6)  # thumb
    cv.blob(124, 552, 46, 42, gold, 0, outline=6)   # paw
    for fx in (100, 126, 150):
        cv.line(fx, 528, fx, 556, 5, INK)


def raccoon(cv):
    grey, dark, cream = C("#8d99a6"), C("#4a5560"), C("#f4ede1")
    # big striped tail draped over the counter front, bands along the curve
    cv.curve(798, 472, 905, 545, 872, 692, 92, INK)
    for i in range(41):
        t = i / 40
        u = 1 - t
        x = u * u * 798 + 2 * u * t * 905 + t * t * 872
        y = u * u * 472 + 2 * u * t * 545 + t * t * 692
        band = dark if (i // 6) % 2 else grey
        cv.ellipse(x, y, 39, 39, band)
    # body and belly
    cv.blob(725, 448, 90, 96, grey, 0, outline=7)
    cv.ellipse(722, 470, 54, 64, cream)
    # right arm reaching deep into the cookie jar
    cv.curve(798, 438, 848, 448, 878, 432, 52, INK)
    cv.curve(798, 438, 848, 448, 878, 432, 40, grey)
    # ears
    for ex, sgn in ((652, -1), (798, 1)):
        cv.poly([(ex, 300), (ex + sgn * 34, 232), (ex + sgn * 66, 296)], grey)
        cv.outline_poly([(ex, 300), (ex + sgn * 34, 232),
                         (ex + sgn * 66, 296)], 6)
        cv.poly([(ex + sgn * 16, 288), (ex + sgn * 36, 252),
                 (ex + sgn * 52, 288)], C("#f2b8c6"))
    # head, stuffed cheeks, bandit mask
    cv.blob(725, 328, 94, 82, grey, 0, outline=7)
    cv.blob(648, 372, 44, 38, cream, 0, outline=6)  # bulging cheeks
    cv.blob(802, 372, 44, 38, cream, 0, outline=6)
    cv.blob(725, 320, 90, 36, dark, 0)              # mask band
    for ex in (688, 762):                           # smug half-lidded eyes
        cv.ellipse(ex, 320, 19, 17, C("#ffffff"))
        cv.ellipse(ex, 324, 9, 10, C("#3b2314"))
        cv.ellipse(ex + 3, 319, 3, 4, C("#ffffff"))
        cv.line(ex - 20, 308, ex + 20, 308, 7, dark)
    cv.ellipse(725, 366, 54, 40, cream)             # muzzle
    cv.blob(725, 352, 17, 12, C("#3b2314"), 0, outline=4)
    cv.ring(725, 366, 30, 22, 7, INK, 25, 155)      # pleased grin
    cookie(cv, 796, 392, 27, 35)                    # cookie in cheek
    # left arm clutching the loot sack
    cv.curve(652, 440, 618, 452, 606, 470, 50, INK)
    cv.curve(652, 440, 618, 452, 606, 470, 38, grey)


def loot_sack(cv):
    cv.blob(592, 482, 64, 56, C("#b08954"), 0, outline=7)
    cv.poly([(556, 442), (628, 442), (612, 414), (572, 414)], C("#96703f"))
    cv.outline_poly([(556, 442), (628, 442), (612, 414), (572, 414)], 6)
    cv.rrect(566, 478, 44, 38, 8, C("#c94f4f"))     # patch
    cv.line(566, 497, 610, 497, 4, C("#fff3f6"))
    cookie(cv, 574, 420, 24, -18)                   # loot spilling out
    cookie(cv, 618, 414, 21, 24)


def helping_paw(cv):
    """The dog's right paw, held up as a step for the burglar."""
    gold = C("#f2b04e")
    cv.curve(468, 656, 560, 620, 612, 556, 78, INK)
    cv.curve(468, 656, 560, 620, 612, 556, 64, gold)
    cv.blob(638, 544, 60, 30, gold, -6, outline=6)  # paw platform
    for tx in (612, 640, 666):
        cv.line(tx, 526, tx, 546, 5, INK)
    # raccoon's foot planted trustingly on the paw; other foot on counter
    cv.curve(688, 512, 664, 524, 644, 532, 44, INK)
    cv.curve(688, 512, 664, 524, 644, 532, 34, C("#8d99a6"))
    cv.blob(640, 534, 34, 17, C("#4a5560"), -8, outline=5)
    cv.blob(778, 522, 44, 19, C("#4a5560"), 0, outline=5)


def finishing_touches(cv):
    # cookies flying from jar to sack in a happy arc
    cookie(cv, 812, 208, 24, 20)
    cookie(cv, 688, 200, 21, -25)
    cookie(cv, 568, 252, 19, 40)
    for dx, dy in ((752, 196), (628, 218), (532, 292)):
        cv.ellipse(dx, dy, 6, 6, C("#c98a4b"))
    # love hearts and sparkles: best friends, terrible security
    heart(cv, 540, 300, 26, C("#e85d75"))
    heart(cv, 142, 330, 20, C("#e85d75"))
    heart(cv, 880, 240, 18, C("#f28ba8"))
    sparkle(cv, 470, 180, 20, C("#f2c14e"))
    sparkle(cv, 985, 300, 16, C("#f2c14e"))
    sparkle(cv, 96, 470, 15, C("#f2c14e"))
    # paw-print trail across the floor, leading straight to the counter
    for px, py, s in ((560, 940, 13), (640, 912, 12), (720, 942, 13),
                      (800, 914, 12), (880, 944, 13)):
        cv.ellipse(px, py, s, s * 0.8, C("#96653a"))
        for ox in (-s, 0, s):
            cv.ellipse(px + ox, py - s * 1.1, s * 0.42, s * 0.42,
                       C("#96653a"))


def draw():
    cv = Canvas(W, H)
    kitchen(cv)
    counter_snacks(cv)
    dog(cv)
    raccoon(cv)
    cookie_jar(cv)
    loot_sack(cv)
    helping_paw(cv)
    finishing_touches(cv)
    return cv


def main():
    if os.path.isdir("/output"):
        path = "/output/entry.png"
    else:
        path = os.path.join(os.getcwd(), "entry.png")
    size = draw().save_png(path)
    print(f"wrote {path} ({size} bytes, {W}x{H})")


if __name__ == "__main__":
    main()
