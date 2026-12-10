"""Speech to text helpers (free): reads the .srt files made with a video, or listens with faster-whisper."""
import re
import subprocess
from pathlib import Path

TS = re.compile(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)")


def _t(h, m, s, ms):
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")[:3]) / 1000


def parse_srt(path):
    cues = []
    for block in re.split(r"\n\s*\n", Path(path).read_text(encoding="utf-8-sig").replace("\r", "")):
        lines = [l for l in block.strip().split("\n") if l.strip()]
        for i, l in enumerate(lines):
            m = TS.search(l)
            if m:
                g = m.groups()
                text = " ".join(x.strip() for x in lines[i + 1:] if x.strip())
                text = re.sub(r"<[^>]+>", "", text)
                if text:
                    cues.append({"s": _t(*g[:4]), "e": _t(*g[4:]), "t": text})
                break
    return sorted(cues, key=lambda c: c["s"])


def extract_audio(video, out, start=None, dur=None):
    cmd = ["ffmpeg", "-y", "-v", "error"]
    if start is not None:
        cmd += ["-ss", f"{start:.2f}"]
    cmd += ["-i", str(video)]
    if dur is not None:
        cmd += ["-t", f"{dur:.2f}"]
    cmd += ["-vn", "-ac", "1", "-ar", "16000", str(out)]
    subprocess.run(cmd, check=True)
    return out


def whisper(audio, language=None, words=False, model="base"):
    """Returns (cues, language). With words=True each cue also has 'words': [{'s','e','w'}]."""
    from faster_whisper import WhisperModel
    m = WhisperModel(model, device="cpu", compute_type="int8")
    segs, info = m.transcribe(str(audio), language=language, vad_filter=True, word_timestamps=words, beam_size=1)
    cues = []
    for s in segs:
        c = {"s": float(s.start), "e": float(s.end), "t": s.text.strip()}
        if words and s.words:
            c["words"] = [{"s": float(w.start), "e": float(w.end), "w": w.word.strip()} for w in s.words if w.word.strip()]
        if c["t"]:
            cues.append(c)
    return cues, info.language


def probe_duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         check=True, capture_output=True, text=True).stdout.strip()
    return float(out)
