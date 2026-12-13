#!/usr/bin/env python3
"""Uploads every marble-race video of a folder to Google Drive (shared by link) and writes
'DRIVE <file>: <link>' lines into notes.txt. Needs the GDRIVE_* secrets; skips quietly without them."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "factory"))
import upload_drive as ud  # noqa: E402

out = Path(sys.argv[1])
notes = Path(sys.argv[2])
metas = json.loads((out / "videos.json").read_text())
lines = []
if os.environ.get("GDRIVE_REFRESH_TOKEN", "").strip():
    token = ud.access_token()
    folder = ud.get_folder(token)
    for m in metas:
        fid = ud.upload(out / m["file"], m["file"], token, folder)
        ud.share(fid, token)
        lines.append(f"DRIVE {m['file']}: https://drive.google.com/file/d/{fid}/view?usp=sharing")
else:
    lines.append("Google Drive not set up, videos are only in the release assets.")
body = "\n".join(f"{m['file']} ({m['size_mb']} MB) - winner {m['winner']}" for m in metas)
notes.write_text(body + "\n\n" + "\n".join(lines) + "\n")
print(notes.read_text())
