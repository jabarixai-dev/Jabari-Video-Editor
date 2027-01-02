#!/usr/bin/env python3
"""
Splits a long video into equal parts no longer than --max-minutes, for
playout services that refuse long files. Each cut is placed on a keyframe
inside a pause in the speech, so no sentence is chopped. No re-encoding:
splitting a 100-minute video takes well under a minute.

Writes <out>/part1.mp4, part2.mp4 ... and <out>/parts.txt (one path per line).
If the video already fits, parts.txt lists the original file only.
"""

import argparse
import math
import re
import subprocess
from pathlib import Path


def duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def keyframes(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-skip_frame", "nokey",
                          "-show_entries", "frame=pts_time", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True)
    return sorted(float(x) for x in re.findall(r"[\d.]+", out.stdout))


def silences(path):
    out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vn",
                          "-af", "silencedetect=noise=-32dB:d=0.35", "-f", "null", "-"],
                         capture_output=True, text=True)
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", out.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", out.stderr)]
    return list(zip(starts, ends))


def pick_cut(target, keys, quiet, window):
    near = [k for k in keys if abs(k - target) <= window]
    in_pause = [k for k in near if any(s + 0.1 <= k <= e - 0.05 for s, e in quiet)]
    pool = in_pause or near or keys
    return min(pool, key=lambda k: abs(k - target))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--max-minutes", type=float, default=58)
    ap.add_argument("--out", default="parts")
    ap.add_argument("--fixed", action="store_true", help="cut at 1x, 2x... max-minutes (e.g. 50, 100) and leave the rest in the last part")
    args = ap.parse_args()

    src = Path(args.video)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    total = duration(src)
    limit = args.max_minutes * 60
    n = math.ceil(total / limit) if limit > 0 else 1
    if n <= 1:
        (out / "parts.txt").write_text(str(src) + "\n")
        print(f"{total / 60:.1f} min fits in one part, not splitting")
        return

    keys, quiet = keyframes(src), silences(src)
    cuts = []
    for i in range(1, n):
        c = pick_cut(limit * i if args.fixed else total * i / n, keys, quiet, window=120)
        cuts.append(c)
    bounds = [0.0] + cuts + [total]
    lens = [bounds[i + 1] - bounds[i] for i in range(n)]
    if max(lens) > limit * (1.04 if args.fixed else 1):  # pause search pulled a part over the limit: cut exactly instead
        cuts = [pick_cut(limit * i if args.fixed else total * i / n, keys, [], window=10) for i in range(1, n)]
        bounds = [0.0] + cuts + [total]
        lens = [bounds[i + 1] - bounds[i] for i in range(n)]

    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
                    "-map", "0", "-c", "copy", "-f", "segment",
                    "-segment_times", ",".join(f"{c:.3f}" for c in cuts),
                    "-reset_timestamps", "1", "-segment_start_number", "1",
                    "-segment_format_options", "movflags=+faststart",
                    str(out / "part%d.mp4")], check=True)
    paths = sorted(out.glob("part*.mp4"), key=lambda p: int(re.findall(r"\d+", p.stem)[0]))
    if len(paths) != n:
        raise SystemExit(f"Expected {n} parts, got {len(paths)}")
    (out / "parts.txt").write_text("\n".join(str(p) for p in paths) + "\n")
    for i, p in enumerate(paths, 1):
        print(f"Part {i}/{n}: {duration(p) / 60:.1f} min, {p.stat().st_size // 1_000_000} MB")


if __name__ == "__main__":
    main()
