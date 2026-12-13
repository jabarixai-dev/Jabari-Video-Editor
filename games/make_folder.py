#!/usr/bin/env python3
"""Moves every marble-race-nivel-*.mp4 that the app uploaded into its own Drive folder and shares the folder."""
import os, sys
from pathlib import Path
import requests
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "factory"))
import upload_drive as ud  # noqa: E402

name = sys.argv[1] if len(sys.argv) > 1 else "Marble Race 120 (shuffle)"
token = ud.access_token()
h = {"Authorization": f"Bearer {token}"}
parent = ud.get_folder(token)
q = f"'{parent}' in parents and name contains 'marble-race-nivel-' and trashed=false"
files, page = [], None
while True:
    r = requests.get("https://www.googleapis.com/drive/v3/files", headers=h, timeout=60,
                     params={"q": q, "fields": "nextPageToken,files(id,name)", "pageSize": 200, **({"pageToken": page} if page else {})})
    ud.check(r, "Listing files")
    j = r.json(); files += j["files"]; page = j.get("nextPageToken")
    if not page: break
print(len(files), "videos found")
r = requests.post("https://www.googleapis.com/drive/v3/files", headers=h, timeout=60,
                  json={"name": name, "mimeType": "application/vnd.google-apps.folder", "parents": [parent]})
ud.check(r, "Creating folder"); fid = r.json()["id"]
for f in files:
    r = requests.patch(f"https://www.googleapis.com/drive/v3/files/{f['id']}", headers=h, timeout=60,
                       params={"addParents": fid, "removeParents": parent, "fields": "id"})
    ud.check(r, "Moving " + f["name"])
ud.share(fid, token)
link = f"https://drive.google.com/drive/folders/{fid}?usp=sharing"
Path("notes.txt").write_text(f"{len(files)} videos moved.\nFOLDER: {link}\n")
print(link)
