#!/usr/bin/env python3
"""
Sends a finished video to Google Drive, split into parts that fit the
playout service's length limit, and writes the links into the GitHub
release notes as:
  DRIVE: <link>             (one part)
  DRIVE 1/2: <link>         (several parts)

With --replace, Drive files listed in the old notes are deleted after the
new upload succeeds (used when re-sending or re-splitting an old video).
Env: GH_TOKEN, GITHUB_REPOSITORY, GDRIVE_* secrets, MAX_PART_MINUTES.
"""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
import upload_drive as ud  # noqa: E402

DRIVE_LINE = re.compile(r"^DRIVE( \d+/\d+)?: .*$", re.M)
DRIVE_ID = re.compile(r"drive\.google\.com/file/d/([A-Za-z0-9_-]+)")


def sh(*cmd, **kw):
    return subprocess.run(cmd, check=True, text=True, capture_output=True, **kw).stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--tag", required=True)
    ap.add_argument("--name", required=True, help="file name without .mp4")
    ap.add_argument("--max-minutes", type=float, default=float(os.environ.get("MAX_PART_MINUTES") or 58))
    ap.add_argument("--replace", action="store_true")
    args = ap.parse_args()
    repo = os.environ["GITHUB_REPOSITORY"]

    subprocess.run([sys.executable, str(Path(__file__).parent / "split_video.py"), args.video,
                    "--max-minutes", str(args.max_minutes), "--out", "parts"] + (["--fixed"] if os.environ.get("SPLIT_FIXED") else []), check=True)
    parts = [Path(p) for p in Path("parts/parts.txt").read_text().split()]
    n = len(parts)

    token = ud.access_token()
    folder = ud.get_folder(token)
    links = []
    for i, p in enumerate(parts, 1):
        name = f"{args.name} - Part {i} of {n}.mp4" if n > 1 else f"{args.name}.mp4"
        print(f"Uploading {name} ({p.stat().st_size // 1_000_000} MB)", flush=True)
        fid = ud.upload(p, name, token, folder)
        ud.share(fid, token)
        links.append(f"https://drive.google.com/file/d/{fid}/view?usp=sharing")

    thumb_line = ""
    thumb = Path(args.video).parent / "thumbnail.jpg"
    if thumb.exists():
        try:
            import thumb_face, thumb_poster  # Jabari's portrait on every thumbnail (poster style, new look each time)
            from PIL import Image as _I
            title = re.sub(r"\s*\(.*$", "", re.sub(r"\s*-\s*[\d.]+ min.*$", "", args.name)).strip()
            words = re.sub(r"[^\w\s&']", "", title).split()[:5] or ["God", "and", "I"]
            tw, th = _I.open(thumb).size
            small, head, tag = "", " ".join(words), "Subscribe|Be amongst the Saved"
            tt = thumb.parent / "thumbnail.txt"
            if tt.exists():
                parts = [x.strip() for x in tt.read_text(encoding="utf-8").split("|")]
                if len(parts) >= 2:
                    small, head = parts[0], parts[1]
                    if len(parts) > 2 and parts[2]: tag = parts[2].replace(";", "|")
                else:
                    head = parts[0]
            try:
                thumb_poster.make(thumb, head, small=small, tag=tag, vertical=th > tw)
            except Exception as e:
                print(f"Poster thumbnail failed, using small face: {e}")
                thumb_face.add_face(thumb)
        except Exception as e:
            print(f"Face not added to thumbnail: {e}")
        try:
            tid = ud.upload(thumb, f"{args.name} - thumbnail.jpg", token, folder)
            ud.share(tid, token)
            thumb_line = f"THUMBNAIL: https://drive.google.com/open?id={tid}"
        except Exception as e:  # the video matters more than the picture
            print(f"Thumbnail not uploaded: {e}")

    old = sh("gh", "release", "view", args.tag, "-R", repo, "--json", "body", "--jq", ".body")
    old_ids = set(DRIVE_ID.findall(old))
    body = DRIVE_LINE.sub("", old)
    if thumb_line:
        body = re.sub(r"^THUMBNAIL: .*$", "", body, flags=re.M)
    body = body.rstrip()
    lines = [f"DRIVE: {links[0]}"] if n == 1 else [f"DRIVE {i}/{n}: {l}" for i, l in enumerate(links, 1)]
    if thumb_line:
        lines.append(thumb_line)
    Path("notes.txt").write_text(body + "\n\n" + "\n".join(lines) + "\n")
    sh("gh", "release", "edit", args.tag, "-R", repo, "--notes-file", "notes.txt")

    if args.replace:
        new_ids = {DRIVE_ID.search(l).group(1) for l in links}
        for fid in old_ids - new_ids:
            r = requests.delete(f"https://www.googleapis.com/drive/v3/files/{fid}",
                                headers={"Authorization": f"Bearer {token}"}, timeout=60)
            print(f"Removed old Drive file {fid}: {r.status_code}")

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("\n## Google Drive link" + ("s" if n > 1 else "") + " (paste into your playout service)\n\n")
            for i, l in enumerate(links, 1):
                fh.write((f"**Part {i} of {n}**\n" if n > 1 else "") + f"```\n{l}\n```\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
