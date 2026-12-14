#!/usr/bin/env python3
"""Joins the marble-race videos of the releases whose tag matches --prefix into N long files in a shuffled
order (stream copy, no re-encode), uploads them to Google Drive and writes notes.txt."""
import argparse, json, os, random, re, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "factory"))
import upload_drive as ud  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--repo", required=True)
ap.add_argument("--tag-regex", required=True)
ap.add_argument("--parts", type=int, default=3)
ap.add_argument("--seed", type=int, default=5)
ap.add_argument("--prefix", default="canicas-nivel")
ap.add_argument("--label", default="Canicas")
a = ap.parse_args()

def sh(*c):
    return subprocess.run(c, check=True, text=True, capture_output=True).stdout

tags = [t for t in sh("gh", "release", "list", "-R", a.repo, "--limit", "100", "--json", "tagName", "--jq", ".[].tagName").split() if re.search(a.tag_regex, t)]
print("releases:", tags)
src = Path("src"); src.mkdir(exist_ok=True)
for t in tags:
    sh("gh", "release", "download", t, "-R", a.repo, "-p", a.prefix + "-*.mp4", "-D", str(src), "--clobber")
files = sorted(src.glob(a.prefix + "-*.mp4"), key=lambda p: int(re.search(r"(\d+)", p.stem.split("nivel-")[1]).group(1)))
levels = {int(re.search(r"nivel-(\d+)", f.name).group(1)): f for f in files}
files = [levels[k] for k in sorted(levels)]
print(len(files), "videos")
random.Random(a.seed).shuffle(files)
n = a.parts
size = -(-len(files) // n)
out = Path("joined"); out.mkdir(exist_ok=True)
lines, meta = [], []
token = ud.access_token() if os.environ.get("GDRIVE_REFRESH_TOKEN", "").strip() else None
folder = ud.get_folder(token) if token else None
for i in range(n):
    chunk = files[i * size:(i + 1) * size]
    if not chunk: continue
    lst = Path(f"list{i}.txt")
    lst.write_text("".join(f"file '{c.resolve()}'\n" for c in chunk))
    name = f"{a.label} mix {i + 1} of {n} ({len(chunk)} min).mp4"
    dst = out / f"{a.prefix}-mix-{i + 1}.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", "-movflags", "+faststart", str(dst)], check=True)
    dur = float(sh("ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(dst)).strip())
    order = ", ".join(re.search(r"nivel-(\d+)", c.name).group(1) for c in chunk)
    info = f"{name}: {dur / 60:.1f} min, {dst.stat().st_size / 1e6:.0f} MB, levels {order}"
    print(info, flush=True)
    meta.append(info)
    if token:
        fid = ud.upload(dst, name, token, folder); ud.share(fid, token)
        lines.append(f"DRIVE mix {i + 1}: https://drive.google.com/file/d/{fid}/view?usp=sharing")
Path("notes.txt").write_text("\n".join(meta) + "\n\n" + "\n".join(lines) + "\n")
print(Path("notes.txt").read_text())
