#!/usr/bin/env python3
"""
Finds the best clips to cut as Shorts from a finished video.
Transcript: the .srt files made with the video (the one in the spoken language), or listening with faster-whisper.
Output JSON: [{"start": "12:30", "start_s": 750, "length": 45, "title": ..., "why": ..., "text": ...}, ...]
"""
import argparse
import json
import re
import sys
from pathlib import Path

import make_video as mv
import transcribe as tr

END = re.compile(r"[.!?…»”\"')]\s*$")


def mmss(t):
    t = int(t)
    return f"{t // 60}:{t % 60:02d}" if t < 3600 else f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}"


def get_cues(video, srt_dir, work):
    srts = sorted(Path(srt_dir).glob("*.srt")) if srt_dir else []
    srts = [s for s in srts if s.stat().st_size > 50]
    if len(srts) == 1:
        mv.log(f"Using the subtitles file {srts[0].name}")
        return tr.parse_srt(srts[0])
    dur = tr.probe_duration(video)
    if len(srts) > 1:
        sample = tr.extract_audio(video, work / "sample.wav", start=dur * 0.3, dur=40)
        _, lang = tr.whisper(sample)
        mv.log(f"Spoken language detected: {lang}")
        for s in srts:
            if s.stem.endswith("_" + lang):
                mv.log(f"Using the subtitles file {s.name}")
                return tr.parse_srt(s)
    mv.log("Listening to the video (this takes a few minutes)...")
    audio = tr.extract_audio(video, work / "all.wav")
    cues, lang = tr.whisper(audio)
    mv.log(f"Heard {len(cues)} sentences in {lang}")
    return cues


def windows(cues, length):
    """Candidate clips that start at the start of a sentence and end at the end of one."""
    out = []
    n = len(cues)
    for i in range(n):
        prev_end_ok = i == 0 or cues[i].get("s", 0) - cues[i - 1]["e"] >= 0.5 or END.search(cues[i - 1]["t"])
        if not prev_end_ok:
            continue
        j = i
        while j < n - 1 and cues[j]["e"] - cues[i]["s"] < length * 0.9:
            j += 1
        while j < n - 1 and not END.search(cues[j]["t"]) and cues[j]["e"] - cues[i]["s"] < length * 1.3:
            j += 1
        d = cues[j]["e"] - cues[i]["s"]
        if d < min(8, length * 0.4) or d > 180:
            continue
        text = " ".join(c["t"] for c in cues[i:j + 1])
        score = text.count("?") * 1.0 + text.count("!") * 0.7 + (1.0 if cues[i]["t"].rstrip().endswith("?") else 0) \
            + len(re.findall(r"\d", text)) * 0.05 + (0.5 if i == 0 or cues[i]["s"] - cues[i - 1]["e"] >= 1.0 else 0)
        out.append({"s": cues[i]["s"], "e": cues[j]["e"], "text": text, "score": score})
    return out


def pick_candidates(wins, length, limit=60):
    chosen = []
    for w in sorted(wins, key=lambda x: -x["score"]):
        if all(w["e"] <= c["s"] or w["s"] >= c["e"] for c in chosen):
            chosen.append(w)
        if len(chosen) >= limit:
            break
    return sorted(chosen, key=lambda x: x["s"])


def ask_ai(cands, count, length):
    lines = []
    for i, c in enumerate(cands):
        words = c["text"].split()
        lines.append(f"[{i}] ({mmss(c['s'])}, {int(c['e'] - c['s'])}s) " + " ".join(words[:60]))
    prompt = (
        f"Below are {len(cands)} candidate clips from one video, each with an id, start time and its opening words. "
        f"Choose the {count} best to post as vertical Shorts (about {length} seconds). A great clip makes sense on its own, "
        "opens with a strong hook (a question, a bold claim, a surprise, an emotional line), and teaches or moves the viewer. "
        "Prefer variety (different parts of the video). Do not invent anything. Return ONLY JSON: "
        '{"moments":[{"id":<number>,"title":"catchy title, max 60 characters, in the SAME language as the clip",'
        '"why":"max 14 words in English on why it works"}]}\n\n' + "\n".join(lines))
    data = mv.ai_json(prompt, temperature=0.4)
    picks = []
    for m in data.get("moments", []):
        try:
            i = int(m["id"])
        except Exception:
            continue
        if 0 <= i < len(cands) and all(p[0] != i for p in picks):
            picks.append((i, str(m.get("title", ""))[:70], str(m.get("why", ""))[:140]))
    return picks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--srt-dir", default="")
    ap.add_argument("--length", type=float, default=45)
    ap.add_argument("--count", type=int, default=5)
    ap.add_argument("--out", default="moments.json")
    ap.add_argument("--work", default="work")
    a = ap.parse_args()
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    cues = get_cues(a.video, a.srt_dir, work)
    if not cues:
        sys.exit("I could not find any speech in this video.")
    length = max(10.0, min(a.length, 180.0))
    cands = pick_candidates(windows(cues, length), length)
    if not cands:
        sys.exit("The video is too short to cut clips from.")
    picks = []
    try:
        picks = ask_ai(cands, a.count, int(length))
    except Exception as e:
        mv.log(f"The writer could not choose ({e}); using the strongest passages instead")
    if not picks:
        ranked = sorted(range(len(cands)), key=lambda i: -cands[i]["score"])
        picks = [(i, re.split(r"(?<=[.!?])\s", cands[i]["text"])[0][:60], "Strong passage that stands on its own") for i in ranked[:a.count]]
    moments = []
    for i, title, why in picks[:a.count]:
        c = cands[i]
        moments.append({"start": mmss(c["s"]), "start_s": int(c["s"]), "length": int(round(c["e"] - c["s"])),
                        "title": title or c["text"][:60], "why": why, "text": c["text"][:150]})
    Path(a.out).write_text(json.dumps(moments, ensure_ascii=False), encoding="utf-8")
    for m in moments:
        mv.log(f"{m['start']} ({m['length']}s) {m['title']} - {m['why']}")


if __name__ == "__main__":
    main()
