#!/usr/bin/env python3
"""
Small stock-footage pack for the Editor tab.
  stock_pack.py --queries '["sunrise","ocean waves"]' --format vertical --count 6 --out out

One short, small clip (about 8 s, no sound, 1 to 2 MB) per search word, so the phone downloads little.
"""
import argparse
import json
import os
import random
import subprocess
import sys
from pathlib import Path

import make_video as mv


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--queries", required=True, help="JSON list of search words")
    ap.add_argument("--format", default="vertical", choices=["vertical", "horizontal"])
    ap.add_argument("--count", type=int, default=6)
    ap.add_argument("--out", default="out")
    ap.add_argument("--work", default="work")
    a = ap.parse_args()
    try:
        queries = [str(q).strip()[:60] for q in json.loads(a.queries) if str(q).strip()][:10]
    except Exception:
        sys.exit("The search words were not understood.")
    if not queries:
        sys.exit("Type at least one search word.")
    mv.VERTICAL = a.format == "vertical"
    work, out = Path(a.work), Path(a.out)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    stock = mv.StockFootage(work / "clips", os.environ.get("PIXABAY_API_KEY", "").strip(), os.environ.get("PEXELS_API_KEY", "").strip())
    if not stock:
        sys.exit("No stock-footage key is set (PIXABAY_API_KEY or PEXELS_API_KEY).")
    import requests
    per = max(1, min(4, round(a.count / len(queries)))) if len(queries) < a.count else 1
    made, names = 0, []
    for q in queries:
        got = 0
        for page in (1, 2):
            items = []
            for name, key in stock.sources:
                items += stock._search(name, key, q, page)
            random.shuffle(items)
            items.sort(key=lambda v: not v.get("fit", True))
            for v in items:
                if got >= per or made >= a.count:
                    break
                if v["id"] in stock.used or float(v["duration"]) < 5:
                    continue
                src = work / f"{v['id']}.mp4"
                try:
                    with requests.get(v["link"], stream=True, timeout=120) as r:
                        r.raise_for_status()
                        with open(src, "wb") as fh:
                            for chunk in r.iter_content(1 << 20):
                                fh.write(chunk)
                except Exception as e:
                    print(f"download failed: {e}")
                    src.unlink(missing_ok=True)
                    continue
                stock.used.add(v["id"])
                w, h = (540, 960) if a.format == "vertical" else (960, 540)
                dst = out / f"stock-{made + 1}-{q.replace(' ', '-')[:20]}.mp4"
                r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-t", "8", "-an",
                                    "-vf", f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps=24",
                                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-pix_fmt", "yuv420p",
                                    "-movflags", "+faststart", str(dst)], capture_output=True, text=True)
                src.unlink(missing_ok=True)
                if r.returncode or not dst.exists():
                    print(f"could not shrink a clip: {r.stderr[-200:]}")
                    continue
                made += 1
                got += 1
                names.append({"file": dst.name, "query": q, "mb": round(dst.stat().st_size / 1e6, 2)})
            if got >= per or made >= a.count:
                break
        if made >= a.count:
            break
    if not made:
        sys.exit("No clips were found for those words. Try other words in English, like: sunrise, ocean, city night.")
    (out / "stock.json").write_text(json.dumps({"clips": names}), encoding="utf-8")
    print(f"{made} clips ready, {sum(n['mb'] for n in names):.1f} MB in total")


if __name__ == "__main__":
    main()
