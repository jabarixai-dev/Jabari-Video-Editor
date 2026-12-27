#!/usr/bin/env python3
"""Build-It videos: "you invent X, one problem and one fix at a time", drawn entirely by code (free).

The picture is a clean animated scene (a "scene pack", see pack_road.py) that changes with every narrated line.
No title card, no labels, no watermark: it starts straight on the story. Captions are big white words and the
word being spoken is highlighted. Voice: free Edge neural voice (real word timings when available).

Script format: one narrated line per row, each starting with the scene beat in brackets:
    [narrow] On a narrow road, two cars meet head on, and one has to back up.
The beats allowed depend on the scene pack. "scene" comes from the app/lesson JSON (default: road).
"""
import argparse
import asyncio
import json
import math
import multiprocessing as mp
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_video as mv  # noqa: E402
import make_robots as mr  # noqa: E402
from make_video import log  # noqa: E402

FPS = 24
SR = mr.SR
PACKS = {"road": "pack_road"}
G = {}


def load_pack(name):
    import importlib
    return importlib.import_module(PACKS[name])


def parse_script(text, beats):
    lines = []
    for raw in text.splitlines():
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        beat = None
        m = re.match(r"^\[(\w+)\]\s*(.*)$", s)
        if m:
            beat = m.group(1).lower()
            s = m.group(2).strip()
            if beat not in beats:
                beat = None
        if not s:
            continue
        lines.append(dict(beat=beat or (lines[-1]["beat"] if lines else sorted(beats)[0]), spoken=s))
    if not lines:
        sys.exit("The script is empty.")
    return lines


# ------------------------------------------------------------------ voice with word timings
def build_audio(lines, a, work):
    d = work / "tts"
    d.mkdir(parents=True, exist_ok=True)
    voice = mv.pick_voice(a.voice, "en")
    log(f"Narrator voice: {voice}")
    base = [d / f"l{i:02d}" for i in range(len(lines))]
    if a.offline_test:
        for i, ln in enumerate(lines):
            mv.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"anullsrc=r={SR}:cl=mono", "-t",
                    f"{max(1.2, len(ln['spoken'].split()) / 2.6):.2f}", "-sample_fmt", "s16", str(base[i].with_suffix(".wav"))])
    else:
        async def go():
            sem = asyncio.Semaphore(4)
            await asyncio.gather(*[mv._tts_one(ln["spoken"], voice, a.rate, base[i].with_suffix(".mp3"), sem,
                                               words_json=base[i].with_suffix(".json")) for i, ln in enumerate(lines)])
        asyncio.run(go())
        for i in range(len(lines)):
            mv.mp3_to_pcm(base[i].with_suffix(".mp3"), base[i].with_suffix(".wav"))
    t = a.lead
    out = np.zeros(int((a.lead + 4) * SR), dtype=np.int16)
    timing, words = [], []
    for i, ln in enumerate(lines):
        raw = mr.read_wav(base[i].with_suffix(".wav"))
        idx = np.where(np.abs(raw.astype(np.int32)) > 350)[0]
        i0 = max(0, int(idx[0]) - int(0.05 * SR)) if len(idx) else 0
        pcm = mr.trim(raw)
        s = int(t * SR)
        need = s + len(pcm) + SR * 3
        if need > len(out):
            out = np.concatenate([out, np.zeros(need - len(out), dtype=np.int16)])
        out[s:s + len(pcm)] = pcm
        dur = len(pcm) / SR
        timing.append((t, t + dur))
        words.append(word_times(ln["spoken"], base[i].with_suffix(".json"), i0 / SR, t, dur))
        t += dur + a.gap
    total = timing[-1][1] + a.tail
    out = out[:int(total * SR)]
    if len(out) < int(total * SR):
        out = np.concatenate([out, np.zeros(int(total * SR) - len(out), dtype=np.int16)])
    return out, timing, words, total


def word_times(text, jpath, shift, t0, dur):
    """[(word, start, end)] on the video clock. Real boundaries from the voice when present, else by letter count."""
    toks = text.split()
    ev = []
    try:
        ev = json.loads(Path(jpath).read_text(encoding="utf-8"))
    except Exception:
        ev = []
    if ev and len(ev) >= len(toks) - 1:
        res = []
        for k, tok in enumerate(toks):
            e = ev[min(k, len(ev) - 1)]
            s0 = max(0.0, e[1] - shift)
            s1 = max(s0 + 0.05, e[2] - shift)
            res.append([tok, t0 + min(s0, dur), t0 + min(s1, dur + 0.2)])
        for k in range(len(res) - 1):                    # a word lasts until the next one starts
            res[k][2] = res[k + 1][1]
        res[-1][2] = max(res[-1][2], t0 + dur)
        return [tuple(r) for r in res]
    wts = [max(len(x), 2) for x in toks]
    tot = sum(wts)
    t, res = t0, []
    for tok, w in zip(toks, wts):
        d = dur * w / tot
        res.append((tok, t, t + d))
        t += d
    return res


# ------------------------------------------------------------------ captions
_fonts = {}
_cap = {}


def font(sz):
    if sz not in _fonts:
        _fonts[sz] = mr.get_font(sz)
    return _fonts[sz]


def caption_groups(words, per=3):
    """Break a line's words into short groups, preferring to end a group at punctuation."""
    groups, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= per or re.search(r"[.,;:!?]$", w[0]):
            groups.append(cur)
            cur = []
    if cur:
        if groups and len(cur) == 1 and len(groups[-1]) < per + 1:
            groups[-1] += cur
        else:
            groups.append(cur)
    return groups


def caption_img(group, hi):
    key = (tuple(w[0] for w in group), hi, G["OW"])
    if key in _cap:
        return _cap[key]
    OW = G["OW"]
    size = int((60 if G["vertical"] else 50) * G["TS"])
    f = font(size)
    toks = [w[0] for w in group]
    lines, cur = [], []
    for k, tk in enumerate(toks):
        trial = " ".join(toks[j] for j in cur + [k])
        if cur and f.getlength(trial) > OW - 90:
            lines.append(cur)
            cur = [k]
        else:
            cur.append(k)
    lines.append(cur)
    lh = int(size * 1.25)
    im = Image.new("RGBA", (OW, lh * len(lines) + 24), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    sp = f.getlength(" ")
    y = 10
    for ln in lines:
        wid = sum(f.getlength(toks[k]) for k in ln) + sp * (len(ln) - 1)
        x = (OW - wid) / 2
        for k in ln:
            col = (255, 64, 110, 255) if k == hi else (255, 255, 255, 255)
            d.text((x, y + lh / 2), toks[k], font=f, fill=col, anchor="lm", stroke_width=8, stroke_fill=(8, 10, 20, 255))
            x += f.getlength(toks[k]) + sp
        y += lh
    _cap[key] = im
    return im


def caption_at(t):
    for grp, (g0, g1) in G["groups"]:
        if g0 <= t < g1:
            hi = 0
            for k, w in enumerate(grp):
                if t >= w[1]:
                    hi = k
            return caption_img(grp, hi)
    return None


# ------------------------------------------------------------------ frame and main
def render(f):
    t = f / FPS
    img = G["pack"].render(f, t).convert("RGBA")
    c = caption_at(t)
    if c is not None:
        img.alpha_composite(c, (0, int(G["OH"] * (0.62 if G["vertical"] else 0.70))))
    return img.convert("RGB").tobytes()


def main():
    ap = argparse.ArgumentParser(description="Build-It videos: invent something one problem and one fix at a time.")
    ap.add_argument("--topic", default="")
    ap.add_argument("--script-file", default="")
    ap.add_argument("--config", default="")
    ap.add_argument("--voice", default="auto")
    ap.add_argument("--rate", default="+2%")
    ap.add_argument("--music", default="yes")
    ap.add_argument("--channel", default="")
    ap.add_argument("--lead", type=float, default=0.7)
    ap.add_argument("--gap", type=float, default=0.30)
    ap.add_argument("--tail", type=float, default=2.6)
    ap.add_argument("--out", default="out")
    ap.add_argument("--work", default="work")
    ap.add_argument("--offline-test", action="store_true")
    ap.add_argument("--only-frames", default="")
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--format", default="vertical")
    ap.add_argument("--text-size", default="normal")
    ap.add_argument("--minutes", type=float, default=2.0)
    a = ap.parse_args()
    cfg = json.loads(a.config) if a.config.strip() else {}
    for k in ("rate", "music"):
        if cfg.get(k):
            setattr(a, k, str(cfg[k]))
    scene = str(cfg.get("scene") or "road").lower()
    if scene in ("lagos", "traffic"):          # the first Plot Twist scene (city traffic) lives in make_twist.py
        import make_twist
        return make_twist.main()
    if scene not in PACKS:
        sys.exit(f"Unknown scene '{scene}'. Available: {', '.join(PACKS)}")
    pack_mod = load_pack(scene)
    title = (a.topic or "Build it").strip()
    vertical = str(a.format).lower() != "horizontal"
    OW, OH = (720, 1280) if vertical else (1280, 720)
    out, work = Path(a.out), Path(a.work)
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    script = mv.unpack_text(cfg.get("draft_text") or "") or cfg.get("script") or \
        (Path(a.script_file).read_text(encoding="utf-8") if a.script_file else "")
    if cfg.get("draft_only") or not script.strip():
        src = pack_mod.SAMPLE
        text = src.read_text(encoding="utf-8") if src.exists() else ""
        if cfg.get("draft_only"):
            (out / "draft.txt").write_text(text, encoding="utf-8")
            log("Sample script written. No video made.")
            return
        script = text
    lines = parse_script(script, pack_mod.BEATS)
    log(f"{len(lines)} script lines, scene '{scene}'")
    pcm, timing, words, total = build_audio(lines, a, work)
    log(f"Narration ready: {total:.1f} s")

    mixed = pcm.astype(np.float32) / 32768.0 * 0.95
    sfx = pack_mod.make_sfx(total, lines, timing, music=a.music.lower() not in ("no", "0", "false", "off"))
    n = min(len(mixed), len(sfx))
    mixed[:n] += sfx[:n]
    peak = float(np.max(np.abs(mixed))) or 1.0
    if peak > 0.97:
        mixed *= 0.97 / peak
    wav = work / "audio.wav"
    mr.write_wav(wav, (mixed * 32767).astype(np.int16))

    pack = pack_mod.Pack(lines, timing, total, OW, OH, vertical, FPS)
    groups = []
    for wl in words:
        gs = caption_groups(wl)
        for gi, grp in enumerate(gs):
            g0 = grp[0][1]
            g1 = gs[gi + 1][0][1] if gi + 1 < len(gs) else grp[-1][2] + 0.25
            groups.append((grp, (g0, g1)))
    G.update(pack=pack, OW=OW, OH=OH, vertical=vertical, groups=groups,
             TS={"normal": 1.0, "large": 1.2, "xlarge": 1.4, "small": 0.85}.get(str(a.text_size), 1.0))
    frames = int(total * FPS) + 1
    if a.only_frames:
        for fi in [int(x) for x in a.only_frames.split(",")]:
            Image.frombytes("RGB", (OW, OH), render(min(fi, frames - 1))).save(work / f"frame_{fi:05d}.png")
            log(f"saved frame {fi}")
        return
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{OW}x{OH}", "-r", str(FPS),
                            "-i", "-", "-i", str(wav), "-c:v", "libx264", "-preset", "veryfast", "-crf", "27", "-maxrate", "1800k",
                            "-bufsize", "3600k", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "112k", "-shortest",
                            "-movflags", "+faststart", str(out / "video.mp4")], stdin=subprocess.PIPE)
    workers = a.workers or max(1, os.cpu_count() or 1)
    t0 = time.time()
    log(f"Rendering {frames} frames with {workers} worker(s)")
    with mp.get_context("fork").Pool(workers) as pool:
        for i, raw in enumerate(pool.imap(render, range(frames), chunksize=4)):
            enc.stdin.write(raw)
            if i % 240 == 0:
                log(f"  frame {i}/{frames} ({time.time() - t0:.0f}s)")
    enc.stdin.close()
    if enc.wait() != 0:
        sys.exit("ffmpeg failed to encode the video")
    if str(cfg.get("subscribe_button", "")).lower() in ("yes", "true", "1", "on") or cfg.get("speaker_photo"):
        try:
            mv.set_format(vertical, "normal")
            fonts = Path(__file__).resolve().parent / "fonts"
            fonts.mkdir(exist_ok=True)
            mv.overlay_whole_video(out / "video.mp4", work, cfg.get("speaker_photo"), cfg.get("subscribe_button", "no"), "Montserrat", str(fonts))
        except Exception as e:
            log(f"Could not add the speaker picture / subscribe button: {e}")
    Image.frombytes("RGB", (OW, OH), render(min(int(total * 0.8 * FPS), frames - 1))).save(out / "thumbnail.jpg", quality=88)
    with open(out / "captions.srt", "w", encoding="utf-8") as fh:
        for i, ln in enumerate(lines, 1):
            fh.write(f"{i}\n{mr.srt_time(timing[i - 1][0])} --> {mr.srt_time(timing[i - 1][1])}\n{ln['spoken']}\n\n")
    story = " ".join(l["spoken"] for l in lines)
    (out / "youtube.txt").write_text(f"TITLE: {title}\n\nDESCRIPTION:\n{story}\n\n#shorts #howitworks #engineering #explained\n", encoding="utf-8")
    size = (out / "video.mp4").stat().st_size / 1e6
    (out / "summary.json").write_text(json.dumps({"title_es": title, "title_en": title, "format": "vertical" if vertical else "horizontal",
                                                  "minutes": round(total / 60, 1), "size_mb": round(size, 1),
                                                  "requested_minutes": round(total / 60, 1), "problem": ""}, indent=2), encoding="utf-8")
    log(f"Done: {out / 'video.mp4'} - {total:.0f} s, {size:.1f} MB (took {(time.time() - t0) / 60:.1f} min)")


if __name__ == "__main__":
    main()
