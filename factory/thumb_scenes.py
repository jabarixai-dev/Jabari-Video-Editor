"""Procedural cinematic backgrounds for thumbnails (free, no downloads). Each returns an RGB PIL image."""
import math, random
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

def _noise(W, H, rng, scales=(4, 8, 16, 32), gain=0.55):
    out = np.zeros((H, W), np.float32); amp = 1.0; tot = 0
    for s in scales:
        a = rng.random((max(2, H * s // W + 2), s + 2)).astype(np.float32)
        im = Image.fromarray((a * 255).astype(np.uint8)).resize((W, H), Image.BICUBIC)
        out += np.asarray(im, np.float32) / 255 * amp; tot += amp; amp *= gain
    return out / tot

def _lerp(c1, c2, t):
    t = np.clip(t, 0, 1)[..., None]
    return np.array(c1, np.float32) * (1 - t) + np.array(c2, np.float32) * t

def _rays(W, H, cx, cy, n=22, sharp=10, rng=None, spread=1.0):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    ang = np.arctan2(yy - cy, xx - cx)
    r = np.hypot(xx - cx, yy - cy) / max(W, H)
    ph = (rng or random.Random(1)).uniform(0, 6.28)
    a = (np.sin(ang * n + ph) * 0.5 + 0.5) ** sharp + 0.5 * (np.sin(ang * n * 0.37 + ph * 2) * 0.5 + 0.5) ** sharp
    return a * np.exp(-r * 1.6 / spread)

def _glow(W, H, cx, cy, rad):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    return np.exp(-(((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * rad ** 2)))

def _embers(img, rng, n, col, yfrac=(0.2, 1.0)):
    W, H = img.size; lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    for _ in range(n):
        x = rng.uniform(0, W); y = rng.uniform(H * yfrac[0], H * yfrac[1]); r = rng.choice([1, 1, 2, 2, 3])
        a = int(rng.uniform(120, 255)); d.ellipse((x - r, y - r, x + r, y + r), fill=col + (a,))
    lay = lay.filter(ImageFilter.GaussianBlur(0.8))
    base = img.convert("RGBA"); base.alpha_composite(lay)
    return base.convert("RGB")

def _crowd(img, rng, base_y, color=(6, 4, 6), n=46, hands=0.55, scale=1.0):
    W, H = img.size; d = ImageDraw.Draw(img)
    for row in range(3):
        k = (0.7 + row * 0.3) * scale; y0 = base_y + (2 - row) * H * 0.035
        for i in range(n):
            x = rng.uniform(-20, W + 20); hr = H * 0.028 * k
            d.ellipse((x - hr, y0 - hr * 2.6, x + hr, y0 - hr * 0.6), fill=color)          # head
            d.ellipse((x - hr * 2.0, y0 - hr * 0.9, x + hr * 2.0, y0 + hr * 6), fill=color)   # shoulders
            if rng.random() < hands:
                for s in (-1, 1):
                    if rng.random() < .8:
                        hx = x + s * hr * rng.uniform(1.6, 3.4); hy = y0 - hr * rng.uniform(4.5, 7.5)
                        d.line([(x + s * hr * 1.5, y0 + hr * 0.4), (hx, hy)], fill=color, width=max(3, int(hr * .55)))
                        d.ellipse((hx - hr * .38, hy - hr * .5, hx + hr * .38, hy + hr * .3), fill=color)
    d.rectangle((0, base_y + H * 0.09, W, H), fill=color)

def _cross(img, cx, cy, h, color=(8, 6, 8)):
    d = ImageDraw.Draw(img); w = h * 0.09
    d.rectangle((cx - w / 2, cy - h, cx + w / 2, cy), fill=color)
    d.rectangle((cx - h * 0.32, cy - h * 0.72, cx + h * 0.32, cy - h * 0.72 + w), fill=color)

def _vignette(a, strength=0.55):
    H, W = a.shape[:2]; yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.hypot((xx - W / 2) / (W / 2), (yy - H / 2) / (H / 2))
    return a * (1 - strength * np.clip(r - 0.35, 0, 1.2) ** 1.6)[..., None]

def _finish(a, rng, grain=6):
    a = _vignette(a)
    a = a + rng.normal(0, grain, a.shape[:2])[..., None]
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))

def sunrise_crowd(W, H, seed="x"):
    """Orange sunrise over a crowd with raised hands."""
    rng_py = random.Random(seed); rng = np.random.default_rng(abs(hash(seed)) % (2**32))
    sy = H * 0.62; yy = np.mgrid[0:H, 0:W][0].astype(np.float32)
    a = _lerp((14, 6, 10), (255, 120, 30), (yy / H) ** 1.6 * 1.4)
    sun = _glow(W, H, W * 0.5, sy, H * 0.32)
    a = a + sun[..., None] * np.array([255, 190, 90], np.float32) * 0.9
    a = a + (_rays(W, H, W * 0.5, sy, 26, 9, rng_py) * 0.8)[..., None] * np.array([255, 170, 70], np.float32)
    cl = _noise(W, H, rng) ; a = a * (0.75 + 0.5 * cl[..., None] * (1 - yy / H)[..., None])
    img = _finish(a, rng)
    _crowd(img, rng_py, H * 0.80, n=44, hands=0.5, scale=0.85)
    return _embers(img, rng_py, 90, (255, 190, 90), (0.1, 0.8))

def cross_hill(W, H, seed="x"):
    """Teal/orange dusk sky, big glowing cross on a hill."""
    rng_py = random.Random(seed); rng = np.random.default_rng(abs(hash(seed)) % (2**32))
    yy = np.mgrid[0:H, 0:W][0].astype(np.float32); cx, cy = W * 0.5, H * 0.58
    a = _lerp((8, 40, 60), (255, 140, 50), (yy / H) ** 1.3 * 1.15)
    a = a + _glow(W, H, cx, cy - H * 0.2, H * 0.4)[..., None] * np.array([255, 200, 120], np.float32)
    a = a + (_rays(W, H, cx, cy - H * 0.22, 18, 12, rng_py) * 0.9)[..., None] * np.array([255, 210, 140], np.float32)
    cl = _noise(W, H, rng, (3, 6, 12)); a = a * (0.7 + 0.6 * cl[..., None] * (1 - (yy / H)) [..., None])
    img = _finish(a, rng); d = ImageDraw.Draw(img)
    pts = [(0, H)]; 
    for x in range(0, W + 20, 20):
        pts.append((x, H * 0.84 - H * 0.08 * math.exp(-((x - cx) / (W * 0.25)) ** 2) + rng_py.uniform(-6, 6)))
    pts.append((W, H)); d.polygon(pts, fill=(8, 6, 8))
    _cross(img, cx, H * 0.80, H * 0.26)
    return _embers(img, rng_py, 60, (255, 200, 120), (0.15, 0.85))

def fire_smoke(W, H, seed="x"):
    """Dark with a burning orange glow rising from below, smoke and sparks."""
    rng_py = random.Random(seed); rng = np.random.default_rng(abs(hash(seed)) % (2**32))
    yy = np.mgrid[0:H, 0:W][0].astype(np.float32)
    sm = _noise(W, H, rng, (3, 6, 12, 24))
    heat = np.clip(((yy / H) - 0.25 + (sm - 0.5) * 0.7) * 1.5, 0, 1) ** 1.8
    a = _lerp((6, 4, 6), (255, 110, 20), heat) + _glow(W, H, W * 0.5, H * 1.02, H * 0.5)[..., None] * np.array([255, 150, 50], np.float32) * 0.6
    img = _finish(a, rng)
    return _embers(img, rng_py, 220, (255, 170, 60), (0.0, 1.0))

def heaven_beams(W, H, seed="x"):
    """Gold V-shaped beams of light from above on a dark warm background."""
    rng_py = random.Random(seed); rng = np.random.default_rng(abs(hash(seed)) % (2**32))
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    a = _lerp((10, 6, 4), (70, 36, 10), yy / H)
    cx = W * 0.5
    a = a + _glow(W, H, cx, -H * 0.05, H * 0.7)[..., None] * np.array([255, 225, 150], np.float32) * 1.1
    a = a + (_rays(W, H, cx, -H * 0.1, 16, 14, rng_py, 1.6) * 1.0)[..., None] * np.array([255, 210, 120], np.float32)
    cl = _noise(W, H, rng, (3, 6, 12)); a = a * (0.8 + 0.4 * cl[..., None])
    return _embers(_finish(a, rng), rng_py, 70, (255, 230, 160), (0.0, 1.0))

SCENES = {
    "sunrise_crowd": (sunrise_crowd, (255, 150, 40), "R"),
    "cross_hill": (cross_hill, (255, 184, 70), "R"),
    "fire_smoke": (fire_smoke, (255, 120, 30), "L"),
    "heaven_beams": (heaven_beams, (255, 214, 110), "R"),
}
NAMES = list(SCENES)
