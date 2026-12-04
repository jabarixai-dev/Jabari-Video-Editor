#!/usr/bin/env python3
"""
Makes short Spanish voice samples so you can compare voices before using one:
  - an OpenRouter speech model (default: the free Fish Audio S3 Pro)
  - the free Edge voice the factory uses today (Dalia), for comparison

Writes out/<name>.mp3 files and out/report.md (shown on the GitHub run page).
Needs OPENROUTER_API_KEY for the OpenRouter sample.
"""

import argparse
import asyncio
import json
import os
from pathlib import Path

import requests

DEFAULT_TEXT = (
    "Hoy quiero hablarte a ti, a la persona que sigue de pie a pesar de todo. "
    "Sé que has cargado con más de lo que cualquiera imagina. "
    "Pero escucha bien: cada paso pequeño cuenta, y hoy puedes dar uno más. "
    "Respira profundo, levanta la mirada y recuerda por qué empezaste."
)


def openrouter_voices(model, key):
    base = model.split(":")[0]
    try:
        r = requests.get(f"https://openrouter.ai/api/v1/audio/speech/models/{base}",
                         headers={"Authorization": f"Bearer {key}"}, timeout=60)
        if r.status_code == 200:
            return json.dumps(r.json(), ensure_ascii=False, indent=2)[:3000]
        return f"HTTP {r.status_code}: {r.text[:300]}"
    except Exception as e:
        return f"error: {e}"


def openrouter_sample(model, key, text, voice, instructions, out):
    body = {"model": model, "input": text, "response_format": "mp3"}
    if voice:
        body["voice"] = voice
    if instructions:
        body["instructions"] = instructions
    r = requests.post("https://openrouter.ai/api/v1/audio/speech",
                      headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                               "HTTP-Referer": "https://github.com/jabarixai-dev/jabari-video-editor",
                               "X-Title": "Jabari Voice Test"},
                      json=body, timeout=180)
    ctype = r.headers.get("content-type", "")
    if r.status_code != 200 or "json" in ctype:
        return False, f"HTTP {r.status_code}: {r.text[:500]}"
    out.write_bytes(r.content)
    return True, f"{len(r.content) // 1024} KB, generation id {r.headers.get('x-generation-id', '-')}"


async def edge_sample(text, voice, out):
    import edge_tts
    await edge_tts.Communicate(text, voice, rate="-6%").save(str(out))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="fish-audio/s3-pro:free")
    ap.add_argument("--voice", default="")
    ap.add_argument("--instructions",
                    default="Voz femenina cálida y serena, español latinoamericano, tono motivacional, ritmo pausado.")
    ap.add_argument("--text", default="")
    ap.add_argument("--out", default="out")
    args = ap.parse_args()

    text = args.text.strip() or DEFAULT_TEXT
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    lines = ["## Voice test", "", f"**Text:** {text}", ""]

    if key and not args.model.endswith(":free"):
        lines += [f"**OpenRouter:** skipped, `{args.model}` is not a free model. Only models ending in `:free` are allowed.", ""]
    elif key:
        ok, info = openrouter_sample(args.model, key, text, args.voice, args.instructions, out / "openrouter.mp3")
        lines += [f"**OpenRouter `{args.model}`** voice=`{args.voice or 'default'}`: "
                  + ("made it, " if ok else "failed, ") + info, ""]
        lines += ["<details><summary>Voices this model reports</summary>", "", "```",
                  openrouter_voices(args.model, key), "```", "</details>", ""]
    else:
        lines += ["**OpenRouter:** skipped, `OPENROUTER_API_KEY` secret is missing.", ""]

    try:
        asyncio.run(edge_sample(text, "es-MX-DaliaNeural", out / "edge-dalia.mp3"))
        lines += ["**Edge Dalia (current factory voice):** made it, for comparison.", ""]
    except Exception as e:
        lines += [f"**Edge Dalia:** failed, {e}", ""]

    (out / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
