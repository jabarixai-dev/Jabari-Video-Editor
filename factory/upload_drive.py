#!/usr/bin/env python3
"""
Uploads a video to the user's own Google Drive and shares it as
"anyone with the link can view", then prints the link.

Secrets (see README "Google Drive setup"):
  GDRIVE_CLIENT_ID, GDRIVE_CLIENT_SECRET, GDRIVE_REFRESH_TOKEN

Uses the drive.file scope: the app can only see files it created itself.
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

import requests


def check(r, what):
    if r.status_code >= 400:
        msg = r.text[:800]
        hint = ""
        if "accessNotConfigured" in msg or "has not been used" in msg or "is disabled" in msg:
            hint = ("\nFix: enable the Google Drive API in the same Google Cloud project as your OAuth client "
                    "(APIs & Services > Library > Google Drive API > Enable), wait 2 minutes, run again.")
        elif "insufficient" in msg.lower() or "scope" in msg.lower():
            hint = ("\nFix: in the OAuth Playground, Step 1 must be exactly "
                    "https://www.googleapis.com/auth/drive.file, then make a new refresh token.")
        sys.exit(f"{what} failed ({r.status_code}): {msg}{hint}")
    return r

CHUNK = 32 * 1024 * 1024  # multiple of 256 KB
FOLDER_NAME = "Jabari Long Videos"


def access_token():
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": os.environ["GDRIVE_CLIENT_ID"].strip(),
        "client_secret": os.environ["GDRIVE_CLIENT_SECRET"].strip(),
        "refresh_token": os.environ["GDRIVE_REFRESH_TOKEN"].strip(),
        "grant_type": "refresh_token"}, timeout=60)
    if r.status_code != 200:
        sys.exit(f"Google sign-in failed ({r.status_code}): {r.text[:300]}\n"
                 "If it says invalid_grant, the refresh token expired: make sure the OAuth app is "
                 "'In production' (not 'Testing') and create a new refresh token.")
    return r.json()["access_token"]


def get_folder(token):
    h = {"Authorization": f"Bearer {token}"}
    q = f"name='{FOLDER_NAME}' and mimeType='application/vnd.google-apps.folder' and trashed=false"
    r = requests.get("https://www.googleapis.com/drive/v3/files", headers=h,
                     params={"q": q, "fields": "files(id)"}, timeout=60)
    check(r, "Looking for the Drive folder")
    files = r.json().get("files", [])
    if files:
        return files[0]["id"]
    r = requests.post("https://www.googleapis.com/drive/v3/files", headers=h,
                      json={"name": FOLDER_NAME, "mimeType": "application/vnd.google-apps.folder"}, timeout=60)
    check(r, "Creating the Drive folder")
    return r.json()["id"]


def upload(path, name, token, folder):
    size = path.stat().st_size
    mime = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".srt": "text/plain"}.get(path.suffix.lower(), "video/mp4")
    r = requests.post("https://www.googleapis.com/upload/drive/v3/files",
                      params={"uploadType": "resumable", "fields": "id"},
                      headers={"Authorization": f"Bearer {token}",
                               "X-Upload-Content-Type": mime,
                               "X-Upload-Content-Length": str(size)},
                      json={"name": name, "parents": [folder], "mimeType": mime}, timeout=60)
    check(r, "Starting the upload")
    session = r.headers["Location"]
    sent = 0
    with open(path, "rb") as fh:
        while sent < size:
            fh.seek(sent)
            data = fh.read(CHUNK)
            end = sent + len(data) - 1
            for attempt in range(6):
                try:
                    resp = requests.put(session, data=data, timeout=600, headers={
                        "Content-Length": str(len(data)), "Content-Range": f"bytes {sent}-{end}/{size}"})
                except Exception as e:
                    print(f"  chunk retry {attempt + 1}: {e}", flush=True)
                    time.sleep(5 * (attempt + 1))
                    continue
                if resp.status_code in (200, 201):
                    print(f"  uploaded {size // 1_000_000} / {size // 1_000_000} MB", flush=True)
                    return resp.json()["id"]
                if resp.status_code == 308:
                    rng = resp.headers.get("Range")
                    sent = int(rng.split("-")[1]) + 1 if rng else 0
                    print(f"  uploaded {sent // 1_000_000} / {size // 1_000_000} MB", flush=True)
                    break
                if resp.status_code >= 500:
                    time.sleep(5 * (attempt + 1))
                    continue
                sys.exit(f"Upload failed ({resp.status_code}): {resp.text[:300]}")
            else:
                sys.exit("Upload failed after retries")
    sys.exit("Upload ended without a file id")


def share(file_id, token):
    r = requests.post(f"https://www.googleapis.com/drive/v3/files/{file_id}/permissions",
                      headers={"Authorization": f"Bearer {token}"},
                      json={"role": "reader", "type": "anyone"}, timeout=60)
    check(r, "Sharing the video link")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--name", default="")
    ap.add_argument("--link-file", default="", help="write the share link to this file")
    args = ap.parse_args()
    for k in ("GDRIVE_CLIENT_ID", "GDRIVE_CLIENT_SECRET", "GDRIVE_REFRESH_TOKEN"):
        if not os.environ.get(k, "").strip():
            sys.exit(f"{k} secret is missing (see README: Google Drive setup).")
    path = Path(args.video)
    name = args.name or path.name
    token = access_token()
    folder = get_folder(token)
    print(f"Uploading {name} ({path.stat().st_size // 1_000_000} MB) to Drive folder '{FOLDER_NAME}'", flush=True)
    file_id = upload(path, name, token, folder)
    share(file_id, token)
    link = f"https://drive.google.com/file/d/{file_id}/view?usp=sharing"
    print(link)
    if args.link_file:
        Path(args.link_file).write_text(link)


if __name__ == "__main__":
    main()
