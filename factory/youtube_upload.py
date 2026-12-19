#!/usr/bin/env python3
"""
Uploads a finished video to the user's own YouTube channel (YouTube Data API v3, resumable upload).
Env: YT_UPLOAD_CLIENT_ID / YT_UPLOAD_CLIENT_SECRET (fall back to the GDRIVE_* pair) and YT_UPLOAD_REFRESH_TOKEN
(refresh token made with the scope https://www.googleapis.com/auth/youtube.upload on the channel to post to).
Prints the video link as: YOUTUBE: https://youtu.be/<id>
"""
import argparse
import os
import sys
import time
from pathlib import Path

import requests

CHUNK = 16 * 1024 * 256  # 4 MiB, a multiple of 256 KiB as the API requires


def token():
    cid = os.environ.get("YT_UPLOAD_CLIENT_ID") or os.environ.get("GDRIVE_CLIENT_ID")
    sec = os.environ.get("YT_UPLOAD_CLIENT_SECRET") or os.environ.get("GDRIVE_CLIENT_SECRET")
    rt = os.environ.get("YT_UPLOAD_REFRESH_TOKEN")
    if not (cid and sec and rt):
        sys.exit("YouTube posting is not set up yet: add the repository secret YT_UPLOAD_REFRESH_TOKEN (see the README).")
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": cid, "client_secret": sec, "refresh_token": rt, "grant_type": "refresh_token"}, timeout=60)
    if r.status_code != 200:
        sys.exit(f"Google refused the sign-in ({r.status_code}): {r.text[:300]}. Make a new refresh token with the youtube.upload scope.")
    return r.json()["access_token"]


def clean(t, n):
    return t.replace("<", "(").replace(">", ")").strip()[:n]


def set_thumbnail(vid, path, at):
    """Never fails the upload: the video is already on YouTube. Prints THUMBNAIL: set / THUMBNAIL FAILED: why."""
    try:
        data = Path(path).read_bytes()
        if len(data) > 2 * 1048576:
            print("THUMBNAIL FAILED: the picture is bigger than 2 MB.", flush=True)
            return
        ctype = "image/png" if data[:4] == b"\x89PNG" else "image/jpeg"
        r = requests.post(f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={vid}",
                          headers={"Authorization": f"Bearer {at}", "Content-Type": ctype}, data=data, timeout=120)
        if r.status_code == 200:
            print("THUMBNAIL: set", flush=True)
        elif r.status_code == 403:
            print("THUMBNAIL FAILED: YouTube only allows custom thumbnails on a verified channel (verify your phone number in YouTube Studio). The video itself is uploaded.", flush=True)
        else:
            print(f"THUMBNAIL FAILED: YouTube said {r.status_code}: {r.text[:200]}", flush=True)
    except Exception as e:  # noqa: BLE001
        print(f"THUMBNAIL FAILED: {e}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--title", required=True)
    ap.add_argument("--description", default="")
    ap.add_argument("--privacy", default="private", choices=["private", "unlisted", "public"])
    ap.add_argument("--category", default="22")
    ap.add_argument("--language", default="")
    ap.add_argument("--thumbnail", default="", help="path to a JPG/PNG (max 2 MB) to set as the custom thumbnail")
    ap.add_argument("--publish-at", default="", help="ISO time, only with privacy=private")
    a = ap.parse_args()
    path = Path(a.video)
    size = path.stat().st_size
    status = {"privacyStatus": a.privacy, "selfDeclaredMadeForKids": False}
    if a.publish_at and a.privacy == "private":
        status["publishAt"] = a.publish_at
    snippet = {"title": clean(a.title, 100) or "Video", "description": clean(a.description, 4900), "categoryId": a.category}
    if a.language:
        snippet["defaultAudioLanguage"] = a.language
    at = token()
    h = {"Authorization": f"Bearer {at}", "Content-Type": "application/json; charset=UTF-8",
         "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": "video/mp4"}
    r = requests.post("https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
                      headers=h, json={"snippet": snippet, "status": status}, timeout=60)
    if r.status_code != 200:
        sys.exit(f"YouTube refused to start the upload ({r.status_code}): {r.text[:400]}")
    url = r.headers["Location"]
    print(f"Uploading {size / 1048576:.0f} MB ...", flush=True)
    sent, last = 0, 0
    with open(path, "rb") as f:
        while sent < size:
            f.seek(sent)
            data = f.read(CHUNK)
            end = sent + len(data) - 1
            for attempt in range(6):
                try:
                    rr = requests.put(url, data=data, headers={"Content-Length": str(len(data)),
                                      "Content-Range": f"bytes {sent}-{end}/{size}"}, timeout=300)
                    break
                except requests.RequestException as e:
                    print("  retry:", e, flush=True)
                    time.sleep(5 * (attempt + 1))
            else:
                sys.exit("The upload kept failing (network).")
            if rr.status_code in (200, 201):
                vid = rr.json()["id"]
                print(f"YOUTUBE: https://youtu.be/{vid}", flush=True)
                print(f"thumbnail argument: {a.thumbnail or '(none)'}", flush=True)
                if a.thumbnail:
                    set_thumbnail(vid, a.thumbnail, at)
                return
            if rr.status_code == 308:
                rng = rr.headers.get("Range", "")
                sent = int(rng.split("-")[1]) + 1 if "-" in rng else 0
            elif rr.status_code in (500, 502, 503, 504):
                time.sleep(5)
            else:
                sys.exit(f"YouTube stopped the upload ({rr.status_code}): {rr.text[:400]}")
            if sent - last >= 50 * 1048576:
                print(f"  {sent * 100 // size}%", flush=True)
                last = sent
    sys.exit("Upload ended without a video id.")


if __name__ == "__main__":
    main()
