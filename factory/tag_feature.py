"""Draws a small label ("Feature: Quiz") on a finished video, so a presentation shows which app feature made it.
Usage: python factory/tag_feature.py out/video.mp4 '<lesson json>'   (does nothing when the lesson has no feature_tag)"""
import json
import os
import subprocess
import sys

from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(__file__))


def main():
    video = sys.argv[1]
    try:
        tag = str(json.loads(sys.argv[2] if len(sys.argv) > 2 else "{}").get("feature_tag") or "").strip()
    except Exception:
        tag = ""
    if not tag or not os.path.exists(video):
        return
    pr = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                         "-of", "csv=p=0", video], capture_output=True, text=True).stdout.strip().split(",")
    W, H = int(pr[0]), int(pr[1])
    S = W / 1280.0 if W >= H else W / 720.0
    try:
        import make_robots as mr
        font = mr.get_font(max(14, int(24 * S)))
    except Exception:
        from PIL import ImageFont
        font = ImageFont.load_default()
    text = f"Feature: {tag}"
    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    l, t, r, b = probe.textbbox((0, 0), text, font=font)
    pad = int(14 * S)
    w, h = r - l + pad * 2, b - t + pad * 2
    pill = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(pill)
    d.rounded_rectangle((0, 0, w - 1, h - 1), radius=h // 2, fill=(15, 15, 30, 205), outline=(255, 190, 40, 255), width=max(2, int(2 * S)))
    d.text((pad - l, pad - t), text, font=font, fill=(255, 255, 255, 255))
    png = video + ".tag.png"
    pill.save(png)
    tmp = video + ".tagged.mp4"
    m = int(24 * S)
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", video, "-loop", "1", "-i", png, "-filter_complex", f"[0:v][1:v]overlay=W-w-{m}:{m}:shortest=1",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", tmp]
    subprocess.run(cmd, check=True)
    os.replace(tmp, video)
    os.remove(png)
    print(f"Label added: {text}")


if __name__ == "__main__":
    main()
