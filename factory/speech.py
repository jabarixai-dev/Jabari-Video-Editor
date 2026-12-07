#!/usr/bin/env python3
"""
Speech generation for the main editor: reads script lines aloud with the free Edge voices.
Writes out/voice.mp3 and out/timings.json (start second of every line, so the editor can place the quotes exactly).
"""
import argparse
import asyncio
import json
import wave
from pathlib import Path

import make_video as mv

PAUSE = 0.55  # seconds of silence between lines


def read_pcm(path):
    with wave.open(str(path), "rb") as w:
        return w.readframes(w.getnframes())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lines", required=True, help="JSON list of lines to speak")
    ap.add_argument("--language", default="es")
    ap.add_argument("--voice", default="auto")
    ap.add_argument("--rate", default="-6%")
    ap.add_argument("--out", default="out")
    ap.add_argument("--work", default="work")
    ap.add_argument("--offline-test", action="store_true")
    a = ap.parse_args()
    lines = [str(x).strip() for x in json.loads(a.lines) if str(x).strip()]
    if not lines:
        raise SystemExit("No lines to read.")
    out, work = Path(a.out), Path(a.work)
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    voice = mv.pick_voice(a.voice, a.language)
    mv.log(f"Reading {len(lines)} lines with {voice}")
    rate = a.rate if a.rate.startswith(("+", "-")) else "+" + a.rate

    async def go():
        sem = asyncio.Semaphore(4)
        jobs = []
        for i, t in enumerate(lines):
            mp3, wav = work / f"l{i:04d}.mp3", work / f"l{i:04d}.wav"
            if a.offline_test:
                mv.synth_tone_wav(t, wav)
            else:
                jobs.append(mv._tts_one(t, voice, rate, mp3, sem))
        if jobs:
            await asyncio.gather(*jobs)
    asyncio.run(go())

    sr = mv.SAMPLE_RATE
    silence = b"\x00\x00" * int(sr * PAUSE)
    pcm, starts, pos = bytearray(), [], 0.0
    for i in range(len(lines)):
        wav = work / f"l{i:04d}.wav"
        if not a.offline_test:
            mv.mp3_to_pcm(work / f"l{i:04d}.mp3", wav)
        data = read_pcm(wav)
        starts.append(round(pos, 3))
        pcm += data + silence
        pos += len(data) / 2 / sr + PAUSE
    with wave.open(str(work / "all.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(bytes(pcm))
    mv.run(["ffmpeg", "-y", "-v", "error", "-i", str(work / "all.wav"), "-ac", "1", "-b:a", "64k", str(out / "voice.mp3")])
    (out / "timings.json").write_text(json.dumps({"starts": starts, "duration": round(pos, 2), "voice": voice}), encoding="utf-8")
    mv.log(f"Done: {pos / 60:.1f} min, {(out / 'voice.mp3').stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
