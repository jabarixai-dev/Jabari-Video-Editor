"""Put Jabari's portrait (gold ring) + 'God & I' on a thumbnail.jpg. Usage: thumb_face.py thumbnail.jpg [photo]"""
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter

def add_face(path, photo=None, brand="God & I"):
    path = Path(path)
    photo = Path(photo or Path(__file__).resolve().parent.parent / "assets" / "host-jabari.jpg")
    if not path.exists() or not photo.exists():
        return False
    im = Image.open(path).convert("RGB")
    W, H = im.size
    d = int(min(W, H) * (0.34 if W > H else 0.24))
    face = Image.open(photo).convert("RGB").resize((d, d), Image.LANCZOS)
    ring = max(6, d // 22)
    big = Image.new("RGBA", (d + 2 * ring, d + 2 * ring), (0, 0, 0, 0))
    bd = ImageDraw.Draw(big)
    bd.ellipse((0, 0, big.width - 1, big.height - 1), fill=(232, 184, 64, 255))
    m = Image.new("L", (d, d), 0); ImageDraw.Draw(m).ellipse((0, 0, d - 1, d - 1), fill=255)
    big.paste(face, (ring, ring), m)
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    mg = int(min(W, H) * 0.04)
    x, y = W - big.width - mg, H - big.height - mg   # bottom-right corner
    ImageDraw.Draw(sh).ellipse((x - 6, y + 4, x + big.width + 6, y + big.height + 14), fill=(0, 0, 0, 150))
    sh = sh.filter(ImageFilter.GaussianBlur(12))
    base = im.convert("RGBA"); base.alpha_composite(sh); base.alpha_composite(big, (x, y))
    dr = ImageDraw.Draw(base)
    fs = max(18, int(d * 0.2))
    try:
        f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", fs)
    except Exception:
        f = ImageFont.load_default()
    tw = dr.textlength(brand, font=f)
    bx, by = x + big.width / 2 - tw / 2, y - fs * 1.5
    dr.rounded_rectangle((bx - fs * .5, by - fs * .2, bx + tw + fs * .5, by + fs * 1.3), radius=fs * .5, fill=(10, 10, 14, 220), outline=(232, 184, 64, 255), width=3)
    dr.text((bx, by), brand, font=f, fill=(255, 255, 255, 255))
    base.convert("RGB").save(path, quality=90)
    return True

if __name__ == "__main__":
    print(add_face(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None))
