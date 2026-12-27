"""Drawing, camera and sound for the "road" scene pack (kept apart from the simulation in pack_road.py)."""
import math

import numpy as np
from PIL import Image, ImageDraw

import pack_road as pr
from pack_road import smooth, lerp, SS, LW, CL, CW, RR, RIN, ROUT

GRASS = (176, 209, 138)
ASPH = (66, 70, 80)
CURB = (208, 208, 202)
DECK = (92, 96, 108)
YEL = (246, 200, 40)
WHITE = (240, 240, 236)

CAM = {"narrow": (0, 0, 330), "two": (0, 0, 350), "wait": (18, -40, 420), "turn": (22, -20, 420), "busy": (0, -150, 700),
       "four": (0, -110, 680), "light": (0, 0, 640), "fly": (0, 0, 820), "stuck": (0, -10, 480), "round": (0, 0, 640),
       "heavy": (0, 0, 640), "lift": (0, 0, 780), "end": (0, 0, 1250)}


def camera(self, t):
    cx = self.stage_val(t, {b: v[0] for b, v in CAM.items()}, 2.2)
    cy = self.stage_val(t, {b: v[1] for b, v in CAM.items()}, 2.2)
    lv = self.stage_val(t, {b: math.log(v[2]) for b, v in CAM.items()}, 2.4)
    return cx + 3 * math.sin(t * 0.4), cy + 3 * math.cos(t * 0.33), math.exp(lv)


def render(self, f, t):
    OW, OH = self.OW, self.OH
    W, H = OW * SS, OH * SS
    cx, cy, vw = self.camera(t)
    vw *= self.vwm
    k = W / vw
    im = Image.new("RGB", (W, H), GRASS)
    d = ImageDraw.Draw(im, "RGBA")
    hx, hy = vw / 2 + 90, H / k / 2 + 90

    def P(x, y, h=0.0):
        s = 1 + 0.10 * h
        return ((x - cx) * s * k + W / 2, (y - cy) * s * k + H / 2)

    def see(x0, y0, x1, y1):
        return not (x1 < cx - hx or x0 > cx + hx or y1 < cy - hy or y0 > cy + hy)

    def rect(x0, y0, x1, y1, col, h=0.0):
        if see(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)):
            d.polygon([P(x0, y0, h), P(x1, y0, h), P(x1, y1, h), P(x0, y1, h)], fill=col)

    # --- buildings and trees
    for (x, y, w, h_, col) in self.blocks:
        if see(x - w, y - h_, x + w, y + h_):
            d.polygon([P(x - w / 2 + 7, y - h_ / 2 + 9), P(x + w / 2 + 7, y - h_ / 2 + 9), P(x + w / 2 + 7, y + h_ / 2 + 9), P(x - w / 2 + 7, y + h_ / 2 + 9)], fill=(40, 60, 30, 70))
            rect(x - w / 2, y - h_ / 2, x + w / 2, y + h_ / 2, col)
            rect(x - w / 2 + 6, y - h_ / 2 + 6, x + w / 2 - 6, y + h_ / 2 - 6, tuple(min(255, c + 22) for c in col))
    for (x, y, r) in self.trees:
        if see(x - r, y - r, x + r, y + r):
            a, b = P(x - r + 4, y - r + 5), P(x + r + 4, y + r + 5)
            d.ellipse([a[0], a[1], b[0], b[1]], fill=(30, 70, 30, 70))
            a, b = P(x - r, y - r), P(x + r, y + r)
            d.ellipse([a[0], a[1], b[0], b[1]], fill=(70, 150, 80))
            a, b = P(x - r * 0.6, y - r * 0.7), P(x + r * 0.4, y + r * 0.3)
            d.ellipse([a[0], a[1], b[0], b[1]], fill=(98, 176, 100))

    w = self.road_w(t) / 2
    west, east = self.ew_halves(t)
    # --- cross street, then the main road (sidewalk, asphalt)
    if east > 0.5:
        rect(0, -east - 13, 1500, east + 13, CURB)
    if west > 0.5:
        rect(-1500, -west - 13, 0, west + 13, CURB)
    rect(-w - 14, -1500, w + 14, 1500, CURB)
    if east > 0.5:
        rect(0, -east, 1500, east, ASPH)
    if west > 0.5:
        rect(-1500, -west, 0, west, ASPH)
    rect(-w, -1500, w, 1500, ASPH)
    ew_full = max(west, east)
    # edge lines
    for sx in (-1, 1):
        rect(sx * (w - 4) - 1.2, -1500, sx * (w - 4) + 1.2, 1500, WHITE + (210,))

    def dashes_v(x, col, a, y0=-1500, y1=1500, step=30, dl=15, wd=1.6):
        if a <= 0.02:
            return
        yy = max(y0, math.floor((cy - hy) / step) * step)
        while yy < min(y1, cy + hy):
            if not (abs(yy) < ew_full + 24 and west > 0.5):
                rect(x - wd, yy, x + wd, yy + dl, col + (int(255 * a),))
            yy += step

    # marking sets fade in and out with the stages
    a_two = self.at("two", t, 1.0) * (1 - self.at("turn", t, 1.2))
    a_turn = self.at("turn", t, 1.2) * (1 - self.at("four", t, 1.2))
    a_four = self.at("four", t, 1.2)
    dashes_v(0, YEL, a_two)
    dashes_v(-17, YEL, a_turn)
    dashes_v(17, YEL, a_turn)
    for s_ in (-1, 1):
        if a_four > 0.02:
            rect(s_ * 3 - 1.1, -1500, s_ * 3 + 1.1, 1500, YEL + (int(255 * a_four),))
        dashes_v(s_ * 34, WHITE, a_four, wd=1.3)
    # new asphalt flash (a freshly built lane looks lighter for a moment)
    for b in ("two", "turn", "four"):
        if self.T[b] < 1e8:
            u = (t - self.T[b]) / 2.6
            if 0 <= u < 1:
                rect(-w, -1500, w, 1500, (255, 240, 180, int(60 * (1 - u))))
    # cross-street markings, stop lines, zebras
    if self.T["light"] < 1e8 and t >= self.T["light"]:
        la = self.at("light", t, 1.2) * (1 - self.at("round", t, 1.0) * (1 - self.lift_b(t) * 0))
        if ew_full > 1:
            for sx in (-1, 1):
                for yy in range(int(-1500 / 30) * 30, 1500, 30):
                    if abs(yy) < 1:
                        continue
                    xx = sx * (w + 40) if False else None
            # dashed centre of the cross street
            xx = -1500
            while xx < 1500:
                if abs(xx) > w + 30:
                    d.rectangle([P(xx, -1.3)[0], P(xx, -1.3)[1], P(xx + 15, 1.3)[0], P(xx + 15, 1.3)[1]], fill=YEL + (int(230 * la),))
                xx += 30
        ls = self.light_state(t)
        stop_y = ew_full + 16
        for s_ in (-1, 1):
            # stop lines on the main road (only the approaching half) and zebra strips
            rect(0 if s_ > 0 else -w, s_ * stop_y - 1.5, w if s_ > 0 else 0, s_ * stop_y + 1.5, WHITE + (int(235 * la),))
            for zz in range(-int(w) + 4, int(w) - 2, 10):
                rect(zz, s_ * (ew_full + 4) - 5 if False else s_ * (ew_full + 4) - 5, zz + 5, s_ * (ew_full + 4) + 5, WHITE + (int(120 * la),))
            rect(s_ * (w + 16) - 1.5, 0 if s_ < 0 else -ew_full, s_ * (w + 16) + 1.5, ew_full if s_ < 0 else 0, WHITE + (int(235 * la),))
        # lights on poles
        if ls is not None:
            for (px, py, grp) in ((-(w + 10), -(ew_full + 10), "NS"), (w + 10, ew_full + 10, "NS"), (-(w + 10), ew_full + 10, "EW"), (w + 10, -(ew_full + 10), "EW")):
                if see(px - 10, py - 10, px + 10, py + 10):
                    col = (60, 220, 90) if ls[0] == grp and ls[1] == "g" else ((250, 200, 40) if ls[0] == grp and ls[1] == "y" else (240, 60, 50))
                    pa = int(255 * la * (1 - self.at("round", t, 1.0)))
                    a1, a2 = P(px - 8, py - 8), P(px + 8, py + 8)
                    d.rounded_rectangle([a1[0], a1[1], a2[0], a2[1]], radius=int(5 * k), fill=(30, 32, 40, pa))
                    c1, c2 = P(px - 5, py - 5), P(px + 5, py + 5)
                    d.ellipse([c1[0], c1[1], c2[0], c2[1]], fill=col + (pa,))
                    gl1, gl2 = P(px - 14, py - 14), P(px + 14, py + 14)
                    d.ellipse([gl1[0], gl1[1], gl2[0], gl2[1]], fill=col + (int(60 * pa / 255),))

    # --- roundabout (ground level)
    rb = self.ring_b(t)
    lb = self.lift_b(t)
    if rb > 0.01:
        ga = 1 - lb
        rr = ROUT * smooth(rb)
        a1, a2 = P(-rr - 12, -rr - 12), P(rr + 12, rr + 12)
        d.ellipse([a1[0], a1[1], a2[0], a2[1]], fill=CURB + (int(255 * ga),))
        a1, a2 = P(-rr, -rr), P(rr, rr)
        d.ellipse([a1[0], a1[1], a2[0], a2[1]], fill=ASPH + (int(255 * ga),))
        ri = RIN * smooth(rb)
        a1, a2 = P(-ri - 8, -ri - 8), P(ri + 8, ri + 8)
        d.ellipse([a1[0], a1[1], a2[0], a2[1]], fill=CURB + (int(255 * ga),))
        a1, a2 = P(-ri, -ri), P(ri, ri)
        d.ellipse([a1[0], a1[1], a2[0], a2[1]], fill=(120, 190, 110, int(255 * ga)))
        a1, a2 = P(-ri * 0.55, -ri * 0.55), P(ri * 0.55, ri * 0.55)
        d.ellipse([a1[0], a1[1], a2[0], a2[1]], fill=(84, 160, 92, int(255 * ga)))
        a1, a2 = P(-ri * 0.28, -ri * 0.28), P(ri * 0.28, ri * 0.28)
        d.ellipse([a1[0], a1[1], a2[0], a2[1]], fill=(236, 190, 60, int(255 * ga)))
        n = 48
        for i in range(n):
            if i % 2:
                continue
            a0, a1_ = i * 2 * math.pi / n, (i + 1) * 2 * math.pi / n
            rrl = RR * smooth(rb)
            d.line([P(rrl * math.cos(a0), rrl * math.sin(a0)), P(rrl * math.cos(a1_), rrl * math.sin(a1_))], fill=WHITE + (int(190 * ga),), width=max(1, int(2.2 * k)))

    # --- helper to draw one car
    def car(c):
        kind, col, x, y, a, elev, brake, blink = c[:8]
        fade = c[8] if len(c) > 8 else 1.0
        if not see(x - 60, y - 60, x + 60, y + 60):
            return
        Lc, Wc = {"car": (CL, CW), "truck": (86.0, 28.0), "bus": (78.0, 28.0)}[kind]
        ca, sa = math.cos(a), math.sin(a)

        def pt(u, v, h=elev):
            return P(x + ca * u - sa * v, y + sa * u + ca * v, h)

        def pt0(u, v, off=(0, 0)):
            return P(x + ca * u - sa * v + off[0], y + sa * u + ca * v + off[1], 0.0)

        al = int(255 * fade)
        ch = 5.0
        body = [(-Lc / 2 + ch, -Wc / 2), (Lc / 2 - ch, -Wc / 2), (Lc / 2, -Wc / 2 + ch), (Lc / 2, Wc / 2 - ch), (Lc / 2 - ch, Wc / 2),
                (-Lc / 2 + ch, Wc / 2), (-Lc / 2, Wc / 2 - ch), (-Lc / 2, -Wc / 2 + ch)]
        off = (3 + 10 * elev, 4 + 16 * elev)
        d.polygon([pt0(u, v, off) for u, v in body], fill=(10, 14, 20, int(80 * fade)))
        if kind == "truck":
            cab = [(Lc / 2 - 28, -Wc / 2), (Lc / 2 - ch, -Wc / 2), (Lc / 2, -Wc / 2 + ch), (Lc / 2, Wc / 2 - ch), (Lc / 2 - ch, Wc / 2), (Lc / 2 - 28, Wc / 2)]
            d.polygon([pt(u, v) for u, v in [(-Lc / 2, -Wc / 2), (Lc / 2 - 30, -Wc / 2), (Lc / 2 - 30, Wc / 2), (-Lc / 2, Wc / 2)]], fill=(236, 238, 236, al))
            d.line([pt(-Lc / 2 + 4, 0), pt(Lc / 2 - 34, 0)], fill=(200, 204, 204, al), width=max(1, int(1.2 * k)))
            d.polygon([pt(u, v) for u, v in cab], fill=col + (al,))
            d.polygon([pt(u, v) for u, v in [(Lc / 2 - 14, -Wc / 2 + 3), (Lc / 2 - 6, -Wc / 2 + 4), (Lc / 2 - 6, Wc / 2 - 4), (Lc / 2 - 14, Wc / 2 - 3)]], fill=(40, 52, 74, al))
        else:
            d.polygon([pt(u, v) for u, v in body], fill=col + (al,))
            lite = tuple(min(255, cc + 38) for cc in col)
            d.polygon([pt(u, v) for u, v in [(-Lc / 2 + 12, -Wc / 2 + 3), (Lc / 2 - 17, -Wc / 2 + 3), (Lc / 2 - 17, Wc / 2 - 3), (-Lc / 2 + 12, Wc / 2 - 3)]], fill=lite + (al,))
            d.polygon([pt(u, v) for u, v in [(Lc / 2 - 17, -Wc / 2 + 2.5), (Lc / 2 - 8, -Wc / 2 + 3.5), (Lc / 2 - 8, Wc / 2 - 3.5), (Lc / 2 - 17, Wc / 2 - 2.5)]], fill=(38, 50, 72, al))
            d.polygon([pt(u, v) for u, v in [(-Lc / 2 + 6, -Wc / 2 + 3), (-Lc / 2 + 12, -Wc / 2 + 3), (-Lc / 2 + 12, Wc / 2 - 3), (-Lc / 2 + 6, Wc / 2 - 3)]], fill=(38, 50, 72, al))
            if kind == "bus":
                d.line([pt(-Lc / 2 + 4, -Wc / 2 + 5), pt(Lc / 2 - 20, -Wc / 2 + 5)], fill=(30, 30, 30, al), width=max(1, int(2 * k)))
                d.line([pt(-Lc / 2 + 4, Wc / 2 - 5), pt(Lc / 2 - 20, Wc / 2 - 5)], fill=(30, 30, 30, al), width=max(1, int(2 * k)))
        for v in (-Wc / 2 + 4, Wc / 2 - 4):
            p1, p2 = pt(Lc / 2 - 1.5, v - 2.2), pt(Lc / 2 + 1, v + 2.2)
            d.polygon([pt(Lc / 2 - 2, v - 2.5), pt(Lc / 2, v - 2.5), pt(Lc / 2, v + 2.5), pt(Lc / 2 - 2, v + 2.5)], fill=(255, 244, 190, al))
            tl = (255, 40, 30, al) if brake else (150, 30, 30, al)
            d.polygon([pt(-Lc / 2, v - 2.5), pt(-Lc / 2 + 2.2, v - 2.5), pt(-Lc / 2 + 2.2, v + 2.5), pt(-Lc / 2, v + 2.5)], fill=tl)
        if blink and int(t * 3.2) % 2 == 0:
            for uu in (Lc / 2 - 1.5, -Lc / 2 + 1.5):
                q = pt(uu, -Wc / 2 - 1)
                r = max(2.0, 3.2 * k)
                d.ellipse([q[0] - r, q[1] - r, q[0] + r, q[1] + r], fill=(255, 160, 20, 255))

    snap = self.frames_data[min(f, len(self.frames_data) - 1)]

    def lvl(c):
        e = c[5]
        if e <= 0.015:
            return 0
        if abs(c[2]) <= 42 and abs(c[3]) < 350 and c[0] != "x":
            return 2 if (abs(c[2]) <= 42 and abs(c[3]) < 350 and not (math.hypot(c[2], c[3]) < ROUT + 8 and lb > 0.02 and abs(abs(c[2]) - RR) > 80)) else 1
        return 1

    # ground cars
    for c in sorted([c for c in snap if lvl(c) == 0], key=lambda c: c[3]):
        car(c)
    # --- elevated ring (level 1) and its ramps
    if lb > 0.01:
        h = 0.5 * lb
        n = 64
        for pass_ in ("shadow", "deck"):
            for i in range(n):
                a0, a1_ = i * 2 * math.pi / n, (i + 1) * 2 * math.pi / n
                q = []
                for (rad, aa) in ((RIN - 4, a0), (ROUT + 4, a0), (ROUT + 4, a1_), (RIN - 4, a1_)):
                    if pass_ == "shadow":
                        q.append(P(rad * math.cos(aa) + 10 * h, rad * math.sin(aa) + 16 * h))
                    else:
                        q.append(P(rad * math.cos(aa), rad * math.sin(aa), h))
                d.polygon(q, fill=(10, 14, 20, 70) if pass_ == "shadow" else DECK + (255,))
        for i in range(n):
            a0, a1_ = i * 2 * math.pi / n, (i + 1) * 2 * math.pi / n
            for rad in (ROUT + 2, RIN - 2):
                d.line([P(rad * math.cos(a0), rad * math.sin(a0), h), P(rad * math.cos(a1_), rad * math.sin(a1_), h)], fill=(214, 216, 220, 255), width=max(1, int(2.6 * k)))
            if i % 2 == 0:
                d.line([P(RR * math.cos(a0), RR * math.sin(a0), h), P(RR * math.cos(a1_), RR * math.sin(a1_), h)], fill=WHITE + (200,), width=max(1, int(1.8 * k)))
        # ramps up to the ring on every arm (one strip per lane)
        for (lx, ly, ax, ay) in ((-51, -1, 0, -1), (51, 1, 0, 1), (51, -1, 0, -1), (-51, 1, 0, 1), (-1, 17, -1, 0), (1, -17, 1, 0), (-1, -17, -1, 0), (1, 17, 1, 0)):
            pass
        for lane_c, axis in ((-51, "v-"), (51, "v+"), (51, "v-"), (-51, "v+"), (17, "h-"), (-17, "h+"), (-17, "h-"), (17, "h+")):
            seg = 12
            for i in range(seg):
                d0 = ROUT + 150 - i * (150 / seg)
                d1 = d0 - 150 / seg
                hh0 = h * smooth((ROUT + 150 - d0) / 150.0)
                hh1 = h * smooth((ROUT + 150 - d1) / 150.0)
                sgn = -1 if axis.endswith("-") else 1
                if axis[0] == "v":
                    pts0 = [(lane_c - 17, sgn * d0), (lane_c + 17, sgn * d0), (lane_c + 17, sgn * d1), (lane_c - 17, sgn * d1)]
                else:
                    pts0 = [(sgn * d0, lane_c - 17), (sgn * d0, lane_c + 17), (sgn * d1, lane_c + 17), (sgn * d1, lane_c - 17)]
                hs = [hh0, hh0, hh1, hh1]
                d.polygon([P(px, py, hq) for (px, py), hq in zip(pts0, hs)], fill=(98, 102, 114, int(255 * min(1, lb * 2))))
    for c in sorted([c for c in snap if lvl(c) == 1], key=lambda c: c[3]):
        car(c)
    # --- flyover (level 2)
    db = self.deck_b(t)
    if db > 0.01:
        yy = -360.0
        step = 12.0
        for pass_ in ("shadow", "deck"):
            yy = -360.0
            while yy < 360.0:
                y1 = yy + step
                e0 = db * smooth((330 - abs(yy)) / 195.0)
                e1 = db * smooth((330 - abs(y1)) / 195.0)
                if pass_ == "shadow":
                    q = [P(-38 + 10 * e0, yy + 16 * e0), P(38 + 10 * e0, yy + 16 * e0), P(38 + 10 * e1, y1 + 16 * e1), P(-38 + 10 * e1, y1 + 16 * e1)]
                    d.polygon(q, fill=(10, 14, 20, 64))
                else:
                    q = [P(-38, yy, e0), P(38, yy, e0), P(38, y1, e1), P(-38, y1, e1)]
                    d.polygon(q, fill=DECK + (255,))
                    for sx in (-1, 1):
                        d.polygon([P(sx * 36, yy, e0), P(sx * 38.5, yy, e0), P(sx * 38.5, y1, e1), P(sx * 36, y1, e1)], fill=(214, 216, 220, 255))
                    d.polygon([P(-1.4, yy, e0), P(1.4, yy, e0), P(1.4, y1, e1), P(-1.4, y1, e1)], fill=YEL + (255,))
                    if int(yy / step) % 2 == 0:
                        for sx in (-1, 1):
                            d.polygon([P(sx * 17 - 1, yy, e0), P(sx * 17 + 1, yy, e0), P(sx * 17 + 1, y1, e1), P(sx * 17 - 1, y1, e1)], fill=WHITE + (150,))
                yy = y1
    for c in sorted([c for c in snap if lvl(c) == 2], key=lambda c: c[3]):
        car(c)

    out = im.resize((OW, OH), Image.LANCZOS)
    # a warm light for the closing wide shot
    ea = self.at("end", t, 4.0) * 0.16
    if ea > 0.005:
        out = Image.blend(out, Image.new("RGB", (OW, OH), (255, 196, 120)), ea * 0.7)
    return out


# ============================================================================== sound
def make_sfx(total, lines, timing, music=True):
    import make_twist as mt
    SR = mt.SR
    n = int(total * SR)
    rng = np.random.RandomState(9)
    out = np.zeros(n, np.float32)
    nz = lambda: (lambda x: x / (np.std(x) + 1e-6))(rng.randn(n).astype(np.float32))
    bed = mt.env_curve(n, [(0, 0), (1.0, 1.0), (total - 2.0, 1.0), (total, 0.0)])
    out += mt.bandpass(nz(), 45, 240) * 0.07 * bed
    out += mt.bandpass(nz(), 800, 3000) * 0.008 * bed
    seen = set()
    for ln, tm in zip(lines, timing):
        b = ln["beat"]
        t0 = tm[0]
        if b in seen:
            continue
        seen.add(b)
        k = int(0.7 * SR)
        tt_ = np.arange(k) / SR
        thump = np.sin(2 * np.pi * 70 * tt_) * np.exp(-tt_ / 0.2) * 0.30
        burst = mt.bandpass(rng.randn(k).astype(np.float32), 700, 3500) * np.exp(-tt_ / 0.09) * 0.10
        mt.put(out, (thump + burst).astype(np.float32), t0 + 0.2)
        if b in ("wait", "busy", "stuck", "heavy"):
            for h in rng.uniform(t0 + 0.8, t0 + 5.0, 3):
                f1 = rng.choice([392, 415, 440, 466])
                dd = rng.uniform(0.18, 0.4)
                mt.put(out, (mt.tone(f1, dd, "square") + 0.8 * mt.tone(f1 * 1.26, dd, "square")).astype(np.float32) * 0.04, h)
        if b == "narrow":
            for h in (t0 + 3.4, t0 + 3.75):
                mt.put(out, (mt.tone(415, 0.28, "square") + 0.8 * mt.tone(523, 0.28, "square")).astype(np.float32) * 0.05, h)
    if music:
        out += mt.make_music(total, None, None)
    return out
