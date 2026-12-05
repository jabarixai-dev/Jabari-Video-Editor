#!/usr/bin/env python3
"""
Deletes old long videos everywhere they live:
  - the file in Google Drive (only files the factory uploaded; drive.file scope)
  - the GitHub Release and its tag
  - the "Make long video" run (its page and logs)

Target (one of):
  12,15,18   run numbers, as shown at the end of a release tag (video-...-12)
  old:7      every finished video older than 7 days
  all        every finished video

Videos still being made are never touched.
Env: GITHUB_TOKEN, GITHUB_REPOSITORY, optional GDRIVE_CLIENT_ID/SECRET/REFRESH_TOKEN.
"""

import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

API = "https://api.github.com"
REPO = os.environ["GITHUB_REPOSITORY"]
GH = {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
      "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
TAG_RE = re.compile(r"^video-.*-(\d+)$")
DRIVE_RE = re.compile(r"drive\.google\.com/file/d/([A-Za-z0-9_-]+)")


def gh_all(path, key=None):
    out, url = [], f"{API}/repos/{REPO}{path}"
    while url:
        r = requests.get(url, headers=GH, timeout=60)
        r.raise_for_status()
        data = r.json()
        out += data[key] if key else data
        url = r.links.get("next", {}).get("url")
    return out


def drive_token():
    ids = [os.environ.get(k, "").strip() for k in ("GDRIVE_CLIENT_ID", "GDRIVE_CLIENT_SECRET", "GDRIVE_REFRESH_TOKEN")]
    if not all(ids):
        return None
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": ids[0], "client_secret": ids[1], "refresh_token": ids[2],
        "grant_type": "refresh_token"}, timeout=60)
    if r.status_code != 200:
        print(f"Google sign-in failed ({r.status_code}), Drive files will be kept: {r.text[:200]}")
        return None
    return r.json()["access_token"]


def parse_time(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def main():
    target = (sys.argv[1] if len(sys.argv) > 1 else "").strip().lower().replace(" ", "")
    if not target:
        sys.exit("Nothing to delete: give run numbers, old:<days> or all.")

    runs = gh_all("/actions/workflows/long-video.yml/runs?per_page=100", "workflow_runs")
    releases = [r for r in gh_all("/releases?per_page=100") if TAG_RE.match(r["tag_name"])]
    rel_by_num = {}
    for rel in releases:
        rel_by_num.setdefault(int(TAG_RE.match(rel["tag_name"]).group(1)), []).append(rel)
    run_by_num = {r["run_number"]: r for r in runs}
    busy = {r["run_number"] for r in runs if r["status"] != "completed"}

    if target == "all" or target.startswith("old:"):
        days = 0 if target == "all" else int(target.split(":", 1)[1] or 0)
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        nums = set()
        for r in runs:
            if r["status"] == "completed" and parse_time(r["updated_at"]) <= cutoff:
                nums.add(r["run_number"])
        for n, rels in rel_by_num.items():
            if all(parse_time(x["created_at"]) <= cutoff for x in rels):
                nums.add(n)
    else:
        nums = {int(x) for x in re.split(r"[,\s]+", target) if x.isdigit()}
    nums -= busy
    if not nums:
        print("Nothing matched. (Videos still being made are skipped.)")
        return

    dtoken = drive_token()
    lines = ["## Deleted videos", ""]
    for n in sorted(nums):
        title = run_by_num.get(n, {}).get("display_title") or (rel_by_num.get(n) or [{}])[0].get("name") or f"#{n}"
        done = []
        for rel in rel_by_num.get(n, []):
            for fid in set(DRIVE_RE.findall(rel.get("body") or "")):
                if not dtoken:
                    done.append("Drive file kept (Drive not set up)")
                    continue
                r = requests.delete(f"https://www.googleapis.com/drive/v3/files/{fid}",
                                    headers={"Authorization": f"Bearer {dtoken}"}, timeout=60)
                if r.status_code in (200, 204, 404):
                    done.append("Drive file")
                else:
                    done.append(f"Drive file kept ({r.status_code})")
            r = requests.delete(f"{API}/repos/{REPO}/releases/{rel['id']}", headers=GH, timeout=60)
            if r.status_code in (204, 404):
                done.append("release")
            requests.delete(f"{API}/repos/{REPO}/git/refs/tags/{rel['tag_name']}", headers=GH, timeout=60)
        run = run_by_num.get(n)
        if run:
            r = requests.delete(f"{API}/repos/{REPO}/actions/runs/{run['id']}", headers=GH, timeout=60)
            if r.status_code in (204, 404):
                done.append("run page")
        line = f"- **{title}**: " + (", ".join(done) if done else "nothing found")
        print(line)
        lines.append(line)
        time.sleep(0.3)

    # Keep the clean-up list itself tidy: remove its own older finished runs.
    me = os.environ.get("GITHUB_RUN_ID", "")
    try:
        for r in gh_all("/actions/workflows/delete-videos.yml/runs?per_page=100", "workflow_runs"):
            if str(r["id"]) != me and r["status"] == "completed":
                requests.delete(f"{API}/repos/{REPO}/actions/runs/{r['id']}", headers=GH, timeout=60)
    except Exception as e:
        print(f"(could not tidy older clean-up runs: {e})")

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
