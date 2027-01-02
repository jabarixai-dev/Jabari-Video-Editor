"""Poster-style thumbnail: Jabari's cut-out portrait + big stacked headline with one accent word.
Different style (colours / side / light) for every video, picked from the headline text.
  thumb_poster.py out.jpg "Forget the old me" [--small "forget"] [--tag "New mindset. New life."] [--vertical] [--style N]"""
import argparse, hashlib, random
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops

ROOT = Path(__file__).resolve().parent.parent
FONT = str(ROOT / "assets" / "fonts" / "Montserrat.ttf")
FONT_I = FONT
STYLES = [  # name, bg top, bg bottom, accent, beam, person side
    ("ember",   (10, 8, 8),   (58, 30, 16),  (226, 98, 20),  (255, 170, 90),  "R"),
    ("gold",    (6, 8, 16),   (32, 26, 8),   (240, 190, 60), (255, 220, 120), "L"),
    ("royal",   (4, 10, 28),  (10, 40, 86),  (70, 200, 255), (130, 190, 255), "R"),
    ("crimson", (10, 4, 6),   (70, 10, 16),  (255, 64, 64),  (255, 120, 110), "L"),
    ("emerald", (4, 14, 10),  (10, 58, 40),  (120, 230, 90), (190, 255, 160), "R"),
    ("violet",  (12, 6, 26),  (56, 20, 96),  (214, 120, 255), (230, 170, 255), "L"),
]

def font(size, weight=800, italic=False):
    f = ImageFont.truetype(FONT_I if italic else FONT, size)
    try: f.set_variation_by_axes([weight])
    except Exception: pass
    return f

def grad(size, top, bot):
    w, h = size
    col = Image.linear_gradient("L").resize((w, h))
    return Image.composite(Image.new("RGB", size, bot), Image.new("RGB", size, top), col)

SACRED = {"god", "jesus", "christ", "lord", "he", "him", "his", "father", "son", "spirit", "holy", "bible", "savior", "saviour", "jehovah", "yahweh", "amen", "i"}

def sacred_case(text):
    """lower-case text, but God/Jesus/Lord/He... always keep their capital first letter."""
    out = []
    for w in text.split(" "):
        core = w.strip(".,?!:;\"'")
        out.append(w.replace(core, core.capitalize(), 1) if core.lower() in SACRED else w)
    return " ".join(out)

def headline_lines(text):
    if "/" in text: return [x.strip() for x in text.split("/") if x.strip()]
    words = text.split()
    if len(words) <= 1: return words
    n = 2 if len(words) <= 4 else 3
    per = -(-len(words) // n)
    return [" ".join(words[i:i + per]) for i in range(0, len(words), per)]

def make(out, headline, small="", tag="", vertical=False, style=None, brand="GOD & I", upper=None):
    W, H = (720, 1280) if vertical else (1280, 720)
    if style is None:
        style = int(hashlib.md5(headline.lower().encode()).hexdigest(), 16) % (len(STYLES) + 4)
    rnd = random.Random(headline)
    scene = None
    if style is not None and style >= len(STYLES):
        import thumb_scenes
        scene = thumb_scenes.NAMES[(style - len(STYLES)) % len(thumb_scenes.NAMES)]
        fn, acc, side = thumb_scenes.SCENES[scene]
        name = scene
        im = fn(W, H, headline).convert("RGBA")
    else:
        name, top, bot, acc, beam, side = STYLES[style % len(STYLES)]
        im = grad((W, H), top, bot).convert("RGBA")
        bx = W * (0.8 if side == "R" else 0.2)
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        d.polygon([(bx - W * .05, -20), (bx + W * .12, -20), (bx + W * .42, H), (bx - W * .3, H)], fill=beam + (60,))
        im.alpha_composite(lay.filter(ImageFilter.GaussianBlur(45)))
    if vertical: side = "R"
    # person
    p = Image.open(ROOT / "assets" / "jabari-cutout.png").convert("RGBA")
    ph = int(H * (1.02 if not vertical else 0.68)); pw = int(p.width * ph / p.height)
    p = p.resize((pw, ph), Image.LANCZOS)
    px = W - pw - int(W * 0.03) if side == "R" else int(W * 0.03)
    py = H - int(ph * 0.93)
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0)); glow.paste(Image.new("RGBA", p.size, acc + (255,)), (px, py), p.split()[3])
    glow = glow.filter(ImageFilter.GaussianBlur(28)); glow.putalpha(glow.split()[3].point(lambda v: int(v * .45)))
    im.alpha_composite(glow)
    im.alpha_composite(p, (px, py))
    if scene:   # darken behind the words so they stay readable on bright scenes
        ov = Image.new("L", (W, H), 0); od = ImageDraw.Draw(ov)
        for x in range(W):
            t = x / W if side == "R" else 1 - x / W      # 0 at the text edge
            od.line([(x, 0), (x, H)], fill=int(190 * max(0, 1 - t / 0.66) ** 1.3))
        if vertical: ov = Image.linear_gradient("L").rotate(180).resize((W, H)).point(lambda v: int(v * .75))
        dark = Image.new("RGBA", (W, H), (0, 0, 0, 255)); dark.putalpha(ov); im.alpha_composite(dark)
    # text block: measured so everything fits inside the frame and is centred vertically
    dr = ImageDraw.Draw(im)
    tx = int(W * 0.06) if side == "R" else W - int(W * 0.06)
    anchor = "l" if side == "R" else "r"
    textw = (W - pw - int(W * 0.12)) if not vertical else int(W * 0.86)
    up = (rnd.random() < .5) if upper is None else upper
    lines = headline_lines(headline.upper() if up else headline.lower())
    if not up: lines = [sacred_case(l) for l in lines]
    tags = [t.strip().upper() for t in tag.split("|") if t.strip()]
    fs = int(H * (0.2 if not vertical else 0.125))
    def total(fs):
        h = (fs * .55 if small else 0) + fs * len(lines) + fs * .24 + fs * .42 + fs * .22 + fs * .3 * len(tags)
        return h
    while fs > 24 and (max(dr.textlength(l, font=font(fs)) for l in lines) > textw or total(fs) > H * (0.84 if not vertical else 0.5)): fs = int(fs * .95)
    y = int(max(H * 0.06, (H - total(fs)) / 2)) if not vertical else int(H * 0.07)
    if small:
        sf = font(int(fs * .42), 700); dr.text((tx, y), sacred_case(small.lower()), font=sf, fill=(255, 255, 255, 255), anchor=anchor + "a"); y += int(fs * .55)
    for i, l in enumerate(lines):
        last = i == len(lines) - 1
        dr.text((tx, y), l, font=font(fs), fill=(acc if last else (255, 255, 255)) + (255,), anchor=anchor + "a", stroke_width=max(2, fs // 40), stroke_fill=(0, 0, 0, 200))
        y += int(fs * 1.0)
    y += int(fs * .24)
    dr.text((tx, y), brand, font=font(int(fs * .2), 700), fill=acc + (255,), anchor=anchor + "a"); y += int(fs * .42)
    dr.line([(tx, y), (tx + int(fs * .5) * (1 if side == "R" else -1), y)], fill=acc + (255,), width=3); y += int(fs * .22)
    for tl in tags:
        dr.text((tx, y), tl, font=font(int(fs * .2), 600), fill=(255, 255, 255, 235), anchor=anchor + "a"); y += int(fs * .3)
    im.convert("RGB").save(out, quality=90)
    return name

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("out"); ap.add_argument("headline")
    ap.add_argument("--small", default=""); ap.add_argument("--tag", default="")
    ap.add_argument("--vertical", action="store_true"); ap.add_argument("--style", type=int)
    a = ap.parse_args(); print(make(a.out, a.headline, a.small, a.tag, a.vertical, a.style))
