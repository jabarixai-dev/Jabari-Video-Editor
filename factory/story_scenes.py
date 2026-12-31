"""Backgrounds for the robot story videos (make_story.py). Everything is drawn by code, no stock footage.

Design canvas is the one make_robots uses for horizontal video: 1654 x 1130, the robots' feet at y = 880..940.
Each scene returns the picture (float32 H x W x 3) for a time t, a scroll distance (so walking feels real) and
its own progress u (0..1) through the scene (used for the sunrise).
"""
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W, H = 1654, 1130
SCENES = {}
COMPACT = False      # podcast scene with a big topic board: set by make_story before rendering


def grad(stops, h=H, w=W):
    """Vertical gradient. stops = [(y_fraction, (r,g,b)), ...]"""
    ys = np.linspace(0, 1, h, dtype=np.float32)
    out = np.zeros((h, 3), np.float32)
    for c in range(3):
        out[:, c] = np.interp(ys, [s[0] for s in stops], [s[1][c] for s in stops])
    return np.repeat(out[:, None, :], w, axis=1)


def rgba(im):
    return np.asarray(im, np.float32)


def over(fr, layer, dx=0, dy=0):
    """Alpha-composite an RGBA float layer (any width) onto fr at an x offset (wraps if the layer is wider)."""
    lh, lw = layer.shape[:2]
    x0 = int(dx) % lw if lw > W else 0
    if lw >= W:
        part = layer[:, x0:x0 + W] if x0 + W <= lw else np.concatenate([layer[:, x0:], layer[:, :x0 + W - lw]], axis=1)
    else:
        part = layer
    ph = min(part.shape[0], H - dy)
    a = part[:ph, :, 3:4] / 255.0
    fr[dy:dy + ph, :part.shape[1]] = fr[dy:dy + ph, :part.shape[1]] * (1 - a) + part[:ph, :, :3] * a


def blur_glow(fr, cx, cy, rad, col, k):
    x0, x1 = max(int(cx - rad), 0), min(int(cx + rad), W)
    y0, y1 = max(int(cy - rad), 0), min(int(cy + rad), H)
    if x0 >= x1 or y0 >= y1 or k <= 0.003:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    g = np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (rad * rad * 0.16)) * k
    fr[y0:y1, x0:x1] += g[..., None] * np.array(col, np.float32)[None, None, :]


def skyline(seed, col, y_range, win_prob, width, windows=True):
    r = np.random.RandomState(seed)
    im = Image.new("RGBA", (width, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    x = -20
    while x < width:
        bw = r.randint(70, 160)
        top = r.randint(*y_range)
        d.rectangle([x, top, x + bw, H], fill=col + (255,))
        if r.rand() < 0.3:
            ax = x + bw // 2
            d.line([ax, top - r.randint(30, 80), ax, top], fill=col + (255,), width=3)
        if windows:
            for wy in range(top + 14, 880, 24):
                for wx in range(x + 8, x + bw - 10, 20):
                    if r.rand() < win_prob:
                        c = [(255, 214, 120), (255, 150, 190), (130, 225, 255), (255, 240, 200)][r.randint(0, 4)]
                        d.rectangle([wx, wy, wx + 8, wy + 11], fill=c + (int(120 + 100 * r.rand()),))
        x += bw + r.randint(-6, 8)
    return rgba(im)


def hills(seed, col, base, amp, width, step=12, snow=False):
    r = np.random.RandomState(seed)
    im = Image.new("RGBA", (width, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    ph = [r.uniform(0, 6.28) for _ in range(4)]
    pts = []
    for x in range(0, width + step, step):
        y = base - amp * (0.55 * math.sin(x * 0.0035 + ph[0]) + 0.3 * math.sin(x * 0.011 + ph[1]) + 0.15 * math.sin(x * 0.027 + ph[2]))
        pts.append((x, y))
    d.polygon(pts + [(width, H), (0, H)], fill=col + (255,))
    return rgba(im), pts


def peaks(seed, col, snow_col, base, hmin, hmax, width):
    r = np.random.RandomState(seed)
    im = Image.new("RGBA", (width, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    x = -80
    while x < width:
        pw = r.randint(260, 520)
        ph = r.randint(hmin, hmax)
        cx = x + pw // 2
        d.polygon([(x, base), (cx, base - ph), (x + pw, base)], fill=col + (255,))
        if snow_col:
            k = 0.28
            d.polygon([(cx, base - ph), (cx - pw * k / 1, base - ph + ph * k * 1.0), (cx - pw * k * 0.35, base - ph + ph * k * 0.8),
                       (cx, base - ph + ph * k * 1.15), (cx + pw * k * 0.4, base - ph + ph * k * 0.85), (cx + pw * k, base - ph + ph * k)], fill=snow_col + (255,))
        x += int(pw * 0.62)
    d.rectangle([0, base - 2, width, H], fill=col + (255,))
    return rgba(im)


def clouds(seed, width, ytop, ybot, col=(255, 255, 255), a=160):
    r = np.random.RandomState(seed)
    im = Image.new("RGBA", (width, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for _ in range(14):
        cx, cy = r.randint(0, width), r.randint(ytop, ybot)
        for _k in range(6):
            rx, ry = r.randint(50, 110), r.randint(22, 42)
            ox = r.randint(-90, 90)
            for wrap in (-width, 0, width):
                d.ellipse([cx + ox - rx + wrap, cy - ry, cx + ox + rx + wrap, cy + ry], fill=col + (a,))
    return rgba(im.filter(ImageFilter.GaussianBlur(8)))


def trees(seed, width, base_y, hmin, hmax, dark, light, spacing=(60, 150)):
    r = np.random.RandomState(seed)
    im = Image.new("RGBA", (width, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    x = 20
    while x < width:
        h = r.randint(hmin, hmax)
        tw = h // 3
        d.rectangle([x - 4, base_y - h * 0.2, x + 4, base_y], fill=(70, 46, 36, 255))
        for i in range(3):
            y1 = base_y - h * (0.18 + 0.27 * i)
            d.polygon([(x - tw * (1 - i * 0.22), y1), (x + tw * (1 - i * 0.22), y1), (x, y1 - h * 0.36)], fill=(dark if i % 2 == 0 else light) + (255,))
        x += r.randint(*spacing)
    return rgba(im)


# ============================================================================== scenes
class Scene:
    name = ""
    floor = 880            # y where the robots' feet are
    slope = 0.0
    dark = 1.0

    def ground_y(self, x):
        return self.floor

    def draw(self, t, scroll, u):
        raise NotImplementedError


class Night(Scene):
    name, floor = "night", 880

    def __init__(self):
        self.sky = grad([(0, (14, 6, 44)), (0.5, (66, 28, 112)), (0.78, (205, 84, 160)), (1, (205, 84, 160))])
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        mx, my, mr_ = 1340, 360, 64
        d.ellipse([mx - mr_, my - mr_, mx + mr_, my + mr_], fill=(250, 240, 255, 255))
        for cx, cy, cr in ((-20, -14, 14), (18, 10, 18), (-8, 30, 9), (28, -26, 8)):
            d.ellipse([mx + cx - cr, my + cy - cr, mx + cx + cr, my + cy + cr], fill=(222, 210, 240, 255))
        self.moon = rgba(im)
        r = np.random.RandomState(4)
        self.stars = [(r.randint(0, W), r.randint(210, 640), r.uniform(0.4, 1), r.uniform(0, 6.28)) for _ in range(110)]
        self.far = skyline(3, (96, 58, 150), (520, 700), 0.05, W * 2)
        self.mid = skyline(11, (44, 22, 84), (620, 800), 0.2, W * 2)
        fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        fd = ImageDraw.Draw(fg)
        fd.rectangle([0, 856, W, H], fill=(52, 30, 88, 255))
        fd.rectangle([0, 850, W, 862], fill=(92, 56, 138, 255))
        for x in range(0, W, 120):
            fd.rectangle([x, 862, x + 3, H], fill=(44, 24, 76, 255))
        self.fg = rgba(fg)

    def draw(self, t, scroll, u):
        fr = self.sky.copy()
        over(fr, self.moon)
        blur_glow(fr, 1340, 360, 260, (120, 90, 190), 0.5)
        for sx, sy, br, ph in self.stars:
            v = 120 + 135 * br * (0.55 + 0.45 * math.sin(t * 1.7 + ph))
            fr[sy, sx] = v
        over(fr, self.far, scroll * 0.2)
        over(fr, self.mid, scroll * 0.5)
        over(fr, self.fg)
        return fr


class Road(Scene):
    name, floor = "road", 930

    def __init__(self):
        self.sky = grad([(0, (60, 70, 140)), (0.38, (240, 130, 110)), (0.55, (255, 190, 120)), (1, (255, 190, 120))])
        self.h1, _ = hills(2, (118, 84, 126), 640, 120, W * 3)
        self.h2, _ = hills(5, (80, 60, 100), 720, 90, W * 3)
        self.t1 = trees(8, W * 2, 790, 90, 160, (52, 66, 90), (64, 84, 108))
        g = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(g)
        d.rectangle([0, 800, W, 860], fill=(78, 94, 80, 255))
        d.rectangle([0, 860, W, H], fill=(66, 66, 84, 255))
        d.rectangle([0, 856, W, 866], fill=(190, 190, 200, 255))
        d.rectangle([0, 1000, W, 1010], fill=(190, 190, 200, 255))
        self.ground = rgba(g)
        L = Image.new("RGBA", (W * 2, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(L)
        for x in range(160, W * 2, 520):
            d.rectangle([x, 700, x + 8, 860], fill=(40, 40, 56, 255))
            d.rectangle([x - 4, 690, x + 36, 702], fill=(40, 40, 56, 255))
            d.ellipse([x + 20, 700, x + 36, 714], fill=(255, 226, 150, 255))
        self.lamps = rgba(L)

    def draw(self, t, scroll, u):
        fr = self.sky.copy()
        blur_glow(fr, 1180, 620, 360, (255, 190, 120), 0.8)
        sun = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(sun).ellipse([1180 - 120, 600 - 120, 1180 + 120, 600 + 120], fill=(255, 238, 190, 255))
        over(fr, rgba(sun))
        over(fr, self.h1, scroll * 0.1)
        over(fr, self.h2, scroll * 0.25)
        over(fr, self.t1, scroll * 0.45)
        over(fr, self.ground)
        dash = np.zeros((H, W, 4), np.float32)
        off = int(scroll) % 160
        for x in range(-160 + off, W, 160):
            dash[930:940, max(x, 0):max(min(x + 80, W), 0)] = (240, 230, 160, 255)
        over(fr, dash)
        over(fr, self.lamps, scroll * 1.0)
        return fr


class Mountain(Scene):
    name = "mountain"
    floor = 960
    storm = False

    def __init__(self, storm=False):
        self.storm = storm
        if storm:
            self.name = "storm"
            self.sky = grad([(0, (28, 34, 52)), (0.5, (62, 72, 92)), (1, (96, 104, 120))])
        else:
            self.sky = grad([(0, (74, 140, 214)), (0.45, (150, 200, 240)), (1, (214, 236, 250))])
        sn = (240, 244, 252) if not storm else (170, 176, 190)
        self.far = peaks(21, (126, 150, 196) if not storm else (62, 70, 90), sn, 700, 220, 380, W * 2)
        self.mid = peaks(33, (86, 112, 150) if not storm else (46, 54, 72), None, 800, 150, 260, W * 2)
        self.cl = clouds(2, W * 2, 260, 520, (255, 255, 255) if not storm else (110, 116, 130), 150 if not storm else 190)
        self.tr = trees(9, W * 2, 860, 100, 190, (34, 86, 64) if not storm else (24, 50, 44), (46, 112, 78) if not storm else (30, 64, 54))
        g = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(g)
        pts = [(x, self.ground_y(x)) for x in range(0, W + 20, 20)]
        d.polygon(pts + [(W, H), (0, H)], fill=(108, 92, 78, 255) if not storm else (62, 56, 54, 255))
        d.line(pts, fill=(150, 170, 110, 255) if not storm else (80, 90, 80, 255), width=14)
        r = np.random.RandomState(7)
        for _ in range(60):
            x = r.randint(0, W)
            y = self.ground_y(x) + r.randint(26, 200)
            if y < H:
                d.ellipse([x, y, x + r.randint(26, 80), y + r.randint(12, 34)], fill=(130, 114, 98, 255) if not storm else (80, 74, 72, 255))
        self.ground = rgba(g)
        self.rain_seed = np.random.RandomState(12)

    def ground_y(self, x):
        return 960 - 0.34 * (x - 300) if x < 1500 else 960 - 0.34 * 1200

    def draw(self, t, scroll, u):
        fr = self.sky.copy()
        over(fr, self.cl, t * 14)
        over(fr, self.far, scroll * 0.02)
        over(fr, self.mid, scroll * 0.04)
        over(fr, self.tr, 0)
        over(fr, self.ground)
        if self.storm:
            fl = max(0.0, math.sin(t * 0.9) * 3 - 2.4)
            fr += fl * 90
        return fr


class Workshop(Scene):
    name, floor = "workshop", 900

    def __init__(self):
        self.wall = grad([(0, (92, 62, 54)), (0.78, (150, 100, 76)), (1, (150, 100, 76))])
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rectangle([0, 880, W, H], fill=(106, 70, 50, 255))
        for x in range(0, W, 140):
            d.line([x, 880, x - 60, H], fill=(84, 54, 38, 255), width=4)
        d.rectangle([0, 872, W, 884], fill=(60, 38, 30, 255))
        # window with a night sky
        d.rectangle([120, 330, 420, 640], fill=(30, 22, 36, 255))
        d.rectangle([132, 342, 408, 628], fill=(24, 30, 80, 255))
        d.ellipse([300, 380, 350, 430], fill=(250, 240, 220, 255))
        d.line([270, 342, 270, 628], fill=(30, 22, 36, 255), width=8)
        d.line([132, 485, 408, 485], fill=(30, 22, 36, 255), width=8)
        # shelves with jars and gears
        for sy in (420, 560):
            d.rectangle([1180, sy, 1600, sy + 14], fill=(60, 38, 30, 255))
            r = np.random.RandomState(sy)
            x = 1200
            while x < 1560:
                kind = r.randint(0, 3)
                if kind == 0:
                    d.rectangle([x, sy - 50, x + 34, sy], fill=(120, 190, 200, 255))
                elif kind == 1:
                    d.ellipse([x, sy - 44, x + 44, sy], fill=(236, 190, 70, 255))
                    d.ellipse([x + 14, sy - 30, x + 30, sy - 14], fill=(150, 100, 76, 255))
                else:
                    d.rectangle([x, sy - 36, x + 48, sy], fill=(200, 90, 80, 255))
                x += r.randint(54, 80)
        # workbench
        d.rectangle([640, 760, 1090, 790], fill=(84, 54, 38, 255))
        d.rectangle([660, 790, 684, 900], fill=(70, 44, 32, 255))
        d.rectangle([1046, 790, 1070, 900], fill=(70, 44, 32, 255))
        d.polygon([(700, 760), (730, 700), (800, 700), (830, 760)], fill=(90, 100, 120, 255))      # vice / tool block
        d.rectangle([860, 740, 900, 760], fill=(200, 200, 210, 255))
        self.room = rgba(im)
        self.gear_r = 90

    def gear(self, fr, cx, cy, rad, ang, col):
        im = Image.new("RGBA", (int(rad * 2 + 40), int(rad * 2 + 40)), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        c = rad + 20
        pts = []
        n = 12
        for i in range(n * 2):
            a = ang + i * math.pi / n
            r_ = rad if i % 2 == 0 else rad * 0.82
            pts.append((c + r_ * math.cos(a), c + r_ * math.sin(a)))
            pts.append((c + r_ * math.cos(a + math.pi / n * 0.5), c + r_ * math.sin(a + math.pi / n * 0.5)))
        d.polygon(pts, fill=col + (255,))
        d.ellipse([c - rad * 0.28, c - rad * 0.28, c + rad * 0.28, c + rad * 0.28], fill=(70, 48, 40, 255))
        a = rgba(im)
        x0, y0 = int(cx - c), int(cy - c)
        reg = fr[y0:y0 + a.shape[0], x0:x0 + a.shape[1]]
        al = a[..., 3:4] / 255
        reg[:] = reg * (1 - al) + a[..., :3] * al

    def draw(self, t, scroll, u):
        fr = self.wall.copy()
        over(fr, self.room)
        self.gear(fr, 840, 520, 84, t * 0.5, (190, 150, 90))
        self.gear(fr, 960, 440, 52, -t * 0.8 + 0.2, (160, 120, 80))
        blur_glow(fr, 890, 600, 520, (255, 190, 110), 0.30 + 0.03 * math.sin(t * 7))
        return fr


class Summit(Scene):
    name, floor = "summit", 900

    def __init__(self):
        self.sky = grad([(0, (46, 80, 160)), (0.3, (176, 120, 170)), (0.56, (255, 170, 100)), (1, (255, 210, 130))])
        r = np.random.RandomState(14)
        sea = Image.new("RGBA", (W * 2, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(sea)
        for _ in range(70):
            cx, cy = r.randint(0, W * 2), r.randint(720, 880)
            rx, ry = r.randint(120, 260), r.randint(20, 46)
            d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=(255, 226, 214, 220))
        self.sea = rgba(sea.filter(ImageFilter.GaussianBlur(10)))
        self.city = skyline(19, (146, 108, 150), (780, 840), 0.0, W * 2, windows=False)
        self.peaks = peaks(40, (150, 110, 150), None, 760, 80, 160, W * 2)
        g = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(g)
        pts = [(x, 880 + 14 * math.sin(x * 0.006)) for x in range(0, W + 20, 20)]
        d.polygon(pts + [(W, H), (0, H)], fill=(136, 128, 76, 255))
        d.line(pts, fill=(176, 170, 100, 255), width=16)
        d.rectangle([1380, 560, 1388, 884], fill=(70, 56, 46, 255))
        self.ground = rgba(g)

    def draw(self, t, scroll, u):
        fr = self.sky.copy()
        sy = 800 - 190 * min(1.0, u * 1.4)
        for k in range(14):                              # soft rays
            a = (k - 6.5) * 0.12 + 0.02 * math.sin(t * 0.3 + k)
            x2, y2 = 827 + 1800 * math.sin(a), sy - 1800 * math.cos(a)
            im = None
        blur_glow(fr, 827, sy, 520, (255, 200, 120), 0.95)
        sun = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(sun).ellipse([827 - 130, sy - 130, 827 + 130, sy + 130], fill=(255, 244, 200, 255))
        over(fr, rgba(sun))
        over(fr, self.peaks, scroll * 0.02)
        over(fr, self.city, 0)
        over(fr, self.sea, t * 8)
        over(fr, self.ground)
        # flag
        pts = [(1388, 566)]
        for i in range(1, 9):
            pts.append((1388 + i * 14, 566 + 6 * math.sin(t * 5 - i * 0.7) * i / 4))
        poly = pts + [(p[0], p[1] + 54) for p in reversed(pts)]
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(im).polygon(poly, fill=(236, 70, 80, 255))
        over(fr, rgba(im))
        return fr


class Stadium(Scene):
    """Floodlit football stadium at night: a crowd that does the wave, camera flashes, striped pitch."""
    name, floor = "stadium", 900

    def __init__(self):
        self.sky = grad([(0, (8, 12, 40)), (0.4, (22, 34, 86)), (0.7, (40, 60, 120)), (1, (40, 60, 120))])
        r = np.random.RandomState(31)
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.polygon([(0, 440), (W, 440), (W, 800), (0, 800)], fill=(26, 30, 62, 255))
        d.rectangle([0, 420, W, 452], fill=(14, 16, 36, 255))
        cols = [(214, 40, 48), (240, 240, 240), (250, 200, 60), (214, 40, 48), (70, 74, 110), (240, 240, 240)]
        for row, y in enumerate(range(486, 790, 24)):
            for x in range(-6 + (row % 2) * 8, W + 10, 17):
                c = cols[r.randint(0, len(cols))]
                jx, jy = r.randint(-2, 3), r.randint(-2, 3)
                d.ellipse([x + jx - 5, y + jy - 6, x + jx + 5, y + jy + 6], fill=c + (255,))
                d.ellipse([x + jx - 3, y + jy - 13, x + jx + 3, y + jy - 7], fill=(236, 190, 150, 255))
        self.crowd = rgba(im)
        pit = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(pit)
        d.rectangle([0, 800, W, 812], fill=(210, 210, 220, 255))
        for i, y in enumerate(range(812, H, 78)):
            d.rectangle([0, y, W, y + 78], fill=((34, 118, 54, 255) if i % 2 == 0 else (44, 136, 66, 255)))
        d.line([0, 818, W, 818], fill=(236, 240, 236, 255), width=6)
        d.arc([W // 2 - 190, 830, W // 2 + 190, 1230], 180, 360, fill=(236, 240, 236, 255), width=5)
        self.pitch = rgba(pit)
        tw = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(tw)
        for x in (150, W - 150):
            d.rectangle([x - 8, 330, x + 8, 440], fill=(20, 22, 40, 255))
            d.rectangle([x - 70, 240, x + 70, 336], fill=(24, 26, 46, 255))
            for ix in range(4):
                for iy in range(3):
                    d.rectangle([x - 62 + ix * 33, 248 + iy * 28, x - 38 + ix * 33, 268 + iy * 28], fill=(255, 250, 225, 255))
        self.towers = rgba(tw)

    def draw(self, t, scroll, u):
        fr = self.sky.copy()
        for x in (150, W - 150):
            blur_glow(fr, x, 280, 520, (255, 250, 220), 0.55)
        over(fr, self.towers)
        over(fr, self.crowd)
        xs = np.arange(W, dtype=np.float32)
        wave = 1.0 + 0.20 * np.maximum(0, np.sin(xs * 0.006 - t * 2.6)) - 0.08
        fr[452:800] *= wave[None, :, None]
        r = np.random.RandomState(int(t * 7) % 997)
        for _ in range(5):
            blur_glow(fr, r.randint(30, W - 30), r.randint(500, 780), 34, (255, 255, 255), 0.9 * r.rand())
        over(fr, self.pitch)
        return fr


class City(Scene):
    """Sunny city street: drifting clouds, two layers of buildings, sidewalk, moving road markings and lamps."""
    name, floor = "city", 920

    def __init__(self):
        self.sky = grad([(0, (70, 130, 214)), (0.5, (160, 206, 240)), (1, (250, 232, 200))])
        self.cl = clouds(3, W * 2, 160, 420, (255, 255, 255), 170)
        self.far = skyline(5, (150, 172, 206), (470, 640), 0.0, W * 2, windows=False)
        self.mid = skyline(8, (92, 108, 148), (560, 780), 0.18, W * 2)
        g = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(g)
        d.rectangle([0, 840, W, 966], fill=(178, 176, 188, 255))
        d.rectangle([0, 834, W, 848], fill=(210, 208, 216, 255))
        for x in range(0, W, 150):
            d.line([x, 848, x - 40, 966], fill=(150, 148, 160, 255), width=3)
        d.rectangle([0, 966, W, 978], fill=(120, 120, 132, 255))
        d.rectangle([0, 978, W, H], fill=(70, 72, 84, 255))
        self.ground = rgba(g)
        L = Image.new("RGBA", (W * 2, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(L)
        for x in range(200, W * 2, 540):
            d.rectangle([x, 660, x + 9, 846], fill=(44, 46, 62, 255))
            d.rectangle([x - 6, 652, x + 40, 664], fill=(44, 46, 62, 255))
            d.ellipse([x + 22, 660, x + 40, 678], fill=(255, 240, 170, 255))
        for x in range(420, W * 2, 1080):
            d.rectangle([x - 5, 760, x + 5, 846], fill=(90, 64, 44, 255))
            d.ellipse([x - 52, 650, x + 52, 770], fill=(52, 128, 76, 255))
        self.props = rgba(L)

    def draw(self, t, scroll, u):
        fr = self.sky.copy()
        blur_glow(fr, 300, 230, 380, (255, 244, 200), 0.7)
        over(fr, self.cl, t * 12)
        over(fr, self.far, scroll * 0.06)
        over(fr, self.mid, scroll * 0.2)
        over(fr, self.ground)
        dash = np.zeros((H, W, 4), np.float32)
        off = int(scroll * 1.0) % 200
        for x in range(-200 + off, W, 200):
            dash[1040:1052, max(x, 0):max(min(x + 100, W), 0)] = (240, 230, 160, 255)
        over(fr, dash)
        over(fr, self.props, scroll * 0.8)
        return fr


class Classroom(Scene):
    """Classroom: chalkboard with chalk being written, sun beam from the window with floating dust, desks."""
    name, floor = "classroom", 900

    def __init__(self):
        self.wall = grad([(0, (238, 228, 198)), (1, (214, 200, 160))])
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rectangle([0, 700, W, 884], fill=(96, 140, 110, 255))
        d.rectangle([0, 884, W, H], fill=(150, 106, 70, 255))
        for x in range(0, W, 180):
            d.line([x, 884, x - 80, H], fill=(122, 84, 54, 255), width=4)
        d.rectangle([0, 876, W, 890], fill=(96, 64, 44, 255))
        d.rectangle([500, 200, 1400, 580], fill=(112, 78, 52, 255))
        d.rectangle([516, 216, 1384, 564], fill=(38, 66, 56, 255))
        r = np.random.RandomState(9)
        y = 260
        for _ in range(5):
            x = 560
            end = r.randint(900, 1280)
            while x < end:
                seg = r.randint(30, 80)
                d.line([x, y, min(x + seg, end), y + r.randint(-3, 4)], fill=(232, 238, 232, 210), width=5)
                x += seg + r.randint(10, 24)
            y += 52
        d.rectangle([540, 566, 1360, 580], fill=(86, 58, 40, 255))
        d.rectangle([100, 230, 410, 600], fill=(112, 78, 52, 255))
        d.rectangle([114, 244, 396, 586], fill=(150, 205, 245, 255))
        d.line([255, 244, 255, 586], fill=(112, 78, 52, 255), width=8)
        d.line([114, 415, 396, 415], fill=(112, 78, 52, 255), width=8)
        d.ellipse([1450, 250, 1570, 370], fill=(250, 250, 246, 255), outline=(60, 50, 44, 255), width=6)
        d.line([1510, 310, 1510, 266], fill=(40, 40, 44, 255), width=5)
        d.line([1510, 310, 1540, 322], fill=(40, 40, 44, 255), width=5)
        for x in (180, 520, 860, 1200, 1540):
            d.rectangle([x, 760, x + 130, 782], fill=(160, 114, 76, 255))
            d.rectangle([x + 10, 782, x + 20, 880], fill=(110, 76, 52, 255))
            d.rectangle([x + 110, 782, x + 120, 880], fill=(110, 76, 52, 255))
            d.rectangle([x + 30, 712, x + 100, 760], fill=(210, 80, 70, 255) if x % 2 == 0 else (80, 120, 210, 255))
        self.room = rgba(im)
        self.dust = [(r.randint(130, 700), r.randint(300, 880), r.uniform(0.3, 1.0), r.uniform(0, 6.28)) for _ in range(46)]

    def draw(self, t, scroll, u):
        fr = self.wall.copy()
        over(fr, self.room)
        beam = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(beam).polygon([(114, 244), (396, 244), (940, 900), (330, 900)], fill=(255, 244, 190, 60))
        over(fr, rgba(beam.filter(ImageFilter.GaussianBlur(14))))
        for x, y, sp, ph in self.dust:
            px = x + 40 * math.sin(t * 0.4 * sp + ph) + 20 * t * sp % 600
            py = y - 28 * sp * math.sin(t * 0.7 + ph)
            blur_glow(fr, px % W, py, 7, (255, 250, 220), 0.55 + 0.35 * math.sin(t * 2 + ph))
        k = (t * 0.45) % 1.0                              # a chalk stroke being written under the last line
        yy = 500
        x1 = int(560 + 520 * k)
        fr[yy:yy + 5, 560:x1] = np.array([240, 220, 120], np.float32)
        blur_glow(fr, x1, yy + 2, 22, (255, 240, 160), 0.8)
        return fr


class Home(Scene):
    """Warm living room in the evening: sofa, lamp glow, window with sunset, family pictures, bookshelf."""
    name, floor = "home", 900

    def __init__(self):
        self.wall = grad([(0, (244, 220, 178)), (1, (214, 176, 132))])
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rectangle([0, 884, W, H], fill=(140, 96, 62, 255))
        for x in range(0, W, 200):
            d.line([x, 884, x - 90, H], fill=(112, 76, 48, 255), width=4)
        d.rectangle([0, 874, W, 890], fill=(96, 62, 42, 255))
        d.rectangle([130, 220, 470, 600], fill=(104, 70, 48, 255))
        d.rectangle([146, 236, 454, 584], fill=(250, 170, 110, 255))
        d.polygon([(146, 236), (454, 236), (454, 380), (146, 450)], fill=(255, 204, 130, 255))
        d.ellipse([250, 400, 350, 500], fill=(255, 236, 170, 255))
        d.rectangle([146, 520, 454, 584], fill=(70, 62, 90, 255))
        d.line([300, 236, 300, 584], fill=(104, 70, 48, 255), width=8)
        d.rectangle([110, 600, 490, 616], fill=(96, 62, 42, 255))
        for i, (x, y, w, h) in enumerate([(600, 260, 130, 100), (760, 300, 100, 130), (640, 400, 90, 70)]):
            d.rectangle([x - 8, y - 8, x + w + 8, y + h + 8], fill=(100, 70, 46, 255))
            d.rectangle([x, y, x + w, y + h], fill=[(150, 190, 220, 255), (226, 190, 150, 255), (170, 210, 170, 255)][i])
            d.ellipse([x + w // 2 - 14, y + h // 2 - 22, x + w // 2 + 14, y + h // 2 + 6], fill=(120, 84, 64, 255))
        d.rounded_rectangle([1280, 300, 1560, 880], 10, fill=(110, 74, 50, 255))
        for i in range(5):
            y = 316 + i * 114
            d.rectangle([1292, y + 92, 1548, y + 100], fill=(84, 56, 38, 255))
            x = 1300
            r = np.random.RandomState(i + 4)
            while x < 1530:
                bw = r.randint(14, 30)
                d.rectangle([x, y + 10, x + bw, y + 92], fill=tuple(int(v) for v in r.choice([60, 90, 140, 190, 220], 3)) + (255,))
                x += bw + 3
        d.rounded_rectangle([760, 640, 1260, 880], 40, fill=(150, 56, 58, 255))
        d.rounded_rectangle([780, 700, 1240, 880], 30, fill=(176, 72, 74, 255))
        d.rounded_rectangle([740, 690, 820, 880], 24, fill=(130, 46, 50, 255))
        d.rounded_rectangle([1200, 690, 1280, 880], 24, fill=(130, 46, 50, 255))
        d.ellipse([560, 860, 1100, 960], fill=(188, 140, 96, 255))
        d.ellipse([600, 868, 1060, 948], fill=(206, 164, 116, 255))
        d.rectangle([1130, 480, 1146, 760], fill=(60, 46, 40, 255))
        d.polygon([(1090, 480), (1186, 480), (1170, 410), (1106, 410)], fill=(246, 214, 150, 255))
        d.polygon([(560, 760), (620, 700), (680, 760)], fill=(60, 140, 82, 255))
        d.rectangle([600, 760, 640, 880], fill=(150, 90, 60, 255))
        self.room = rgba(im)

    def draw(self, t, scroll, u):
        fr = self.wall.copy()
        over(fr, self.room)
        blur_glow(fr, 300, 460, 330, (255, 190, 120), 0.45 + 0.05 * math.sin(t * 0.7))
        blur_glow(fr, 1138, 440, 360, (255, 224, 160), 0.62 + 0.07 * math.sin(t * 5.3) * math.sin(t * 1.7))
        return fr


class Church(Scene):
    """Church: tall arches, stained-glass window with coloured light shafts and dust, candles, cross, red carpet."""
    name, floor = "church", 900

    def __init__(self):
        self.wall = grad([(0, (86, 70, 96)), (0.5, (150, 128, 130)), (1, (196, 176, 150))])
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        for x in (150, 450, 1150, 1450):
            d.rectangle([x - 34, 120, x + 34, 884], fill=(176, 154, 130, 255))
            d.rectangle([x - 46, 850, x + 46, 884], fill=(150, 128, 106, 255))
        d.rectangle([0, 884, W, H], fill=(120, 108, 100, 255))
        for x in range(0, W, 160):
            d.line([x, 884, x - 100, H], fill=(96, 86, 80, 255), width=3)
        d.polygon([(620, 884), (1000, 884), (1180, H), (440, H)], fill=(150, 30, 40, 255))
        d.rectangle([660, 740, 960, 884], fill=(120, 84, 56, 255))
        d.rectangle([640, 724, 980, 746], fill=(150, 108, 72, 255))
        d.rectangle([803, 380, 817, 724], fill=(238, 212, 130, 255))
        d.rectangle([760, 450, 860, 464], fill=(238, 212, 130, 255))
        for x in (700, 920):
            d.rectangle([x, 660, x + 14, 724], fill=(240, 236, 220, 255))
        d.rectangle([0, 890, W, 940], fill=(0, 0, 0, 0))
        d.rounded_rectangle([-40, 790, 330, 884], 8, fill=(104, 68, 44, 255))
        d.rounded_rectangle([1290, 790, 1660, 884], 8, fill=(104, 68, 44, 255))
        self.room = rgba(im)
        win = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        wd = ImageDraw.Draw(win)
        wd.rounded_rectangle([700, 90, 920, 360], 110, fill=(70, 50, 40, 255))
        cols = [(214, 70, 76), (80, 130, 220), (240, 200, 70), (90, 190, 120), (170, 90, 200), (240, 140, 60)]
        r = np.random.RandomState(12)
        for i in range(3):
            for j in range(4):
                wd.rectangle([714 + i * 66, 130 + j * 56, 774 + i * 66, 180 + j * 56], fill=cols[r.randint(0, 6)] + (255,))
        wd.ellipse([714, 96, 906, 150], fill=cols[r.randint(0, 6)] + (255,))
        self.window = rgba(win)
        self.dust = [(r.randint(300, 1300), r.randint(200, 860), r.uniform(0.3, 1.0), r.uniform(0, 6.28)) for _ in range(40)]

    def draw(self, t, scroll, u):
        fr = self.wall.copy()
        over(fr, self.window)
        beams = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        bd = ImageDraw.Draw(beams)
        for i, c in enumerate([(240, 120, 110), (130, 170, 255), (255, 220, 120)]):
            x = 730 + i * 70
            bd.polygon([(x, 340), (x + 60, 340), (x + 220 - i * 180, 900), (x - 160 - i * 100, 900)], fill=c + (46,))
        over(fr, rgba(beams.filter(ImageFilter.GaussianBlur(10))))
        over(fr, self.room)
        for x in (708, 928):
            blur_glow(fr, x + 7, 650, 90, (255, 200, 110), 0.7 + 0.2 * math.sin(t * 7 + x))
        blur_glow(fr, 810, 420, 220, (255, 230, 150), 0.38)
        for x, y, sp, ph in self.dust:
            blur_glow(fr, (x + 14 * t * sp) % W, y - 22 * sp * math.sin(t * 0.6 + ph), 6, (255, 246, 210), 0.5 + 0.3 * math.sin(t * 1.8 + ph))
        return fr


class Office(Scene):
    """Modern office: big window onto a skyline, desks with glowing screens, a whiteboard chart that climbs."""
    name, floor = "office", 900

    def __init__(self):
        self.wall = grad([(0, (226, 232, 240)), (1, (196, 206, 220))])
        self.sky = skyline(6, (110, 138, 184), (330, 560), 0.1, W)
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rectangle([0, 884, W, H], fill=(94, 100, 116, 255))
        for x in range(0, W, 220):
            d.line([x, 884, x - 110, H], fill=(76, 82, 98, 255), width=3)
        d.rectangle([0, 876, W, 888], fill=(70, 76, 92, 255))
        d.rectangle([80, 150, 760, 640], fill=(80, 90, 110, 255))
        d.rectangle([94, 164, 746, 626], fill=(0, 0, 0, 0))
        d.line([420, 164, 420, 626], fill=(80, 90, 110, 255), width=8)
        d.rectangle([1000, 180, 1560, 560], fill=(210, 214, 222, 255))
        d.rectangle([1012, 192, 1548, 548], fill=(250, 252, 254, 255))
        d.line([1060, 520, 1060, 230], fill=(120, 124, 140, 255), width=3)
        d.line([1060, 520, 1500, 520], fill=(120, 124, 140, 255), width=3)
        d.rectangle([1000, 560, 1560, 574], fill=(150, 154, 166, 255))
        for x in (200, 560, 1280):
            d.rectangle([x, 760, x + 280, 784], fill=(120, 84, 56, 255))
            d.rectangle([x + 20, 784, x + 34, 884], fill=(84, 60, 44, 255))
            d.rectangle([x + 246, 784, x + 260, 884], fill=(84, 60, 44, 255))
            d.rectangle([x + 70, 640, x + 210, 740], fill=(30, 34, 46, 255))
            d.rectangle([x + 132, 740, x + 148, 760], fill=(60, 64, 76, 255))
        d.rectangle([1640, 700, 1700, 884], fill=(150, 98, 64, 255))
        for k in range(3):
            d.ellipse([1600 - k * 6, 560 + k * 40, 1740 + k * 6, 680 + k * 40], fill=(52, 128, 76, 255))
        self.room = rgba(im)

    def draw(self, t, scroll, u):
        fr = self.wall.copy()
        w = np.zeros((H, W, 4), np.float32)
        w[164:626, 94:746] = (150, 196, 238, 255)
        over(fr, w)
        sk = self.sky.copy()
        sk[:, :94] = 0
        sk[:, 746:] = 0
        sk[:330] = 0
        sk[626:] = 0
        over(fr, sk, t * 2)
        over(fr, self.room)
        for x in (200, 560, 1280):
            fl = 0.85 + 0.15 * math.sin(t * 3 + x)
            fr[648:732, x + 78:x + 202] = np.array([70, 150, 255], np.float32) * fl
            blur_glow(fr, x + 140, 690, 160, (90, 160, 255), 0.35 * fl)
        k = min(1.0, (t * 0.3) % 1.4)                    # the chart line climbs and starts again
        pts = [(1080, 500), (1160, 470), (1240, 480), (1320, 420), (1400, 390), (1480, 300)]
        n = int(len(pts) * min(1.0, k))
        for i in range(max(0, n - 1)):
            x0, y0 = pts[i]
            x1, y1 = pts[i + 1]
            for q in np.linspace(0, 1, 18):
                cx, cy = int(x0 + (x1 - x0) * q), int(y0 + (y1 - y0) * q)
                fr[cy - 3:cy + 4, cx - 3:cx + 4] = (40, 170, 90)
        return fr


class Beach(Scene):
    """Calm beach: sun, moving waves, palm trees, gulls and sand."""
    name, floor = "beach", 905

    def __init__(self):
        self.sky = grad([(0, (96, 170, 236)), (0.4, (190, 226, 248)), (0.55, (252, 236, 200)), (1, (252, 236, 200))])
        self.cl = clouds(4, W * 2, 120, 330, (255, 255, 255), 190)
        im = Image.new("RGBA", (W * 2, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        for x in (260, 1300, 2300):
            d.polygon([(x - 8, 900), (x + 8, 900), (x + 30, 480), (x + 14, 480)], fill=(96, 68, 44, 255))
            for ang in range(-80, 100, 32):
                ex = x + 22 + 150 * math.sin(math.radians(ang))
                ey = 480 + 60 - 90 * math.cos(math.radians(ang)) + 70 * abs(math.sin(math.radians(ang)))
                d.polygon([(x + 22, 480), (ex, ey), (ex, ey + 26), (x + 22, 500)], fill=(44, 130, 78, 255))
        self.palms = rgba(im)
        sand = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sand)
        sd.rectangle([0, 880, W, H], fill=(232, 208, 156, 255))
        sd.rectangle([0, 868, W, 886], fill=(246, 232, 196, 255))
        self.sand = rgba(sand)

    def draw(self, t, scroll, u):
        fr = self.sky.copy()
        blur_glow(fr, 1300, 220, 300, (255, 240, 190), 0.8)
        over(fr, self.cl, t * 9)
        fr[560:870] = np.array([46, 150, 196], np.float32)
        yy = np.arange(560, 870, dtype=np.float32)[:, None]
        xx = np.arange(W, dtype=np.float32)[None, :]
        wave = np.sin(xx * 0.02 + t * 1.6 + yy * 0.09) + np.sin(xx * 0.011 - t * 1.1 + yy * 0.05)
        fr[560:870] += np.clip(wave, 0, 2)[:, :, None] * np.array([14, 18, 16], np.float32)
        fr[560:870] *= (0.82 + 0.18 * (yy - 560) / 310)[:, :, None]
        fr[552:566] = (210, 236, 248)
        foam = 0.5 + 0.5 * math.sin(t * 0.9)
        fr[858 - int(10 * foam):880] = (240, 248, 252)
        over(fr, self.palms, scroll * 0.2 % (W * 2))
        for i in range(4):
            gx = (300 + i * 380 + t * 40) % (W + 100) - 50
            gy = 220 + i * 40 + 14 * math.sin(t * 1.3 + i)
            fl = math.sin(t * 6 + i) * 8
            for sgn in (-1, 1):
                for q in np.linspace(0, 1, 12):
                    px, py = int(gx + sgn * 26 * q), int(gy - (14 + fl) * q * q + 4 * q)
                    if 0 <= px < W and 0 <= py < H:
                        fr[py:py + 3, px:px + 3] = (250, 250, 252)
        over(fr, self.sand)
        return fr


class Hospital(Scene):
    """Quiet hospital room: bed, heart monitor with a moving line, soft window light, curtain, cross sign."""
    name, floor = "hospital", 900

    def __init__(self):
        self.wall = grad([(0, (226, 242, 242)), (1, (200, 224, 226))])
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rectangle([0, 884, W, H], fill=(214, 226, 228, 255))
        for x in range(0, W, 180):
            d.line([x, 884, x - 80, H], fill=(190, 206, 210, 255), width=3)
        d.rectangle([0, 876, W, 888], fill=(160, 186, 190, 255))
        d.rectangle([120, 200, 520, 560], fill=(120, 150, 156, 255))
        d.rectangle([134, 214, 506, 546], fill=(214, 238, 252, 255))
        d.polygon([(134, 214), (250, 214), (190, 546), (134, 546)], fill=(150, 210, 190, 255))
        d.polygon([(506, 214), (390, 214), (450, 546), (506, 546)], fill=(150, 210, 190, 255))
        d.rectangle([780, 120, 880, 150], fill=(250, 250, 252, 255))
        d.rectangle([819, 96, 841, 176], fill=(214, 60, 66, 255))
        d.rectangle([790, 124, 870, 146], fill=(214, 60, 66, 255))
        d.rounded_rectangle([1180, 620, 1660, 760], 18, fill=(250, 252, 252, 255))
        d.rounded_rectangle([1180, 700, 1660, 780], 18, fill=(94, 150, 200, 255))
        d.rectangle([1170, 600, 1200, 884], fill=(150, 170, 176, 255))
        d.rectangle([1640, 600, 1670, 884], fill=(150, 170, 176, 255))
        d.rectangle([1180, 770, 1210, 884], fill=(150, 170, 176, 255))
        d.rectangle([1640, 770, 1670, 884], fill=(150, 170, 176, 255))
        d.rounded_rectangle([1560, 660, 1650, 710], 18, fill=(255, 255, 255, 255))
        d.rectangle([1040, 340, 1180, 560], fill=(60, 68, 82, 255))
        d.rectangle([1050, 350, 1170, 520], fill=(14, 24, 24, 255))
        d.rectangle([1100, 560, 1120, 740], fill=(150, 160, 170, 255))
        d.rectangle([1700, 560, 1760, 884], fill=(190, 150, 90, 255))
        d.ellipse([1690, 480, 1770, 580], fill=(84, 168, 100, 255))
        self.room = rgba(im)

    def draw(self, t, scroll, u):
        fr = self.wall.copy()
        over(fr, self.room)
        blur_glow(fr, 320, 380, 420, (255, 250, 230), 0.4)
        beat = (t * 1.1) % 1.0
        xs = np.arange(1056, 1164)
        for i, x in enumerate(xs):
            ph = ((x - 1056) / 108.0 - beat) % 1.0
            y = 440 - (60 * math.exp(-((ph - 0.5) / 0.03) ** 2) - 18 * math.exp(-((ph - 0.56) / 0.02) ** 2) + 10 * math.exp(-((ph - 0.3) / 0.07) ** 2))
            fr[int(y) - 1:int(y) + 2, x] = (90, 255, 140)
        blur_glow(fr, 1110, 440, 60, (90, 255, 140), 0.2 + 0.2 * (1 - beat))
        return fr


class Podcast(Scene):
    """Podcast studio: sound foam on the wall, ON AIR sign, level bars, desk with two microphones in front of the robots."""
    name, floor = "podcast", 975
    rscale = 1.3
    xs = (330, 640)

    def __init__(self):
        import make_robots as mr
        dy = 80 if COMPACT else 0
        self.dy = dy
        if COMPACT:                                  # smaller robots at the bottom, room for a big board above
            self.floor, self.rscale, self.xs = 1058, 1.05, (470, 1010)
        self.wall = grad([(0, (26, 30, 48)), (0.7, (34, 40, 64)), (1, (22, 24, 38))])
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        for gy in range(150, 820, 90):
            for gx in range(10, W, 90):
                sh = 40 + ((gx // 90 + gy // 90) % 2) * 10
                d.rectangle([gx, gy, gx + 80, gy + 80], fill=(sh - 8, sh, sh + 24, 255))
                d.polygon([(gx, gy), (gx + 80, gy), (gx + 40, gy + 40)], fill=(sh + 12, sh + 14, sh + 38, 255))
                d.polygon([(gx, gy + 80), (gx + 80, gy + 80), (gx + 40, gy + 40)], fill=(sh - 14, sh - 12, sh + 8, 255))
        d.rectangle([0, 884, W, H], fill=(46, 32, 34, 255))
        d.rectangle([60, 1090, 1060, H], fill=(0, 0, 0, 0))
        self.back = rgba(im)
        sign = Image.new("RGBA", (300, 110), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sign)
        sd.rounded_rectangle([4, 4, 296, 106], 22, outline=(255, 70, 80, 255), width=8)
        sd.text((150, 56), "ON AIR", font=mr.get_font(54), fill=(255, 120, 126, 255), anchor="mm")
        self.sign = rgba(sign)
        ds = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dd = ImageDraw.Draw(ds)
        dd.rounded_rectangle([40, 880 + dy, 1614 if COMPACT else 1000, 912 + dy], 10, fill=(176, 124, 82, 255))
        dd.rectangle([60, 912 + dy, 1594 if COMPACT else 980, H], fill=(52, 38, 38, 255))
        dd.rectangle([60, 912 + dy, 1594 if COMPACT else 980, 920 + dy], fill=(80, 230, 220, 255))
        for x in self.xs:
            dd.line([x + 190, 892 + dy, x + 150, 830 + dy, x + 120, 800 + dy], fill=(30, 30, 36, 255), width=10)
            dd.ellipse([x + 92, 752 + dy, x + 142, 822 + dy], fill=(36, 38, 46, 255), outline=(150, 156, 170, 255), width=3)
            for q in range(3):
                dd.line([x + 98, 768 + dy + q * 17, x + 136, 768 + dy + q * 17], fill=(110, 116, 130, 255), width=2)
            dd.ellipse([x + 72, 748 + dy, x + 162, 836 + dy], outline=(210, 214, 224, 150), width=3)
        dd.rounded_rectangle([1500 if COMPACT else 900, 840 + dy, 1550 if COMPACT else 950, 886 + dy], 6, fill=(238, 238, 244, 255))
        dd.rectangle([1550 if COMPACT else 950, 854 + dy, 1562 if COMPACT else 962, 874 + dy], fill=(238, 238, 244, 255))
        dd.rounded_rectangle([140, 836 + dy, 260, 884 + dy], 6, fill=(60, 66, 80, 255))
        dd.rectangle([150, 844 + dy, 250, 876 + dy], fill=(30, 34, 46, 255))
        self.desk = rgba(ds)

    def draw(self, t, scroll, u):
        fr = self.wall.copy()
        over(fr, self.back)
        glow = 0.55 + 0.45 * (0.5 + 0.5 * math.sin(t * 2.2))
        sy, sx = 235, 90
        if not COMPACT:
            fr[sy:sy + 110, sx:sx + 300] = fr[sy:sy + 110, sx:sx + 300] * (1 - self.sign[..., 3:4] / 255 * glow) + self.sign[..., :3] * (self.sign[..., 3:4] / 255) * glow
            blur_glow(fr, sx + 150, sy + 55, 190, (255, 60, 70), 0.5 * glow)
        for i in range(0 if COMPACT else 14):                                  # level bars (a sound meter)
            hh = 14 + 60 * abs(math.sin(t * (2.0 + 0.23 * i) + i * 1.3)) * abs(math.sin(t * 0.9 + i))
            x = 1280 + i * 24
            fr[int(345 - hh):345, x:x + 14] = (80, 230, 220)
        for x in self.xs:
            blur_glow(fr, x, 520, 330, (255, 226, 190), 0.16)
        return fr

    def fg(self, fr, t, xs):
        over(fr, self.desk)


def build(name):
    if name not in SCENES:
        SCENES[name] = {"night": Night, "road": Road, "mountain": Mountain, "storm": lambda: Mountain(True),
                        "workshop": Workshop, "summit": Summit, "stadium": Stadium, "city": City,
                        "classroom": Classroom, "home": Home, "church": Church,
                        "office": Office, "beach": Beach, "hospital": Hospital, "podcast": Podcast}[name]()
    return SCENES[name]


NAMES = ("night", "road", "mountain", "storm", "workshop", "summit", "stadium", "city", "classroom", "home", "church", "office", "beach", "hospital", "podcast")
