#!/usr/bin/env python3
"""Lesson videos drawn entirely by code (no stock footage):

  quiz      a word in language A, a countdown timer, then the answer in language B
            (spoken, repeated slowly, with an example sentence), a score bar and a recap round.
  tutorial  step-by-step how-to. Without screenshots every step is an animated drawn screen
            (phone or browser with a moving cursor and a highlight). With screenshots from a
            Google Drive folder, a free vision AI reads each one, writes the narration and the
            video spotlights the part being explained.

Reuses the writer / voice / sound-effect / end-card code of make_video.py.
"""
import argparse
import array
import asyncio
import base64
import io
import json
import math
import os
import random
import re
import sys
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_video as mv  # noqa: E402
from make_video import log, run, ass_time, ass_text  # noqa: E402

NATIVE = {"es": "ESPAÑOL", "en": "ENGLISH", "fr": "FRANÇAIS", "pt": "PORTUGUÊS", "de": "DEUTSCH",
          "it": "ITALIANO", "ja": "日本語", "ko": "한국어", "zh": "中文", "ar": "العربية", "hi": "हिन्दी",
          "ru": "РУССКИЙ", "tr": "TÜRKÇE", "id": "INDONESIA", "nl": "NEDERLANDS", "sw": "KISWAHILI",
          "pl": "POLSKI", "vi": "TIẾNG VIỆT", "th": "ไทย"}
PALETTES = [("0x0b1026", "0x203a8f"), ("0x1a0b26", "0x6a2a8f"), ("0x062a2a", "0x138f7a"), ("0x2a1306", "0x9a4a1a")]
GOLD, CYAN, GREEN, RED = "FFD737", "3CC8F0", "3DDC84", "FF5A4D"
SR = mv.SAMPLE_RATE

# ---------------------------------------------------------------- small helpers


def bgr(h):
    h = h.lstrip("#")
    return f"&H{h[4:6]}{h[2:4]}{h[0:2]}&"


def tw(s, fs):
    return sum(fs * (1.0 if ord(c) > 0x2E80 else 0.66) for c in s)


def fit(s, fs, maxw):
    return max(14, min(fs, fs * maxw / max(tw(s, fs), 1)))


def wrap(s, fs, maxw):
    s = (s or "").strip()
    if not s:
        return [""]
    if " " not in s:
        per = max(1, int(maxw / (fs * (1.0 if any(ord(c) > 0x2E80 for c in s) else 0.66))))
        return [s[i:i + per] for i in range(0, len(s), per)]
    lines, cur = [], ""
    for w in s.split():
        t = (cur + " " + w).strip()
        if cur and tw(t, fs) > maxw:
            lines.append(cur)
            cur = w
        else:
            cur = t
    if cur:
        lines.append(cur)
    return lines


def rect(w, h):
    return f"m 0 0 l {w:.0f} 0 {w:.0f} {h:.0f} 0 {h:.0f}"


def rrect(w, h, r):
    r = min(r, w / 2, h / 2)
    return (f"m {r:.0f} 0 l {w - r:.0f} 0 b {w:.0f} 0 {w:.0f} 0 {w:.0f} {r:.0f} l {w:.0f} {h - r:.0f} "
            f"b {w:.0f} {h:.0f} {w:.0f} {h:.0f} {w - r:.0f} {h:.0f} l {r:.0f} {h:.0f} "
            f"b 0 {h:.0f} 0 {h:.0f} 0 {h - r:.0f} l 0 {r:.0f} b 0 0 0 0 {r:.0f} 0")


def circle(r):
    k = 0.5523 * r
    return (f"m 0 {r:.1f} b 0 {r - k:.1f} {r - k:.1f} 0 {r:.1f} 0 b {r + k:.1f} 0 {2 * r:.1f} {r - k:.1f} {2 * r:.1f} {r:.1f} "
            f"b {2 * r:.1f} {r + k:.1f} {r + k:.1f} {2 * r:.1f} {r:.1f} {2 * r:.1f} b {r - k:.1f} {2 * r:.1f} 0 {r + k:.1f} 0 {r:.1f}")


CHECK = "m 0 7 l 4 3 l 8 8 l 17 -3 l 21 1 l 8 14"
ARROW = "m 0 0 l 0 26 l 7 20 l 12 32 l 17 30 l 12 18 l 21 18"


class A:
    """Builds the ASS events of one scene."""

    def __init__(self):
        self.ev = []

    def add(self, t0, t1, layer, tags, body):
        self.ev.append(f"Dialogue: {layer},{ass_time(t0)},{ass_time(max(t1, t0 + 0.05))},T,,0,0,0,,{{{tags}}}{body}")

    def text(self, t0, t1, x, y, txt, fs, col="FFFFFF", an=5, bord=0, tags="", layer=5, bcol="000000"):
        lines = txt if isinstance(txt, list) else [txt]
        body = "\\N".join(ass_text(l) for l in lines)
        self.add(t0, t1, layer, f"\\an{an}\\pos({x:.0f},{y:.0f})\\fs{fs:.0f}\\1c{bgr(col)}\\bord{bord}\\3c{bgr(bcol)}\\shad0\\q2{tags}", body)

    def shape(self, t0, t1, x, y, path, col, alpha=0, tags="", layer=2, bord=0, bcol="FFFFFF", an=7):
        self.add(t0, t1, layer, f"\\an{an}\\pos({x:.0f},{y:.0f})\\1c{bgr(col)}\\1a&H{alpha:02X}&\\bord{bord}\\3c{bgr(bcol)}\\shad0{tags}\\p1",
                 f"{path}{{\\p0}}")

    def circ(self, t0, t1, cx, cy, r, col, alpha=0, tags="", layer=2, bord=0, bcol="FFFFFF"):
        self.shape(t0, t1, cx, cy, circle(r), col, alpha, tags, layer, bord, bcol, an=5)

    def sparkles(self, dur, n=14):
        for _ in range(n):
            sx, sy = random.randint(0, mv.W), random.randint(int(mv.H * 0.1), mv.H)
            t0 = random.uniform(0, max(0.1, dur - 1.5))
            r = random.choice((2, 3, 3, 4))
            self.circ(t0, min(dur, t0 + random.uniform(1.5, 3.2)), sx, sy, r, "FFFFFF", 0x60,
                      f"\\move({sx},{sy},{sx + random.randint(-25, 25)},{sy - random.randint(60, 200)})\\fad(400,500)", layer=1)

    def head(self, font):
        return (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {mv.W}\nPlayResY: {mv.H}\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n"
                "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
                "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
                f"Style: T,{font},48,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1\n\n"
                "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")

    def write(self, path, font):
        Path(path).write_text(self.head(font) + "\n".join(self.ev) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- audio


def read_wav(p):
    with wave.open(str(p), "rb") as wf:
        return array.array("h", wf.readframes(wf.getnframes()))


def write_wav(p, pcm):
    with wave.open(str(p), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


class Track:
    def __init__(self):
        self.pcm = array.array("h")

    @property
    def t(self):
        return len(self.pcm) / SR

    def pause(self, s):
        self.pcm.extend(array.array("h", [0]) * int(s * SR))

    def add(self, a):
        t0 = self.t
        self.pcm.extend(a)
        return t0, self.t


_tts_n = [0]


def synth(jobs, work, offline):
    """jobs: {key: (text, voice, rate)} -> {key: pcm array}"""
    d = work / "tts"
    d.mkdir(exist_ok=True)
    keys = list(jobs)
    base = {}
    for k in keys:
        _tts_n[0] += 1
        base[k] = d / f"t{_tts_n[0]:06d}"
    if offline:
        for k in keys:
            mv.synth_tone_wav(mv.plain(jobs[k][0]), base[k].with_suffix(".wav"))
    else:
        async def go():
            sem = asyncio.Semaphore(6)
            await asyncio.gather(*[mv._tts_one(mv.plain(jobs[k][0]) or ".", jobs[k][1], jobs[k][2],
                                               base[k].with_suffix(".mp3"), sem) for k in keys])
        asyncio.run(go())
        for k in keys:
            mv.mp3_to_pcm(base[k].with_suffix(".mp3"), base[k].with_suffix(".wav"))
            base[k].with_suffix(".mp3").unlink(missing_ok=True)
    out = {}
    for k in keys:
        out[k] = read_wav(base[k].with_suffix(".wav"))
        base[k].with_suffix(".wav").unlink(missing_ok=True)
    return out


def make_lesson_sfx(work):
    mv.make_sfx(work)
    sr = SR
    extra = {
        "tick": f"aevalsrc='0.55*sin(2*PI*1300*t)*exp(-70*t)':s={sr}:d=0.12",
        "tock": f"aevalsrc='0.65*sin(2*PI*820*t)*exp(-45*t)':s={sr}:d=0.2",
        "ding": f"aevalsrc='0.5*(sin(2*PI*1318*t)+0.5*sin(2*PI*1975*t)+0.25*sin(2*PI*2637*t))*exp(-4*t)':s={sr}:d=1.1",
        "pop": f"aevalsrc='0.7*sin(2*PI*(260+1800*t)*t)*exp(-22*t)':s={sr}:d=0.18",
        "click": f"aevalsrc='0.5*sin(2*PI*2200*t)*exp(-90*t)+0.3*(random(0)-0.5)*exp(-120*t)':s={sr}:d=0.1",
    }
    for name, src in extra.items():
        if name in mv.SFX:
            continue
        out = work / f"sfx_{name}.wav"
        run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", src, "-ac", "1", "-ar", str(sr), "-sample_fmt", "s16", str(out)])
        mv.SFX[name] = read_wav(out)


# ---------------------------------------------------------------- rendering


def render_scene(work, name, ass, wav, dur, palette, fontsdir, image=None, box=None):
    """One scene -> mp4 (gradient background, or a blurred screenshot with the sharp one on top)."""
    W, H, FPS = mv.W, mv.H, mv.FPS
    out = work / f"{name}.mp4"
    ass_esc = str(ass).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    fd = str(fontsdir).replace(":", "\\:")
    a_filter = (f"[1:a]apad=whole_dur={dur:.2f},aresample=48000,"
                f"aformat=sample_fmts=fltp:channel_layouts=stereo,atrim=0:{dur:.2f}[a]")
    if image is not None:
        fx, fy, fw, fh = box
        cmd = ["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", str(FPS), "-t", f"{dur + 0.5:.2f}", "-i", str(image),
               "-i", str(wav),
               "-filter_complex",
               f"[0:v]split[a][b];[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=28:3,"
               f"eq=brightness=-0.22[bg];[b]scale={fw}:{fh}[fg];[bg][fg]overlay={fx}:{fy},trim=0:{dur:.2f},setpts=PTS-STARTPTS,"
               f"setsar=1,subtitles='{ass_esc}':fontsdir='{fd}',format=yuv420p[v];{a_filter}"]
    else:
        c0, c1 = palette
        cmd = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
               f"gradients=s={W}x{H}:r={FPS}:c0={c0}:c1={c1}:speed=0.012:d={dur + 0.5:.2f}",
               "-i", str(wav),
               "-filter_complex",
               f"[0:v]trim=0:{dur:.2f},setpts=PTS-STARTPTS,setsar=1,vignette=angle=PI/4,"
               f"subtitles='{ass_esc}':fontsdir='{fd}',format=yuv420p[v];{a_filter}"]
    cmd += ["-map", "[v]", "-map", "[a]", "-t", f"{dur:.2f}",
            "-c:v", "libx264", "-preset", "superfast", "-crf", "24", "-maxrate", "1500k", "-bufsize", "3000k",
            "-r", str(FPS), "-g", str(FPS * 2), "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
            "-video_track_timescale", "15360", str(out)]
    run(cmd)
    ass.unlink(missing_ok=True)
    wav.unlink(missing_ok=True)
    return out


def seal(work, name, a, tr, sfx, font, palette, fontsdir, image=None, box=None):
    """Writes the ASS + WAV of a finished scene, and returns the render arguments."""
    dur = tr.t
    ass = work / f"{name}.ass"
    a.write(ass, font)
    wav = work / f"{name}.wav"
    write_wav(wav, tr.pcm)
    try:
        mv.mix_sfx(wav, sfx)
    except Exception as e:  # sounds are a bonus
        log(f"  sound effects skipped: {e}")
    return (work, name, ass, wav, dur, palette, fontsdir, image, box)


def caption_scene(work, name, font, palette, fontsdir, title, sentences, voices, sub_on, big=True):
    """Title (+ spoken sentences with captions). sentences: [(main, sub)], voices: [pcm]."""
    W, H = mv.W, mv.H
    a, tr, cues = A(), Track(), []
    tr.pause(0.4)
    for (m, s), pcm in zip(sentences, voices):
        t0, t1 = tr.add(pcm)
        cues.append((t0, t1 + 0.25, m, s))
        tr.pause(0.4)
    tr.pause(0.4)
    dur = tr.t
    a.sparkles(dur)
    fs = fit(title, 76 if big else 56, W * 0.86)
    lines = wrap(title, fs, W * 0.86)
    a.text(0.1, dur, W / 2, H * 0.30, lines, fs, "FFFFFF", bord=0, tags="\\b1\\fscx70\\fscy70\\alpha&HFF&\\t(0,300,\\fscx100\\fscy100\\alpha&H00&)")
    a.shape(0.3, dur, W / 2 - 90, H * 0.30 + len(lines) * fs * 0.62 + 12, rect(180, 6), GOLD, 0, "\\fad(300,0)")
    for t0, t1, m, s in cues:
        ml = wrap(m, 40, W * 0.86)
        a.text(t0, t1, W / 2, H * 0.62, ml, 40, "FFFFFF", bord=3, tags="\\fad(150,100)")
        if sub_on and s and s != m:
            a.text(t0, t1, W / 2, H * 0.62 + len(ml) * 26 + 40, wrap(s, 30, W * 0.86), 30, GOLD, bord=2, tags="\\fad(150,100)")
    return seal(work, name, a, tr, [(0.05, "pop", 0.8), (0.1, "whoosh", 0.35)], font, palette, fontsdir)


# ---------------------------------------------------------------- QUIZ


def quiz_prompt(topic, level, l_from, l_to, n, avoid):
    return f"""You are a friendly language teacher making a vocabulary quiz video for YouTube (children and adults watch).
Viewers speak {mv.lang_name(l_from)} and are learning {mv.lang_name(l_to)}.
Topic: {topic}. Level: {level}.
Return JSON only: {{"title": "catchy video title in {mv.lang_name(l_from)}",
 "intro": "2 short energetic sentences in {mv.lang_name(l_from)}: welcome the viewers, say a word in {mv.lang_name(l_from)} will appear and they must say it in {mv.lang_name(l_to)} before the timer ends",
 "outro": "1 short sentence in {mv.lang_name(l_from)} praising the viewers and asking them to subscribe",
 "items": [{{"src": "word or very short phrase in {mv.lang_name(l_from)}", "dst": "its translation in {mv.lang_name(l_to)}",
   "ex": "a short simple example sentence in {mv.lang_name(l_to)} that uses the dst word",
   "ex_src": "that example sentence translated into {mv.lang_name(l_from)}"}}]}}
Exactly {n} items, all different, suitable for the level, correct translations, no offensive words.
{('Do NOT repeat any of these: ' + ', '.join(avoid[:80])) if avoid else ''}"""


def offline_quiz(n):
    base = [("casa", "house", "I live in a big house.", "Vivo en una casa grande."),
            ("agua", "water", "I drink water every day.", "Bebo agua todos los días."),
            ("libro", "book", "This book is very good.", "Este libro es muy bueno."),
            ("perro", "dog", "The dog is happy.", "El perro está feliz."),
            ("amigo", "friend", "He is my best friend.", "Él es mi mejor amigo."),
            ("ventana", "window", "Open the window, please.", "Abre la ventana, por favor.")]
    items = [{"src": s, "dst": d, "ex": e, "ex_src": x} for s, d, e, x in base]
    return {"title": "Aprende inglés jugando", "intro": "¡Hola! Di la palabra en inglés antes de que termine el tiempo.",
            "outro": "¡Gracias por jugar! Suscríbete para más.", "items": (items * 5)[:n]}


def get_quiz_items(args, n, offline):
    if offline:
        return offline_quiz(n)
    items, meta, tries = [], {}, 0
    while len(items) < n and tries < 8:
        tries += 1
        want = min(20, n - len(items)) if tries > 1 or n > 20 else n
        try:
            data = mv.ai_json(quiz_prompt(args.topic, args.level, args.language, args.to_language, want,
                                          [i["src"] for i in items]), 0.8)
        except Exception as e:
            log(f"  word list problem: {e}")
            time.sleep(10)
            continue
        if not meta:
            meta = {k: data.get(k, "") for k in ("title", "intro", "outro")}
        seen = {i["src"].lower() for i in items}
        for it in data.get("items", []):
            if isinstance(it, dict) and it.get("src") and it.get("dst") and str(it["src"]).lower() not in seen:
                items.append({k: str(it.get(k, "")).strip() for k in ("src", "dst", "ex", "ex_src")})
                seen.add(str(it["src"]).lower())
        time.sleep(4)
    if not items:
        raise RuntimeError("the writer could not make a word list (free limit reached?)")
    meta["items"] = items[:n]
    return meta


def quiz_item_scene(work, name, font, palette, fontsdir, idx, total, it, vc, T, slow, recap, l_from, l_to):
    W, H = mv.W, mv.H
    cx = W / 2
    a, tr, sfx = A(), Track(), []
    tr.pause(0.5)
    sfx.append((0.0, "pop", 0.8))
    sfx.append((0.0, "whoosh2", 0.25))
    s0, s1 = tr.add(vc["src"])
    tr.pause(0.3)
    t_cd = tr.t
    if not recap and T > 0:
        tr.pause(T)
        for k in range(T):
            sfx.append((t_cd + k, "tock" if T - k <= 2 else "tick", 0.9))
    t_rev = tr.t
    sfx.append((t_rev + 0.02, "ding", 0.9))
    sfx.append((t_rev, "pop", 0.6))
    tr.pause(0.12)
    tr.add(vc["dst"])
    tr.pause(0.45)
    if slow and not recap:
        tr.add(vc["dst_slow"])
        tr.pause(0.45)
    e0 = e1 = None
    if it.get("ex") and not recap:
        tr.pause(0.15)
        e0, e1 = tr.add(vc["ex"])
        tr.pause(0.35)
    tr.pause(0.5 if recap else 0.7)
    dur = tr.t
    a.sparkles(dur, 10)
    # progress bar + header
    a.shape(0, dur, 0, 0, rect(W, 8), "FFFFFF", 0xC0, layer=2)
    a.shape(0, dur, 0, 0, rect(W * (idx + 1) / total, 8), GOLD, 0, layer=3)
    head = f"{NATIVE.get(l_from, l_from.upper())}  →  {NATIVE.get(l_to, l_to.upper())}" + ("   ·   REVIEW" if recap else "")
    a.text(0, dur, cx, H * 0.065, head, 26, "FFFFFF", bord=0, tags="\\b1\\fsp3\\alpha&H30&")
    a.text(0, dur, W - 30, H * 0.065, f"{idx + 1} / {total}", 28, GOLD, an=6, tags="\\b1")
    # card
    cw, ch = min(W * 0.88, 900), H * (0.28 if mv.VERTICAL else 0.30)
    cy = H * (0.29 if mv.VERTICAL else 0.31)
    a.shape(0, dur, cx - cw / 2, cy - ch / 2, rrect(cw, ch, 36), "0A0E1F", 0x38, "\\fad(200,0)", layer=2)
    a.shape(0, dur, cx - cw / 2, cy - ch / 2, rrect(cw, ch, 36), "FFFFFF", 0xFF, "\\fad(200,0)", layer=3, bord=3, bcol=CYAN)
    fs = fit(it["src"], 128, cw - 70)
    lines = wrap(it["src"], fs, cw - 70)
    fs = fit(max(lines, key=len), fs, cw - 70)
    a.text(0.0, dur, cx, cy, lines, fs, "FFFFFF", bord=0,
           tags="\\b1\\fscx40\\fscy40\\t(0,180,\\fscx112\\fscy112)\\t(180,320,\\fscx100\\fscy100)", layer=6)
    ty = H * 0.645
    if not recap and T > 0:
        a.circ(s1 - 0.2 if s1 - 0.2 < t_cd else t_cd, t_rev, cx, ty, 78, "FFFFFF", 0xFF, "\\fad(150,60)", layer=3, bord=5, bcol=CYAN)
        for k in range(T):
            n_left = T - k
            col = "FFFFFF" if n_left > 2 else RED
            a.text(t_cd + k, t_cd + k + 1, cx, ty, str(n_left), 116, col,
                   tags="\\b1\\fscx140\\fscy140\\t(0,160,\\fscx100\\fscy100)", layer=6, bord=0)
        bw, by = min(W * 0.74, 640), H * 0.775
        a.shape(t_cd - 0.1, t_rev, cx - bw / 2, by, rrect(bw, 16, 8), "FFFFFF", 0xA0, "\\fad(150,0)", layer=3)
        x0, x1 = cx - bw / 2, cx + bw / 2
        a.shape(t_cd, t_rev, cx - bw / 2, by, rrect(bw, 16, 8), GREEN, 0,
                f"\\clip({x0:.0f},{by - 4:.0f},{x1:.0f},{by + 20:.0f})\\t(0,{int(T * 1000)},\\clip({x0:.0f},{by - 4:.0f},{x0:.0f},{by + 20:.0f}))"
                f"\\t(0,{int(T * 1000)},\\1c&H4D5AFF&)",
                layer=4)
    # reveal
    a.shape(t_rev, t_rev + 0.3, 0, 0, rect(W, H), "FFFFFF", 0x70, "\\t(0,300,\\1a&HFF&)", layer=9)
    a.shape(t_rev, dur, cx - cw / 2, cy - ch / 2, rrect(cw, ch, 36), "FFFFFF", 0xFF, "\\fad(150,0)", layer=4, bord=5, bcol=GOLD)
    fd = fit(it["dst"], 120, W * 0.88)
    dl = wrap(it["dst"], fd, W * 0.88)
    a.text(t_rev, dur, cx, ty, dl, fd, GOLD, bord=0,
           tags="\\b1\\fscx30\\fscy30\\t(0,150,\\fscx118\\fscy118)\\t(150,300,\\fscx100\\fscy100)", layer=6)
    if e0 is not None:
        el = wrap(it["ex"], 36, W * 0.88)
        a.text(e0 - 0.15, dur, cx, H * 0.855, el, 36, "FFFFFF", bord=3, tags="\\fad(200,100)")
        if it.get("ex_src"):
            a.text(e0 - 0.15, dur, cx, H * 0.855 + len(el) * 24 + 34, wrap(it["ex_src"], 28, W * 0.88), 28, "C8D2E6", bord=2,
                   tags="\\fad(200,100)")
    return seal(work, name, a, tr, sfx, font, palette, fontsdir)


def run_quiz(args, work, font, fontsdir, offline):
    l_from, l_to = args.language, args.to_language
    T = max(0, int(args.seconds))
    est = 0.5 + 1.2 + 0.3 + T + 0.15 + 1.1 + 0.45 + (1.6 if args.slow else 0) + (3.8 if args.examples else 0) + 0.7
    n = args.words or max(3, int(round(args.minutes * 60 / (est + 0.2))))
    n = min(n, 150)
    log(f"Quiz: {n} words, {T}s timer, {mv.lang_name(l_from)} -> {mv.lang_name(l_to)}")
    data = text_to_draft("vocab", args.draft_text) if args.draft_text else get_quiz_items(args, n, offline)
    if args.draft_only:
        draft_stop(args, "vocab", data, Path(args.out))
        return None, None
    items = data["items"]
    palette = PALETTES[sum(map(ord, args.topic)) % len(PALETTES)]
    v_from = mv.pick_voice(args.voice, l_from)
    v_to = mv.pick_voice(args.voice_to, l_to)
    make_lesson_sfx(work)
    pool = ThreadPoolExecutor(max_workers=2)
    futs = []

    def submit(sc):
        futs.append(pool.submit(render_scene, *sc))

    title = data.get("title") or args.topic
    intro = [data.get("intro") or title]
    vi = synth({0: (intro[0], v_from, args.rate)}, work, offline)
    submit(caption_scene(work, "s_intro", font, palette, fontsdir, title, [(intro[0], "")], [vi[0]], False))
    total = len(items)
    for c0 in range(0, total, 8):
        chunk = items[c0:c0 + 8]
        jobs = {}
        for j, it in enumerate(chunk):
            jobs[(j, "src")] = (it["src"], v_from, "+0%")
            jobs[(j, "dst")] = (it["dst"], v_to, "+0%")
            if args.slow:
                jobs[(j, "dst_slow")] = (it["dst"], v_to, "-40%")
            if args.examples and it.get("ex"):
                jobs[(j, "ex")] = (it["ex"], v_to, "-5%")
        voc = synth(jobs, work, offline)
        for j, it in enumerate(chunk):
            vc = {k: voc[(j, k)] for k in ("src", "dst", "dst_slow", "ex") if (j, k) in voc}
            submit(quiz_item_scene(work, f"s_q{c0 + j:03d}", font, palette, fontsdir, c0 + j, total, it, vc, T,
                                   args.slow, False, l_from, l_to))
        log(f"  words {c0 + 1}-{c0 + len(chunk)} voiced")
    if args.recap and total >= 4:
        rec = random.sample(items, min(8, total))
        jobs = {}
        for j, it in enumerate(rec):
            jobs[(j, "src")] = (it["src"], v_from, "+0%")
            jobs[(j, "dst")] = (it["dst"], v_to, "+0%")
        voc = synth(jobs, work, offline)
        for j, it in enumerate(rec):
            vc = {"src": voc[(j, "src")], "dst": voc[(j, "dst")]}
            submit(quiz_item_scene(work, f"s_r{j:03d}", font, palette, fontsdir, j, len(rec), it, vc, 0, False, True, l_from, l_to))
    outro = data.get("outro") or ""
    if outro:
        vo = synth({0: (outro, v_from, args.rate)}, work, offline)
        submit(caption_scene(work, "s_outro", font, palette, fontsdir, "🎉" if False else title, [(outro, "")], [vo[0]], False))
    files = [f.result() for f in futs]
    pool.shutdown()
    return files, {"title": title, "title_sub": "", "description": f"{title}\n\n" + "\n".join(f"{i['src']} = {i['dst']}" for i in items)}


# ---------------------------------------------------------------- TRIVIA (questions with 3 answers)


def trivia_prompt(topic, level, lang, n, avoid):
    L = mv.lang_name(lang)
    return f"""You write a Bible trivia quiz video for YouTube (children and adults watch). Language of everything: {L}.
Topic: {topic}. Level: {level}.
Return JSON only: {{"title": "catchy video title in {L}",
 "intro": "2 short energetic sentences in {L}: welcome, say a question with three answers will appear and they must choose before the timer ends",
 "outro": "1 short sentence in {L}: thank the viewers, ask them to subscribe and share",
 "items": [{{"q": "clear question in {L} (max 22 words)", "a": "the correct answer (max 6 words)",
   "wrong": ["plausible wrong answer", "another plausible wrong answer"],
   "ref": "Book chapter:verse in {L} where the answer is found", "exp": "one short sentence in {L} explaining the answer"}}]}}
Exactly {n} items, all different. Use only facts clearly stated in the Bible text, accurate and checkable at the given reference; no denominational controversy; the wrong answers must be clearly wrong but believable (other Bible names/places/numbers); the correct answer must never be hinted at in the question.
{('Do NOT repeat any of these questions: ' + ' | '.join(avoid[-60:])) if avoid else ''}"""


def offline_trivia(n):
    base = [("¿Quién construyó el arca?", "Noé", ["Moisés", "Abraham"], "Génesis 6:14", "Dios le pidió construir un arca."),
            ("¿Cuántos días ayunó Jesús en el desierto?", "40 días", ["7 días", "21 días"], "Mateo 4:2", "Después tuvo hambre."),
            ("¿Quién derrotó a Goliat?", "David", ["Saúl", "Jonatán"], "1 Samuel 17:50", "Con una honda y una piedra.")]
    return {"title": "Quiz bíblico", "intro": "¡Hola! Elige la respuesta correcta antes de que termine el tiempo.",
            "outro": "¡Gracias por jugar! Suscríbete.",
            "items": [{"q": q, "a": a, "wrong": w, "ref": r, "exp": e} for q, a, w, r, e in (base * 20)[:n]]}


def get_trivia_items(args, n, offline):
    if offline:
        return offline_trivia(n)
    items, meta, tries = [], {}, 0
    while len(items) < n and tries < 10:
        tries += 1
        want = min(20, n - len(items))
        try:
            data = mv.ai_json(trivia_prompt(args.topic, args.level, args.language, want, [i["q"] for i in items]), 0.8)
        except Exception as e:
            log(f"  question list problem: {e}")
            time.sleep(10)
            continue
        if not meta:
            meta = {k: data.get(k, "") for k in ("title", "intro", "outro")}
        seen = {i["q"].lower() for i in items}
        for it in data.get("items", []):
            if not isinstance(it, dict):
                continue
            w = [str(x).strip() for x in it.get("wrong", []) if str(x).strip()][:2]
            q, a = str(it.get("q", "")).strip(), str(it.get("a", "")).strip()
            if q and a and len(w) == 2 and q.lower() not in seen and a.lower() not in [x.lower() for x in w]:
                items.append({"q": q, "a": a, "wrong": w, "ref": str(it.get("ref", "")).strip(), "exp": str(it.get("exp", "")).strip()})
                seen.add(q.lower())
        log(f"  {len(items)}/{n} questions")
        time.sleep(4)
    if not items:
        raise RuntimeError("the writer could not make the questions (free limit reached?)")
    meta["items"] = items[:n]
    return meta


def trivia_item_scene(work, name, font, palette, fontsdir, idx, total, it, vc, T, head):
    W, H = mv.W, mv.H
    cx = W / 2
    a, tr, sfx = A(), Track(), []
    tr.pause(0.5)
    sfx += [(0.0, "pop", 0.8), (0.0, "whoosh2", 0.25)]
    q0, q1 = tr.add(vc["q"])
    tr.pause(0.25)
    o0, o1 = tr.add(vc["opts"])
    tr.pause(0.3)
    t_cd = tr.t
    tr.pause(T)
    for k in range(T):
        sfx.append((t_cd + k, "tock" if T - k <= 3 else "tick", 0.8))
    t_rev = tr.t
    sfx += [(t_rev + 0.02, "ding", 0.9), (t_rev, "pop", 0.6)]
    tr.pause(0.12)
    tr.add(vc["ans"])
    tr.pause(0.3)
    e0 = e1 = None
    if "exp" in vc:
        e0, e1 = tr.add(vc["exp"])
        tr.pause(0.3)
    tr.pause(0.9)
    dur = tr.t
    a.sparkles(dur, 8)
    a.shape(0, dur, 0, 0, rect(W, 8), "FFFFFF", 0xC0, layer=2)
    a.shape(0, dur, 0, 0, rect(W * (idx + 1) / total, 8), GOLD, 0, layer=3)
    a.text(0, dur, cx, H * 0.05, head[:40].upper(), 24, "FFFFFF", tags="\\b1\\fsp3\\alpha&H30&")
    a.text(0, dur, W - 30, H * 0.05, f"{idx + 1} / {total}", 28, GOLD, an=6, tags="\\b1")
    cw = min(W * 0.9, 1000)
    ch = H * (0.22 if mv.VERTICAL else 0.24)
    cy = H * (0.22 if mv.VERTICAL else 0.25)
    a.shape(0, dur, cx - cw / 2, cy - ch / 2, rrect(cw, ch, 32), "0A0E1F", 0x38, "\\fad(200,0)", layer=2)
    a.shape(0, dur, cx - cw / 2, cy - ch / 2, rrect(cw, ch, 32), "FFFFFF", 0xFF, "\\fad(200,0)", layer=3, bord=3, bcol=CYAN)
    fs = 50
    while fs > 26:
        ql = wrap(it["q"], fs, cw - 70)
        if len(ql) * fs * 1.22 <= ch - 36:
            break
        fs -= 2
    ql = wrap(it["q"], fs, cw - 70)
    a.text(0.1, dur, cx, cy, ql, fs, "FFFFFF", tags="\\b1\\fscx60\\fscy60\\t(0,200,\\fscx100\\fscy100)", layer=6)
    ow = min(W * 0.88, 900)
    oh = H * (0.085 if mv.VERTICAL else 0.095)
    gap = oh * 0.22
    oy0 = H * (0.42 if mv.VERTICAL else 0.46)
    for i, opt in enumerate(it["opts"]):
        y = oy0 + i * (oh + gap)
        ta = max(q1 + 0.1, 0.8) + 0.15 * i
        right = i == it["ci"]
        a.shape(ta, dur, cx - ow / 2, y, rrect(ow, oh, oh / 2.6), "10173A", 0x30, "\\fad(250,0)", layer=3)
        a.shape(ta, dur, cx - ow / 2, y, rrect(ow, oh, oh / 2.6), "FFFFFF", 0xFF, "\\fad(250,0)", layer=4, bord=3, bcol="6D7AB8")
        a.circ(ta, dur, cx - ow / 2 + oh / 2, y + oh / 2, oh * 0.36, GOLD, 0, "\\fad(250,0)", layer=5)
        a.text(ta, dur, cx - ow / 2 + oh / 2, y + oh / 2, "ABC"[i], oh * 0.5, "10141B", tags="\\b1\\fad(250,0)", layer=6)
        ofs = fit(opt, 40, ow - oh * 1.2 - 30)
        ol = wrap(opt, ofs, ow - oh * 1.2 - 30)
        a.text(ta, dur, cx - ow / 2 + oh + 14, y + oh / 2, ol, ofs if len(ol) == 1 else ofs * 0.8, "FFFFFF", an=4, tags="\\b1\\fad(250,0)", layer=6)
        if right:
            a.shape(t_rev, dur, cx - ow / 2, y, rrect(ow, oh, oh / 2.6), GREEN, 0x30, "\\fad(150,0)", layer=5)
            a.shape(t_rev, dur, cx - ow / 2, y, rrect(ow, oh, oh / 2.6), "FFFFFF", 0xFF,
                    "\\fad(150,0)\\t(0,500,\\bord9)\\t(500,1000,\\bord5)\\t(1000,1500,\\bord9)\\t(1500,2000,\\bord5)", layer=7, bord=6, bcol=GREEN)
        else:
            a.shape(t_rev, dur, cx - ow / 2, y, rrect(ow, oh, oh / 2.6), "0A0E1F", 0x28, "\\fad(200,0)", layer=7)
    ty = H * 0.865
    a.circ(t_cd - 0.2, t_rev, cx, ty, 50, "FFFFFF", 0xFF, "\\fad(150,60)", layer=3, bord=5, bcol=CYAN)
    for k in range(T):
        left = T - k
        a.text(t_cd + k, t_cd + k + 1, cx, ty, str(left), 64, "FFFFFF" if left > 3 else RED,
               tags="\\b1\\fscx140\\fscy140\\t(0,160,\\fscx100\\fscy100)", layer=6)
    a.shape(t_rev, t_rev + 0.3, 0, 0, rect(W, H), "FFFFFF", 0x78, "\\t(0,300,\\1a&HFF&)", layer=9)
    if it.get("ref"):
        a.text(t_rev, dur, cx, H * (0.835 if not mv.VERTICAL else 0.83), it["ref"], 40, GOLD, bord=3,
               tags="\\b1\\fscx40\\fscy40\\t(0,150,\\fscx115\\fscy115)\\t(150,300,\\fscx100\\fscy100)", layer=6)
    if e0 is not None and it.get("exp"):
        el = wrap(it["exp"], 28, W * 0.88)[:2]
        a.text(e0 - 0.1, dur, cx, H * (0.925 if not mv.VERTICAL else 0.9), el, 28, "E8ECF7", bord=2, tags="\\fad(200,100)", layer=6)
    return seal(work, name, a, tr, sfx, font, palette, fontsdir)


def run_trivia(args, work, font, fontsdir, offline):
    lang, T = args.language, max(3, int(args.seconds))
    est = 0.5 + 4.5 + 0.25 + 6 + 0.3 + T + 0.12 + 3 + 0.3 + 4 + 0.3 + 0.9
    n = args.words or max(3, int(round(args.minutes * 60 / est)))
    n = min(n, 150)
    log(f"Trivia: {n} questions, {T}s timer, {mv.lang_name(lang)}")
    if args.draft_text:
        data = text_to_draft("trivia", args.draft_text)
    elif args.questions_file:
        data = json.loads((Path(__file__).resolve().parent / "quizzes" / Path(args.questions_file).name).read_text(encoding="utf-8"))
        log(f"  using the prepared question file {args.questions_file}")
    else:
        data = get_trivia_items(args, n, offline)
    if args.draft_only:
        draft_stop(args, "trivia", data, Path(args.out))
        return None, None
    items = data["items"]
    rnd = random.Random(args.topic + str(time.time()))
    for it in items:
        opts = [it["a"]] + it["wrong"]
        rnd.shuffle(opts)
        it["opts"], it["ci"] = opts, opts.index(it["a"])
    palette = PALETTES[sum(map(ord, args.topic)) % len(PALETTES)]
    voice = mv.pick_voice(args.voice, lang)
    make_lesson_sfx(work)
    pool = ThreadPoolExecutor(max_workers=2)
    futs = []

    def submit(sc):
        futs.append(pool.submit(render_scene, *sc))

    title = data.get("title") or args.topic
    intro = data.get("intro") or title
    vi = synth({0: (intro, voice, args.rate)}, work, offline)
    submit(caption_scene(work, "s_intro", font, palette, fontsdir, title, [(intro, "")], [vi[0]], False))
    total = len(items)
    word = {"es": "Respuesta", "en": "Answer", "fr": "Réponse", "pt": "Resposta", "de": "Antwort", "it": "Risposta"}.get(lang, "Answer")
    for c0 in range(0, total, 8):
        chunk = items[c0:c0 + 8]
        jobs = {}
        for j, it in enumerate(chunk):
            jobs[(j, "q")] = (it["q"], voice, args.rate)
            jobs[(j, "opts")] = (". ".join(f"{'ABC'[i]}. {o}" for i, o in enumerate(it["opts"])), voice, args.rate)
            jobs[(j, "ans")] = (f"{word}: {'ABC'[it['ci']]}. {it['a']}. {it['ref']}", voice, args.rate)
            if it.get("exp"):
                jobs[(j, "exp")] = (it["exp"], voice, args.rate)
        voc = synth(jobs, work, offline)
        for j, it in enumerate(chunk):
            vc = {k: voc[(j, k)] for k in ("q", "opts", "ans", "exp") if (j, k) in voc}
            submit(trivia_item_scene(work, f"s_v{c0 + j:03d}", font, palette, fontsdir, c0 + j, total, it, vc, T, title))
        log(f"  questions {c0 + 1}-{c0 + len(chunk)} voiced")
    outro = data.get("outro") or ""
    if outro:
        vo = synth({0: (outro, voice, args.rate)}, work, offline)
        submit(caption_scene(work, "s_outro", font, palette, fontsdir, title, [(outro, "")], [vo[0]], False))
    files = [f.result() for f in futs]
    pool.shutdown()
    qa = "\n".join(f"{i + 1}. {it['q']} -> {it['a']} ({it['ref']})" for i, it in enumerate(items))
    return files, {"title": title, "title_sub": "", "description": f"{title}\n\n{qa}"}


# ---------------------------------------------------------------- TUTORIAL (drawn screens)


def tut_meta_prompt(topic, lang, sub, n, headings=None):
    subtxt = f' and also in {mv.lang_name(sub)} ("s")' if sub else ' ("s" is always an empty string)'
    return f"""You are a patient teacher writing a how-to video tutorial for complete beginners (old and young).
Topic: {topic}. Narration language: {mv.lang_name(lang)}{subtxt}.
{('The tutorial has these steps: ' + json.dumps(headings, ensure_ascii=False)) if headings else f'Plan exactly {n} steps, in order.'}
Return JSON only: {{"title": "catchy title in {mv.lang_name(lang)}", "title_sub": "same title in {mv.lang_name(sub) if sub else 'the same language'}",
 "intro": {{"t": "1-2 friendly sentences saying what viewers will learn", "s": "translation or empty"}},
 "headings": ["short step heading (max 6 words)" x {n}],
 "recap": [{{"t": "very short summary point (max 8 words)", "s": "translation or empty"}} x 3-4],
 "outro": {{"t": "one sentence: well done, subscribe for more", "s": "translation or empty"}}}}"""


def tut_steps_prompt(topic, lang, sub, headings, start, count, total):
    sel = headings[start:start + count]
    subtxt = f' and "s" is the same sentence in {mv.lang_name(sub)}' if sub else ' and "s" is always an empty string'
    return f"""You are a patient teacher writing a how-to video tutorial (step by step) for complete beginners.
Topic: {topic}. All steps in order: {json.dumps(headings, ensure_ascii=False)}.
Write the details of steps {start + 1} to {start + len(sel)} of {total}: {json.dumps(sel, ensure_ascii=False)}.
Narration language: {mv.lang_name(lang)}{subtxt}.
Each step needs 2-4 short clear spoken sentences ("say") and a "visual" that shows what is being taught:
 - "visual": "board" for ANYTHING that is not using an app or website (math, languages, science, cooking, crafts, health, money, theory, habits...). "board" = 2-5 short lines (max 26 characters each) that appear one by one while the teacher speaks, showing the REAL content of the step: the actual numbers, calculation, words, formula or key phrase. Line i is shown while sentence i is spoken. The last line is the result or key idea and starts with "=> ". Example for a math trick: ["7 x 9 = ?", "Hold up 10 fingers", "Fold finger number 7", "6 fingers | 3 fingers", "=> 7 x 9 = 63"].
 - "visual": "screen" ONLY when the step is about using a phone app or website. Then also give "ui": device "phone" or "browser", "title" = screen title (max 3 words), "elements" = 3-5 items {{"kind": "button|field|toggle|menu|text|icon", "label": "very short label, max 16 chars, in {mv.lang_name(lang)}"}}, "target" = index (from 0) of the element being explained, "action" = "tap" | "type" | "toggle" | "look", "typed" = sample text when action is type (else "").
Lines and labels are in {mv.lang_name(lang)}.
Return JSON only: {{"steps": [{{"heading": "...", "say": [{{"t": "...", "s": "..."}}], "visual": "board", "board": ["line", "line", "=> result"]}}, {{"heading": "...", "say": [...], "visual": "screen", "ui": {{...}}}}]}}"""


def offline_tutorial(n):
    steps = []
    for i in range(n):
        steps.append({"heading": f"Paso {i + 1}: abre los ajustes",
                      "say": [{"t": "Primero, abre la aplicación de ajustes.", "s": "First, open the settings app."},
                              {"t": "Toca el botón que ves resaltado.", "s": "Tap the highlighted button."}],
                      "ui": {"device": "phone" if i % 2 == 0 else "browser", "title": "Ajustes",
                             "elements": [{"kind": "menu", "label": "Wi-Fi"}, {"kind": "toggle", "label": "Bluetooth"},
                                          {"kind": "field", "label": "Buscar"}, {"kind": "button", "label": "Guardar"}],
                             "target": [1, 2, 3, 0][i % 4], "action": ["toggle", "type", "tap", "tap"][i % 4], "typed": "wifi"}})
    return {"title": "Cómo usar tu teléfono", "title_sub": "How to use your phone",
            "intro": {"t": "Hoy aprenderás paso a paso.", "s": "Today you will learn step by step."},
            "recap": [{"t": "Abre los ajustes", "s": "Open settings"}, {"t": "Toca el botón", "s": "Tap the button"}],
            "outro": {"t": "¡Muy bien! Suscríbete para más.", "s": "Well done! Subscribe for more."}, "steps": steps}


def get_tutorial(args, n, sub, offline):
    if offline:
        return offline_tutorial(n)
    meta = mv.ai_json(tut_meta_prompt(args.topic, args.language, sub, n), 0.7)
    heads = [str(h) for h in meta.get("headings", [])][:n]
    while len(heads) < n:
        heads.append(f"{args.topic} - {len(heads) + 1}")
    steps = []
    for s0 in range(0, n, 4):
        for attempt in range(3):
            try:
                data = mv.ai_json(tut_steps_prompt(args.topic, args.language, sub, heads, s0, 4, n), 0.7)
                got = [s for s in data.get("steps", []) if isinstance(s, dict) and s.get("say")]
                if got:
                    steps += got
                    break
            except Exception as e:
                log(f"  steps problem: {e}")
            time.sleep(8)
        time.sleep(4)
    if not steps:
        raise RuntimeError("the writer could not plan the tutorial (free limit reached?)")
    meta["steps"] = steps
    return meta


def sent(x):
    if isinstance(x, dict):
        return str(x.get("t", "")).strip(), str(x.get("s", "") or "").strip()
    return str(x).strip(), ""


def draw_device(a, t0, dur, cx, cy, w, h, ui, say_start):
    """A phone or a browser window with a few UI elements, a moving cursor and a highlight."""
    kind = "browser" if str(ui.get("device", "phone")).startswith("b") else "phone"
    els = [e for e in ui.get("elements", []) if isinstance(e, dict)][:5] or [{"kind": "button", "label": "OK"}]
    n = len(els)
    tgt = ui.get("target", 0)
    tgt = tgt if isinstance(tgt, int) and 0 <= tgt < n else 0
    action = ui.get("action", "tap")
    x0, y0 = cx - w / 2, cy - h / 2
    fade = "\\fad(350,0)"
    if kind == "phone":
        a.shape(t0, dur, x0 + 8, y0 + 12, rrect(w, h, 40), "000000", 0xA0, fade, layer=2)
        a.shape(t0, dur, x0, y0, rrect(w, h, 40), "10141B", 0, fade, layer=2)
        sx0, sy0, sx1, sy1 = x0 + 10, y0 + 10, x0 + w - 10, y0 + h - 10
        a.shape(t0, dur, sx0, sy0, rrect(w - 20, h - 20, 31), "F4F6FA", 0, fade, layer=3)
        a.shape(t0, dur, cx - 38, y0 + 16, rrect(76, 16, 8), "10141B", 0, fade, layer=4)
        top = sy0 + 56
    else:
        a.shape(t0, dur, x0 + 8, y0 + 12, rrect(w, h, 16), "000000", 0xA0, fade, layer=2)
        a.shape(t0, dur, x0, y0, rrect(w, h, 16), "DDE2EA", 0, fade, layer=2)
        for i, c in enumerate(("FF5F57", "FEBC2E", "28C840")):
            a.circ(t0, dur, x0 + 22 + i * 22, y0 + 22, 7, c, 0, fade, layer=4)
        a.shape(t0, dur, x0 + 100, y0 + 8, rrect(w - 120, 28, 14), "FFFFFF", 0, fade, layer=4)
        a.text(t0, dur, x0 + 118, y0 + 22, ui.get("title", "") or "", 17, "7A8294", an=4, tags=fade, layer=5)
        sx0, sy0, sx1, sy1 = x0 + 8, y0 + 46, x0 + w - 8, y0 + h - 8
        a.shape(t0, dur, sx0, sy0, rrect(w - 16, h - 54, 10), "FFFFFF", 0, fade, layer=3)
        top = sy0 + 26
    if kind == "phone":
        a.text(t0, dur, (sx0 + sx1) / 2, top - 6, ui.get("title", "") or "", fit(ui.get("title", "") or " ", 30, w - 90), "1B1F2A",
               tags="\\b1" + fade, layer=5)
    bottom = sy1 - 22
    start = top + 36
    gap = 14
    rh = max(34, min(70, (bottom - start - gap * (n - 1)) / n))
    rx0, rx1 = sx0 + 22, sx1 - 22
    rw = rx1 - rx0
    th = max(1.4, min(say_start, dur - 2.6))     # when the highlight begins
    rows = []
    for i, e in enumerate(els):
        yy = start + i * (rh + gap)
        ta = t0 + 0.3 + 0.14 * i
        fa = f"\\fad(250,0)"
        k = str(e.get("kind", "button")).lower()
        lab = str(e.get("label", ""))
        fs = fit(lab or " ", 30, rw - 80)
        rows.append((rx0, yy, rw, rh))
        if k == "button":
            a.shape(ta, dur, rx0, yy, rrect(rw, rh, rh / 2.4), "2F6BFF", 0, fa, layer=4)
            a.text(ta, dur, (rx0 + rx1) / 2, yy + rh / 2, lab, fs, "FFFFFF", tags="\\b1" + fa, layer=6)
        elif k == "field":
            a.shape(ta, dur, rx0, yy, rrect(rw, rh, 10), "FFFFFF", 0, fa, layer=4, bord=2, bcol="C9D0DC")
            if i == tgt and action == "type" and ui.get("typed"):
                a.text(ta, th + 1.0, rx0 + 18, yy + rh / 2, lab, fs, "9AA3B5", an=4, tags=fa, layer=6)
                typed = str(ui["typed"])[:28]
                wdt = tw(typed, fs) + 6
                a.text(th + 1.0, dur, rx0 + 18, yy + rh / 2, typed, fs, "1B1F2A", an=4,
                       tags=f"\\clip({rx0 + 14:.0f},{yy:.0f},{rx0 + 14:.0f},{yy + rh:.0f})\\t(0,1100,\\clip({rx0 + 14:.0f},{yy:.0f},{rx0 + 18 + wdt:.0f},{yy + rh:.0f}))",
                       layer=6)
            else:
                a.text(ta, dur, rx0 + 18, yy + rh / 2, lab, fs, "9AA3B5", an=4, tags=fa, layer=6)
        elif k == "toggle":
            a.shape(ta, dur, rx0, yy, rrect(rw, rh, 12), "FFFFFF", 0, fa, layer=4, bord=2, bcol="E1E5EC")
            a.text(ta, dur, rx0 + 18, yy + rh / 2, lab, fs, "1B1F2A", an=4, tags=fa, layer=6)
            sw, sh = 62, 32
            sxx, syy = rx1 - sw - 16, yy + (rh - sh) / 2
            tclick = th + 0.9
            on_t = tclick if (i == tgt and action in ("toggle", "tap")) else None
            a.shape(ta, on_t or dur, sxx, syy, rrect(sw, sh, 16), "C3C9D4", 0, fa, layer=5)
            a.circ(ta, on_t or dur, sxx + 16, syy + 16, 13, "FFFFFF", 0, fa, layer=6)
            if on_t:
                a.shape(on_t, dur, sxx, syy, rrect(sw, sh, 16), GREEN, 0, layer=5)
                a.circ(on_t, dur, sxx + sw - 16, syy + 16, 13, "FFFFFF", 0, layer=6)
        elif k == "menu":
            a.shape(ta, dur, rx0, yy, rrect(rw, rh, 12), "FFFFFF", 0, fa, layer=4, bord=2, bcol="E1E5EC")
            a.text(ta, dur, rx0 + 18, yy + rh / 2, lab, fs, "1B1F2A", an=4, tags=fa, layer=6)
            a.text(ta, dur, rx1 - 22, yy + rh / 2, "›", 36, "9AA3B5", tags="\\b1" + fa, layer=6)
        elif k == "icon":
            a.circ(ta, dur, rx0 + rh / 2, yy + rh / 2, rh / 2 - 4, CYAN, 0, fa, layer=4)
            a.text(ta, dur, rx0 + rh / 2, yy + rh / 2, (lab[:1] or "•").upper(), 28, "FFFFFF", tags="\\b1" + fa, layer=6)
            a.text(ta, dur, rx0 + rh + 14, yy + rh / 2, lab, fs, "1B1F2A", an=4, tags=fa, layer=6)
        else:  # text
            a.text(ta, dur, rx0 + 6, yy + rh / 2, lab, fs, "4A5368", an=4, tags=fa, layer=6)
    rx, ry, rw_, rh_ = rows[tgt]
    # highlight + cursor + click
    hx, hy = rx - 8, ry - 8
    hold = dur
    a.shape(th + 0.9, hold, hx, hy, rrect(rw_ + 16, rh_ + 16, 16), "FFFFFF", 0xFF,
            "\\fad(150,0)\\t(0,450,\\bord8)\\t(450,900,\\bord4)\\t(900,1350,\\bord8)\\t(1350,1800,\\bord4)", layer=8, bord=5, bcol=GOLD)
    sx, sy = cx + w * 0.30, cy + h * 0.42
    ex, ey = rx + rw_ * (0.78 if action != "type" else 0.35), ry + rh_ * 0.55
    a.shape(th, th + 0.9, sx, sy, ARROW, "FFFFFF", 0, f"\\move({sx:.0f},{sy:.0f},{ex:.0f},{ey:.0f},0,850)\\fad(150,0)", layer=9, bord=2, bcol="000000")
    a.shape(th + 0.9, hold, ex, ey, ARROW, "FFFFFF", 0, "", layer=9, bord=2, bcol="000000")
    if action in ("tap", "toggle"):
        a.circ(th + 0.9, th + 1.4, ex, ey, 34, GOLD, 0x40, "\\fscx25\\fscy25\\t(0,500,\\fscx170\\fscy170\\1a&HFF&)", layer=8)
    if action == "type":
        a.shape(th + 0.9, hold, rx + 16 + 0, ry + 10, rect(3, rh_ - 20), "2F6BFF", 0, "\\t(0,500,\\alpha&HFF&)\\t(500,1000,\\alpha&H00&)", layer=7)
    return th, ("click" if action != "look" else None)


def tutorial_step_scene(work, name, font, palette, fontsdir, no, total, step, voices, sub_on):
    W, H = mv.W, mv.H
    a, tr = A(), Track()
    sents = [sent(x) for x in step.get("say", [])]
    tr.pause(0.5)
    cues = []
    for (m, s), pcm in zip(sents, voices):
        t0, t1 = tr.add(pcm)
        cues.append((t0, t1 + 0.3, m, s))
        tr.pause(0.4)
    tr.pause(0.5)
    dur = tr.t
    a.sparkles(dur, 8)
    head = str(step.get("heading", ""))
    ui = step.get("ui") or {}
    if mv.VERTICAL:
        dev_kind = str(ui.get("device", "phone")).startswith("b")
        dw, dh = (W * 0.90, H * 0.34) if dev_kind else (W * 0.58, H * 0.54)
        dcx, dcy = W / 2, H * 0.47
        hfs = fit(head, 54, W * 0.80)
        a.circ(0.05, dur, 52, H * 0.075, 34, GOLD, 0, "\\fad(200,0)", layer=4)
        a.text(0.05, dur, 52, H * 0.075, str(no), 38, "10141B", tags="\\b1", layer=6)
        a.text(0.05, dur, W / 2 + 40, H * 0.075, wrap(head, hfs, W * 0.74), hfs, "FFFFFF", bord=0, tags="\\b1\\fad(300,0)", layer=5)
        cap_x, cap_y, cap_w, an_c = W / 2, H * 0.80, W * 0.88, 5
    else:
        dev_kind = str(ui.get("device", "phone")).startswith("b")
        dw, dh = (W * 0.46, H * 0.66) if dev_kind else (W * 0.26, H * 0.90)
        dcx, dcy = W * 0.72, H * 0.5
        hl = wrap(head, 56, W * 0.40)
        hfs = fit(max(hl, key=len), 56, W * 0.40)
        a.circ(0.05, dur, W * 0.09, H * 0.17, 38, GOLD, 0, "\\fad(200,0)", layer=4)
        a.text(0.05, dur, W * 0.09, H * 0.17, str(no), 44, "10141B", tags="\\b1", layer=6)
        a.text(0.05, dur, W * 0.05, H * 0.36, hl, hfs, "FFFFFF", an=4, tags="\\b1\\fad(300,0)", layer=5)
        cap_x, cap_y, cap_w, an_c = W * 0.05, H * 0.66, W * 0.40, 4
    if mv.VERTICAL:
        pass
    first = cues[0][0] if cues else 1.0
    th, click = draw_device(a, 0.1, dur, dcx, dcy, dw, dh, ui, max(1.6, first + (cues[0][1] - cues[0][0]) * 0.6 if cues else 1.6))
    for t0, t1, m, s in cues:
        ml = wrap(m, 36, cap_w)
        a.text(t0, t1, cap_x, cap_y, ml, 36, "FFFFFF", an=an_c, bord=3, tags="\\fad(150,100)", layer=7)
        if sub_on and s and s != m:
            a.text(t0, t1, cap_x, cap_y + len(ml) * 24 + 32, wrap(s, 28, cap_w), 28, GOLD, an=an_c, bord=2, tags="\\fad(150,100)", layer=7)
    sfx = [(0.1, "whoosh2", 0.3), (0.3, "pop", 0.5)]
    if click:
        sfx.append((th + 0.9, "click", 1.0))
    return seal(work, name, a, tr, sfx, font, palette, fontsdir)


def board_step_scene(work, name, font, palette, fontsdir, no, total, step, voices, sub_on):
    """A teaching board: lines appear one by one while the teacher speaks (math, languages, theory...)."""
    W, H = mv.W, mv.H
    a, tr = A(), Track()
    sents = [sent(x) for x in step.get("say", [])]
    tr.pause(0.5)
    cues = []
    for (m, s), pcm in zip(sents, voices):
        t0, t1 = tr.add(pcm)
        cues.append((t0, t1 + 0.3, m, s))
        tr.pause(0.4)
    tr.pause(0.9)
    dur = tr.t
    a.sparkles(dur, 8)
    head = str(step.get("heading", ""))
    lines = [str(x).strip() for x in step.get("board", []) if str(x).strip()][:6] or [head]
    if mv.VERTICAL:
        hfs = fit(head, 54, W * 0.74)
        a.circ(0.05, dur, 52, H * 0.075, 34, GOLD, 0, "\\fad(200,0)", layer=4)
        a.text(0.05, dur, 52, H * 0.075, str(no), 38, "10141B", tags="\\b1", layer=6)
        a.text(0.05, dur, W / 2 + 40, H * 0.075, wrap(head, hfs, W * 0.74), hfs, "FFFFFF", tags="\\b1\\fad(300,0)", layer=5)
        bx, bw, by, bh = W * 0.06, W * 0.88, H * 0.17, H * 0.52
        cap_x, cap_y, cap_w, an_c = W / 2, H * 0.80, W * 0.88, 5
    else:
        hl = wrap(head, 56, W * 0.38)
        hfs = fit(max(hl, key=len), 56, W * 0.38)
        a.circ(0.05, dur, W * 0.09, H * 0.17, 38, GOLD, 0, "\\fad(200,0)", layer=4)
        a.text(0.05, dur, W * 0.09, H * 0.17, str(no), 44, "10141B", tags="\\b1", layer=6)
        a.text(0.05, dur, W * 0.05, H * 0.36, hl, hfs, "FFFFFF", an=4, tags="\\b1\\fad(300,0)", layer=5)
        bx, bw, by, bh = W * 0.47, W * 0.49, H * 0.10, H * 0.80
        cap_x, cap_y, cap_w, an_c = W * 0.05, H * 0.66, W * 0.38, 4
    a.shape(0.1, dur, bx, by, rrect(bw, bh, 34), "0A0E1F", 0x30, "\\fad(300,0)", layer=2)
    a.shape(0.1, dur, bx, by, rrect(bw, bh, 34), "FFFFFF", 0xFF, "\\fad(300,0)", layer=3, bord=3, bcol=CYAN)
    n = len(lines)
    slot = min(bh / (n + 0.4), 150 if mv.VERTICAL else 130)
    y0 = by + (bh - slot * n) / 2 + slot / 2
    starts = []
    for i in range(n):
        if cues:
            c = cues[min(i, len(cues) - 1)][0] - 0.1
            if i >= len(cues):
                c += 0.9 * (i - len(cues) + 1)
        else:
            c = 0.8 + i
        starts.append(max(0.3, c))
    sfx = [(0.1, "whoosh2", 0.3)]
    for i, ln in enumerate(lines):
        res = ln.startswith("=>")
        txt = ln[2:].strip() if res else ln
        txt = txt.replace("|", "   |   ")
        y = y0 + i * slot
        fs = fit(txt, 90 if res else 72, bw - 60)
        end_bright = starts[i + 1] if i + 1 < n else dur
        pop = "\\b1\\fscx60\\fscy60\\t(0,180,\\fscx108\\fscy108)\\t(180,320,\\fscx100\\fscy100)"
        if res:
            a.text(starts[i], dur, bx + bw / 2, y, txt, fs, GOLD, tags=pop, layer=6)
            a.shape(starts[i] + 0.1, dur, bx + bw * 0.2, y + fs * 0.62, rect(bw * 0.6, 5), GOLD, 0, "\\fad(300,0)", layer=5)
            sfx.append((starts[i], "ding", 0.8))
        else:
            a.text(starts[i], end_bright, bx + bw / 2, y, txt, fs, "FFFFFF", tags=pop, layer=6)
            if end_bright < dur:
                a.text(end_bright, dur, bx + bw / 2, y, txt, fs, "9FB0D6", tags="\\b1", layer=6)
            sfx.append((starts[i], "pop", 0.6))
    for t0, t1, m, s in cues:
        ml = wrap(m, 36, cap_w)
        a.text(t0, t1, cap_x, cap_y, ml, 36, "FFFFFF", an=an_c, bord=3, tags="\\fad(150,100)", layer=7)
        if sub_on and s and s != m:
            a.text(t0, t1, cap_x, cap_y + len(ml) * 24 + 32, wrap(s, 28, cap_w), 28, GOLD, an=an_c, bord=2, tags="\\fad(150,100)", layer=7)
    return seal(work, name, a, tr, sfx, font, palette, fontsdir)


def recap_scene(work, name, font, palette, fontsdir, title, points, voices, sub_on):
    W, H = mv.W, mv.H
    a, tr, cues = A(), Track(), []
    tr.pause(0.4)
    for (m, s), pcm in zip(points, voices):
        t0, t1 = tr.add(pcm)
        cues.append((t0, m, s))
        tr.pause(0.5)
    tr.pause(0.6)
    dur = tr.t
    a.sparkles(dur, 10)
    tfs = fit(title, 64, W * 0.86)
    a.text(0.1, dur, W / 2, H * 0.14, wrap(title, tfs, W * 0.86), tfs, "FFFFFF", tags="\\b1\\fad(300,0)")
    y = H * 0.30
    step = min(H * 0.16, 130)
    sfx = []
    for t0, m, s in cues:
        a.shape(t0 - 0.05, dur, W * 0.06, y - 18, CHECK, GREEN, 0, "\\fscx170\\fscy170\\fad(200,0)", layer=5)
        fs = fit(m, 40, W * 0.78)
        ml = wrap(m, fs, W * 0.78)
        a.text(t0 - 0.05, dur, W * 0.06 + 62, y, ml, fs, "FFFFFF", an=4, bord=2, tags="\\b1\\fad(200,0)", layer=6)
        if sub_on and s and s != m:
            a.text(t0 - 0.05, dur, W * 0.06 + 62, y + len(ml) * fs * 0.62 + 26, s, 26, GOLD, an=4, bord=2, tags="\\fad(200,0)", layer=6)
        sfx.append((t0 - 0.05, "pop", 0.7))
        y += step
    return seal(work, name, a, tr, sfx, font, palette, fontsdir)


def finish_tutorial_scenes(work, font, fontsdir, args, meta, steps_voices, sub, palette, step_scene_fn, offline):
    pass


def run_tutorial(args, work, font, fontsdir, offline):
    sub = args.subtitles if args.subtitles not in ("", "none", "off", args.language) else ""
    palette = PALETTES[sum(map(ord, args.topic)) % len(PALETTES)]
    voice = mv.pick_voice(args.voice, args.language)
    make_lesson_sfx(work)
    shots = []
    folder, clips_dir = args.folder, args.clips_dir
    if folder.startswith("repo:"):      # screenshots committed in the repository
        folder, clips_dir = "", folder[5:]
    if folder or clips_dir:
        own = mv.OwnClips(work / "shots", folder, os.environ.get("GDRIVE_API_KEY", "").strip(), clips_dir)
        shots = [it for it in own.items if it["kind"] == "image"]
        shots.sort(key=lambda it: [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", it["name"])])
        if not shots:
            log("No screenshots found in the folder; drawing the screens by code instead.")
    pool = ThreadPoolExecutor(max_workers=2)
    futs = []

    def submit(sc):
        futs.append(pool.submit(render_scene, *sc))

    if shots and args.draft_text:
        # the narration is written by a person (a draft); screenshot i belongs to step i
        meta = text_to_draft("tutorial", args.draft_text)
        step_data = meta["steps"]
        for i, st in enumerate(step_data):
            if i < len(shots):
                st["_shot"], st["_path"] = True, own._fetch(shots[i])
                foc = st.get("focus")
                st["focus"] = foc if (isinstance(foc, list) and len(foc) == 4) else None
        n = len(step_data)
    elif shots:
        meta, step_data = plan_from_screenshots(args, own, shots, sub, offline, work)
        n = len(step_data)
    else:
        n = max(3, min(40, int(round(args.minutes * 60 / 24))))
        log(f"Tutorial: {n} drawn steps")
        meta = text_to_draft("tutorial", args.draft_text) if args.draft_text else get_tutorial(args, n, sub, offline)
        if args.draft_only:
            draft_stop(args, "tutorial", meta, Path(args.out))
            return None, None
        step_data = meta["steps"]
        n = len(step_data)
    title = meta.get("title") or args.topic
    intro = sent(meta.get("intro", title))
    outro = sent(meta.get("outro", ""))
    v = synth({0: (intro[0], voice, args.rate)}, work, offline)
    submit(caption_scene(work, "s_intro", font, palette, fontsdir, title, [intro], [v[0]], bool(sub)))
    for c0 in range(0, n, 6):
        chunk = step_data[c0:c0 + 6]
        jobs = {}
        for j, st in enumerate(chunk):
            for k, x in enumerate(st.get("say", [])):
                jobs[(j, k)] = (sent(x)[0], voice, args.rate)
        voc = synth(jobs, work, offline)
        for j, st in enumerate(chunk):
            vs = [voc[(j, k)] for k in range(len(st.get("say", [])))]
            if not vs:
                continue
            if not st.get("_shot") and (st.get("visual") == "board" or (not st.get("ui") and st.get("board"))) and st.get("board"):
                submit(board_step_scene(work, f"s_t{c0 + j:03d}", font, palette, fontsdir, c0 + j + 1, n, st, vs, bool(sub)))
            elif st.get("_shot"):
                submit(screenshot_scene(work, f"s_t{c0 + j:03d}", font, palette, fontsdir, c0 + j + 1, n, st, vs, bool(sub)))
            else:
                submit(tutorial_step_scene(work, f"s_t{c0 + j:03d}", font, palette, fontsdir, c0 + j + 1, n, st, vs, bool(sub)))
        log(f"  steps {c0 + 1}-{c0 + len(chunk)} voiced")
    rec = [sent(x) for x in meta.get("recap", [])][:5]
    if rec:
        voc = synth({i: (m, voice, args.rate) for i, (m, s) in enumerate(rec)}, work, offline)
        label = {"es": "Resumen", "en": "Recap", "fr": "Résumé", "pt": "Resumo", "de": "Zusammenfassung", "it": "Riepilogo"}.get(args.language, "Recap")
        submit(recap_scene(work, "s_recap", font, palette, fontsdir, label, rec, [voc[i] for i in range(len(rec))], bool(sub)))
    if outro[0]:
        vo = synth({0: (outro[0], voice, args.rate)}, work, offline)
        submit(caption_scene(work, "s_outro", font, palette, fontsdir, title, [outro], [vo[0]], bool(sub)))
    files = [f.result() for f in futs]
    pool.shutdown()
    desc = title + "\n\n" + "\n".join(f"{i + 1}. {s.get('heading', '')}" for i, s in enumerate(step_data))
    return files, {"title": title, "title_sub": meta.get("title_sub", ""), "description": desc}


# ---------------------------------------------------------------- TUTORIAL (screenshots)


def _jpeg_b64(path, maxside=1280):
    from PIL import Image
    im = Image.open(path).convert("RGB")
    im.thumbnail((maxside, maxside))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=82)
    return base64.b64encode(buf.getvalue()).decode()


def vision_json(prompt, path):
    """Free vision models: Gemini first, then Groq."""
    import requests
    b64 = _jpeg_b64(path)
    last = None
    gk = os.environ.get("GEMINI_API_KEY", "").strip()
    if gk:
        for model in mv.GEMINI_MODELS:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            body = {"contents": [{"role": "user", "parts": [{"text": prompt}, {"inline_data": {"mime_type": "image/jpeg", "data": b64}}]}],
                    "generationConfig": {"temperature": 0.5, "responseMimeType": "application/json", "maxOutputTokens": 4096}}
            for attempt in range(3):
                try:
                    r = requests.post(url, params={"key": gk}, json=body, timeout=180)
                except Exception as e:
                    last = str(e)
                    time.sleep(5)
                    continue
                if r.status_code in (429, 500, 503):
                    last = f"gemini {model}: HTTP {r.status_code}"
                    time.sleep(mv._retry_wait(r, attempt))
                    continue
                if r.status_code != 200:
                    last = f"gemini {model}: HTTP {r.status_code} {r.text[:150]}"
                    break
                try:
                    return mv.parse_json_text(r.json()["candidates"][0]["content"]["parts"][0]["text"])
                except Exception as e:
                    last = f"gemini {model}: bad JSON ({e})"
            log(f"  {last}")
    qk = os.environ.get("GROQ_API_KEY", "").strip()
    if qk:
        for model in ("meta-llama/llama-4-scout-17b-16e-instruct", "meta-llama/llama-4-maverick-17b-128e-instruct"):
            body = {"model": model, "temperature": 0.5, "max_tokens": 2000, "response_format": {"type": "json_object"},
                    "messages": [{"role": "user", "content": [{"type": "text", "text": prompt},
                                                              {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}]}]}
            try:
                r = requests.post("https://api.groq.com/openai/v1/chat/completions",
                                  headers={"Authorization": f"Bearer {qk}"}, json=body, timeout=120)
                if r.status_code == 200:
                    return mv.parse_json_text(r.json()["choices"][0]["message"]["content"])
                last = f"groq {model}: HTTP {r.status_code} {r.text[:150]}"
            except Exception as e:
                last = f"groq {model}: {e}"
            log(f"  {last}")
    raise RuntimeError(last or "no vision model available")


def shot_prompt(topic, lang, sub, no, total, notes, prev):
    subtxt = f' and "s" is the same sentence in {mv.lang_name(sub)}' if sub else ' and "s" is always an empty string'
    return f"""You are a patient teacher writing a how-to video tutorial. This image is a screenshot for step {no} of {total}.
Tutorial topic: {topic}. Previous steps: {json.dumps(prev, ensure_ascii=False)}.
{('The creator says about this screenshot: ' + notes) if notes else ''}
Look at the screenshot and explain what the viewer should do or notice on it. Narration language: {mv.lang_name(lang)}{subtxt}.
Return JSON only: {{"heading": "short step heading, max 6 words", "say": [{{"t": "short clear sentence", "s": "..."}} x 2-4],
 "focus": [ymin, xmin, ymax, xmax] }}
"focus" = the bounding box of the part of the screenshot being explained, as integers from 0 to 1000 (fractions of height and width), or null if the whole screen matters."""


def parse_notes(text):
    notes = {}
    for line in (text or "").replace(";", "\n").splitlines():
        m = re.match(r"\s*(\d+)\s*[:.)-]\s*(.+)", line)
        if m:
            notes[int(m.group(1))] = m.group(2).strip()
    return notes


def plan_from_screenshots(args, own, shots, sub, offline, work):
    notes = parse_notes(args.notes)
    n = len(shots)
    log(f"Tutorial from {n} screenshot(s)")
    steps, prev = [], []
    for i, it in enumerate(shots):
        path = own._fetch(it)
        st = None
        if not offline:
            try:
                st = vision_json(shot_prompt(args.topic, args.language, sub, i + 1, n, notes.get(i + 1, ""), prev[-4:]), path)
            except Exception as e:
                log(f"  vision problem on {it['name']}: {e}")
            time.sleep(4)
        if not isinstance(st, dict) or not st.get("say"):
            st = {"heading": f"{args.topic} {i + 1}", "say": [notes.get(i + 1, args.topic)], "focus": None}
        foc = st.get("focus")
        if not (isinstance(foc, list) and len(foc) == 4 and all(isinstance(v, (int, float)) for v in foc)):
            foc = None
        st["focus"], st["_shot"], st["_path"] = foc, True, path
        steps.append(st)
        prev.append(str(st.get("heading", "")))
    if offline:
        meta = offline_tutorial(n)
    else:
        try:
            meta = mv.ai_json(tut_meta_prompt(args.topic, args.language, sub, n, prev), 0.7)
        except Exception as e:
            log(f"  intro/recap problem: {e}")
            meta = {"title": args.topic, "intro": args.topic, "recap": [], "outro": ""}
    meta["steps"] = steps
    return meta, steps


def screenshot_scene(work, name, font, palette, fontsdir, no, total, st, voices, sub_on):
    from PIL import Image
    W, H = mv.W, mv.H
    a, tr = A(), Track()
    tr.pause(0.5)
    cues = []
    for x, pcm in zip(st.get("say", []), voices):
        m, s = sent(x)
        t0, t1 = tr.add(pcm)
        cues.append((t0, t1 + 0.3, m, s))
        tr.pause(0.4)
    tr.pause(0.5)
    dur = tr.t
    iw, ih = Image.open(st["_path"]).size
    if mv.VERTICAL:
        ax, ay, aw, ah = W * 0.05, H * 0.11, W * 0.90, H * 0.60
        cap_y, cap_w = H * 0.84, W * 0.88
    else:
        ax, ay, aw, ah = W * 0.04, H * 0.05, W * 0.92, H * 0.70
        cap_y, cap_w = H * 0.875, W * 0.88
    f = min(aw / iw, ah / ih)
    fw, fh = int(iw * f) // 2 * 2, int(ih * f) // 2 * 2
    fx, fy = int(ax + (aw - fw) / 2), int(ay + (ah - fh) / 2)
    a.shape(0, dur, fx - 4, fy - 4, rrect(fw + 8, fh + 8, 6), "FFFFFF", 0xFF, "\\fad(250,0)", layer=2, bord=4, bcol="FFFFFF")
    hfs = fit(str(st.get("heading", "")), 44, W * 0.70)
    a.circ(0.05, dur, 46, 40 if not mv.VERTICAL else H * 0.05, 30, GOLD, 0, "\\fad(200,0)", layer=6)
    a.text(0.05, dur, 46, 40 if not mv.VERTICAL else H * 0.05, str(no), 34, "10141B", tags="\\b1", layer=7)
    a.text(0.05, dur, 92, 40 if not mv.VERTICAL else H * 0.05, str(st.get("heading", "")), hfs, "FFFFFF", an=4, bord=3,
           tags="\\b1\\fad(300,0)", layer=7)
    foc = st.get("focus")
    sfx = [(0.1, "whoosh2", 0.3)]
    if foc:
        ymin, xmin, ymax, xmax = [max(0, min(1000, v)) / 1000 for v in foc]
        x1, y1 = fx + xmin * fw - 10, fy + ymin * fh - 10
        x2, y2 = fx + xmax * fw + 10, fy + ymax * fh + 10
        x1, y1, x2, y2 = max(fx, x1), max(fy, y1), min(fx + fw, x2), min(fy + fh, y2)
        if x2 - x1 > 30 and y2 - y1 > 20 and (x2 - x1) * (y2 - y1) < 0.7 * fw * fh:
            th = min(1.2, max(0.6, dur * 0.2))
            a.shape(th, dur, 0, 0, rect(W, H), "000000", 0x78,
                    f"\\fad(500,0)\\iclip({x1:.0f},{y1:.0f},{x2:.0f},{y2:.0f})", layer=4)
            a.shape(th, dur, x1, y1, rrect(x2 - x1, y2 - y1, 14), "FFFFFF", 0xFF,
                    "\\fad(500,0)\\t(0,500,\\bord8)\\t(500,1000,\\bord4)\\t(1000,1500,\\bord8)\\t(1500,2000,\\bord4)", layer=5, bord=5, bcol=GOLD)
            sfx.append((th, "pop", 0.6))
    a.shape(0.2, dur, 0, cap_y - 44, rect(W, 1), "000000", 0xFF)  # (placeholder keeps layer order stable)
    for t0, t1, m, s in cues:
        ml = wrap(m, 34, cap_w)
        hh = len(ml) * 30 + (46 if (sub_on and s) else 8)
        a.shape(t0, t1, W * 0.04, cap_y - hh / 2 - 14, rrect(W * 0.92, hh + 28, 18), "0A0E1F", 0x40, "\\fad(150,100)", layer=6)
        a.text(t0, t1, W / 2, cap_y - (14 if (sub_on and s) else 0), ml, 34, "FFFFFF", bord=2, tags="\\fad(150,100)", layer=7)
        if sub_on and s and s != m:
            a.text(t0, t1, W / 2, cap_y + len(ml) * 20 + 4, wrap(s, 26, cap_w), 26, GOLD, bord=2, tags="\\fad(150,100)", layer=7)
    return seal(work, name, a, tr, sfx, font, palette, fontsdir, image=st["_path"], box=(fx, fy, fw, fh))


# ---------------------------------------------------------------- DRAFTS (editable text before the video is made)


def _pair(v):
    a, _, b = v.partition(" | ")
    return a.strip(), b.strip()


def draft_to_text(kind, d):
    L = [f"TITLE: {d.get('title', '')}"]
    if kind == "tutorial":
        L.append(f"TITLE_SUB: {d.get('title_sub', '')}")
    for k in ("intro", "outro"):
        v = d.get(k, "")
        if isinstance(v, dict):
            v = f"{v.get('t', '')} | {v.get('s', '')}".rstrip(" |")
        L.append(f"{k.upper()}: {v}")
    L.append("")
    if kind == "trivia":
        L.insert(0, "# Edit anything. In each question: the line with * is the correct answer, the lines with - are the wrong ones.")
        for i, it in enumerate(d["items"], 1):
            L += [f"Q{i}: {it['q']}", f"* {it['a']}"] + [f"- {w}" for w in it["wrong"]]
            L.append(f"REF: {it.get('ref', '')}")
            if it.get("exp"):
                L.append(f"NOTE: {it['exp']}")
            L.append("")
    elif kind == "vocab":
        L.insert(0, "# Edit anything. One WORD line per word: shown word = answer. EX line: example sentence | its translation. Delete a word by deleting its lines.")
        for it in d["items"]:
            L.append(f"WORD: {it['src']} = {it['dst']}")
            if it.get("ex"):
                L.append(f"EX: {it['ex']} | {it.get('ex_src', '')}")
            L.append("")
    else:
        L.insert(0, "# Edit anything. SAY = what the teacher says (sentence | caption translation). BOARD lines appear on the board one by one (start the result with =>). SCREEN steps show a phone/browser.")
        for x in d.get("recap", []):
            m, t = sent(x)
            L.append(f"RECAP: {m} | {t}".rstrip(" |"))
        L.append("")
        for i, st in enumerate(d["steps"], 1):
            L.append(f"STEP {i}: {st.get('heading', '')}")
            for x in st.get("say", []):
                m, t = sent(x)
                L.append(f"SAY: {m} | {t}".rstrip(" |"))
            if st.get("board"):
                L += [f"BOARD: {b}" for b in st["board"]]
            else:
                ui = st.get("ui") or {}
                L.append(f"SCREEN: {ui.get('device', 'phone')} | {ui.get('title', '')} | {ui.get('action', 'tap')} | {int(ui.get('target', 0)) + 1} | {ui.get('typed', '')}")
                L += [f"ITEM: {e.get('kind', 'button')} | {e.get('label', '')}" for e in ui.get("elements", []) if isinstance(e, dict)]
            L.append("")
    return "\n".join(L).strip() + "\n"


def text_to_draft(kind, text):
    head, items, cur = {}, [], None
    recap = []
    for raw in text.splitlines():
        ln = raw.strip()
        if not ln or ln.startswith("#"):
            continue
        up = ln.upper()
        if kind == "trivia":
            m = re.match(r"^Q\d*\s*[:.)]\s*(.+)", ln, re.I)
            if m:
                cur = {"q": m.group(1).strip(), "a": "", "wrong": [], "ref": "", "exp": ""}
                items.append(cur)
                continue
            if cur is not None:
                if ln.startswith("*"):
                    cur["a"] = ln[1:].strip()
                elif ln.startswith("-"):
                    cur["wrong"].append(ln[1:].strip())
                elif up.startswith("REF:"):
                    cur["ref"] = ln[4:].strip()
                elif up.startswith("NOTE:"):
                    cur["exp"] = ln[5:].strip()
                continue
        elif kind == "vocab":
            if up.startswith("WORD:"):
                a, _, b = ln[5:].partition("=")
                cur = {"src": a.strip(), "dst": b.strip(), "ex": "", "ex_src": ""}
                items.append(cur)
                continue
            if up.startswith("EX:") and cur is not None:
                cur["ex"], cur["ex_src"] = _pair(ln[3:])
                continue
        else:
            m = re.match(r"^STEP\s*\d*\s*[:.)]\s*(.*)", ln, re.I)
            if m:
                cur = {"heading": m.group(1).strip(), "say": [], "board": [], "ui": {"elements": []}}
                items.append(cur)
                continue
            if up.startswith("RECAP:"):
                t, u = _pair(ln[6:])
                recap.append({"t": t, "s": u})
                continue
            if cur is not None:
                if up.startswith("SAY:"):
                    t, u = _pair(ln[4:])
                    cur["say"].append({"t": t, "s": u})
                elif up.startswith("BOARD:"):
                    cur["board"].append(ln[6:].strip())
                elif up.startswith("FOCUS:"):     # screenshot tutorials: area to spotlight, 0-1000: top left bottom right
                    try:
                        cur["focus"] = [int(x) for x in ln[6:].replace(",", " ").split()][:4]
                    except ValueError:
                        pass
                elif up.startswith("SCREEN:"):
                    f = [x.strip() for x in ln[7:].split("|")] + [""] * 5
                    try:
                        tg = max(0, int(f[3]) - 1)
                    except ValueError:
                        tg = 0
                    cur["ui"].update({"device": f[0] or "phone", "title": f[1], "action": f[2] or "tap", "target": tg, "typed": f[4]})
                elif up.startswith("ITEM:"):
                    k, _, lab = ln[5:].partition("|")
                    cur["ui"]["elements"].append({"kind": k.strip() or "button", "label": lab.strip()})
                continue
        k, _, v = ln.partition(":")
        head[k.strip().upper()] = v.strip()
    d = {"title": head.get("TITLE", ""), "title_sub": head.get("TITLE_SUB", ""), "items": [], "steps": []}
    for k in ("intro", "outro"):
        v = head.get(k.upper(), "")
        d[k] = {"t": _pair(v)[0], "s": _pair(v)[1]} if kind == "tutorial" else v
    if kind == "trivia":
        for it in items:
            if it["q"] and it["a"] and len(it["wrong"]) >= 2:
                it["wrong"] = it["wrong"][:2]
                d["items"].append(it)
            else:
                log(f"  draft: question skipped (needs one * answer and two - answers): {it['q'][:50]}")
    elif kind == "vocab":
        d["items"] = [it for it in items if it["src"] and it["dst"]]
    else:
        d["recap"] = recap
        for st in items:
            if not st["say"]:
                continue
            if st["board"]:
                st["visual"] = "board"
            elif st["ui"]["elements"]:
                st["visual"] = "screen"
            else:
                st["visual"], st["board"] = "board", [st["heading"]]
            d["steps"].append(st)
    if not (d["items"] or d["steps"]):
        raise RuntimeError("the draft has no usable questions/words/steps")
    return d


def draft_stop(args, kind, data, out):
    """Draft-only run: write the editable text and stop before any voice or video work."""
    (out / "draft.txt").write_text(draft_to_text(kind, data), encoding="utf-8")
    log(f"Draft written ({len(data.get('items') or data.get('steps'))} items). No video made.")


# ---------------------------------------------------------------- main


def main():
    ap = argparse.ArgumentParser(description="Quiz and tutorial videos drawn by code.")
    ap.add_argument("--mode", default="", choices=["", "quiz", "tutorial"])
    ap.add_argument("--topic", required=True)
    ap.add_argument("--minutes", type=float, default=10)
    ap.add_argument("--language", default="es", help="language of the narration (quiz: the language of the shown word)")
    ap.add_argument("--to-language", default="en", help="quiz: the language the answer is revealed in")
    ap.add_argument("--subtitles", default="none", help="tutorial: second caption line language, or none")
    ap.add_argument("--voice", default="auto")
    ap.add_argument("--voice-to", default="auto")
    ap.add_argument("--rate", default="-4%")
    ap.add_argument("--kind", default="vocab", choices=["vocab", "trivia"], help="quiz kind: vocab (translate a word) or trivia (question with 3 answers)")
    ap.add_argument("--questions-file", default="", help="trivia: a prepared JSON file in factory/quizzes (skips the AI writer)")
    ap.add_argument("--level", default="beginner")
    ap.add_argument("--seconds", type=int, default=5, help="quiz countdown seconds")
    ap.add_argument("--words", type=int, default=0, help="quiz: number of words (0 = from the minutes)")
    ap.add_argument("--slow", type=lambda s: s.lower() not in ("0", "false", "no", "n"), default=True)
    ap.add_argument("--examples", type=lambda s: s.lower() not in ("0", "false", "no", "n"), default=True)
    ap.add_argument("--recap", type=lambda s: s.lower() not in ("0", "false", "no", "n"), default=True)
    ap.add_argument("--folder", default="", help="tutorial: Google Drive folder of screenshots (shared with the link)")
    ap.add_argument("--clips-dir", default="", help="tutorial: local screenshots folder (testing)")
    ap.add_argument("--notes", default="", help="tutorial: notes per screenshot, e.g. '1: tap the green button; 3: type your name'")
    ap.add_argument("--format", default="horizontal", choices=["horizontal", "vertical"])
    ap.add_argument("--speaker-photo", default="", help="Google Drive link (anyone with the link) of a picture shown in a small pulsing circle")
    ap.add_argument("--subscribe-button", default="no", help="yes = animated SUBSCRIBE button every minute")
    ap.add_argument("--channel", default="")
    ap.add_argument("--font", default="Montserrat")
    ap.add_argument("--out", default="out")
    ap.add_argument("--work", default="work")
    ap.add_argument("--offline-test", action="store_true")
    ap.add_argument("--draft-only", type=lambda v: str(v).lower() in ("1", "true", "yes"), default=False, help="write an editable text draft and stop")
    ap.add_argument("--draft-text", default="", help="an (edited) draft to make the video from")
    ap.add_argument("--config", default="", help="JSON with extra settings from the app (mode, to_language, seconds, words, level, folder, notes)")
    args = ap.parse_args()
    if args.config.strip():
        for k, v in json.loads(args.config).items():
            if hasattr(args, k.replace("-", "_")) and v not in ("", None):
                setattr(args, k.replace("-", "_"), v)
    args.draft_text = mv.unpack_text(args.draft_text)
    if not args.mode:
        sys.exit("--mode is required (quiz or tutorial)")

    mv.set_format(args.format == "vertical", "normal")
    args.language = args.language.lower().strip() or "es"
    args.to_language = args.to_language.lower().strip() or "en"
    args.subtitles = (args.subtitles or "none").lower().strip()
    mv.LANG["main"] = args.language
    mv.LANG["sub"] = args.to_language if args.mode == "quiz" else ("" if args.subtitles in ("none", "off", "") else args.subtitles)
    out, work = Path(args.out), Path(args.work)
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    fontsdir = Path(__file__).parent / "fonts"
    fontsdir.mkdir(exist_ok=True)
    if not args.offline_test and not mv.available_writers():
        sys.exit("No script-writer key found. Add GROQ_API_KEY, OPENROUTER_API_KEY or GEMINI_API_KEY.")
    random.seed(args.topic)
    t_start = time.time()
    if args.mode == "quiz" and args.kind == "trivia":
        files, meta = run_trivia(args, work, args.font, fontsdir, args.offline_test)
    elif args.mode == "quiz":
        files, meta = run_quiz(args, work, args.font, fontsdir, args.offline_test)
    else:
        files, meta = run_tutorial(args, work, args.font, fontsdir, args.offline_test)
    if files is None:
        return
    files = list(files)
    try:
        end = work / "scene_end.mp4"
        mv.render_endcard(end, work / "end.ass", args.font, fontsdir)
        files.append(end)
    except Exception as e:
        log(f"  end card skipped: {e}")
    log("Joining scenes")
    lst = work / "scenes.txt"
    lst.write_text("".join(f"file '{Path(p).resolve()}'\n" for p in files))
    final = out / "video.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", "-movflags", "+faststart", str(final)])
    try:
        mv.overlay_whole_video(final, work, args.speaker_photo, args.subscribe_button, args.font, fontsdir)
    except Exception as e:
        log(f"  picture/subscribe overlay skipped: {e}")
    dur = float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(final)]).strip() or 0)
    for p in files:
        Path(p).unlink(missing_ok=True)
    (out / "youtube.txt").write_text(f"TITLE: {meta['title']}\nTITLE ({args.to_language if args.mode == 'quiz' else args.subtitles}): "
                                     f"{meta.get('title_sub', '')}\n\nDESCRIPTION:\n{meta['description']}\n", encoding="utf-8")
    size_mb = final.stat().st_size / 1e6
    log(f"Done: {final} - {dur / 60:.1f} min, {size_mb:.0f} MB (took {(time.time() - t_start) / 60:.1f} min)")
    (out / "summary.json").write_text(json.dumps({"title_es": meta["title"], "title_en": meta.get("title_sub", ""), "format": args.format,
                                                  "minutes": round(dur / 60, 1), "size_mb": round(size_mb),
                                                  "requested_minutes": args.minutes, "problem": ""}, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
