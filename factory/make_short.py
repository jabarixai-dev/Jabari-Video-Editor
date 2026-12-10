#!/usr/bin/env python3
"""
Cuts a vertical 9:16 Short out of a finished video.
  make_short.py video.mp4 --start 12:30 --length 45 --mode fit --out short.mp4
mode fit  : the whole picture, centred, on a blurred copy of itself (nothing is cut off, captions stay readable)
mode crop : fills the screen (cuts the sides of a horizontal video)
A video that is already vertical is only cut.
"""
import argparse
import json
import subprocess
import sys


def secs(t):
    t = str(t).strip()
    if not t:
        return 0.0
    parts = [float(x) for x in t.split(":")]
    out = 0.0
    for x in parts:
        out = out * 60 + x
    return out


def probe(path):
    j = json.loads(subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)],
                                  check=True, capture_output=True, text=True).stdout)
    v = [s for s in j["streams"] if s["codec_type"] == "video"][0]
    return int(v["width"]), int(v["height"]), float(j["format"]["duration"]), any(s["codec_type"] == "audio" for s in j["streams"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--start", default="0")
    ap.add_argument("--length", type=float, default=45)
    ap.add_argument("--mode", default="fit", choices=["fit", "crop"])
    ap.add_argument("--out", default="short.mp4")
    a = ap.parse_args()
    w, h, dur, has_audio = probe(a.video)
    start = secs(a.start)
    if start >= dur - 1:
        sys.exit(f"The start time {a.start} is after the end of the video ({int(dur // 60)}:{int(dur % 60):02d}).")
    length = max(3.0, min(a.length, 180.0, dur - start))
    if h >= w:
        vf = "scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1"
    elif a.mode == "crop":
        vf = "scale=-2:1280,crop=720:1280,setsar=1"
    else:
        vf = ("split[a][b];[a]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,boxblur=24:3,eq=brightness=-0.12[bg];"
              "[b]scale=720:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1")
    cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.2f}", "-i", a.video, "-t", f"{length:.2f}", "-vf", vf,
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-r", "30"]
    if has_audio:
        cmd += ["-af", f"afade=t=in:d=0.25,afade=t=out:st={max(length - 0.4, 0):.2f}:d=0.4", "-c:a", "aac", "-b:a", "96k"]
    cmd += ["-movflags", "+faststart", a.out]
    subprocess.run(cmd, check=True)
    print(f"Short ready: {length:.0f} s from {a.start}")


if __name__ == "__main__":
    main()
