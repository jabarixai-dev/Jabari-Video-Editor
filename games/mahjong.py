#!/usr/bin/env python3
"""
Self-playing tile-matching Mahjong (solitaire style), 720x1280, 60 s.
The board is always solvable: it is built by playing the game backwards. Every pair is highlighted,
joined by a golden line and removed with sparkles. Symbols are drawn by hand (dots, bamboo, shapes).
"""
import math
import random
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import marble_race as mr  # noqa: E402  (fonts and wav writer)

W, H, FPS = 720, 1280, 30
DURATION = 60.0
TW, TH, DEP = 84, 108, 10          # tile face size and 3D depth
COLS, ROWS = 6, 7
BX, BY = (W - COLS * TW) // 2 - 6, 330   # board origin
LAYER_SHIFT = 7                    # each higher layer sits a little up-left
START, END_PAIRS = 6.0, 47.5       # pair removal runs between these times
HIGHLIGHT, REMOVE = 0.55, 0.30

# ---------------------------------------------------------------- layout
def positions():
    pos = []
    for r in range(ROWS):
        for c in range(COLS):
            if (c, r) in ((0, 0), (COLS - 1, 0), (0, ROWS - 1), (COLS - 1, ROWS - 1)):
                continue
            pos.append((0, c, r))
    for r in range(1, ROWS - 1):
        for c in range(1, COLS - 1):
            if (c, r) in ((1, 1), (COLS - 2, 1), (1, ROWS - 2), (COLS - 2, ROWS - 2)):
                continue
            pos.append((1, c, r))
    for r in range(2, ROWS - 2):
        for c in range(2, COLS - 2):
            pos.append((2, c, r))
    return pos


def is_free(p, alive):
    l, c, r = p
    if (l + 1, c, r) in alive:
        return False
    return (l, c - 1, r) not in alive or (l, c + 1, r) not in alive


def build_solution(rng):
    """-> list of pairs [(posA, posB), ...] in a valid removal order."""
    allpos = positions()
    for _ in range(500):
        alive = set(allpos)
        pairs = []
        while alive:
            free = [p for p in alive if is_free(p, alive)]
            if len(free) < 2:
                break
            a, b = rng.sample(free, 2)
            pairs.append((a, b))
            alive.discard(a)
            alive.discard(b)
        if not alive:
            return pairs
    raise RuntimeError("could not build a solvable board")


# ---------------------------------------------------------------- tiles
DOT_COLORS = [(196, 30, 58), (20, 120, 70), (28, 70, 160)]
SYMS = [("dots", n) for n in range(1, 7)] + [("bamboo", n) for n in range(1, 6)] + \
       [("flower", 0), ("star", 0), ("diamond", 0), ("wave", 0), ("moon", 0), ("sun", 0)]


def _dots(d, cx, cy, n, w, h):
    layouts = {1: [(0, 0)], 2: [(0, -1), (0, 1)], 3: [(-1, -1), (0, 0), (1, 1)],
               4: [(-1, -1), (1, -1), (-1, 1), (1, 1)], 5: [(-1, -1), (1, -1), (0, 0), (-1, 1), (1, 1)],
               6: [(-1, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (1, 1)]}
    pts = layouts[n]
    big = n == 1
    for i, (gx, gy) in enumerate(pts):
        x, y = cx + gx * w * 0.24, cy + gy * h * 0.22
        r = (w * 0.30) if big else (w * 0.115)
        col = DOT_COLORS[(i + n) % 3] if not big else DOT_COLORS[0]
        d.ellipse((x - r, y - r, x + r, y + r), fill=col, outline=(30, 30, 30), width=2)
        d.ellipse((x - r * 0.45, y - r * 0.45, x + r * 0.45, y + r * 0.45), outline=(255, 235, 200), width=2)


def _bamboo(d, cx, cy, n, w, h):
    cols = [(20, 120, 70), (196, 30, 58), (20, 120, 70)]
    per = {1: [1], 2: [2], 3: [3], 4: [2, 2], 5: [2, 1, 2]}[n]
    gap_x = w * 0.2
    x0 = cx - gap_x * (len(per) - 1) / 2
    for i, k in enumerate(per):
        x = x0 + i * gap_x
        sh = h * 0.55 / max(k, 1) if k > 1 else h * 0.5
        y0 = cy - (k * sh) / 2 if k > 1 else cy - sh / 2
        for j in range(k):
            top = y0 + j * sh + (3 if k > 1 else 0)
            d.rounded_rectangle((x - w * 0.06, top, x + w * 0.06, top + sh - (6 if k > 1 else 0)), 5,
                                fill=cols[(i + j) % 3], outline=(20, 50, 30), width=2)
            d.line((x - w * 0.06, top + (sh - 6) / 2, x + w * 0.06, top + (sh - 6) / 2), fill=(240, 240, 220), width=2)


def _shape(d, cx, cy, name, w, h):
    s = w * 0.30
    if name == "flower":
        for k in range(6):
            a = k * math.pi / 3
            x, y = cx + math.cos(a) * s * 0.75, cy + math.sin(a) * s * 0.75
            d.ellipse((x - s * 0.45, y - s * 0.45, x + s * 0.45, y + s * 0.45), fill=(214, 60, 120), outline=(120, 20, 60), width=2)
        d.ellipse((cx - s * 0.35, cy - s * 0.35, cx + s * 0.35, cy + s * 0.35), fill=(250, 200, 40), outline=(150, 100, 0), width=2)
    elif name == "star":
        pts = []
        for k in range(10):
            rr = s * 1.25 if k % 2 == 0 else s * 0.55
            a = -math.pi / 2 + k * math.pi / 5
            pts.append((cx + math.cos(a) * rr, cy + math.sin(a) * rr))
        d.polygon(pts, fill=(240, 170, 20), outline=(130, 80, 0))
    elif name == "diamond":
        d.polygon([(cx, cy - s * 1.35), (cx + s, cy), (cx, cy + s * 1.35), (cx - s, cy)], fill=(40, 120, 200), outline=(10, 50, 110))
        d.polygon([(cx, cy - s * 0.7), (cx + s * 0.5, cy), (cx, cy + s * 0.7), (cx - s * 0.5, cy)], outline=(220, 240, 255), width=2)
    elif name == "wave":
        for k in range(3):
            y = cy + (k - 1) * s * 0.75
            pts = [(cx - s * 1.1 + i * s * 0.22, y + math.sin(i * 0.9) * s * 0.28) for i in range(11)]
            d.line(pts, fill=(30, 110, 190), width=7, joint="curve")
    elif name == "moon":
        d.ellipse((cx - s * 1.1, cy - s * 1.1, cx + s * 1.1, cy + s * 1.1), fill=(235, 200, 70), outline=(130, 100, 0))
        d.ellipse((cx - s * 0.5, cy - s * 1.2, cx + s * 1.5, cy + s * 0.9), fill=(250, 246, 232))
    elif name == "sun":
        for k in range(12):
            a = k * math.pi / 6
            d.line((cx + math.cos(a) * s * 0.8, cy + math.sin(a) * s * 0.8, cx + math.cos(a) * s * 1.3, cy + math.sin(a) * s * 1.3),
                   fill=(230, 110, 20), width=5)
        d.ellipse((cx - s * 0.7, cy - s * 0.7, cx + s * 0.7, cy + s * 0.7), fill=(245, 170, 30), outline=(150, 80, 0), width=2)


def make_tile(sym):
    """RGBA sprite (TW+DEP, TH+DEP): green 3D side + ivory face with the symbol."""
    S = 3
    img = Image.new("RGBA", ((TW + DEP) * S, (TH + DEP) * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    rad = 14 * S
    d.rounded_rectangle((DEP * S, DEP * S, (TW + DEP) * S - 1, (TH + DEP) * S - 1), rad, fill=(24, 96, 74), outline=(10, 50, 40), width=2 * S)
    d.rounded_rectangle((0, 0, TW * S, TH * S), rad, fill=(252, 246, 228), outline=(150, 135, 100), width=2 * S)
    d.rounded_rectangle((5 * S, 5 * S, (TW - 5) * S, (TH - 5) * S), rad - 4 * S, outline=(228, 218, 190), width=2 * S)
    kind, n = sym
    cx, cy, w, h = TW * S / 2, TH * S / 2, TW * S, TH * S
    if kind == "dots":
        _dots(d, cx, cy, n, w, h)
    elif kind == "bamboo":
        _bamboo(d, cx, cy, n, w, h)
    else:
        _shape(d, cx, cy, kind, w, h)
    return img.resize((TW + DEP, TH + DEP), Image.LANCZOS)


def make_glow():
    g = Image.new("RGBA", (TW + DEP + 60, TH + DEP + 60), (0, 0, 0, 0))
    d = ImageDraw.Draw(g)
    d.rounded_rectangle((26, 26, 26 + TW + DEP, 26 + TH + DEP), 18, fill=(255, 214, 90, 255))
    return g.filter(ImageFilter.GaussianBlur(10))


def tile_xy(p):
    l, c, r = p
    return BX + c * TW - l * LAYER_SHIFT, BY + r * TH - l * LAYER_SHIFT


# ---------------------------------------------------------------- the game
class Game:
    def __init__(self, seed, level):
        self.seed, self.level = seed, level
        rng = random.Random(seed * 7919 + level)
        self.pairs = build_solution(rng)
        types = rng.sample(SYMS, len(self.pairs) // 2)
        syms = types + types
        rng.shuffle(syms)
        self.sym = {}
        for (a, b), s in zip(self.pairs, syms):
            self.sym[a] = self.sym[b] = s
        n = len(self.pairs)
        self.t_start = [START + k * (END_PAIRS - START - HIGHLIGHT - REMOVE) / max(n - 1, 1) for k in range(n)]
        self.t_pop = [t + HIGHLIGHT for t in self.t_start]
        self.first_t = self.t_pop[-1] + REMOVE            # board cleared
        self.n = n
        # voice moments
        self.times = {"intro": 0.5}
        for name, frac in (("pegs", 0.12), ("ramps", 0.32), ("bars", 0.52), ("bumpers", 0.68), ("funnel", 0.86)):
            self.times[name] = self.t_start[min(int(frac * n), n - 1)]
        self.rng = random.Random(seed)

    # -- audio
    def audio(self, sr=24000):
        total = int(DURATION * sr)
        out = np.zeros(total, dtype=np.float32)

        def add(t, sig, gain=1.0):
            i = int(t * sr)
            if i < 0 or i >= total:
                return
            sig = sig[: total - i]
            out[i:i + len(sig)] += sig * gain

        def bell(freq, dur=0.55):
            t = np.arange(int(dur * sr)) / sr
            s = np.sin(2 * np.pi * freq * t) + 0.45 * np.sin(2 * np.pi * freq * 2.76 * t) + 0.2 * np.sin(2 * np.pi * freq * 5.4 * t)
            return (s * np.exp(-t * 7.5) * np.minimum(t * 800, 1)).astype(np.float32)

        def tick():
            t = np.arange(int(0.07 * sr)) / sr
            return (np.sin(2 * np.pi * 1900 * t) * np.exp(-t * 90) * 0.7 + np.sin(2 * np.pi * 320 * t) * np.exp(-t * 60)).astype(np.float32)

        pent = [261.63, 293.66, 329.63, 392.0, 440.0]
        rng = np.random.default_rng(self.seed)
        for k, (t0, tp) in enumerate(zip(self.t_start, self.t_pop)):
            add(t0, tick(), 0.30)
            add(t0 + 0.12, tick(), 0.22)
            octv = 2 if (k // 5) % 2 else 1
            add(tp, bell(pent[k % 5] * octv), 0.32)
            click = (rng.standard_normal(int(0.04 * sr)) * np.exp(-np.arange(int(0.04 * sr)) / (0.01 * sr))).astype(np.float32)
            add(tp, click, 0.18)
        for j, f in enumerate([523.25, 659.25, 783.99, 1046.5, 1318.5]):
            add(self.first_t + 0.1 + j * 0.13, bell(f, 1.1), 0.34)
        t = np.arange(total) / sr
        pad = (np.sin(2 * np.pi * 110 * t) + 0.6 * np.sin(2 * np.pi * 164.8 * t)) * 0.018 * (0.7 + 0.3 * np.sin(2 * np.pi * 0.12 * t))
        out += pad.astype(np.float32)
        out = np.tanh(out * 1.2)
        return out, sr

    # -- video
    def render(self, out_mp4, wav, level, seed, compact=True):
        rngp = random.Random(self.seed + 5)
        sprites = {s: make_tile(s) for s in set(self.sym.values())}
        glow = make_glow()
        f_title, f_small, f_big, f_mid = mr.font(26), mr.font(24, "Bold"), mr.font(70), mr.font(34)
        # felt background
        yy = np.linspace(0, 1, H)[:, None, None]
        xx = np.linspace(-1, 1, W)[None, :, None]
        base = np.array([12, 78, 62], dtype=np.float32) * (1 - yy * 0.55) + np.array([4, 28, 28], dtype=np.float32) * (yy * 0.55)
        base = base * (1 - 0.30 * xx ** 2) + 0.0
        bg = Image.fromarray(np.clip(np.broadcast_to(base, (H, W, 3)), 0, 255).astype(np.uint8))
        bd = ImageDraw.Draw(bg)
        for k in range(0, H, 64):                                   # faint felt weave
            bd.line((0, k, W, k), fill=(10, 66, 54), width=1)
        # static HUD overlay
        hud = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        hd = ImageDraw.Draw(hud)
        hd.rounded_rectangle((24, 22, 470, 112), 22, fill=(6, 24, 22, 185))
        hd.text((247, 50), f"MAHJONG  -  LEVEL {level}", font=f_title, fill=(255, 255, 255), anchor="mm")
        hd.text((247, 86), "MATCH THE PAIRS", font=f_small, fill=(255, 214, 102), anchor="mm")
        hd.rounded_rectangle((W - 46, 330, W - 30, H - 300), 8, fill=(255, 255, 255, 50))
        hd.rounded_rectangle((BX - 14, BY - 14, BX + COLS * TW + DEP + 8, BY + ROWS * TH + DEP + 8), 26, fill=(4, 40, 32, 150))
        hud_rgb, hud_a = hud.convert("RGB"), hud.split()[3]

        # drawing order: layer, then row, then column
        order = sorted(self.sym, key=lambda p: (p[0], p[2], p[1]))
        appear = {}
        for p in order:
            l, c, r = p
            appear[p] = 0.3 + l * 1.4 + (r * COLS + c) * 0.022
        pair_of = {}
        for k, (a, b) in enumerate(self.pairs):
            pair_of[a] = pair_of[b] = k
        confetti = [(rngp.random() * W, rngp.random() * 900, 60 + rngp.random() * 140, rngp.random() * 6.28,
                     rngp.choice([(255, 214, 102), (255, 90, 120), (120, 220, 255), (150, 255, 160), (255, 255, 255)])) for _ in range(90)]
        sparkles = {}
        for k, (a, b) in enumerate(self.pairs):
            sp = []
            for p in (a, b):
                x, y = tile_xy(p)
                for _ in range(10):
                    ang = rngp.random() * 6.28
                    v = 90 + rngp.random() * 220
                    sp.append((x + TW / 2, y + TH / 2, math.cos(ang) * v, math.sin(ang) * v - 60, rngp.choice([(255, 235, 140), (255, 255, 255), (255, 190, 80)])))
            sparkles[k] = sp

        ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                               "-i", "-", "-i", str(wav), "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                               "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(out_mp4)], stdin=subprocess.PIPE)
        nframes = int(DURATION * FPS)
        for f in range(nframes):
            t = f / FPS
            img = bg.copy()
            img.paste(hud_rgb, (0, 0), hud_a)
            d = ImageDraw.Draw(img)
            done = sum(1 for tp in self.t_pop if t >= tp + REMOVE)
            prog = done / self.n
            d.rounded_rectangle((W - 46, int((H - 300) - (H - 300 - 330) * prog), W - 30, H - 300), 8, fill=(255, 214, 102))
            # tiles
            line = None
            for p in order:
                ap = (t - appear[p]) / 0.35
                if ap <= 0:
                    continue
                k = pair_of[p]
                tp, ts = self.t_pop[k], self.t_start[k]
                scale, alpha, glow_k = min(1.0, 0.6 + 0.4 * ap) if ap < 1 else 1.0, min(1.0, ap), 0.0
                if t >= tp + REMOVE:
                    continue
                if t >= ts:
                    if t < tp:
                        glow_k = 0.55 + 0.45 * math.sin((t - ts) * 14)
                        scale = 1.0 + 0.05 * math.sin((t - ts) / HIGHLIGHT * math.pi)
                    else:
                        u = (t - tp) / REMOVE
                        scale, alpha = 1.0 + 0.25 * u - 0.9 * u * u, 1.0 - u
                x, y = tile_xy(p)
                spr = sprites[self.sym[p]]
                if glow_k > 0:
                    g = glow.copy()
                    g.putalpha(g.split()[3].point(lambda v, kk=glow_k: int(v * kk)))
                    img.paste(g, (int(x - 30), int(y - 30)), g)
                if scale != 1.0 or alpha < 1.0:
                    sw, sh = max(2, int(spr.width * scale)), max(2, int(spr.height * scale))
                    s2 = spr.resize((sw, sh), Image.BILINEAR)
                    if alpha < 1.0:
                        s2.putalpha(s2.split()[3].point(lambda v, a=alpha: int(v * a)))
                    img.paste(s2, (int(x + (spr.width - sw) / 2), int(y + (spr.height - sh) / 2)), s2)
                else:
                    img.paste(spr, (int(x), int(y)), spr)
            # golden line between the pair being matched, sparkles after pop
            for k in range(self.n):
                ts, tp = self.t_start[k], self.t_pop[k]
                if ts <= t < tp:
                    a, b = self.pairs[k]
                    (x1, y1), (x2, y2) = tile_xy(a), tile_xy(b)
                    d.line((x1 + TW / 2, y1 + TH / 2, x2 + TW / 2, y2 + TH / 2), fill=(255, 226, 120), width=5)
                if tp <= t < tp + 0.7:
                    u = t - tp
                    for (sx, sy, vx, vy, col) in sparkles[k]:
                        r = max(0.0, 5 * (1 - u / 0.7))
                        px, py = sx + vx * u, sy + vy * u + 260 * u * u
                        d.ellipse((px - r, py - r, px + r, py + r), fill=col)
            # finish card
            if t >= self.first_t:
                u = t - self.first_t
                a = min(1.0, u / 0.5)
                ov = Image.new("RGBA", (W, H), (0, 0, 0, int(120 * a)))
                img.paste(ov, (0, 0), ov)
                d = ImageDraw.Draw(img)
                cy = 700 + (1 - min(1, u / 0.5)) * 80
                d.rounded_rectangle((70, cy - 150, W - 70, cy + 150), 40, fill=(8, 36, 30), outline=(255, 214, 102), width=6)
                d.text((W // 2, cy - 70), "NIVEL", font=f_mid, fill=(255, 255, 255), anchor="mm")
                d.text((W // 2, cy), "COMPLETADO", font=mr.font(64), fill=(255, 214, 102), anchor="mm")
                d.text((W // 2, cy + 85), f"{self.n} PARES - LEVEL {level}", font=f_small, fill=(210, 255, 230), anchor="mm")
                for (cx0, cy0, sp, ph, col) in confetti:
                    y = (cy0 + sp * u * 2.2) % (H + 40) - 20
                    x = cx0 + math.sin(ph + u * 3) * 30
                    d.rectangle((x, y, x + 9, y + 14), fill=col)
            ff.stdin.write(img.tobytes())
        ff.stdin.close()
        ff.wait()


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="mahjong_sample.mp4")
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--level", type=int, default=1)
    a = ap.parse_args()
    g = Game(a.seed, a.level)
    audio, sr = g.audio()
    mr.write_wav("/tmp/mj.wav", audio, sr)
    g.render(a.out, "/tmp/mj.wav", a.level, a.seed)
    print("pairs", g.n, "clear at", round(g.first_t, 1))
