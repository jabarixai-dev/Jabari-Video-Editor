#!/usr/bin/env python3
"""Robot story videos, drawn entirely by code (no stock footage, no paid service).

Two egg-shaped 3D-cartoon robots (Red and Blue) on a night rooftop in a purple city.
One narrator voice (a free Edge neural voice) reads the whole story; the robots act and
react (no lip-sync). Captions are English, with a colored label such as "Blue replied:".
Vertical 720x1280.

Script format (one line = one narrated line):
    [beat] Red said: text...        label "Red said:" is shown on screen and read aloud
    [beat] Plain narrator text...   no label
    [beat] MESSAGE: closing text    big closing caption
Beats: idle, talk, excuses, think, sad, far, lift, climb, light, cheer.

Completely separate from the Spanish pipeline: it only borrows voice names and the TTS helper
from make_video.py.
"""
import argparse
import array
import asyncio
import json
import math
import multiprocessing as mp
import os
import re
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_video as mv  # noqa: E402
from make_video import log  # noqa: E402

FPS = 30
W, H, OW, OH = 720, 1280, 720, 1280   # design canvas and output size
VERTICAL, CROP, CAMK, TS = True, (0, 1280), 1.0, 1.0
FLOOR = 880            # y of the robots' feet
WORLD = 1200           # width of the world the camera pans over
SR = 24000
BEATS = {"idle", "talk", "excuses", "think", "sad", "far", "lift", "climb", "light", "cheer"}

RED = dict(name="Red", base=(0.93, 0.15, 0.20), eye=(1.0, 0.86, 0.45), chip=(235, 52, 66))
BLUE = dict(name="Blue", base=(0.16, 0.42, 0.97), eye=(0.55, 1.0, 1.0), chip=(48, 112, 245))
GOLD = dict(name="Gold", base=(0.98, 0.74, 0.16), eye=(1.0, 1.0, 0.85), chip=(240, 190, 40))

# stage per beat: (red_x, blue_x, camera_x)
STAGE_V = {"default": (200, 530, 0), "far": (560, 790, 420), "lift": (270, 570, 110),
           "climb": (800, 590, 330), "light": (800, 600, 330), "cheer": (270, 570, 140)}
STAGE_H = {"default": (560, 900, 0), "far": (470, 760, 0), "lift": (560, 900, 0),
           "climb": (1230, 1010, 0), "light": (1230, 1020, 0), "cheer": (560, 900, 0)}
STAGE = dict(STAGE_V)
LADDER_X = 800         # world x of Red's own ladder
LADDER_TOP = 340
FAR_X, FAR_ROOF, FAR_TOP = 880, 650, 500   # layer coordinates of the gold robot's tower
MOON = (540, 215)


def set_layout(vertical, text_size="normal"):
    """Vertical 720x1280, or horizontal 1280x720 (drawn on a wider canvas, then cropped and scaled)."""
    global W, H, OW, OH, VERTICAL, CROP, CAMK, TS, WORLD, LADDER_X, FAR_X, MOON, STAGE, YY, XX
    VERTICAL = vertical
    TS = {"normal": 1.0, "large": 1.2, "xlarge": 1.4, "small": 0.85}.get(str(text_size), 1.0)
    if vertical:
        W, H, OW, OH, CROP, CAMK, WORLD = 720, 1280, 720, 1280, (0, 1280), 1.0, 1200
        LADDER_X, FAR_X, MOON, STAGE = 800, 880, (540, 215), dict(STAGE_V)
    else:
        W, H, OW, OH, CROP, CAMK, WORLD = 1654, 1130, 1280, 720, (200, 1130), 0.0, 1654
        LADDER_X, FAR_X, MOON, STAGE = 1230, 1500, (1360, 330), dict(STAGE_H)
    YY, XX = np.mgrid[0:H, 0:W].astype(np.float32)


# ------------------------------------------------------------------ script

def parse_script(text):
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
            if beat not in BEATS:
                beat = None
        message = False
        m = re.match(r"^(message|moral)\s*:\s*(.*)$", s, re.I)
        if m:
            message, s = True, m.group(2).strip()
        speaker, label, body = None, "", s
        m = re.match(r"^(red|blue)\b([^:\n]{0,24}):\s*(.+)$", s, re.I)
        if m:
            speaker = m.group(1).lower()
            label = (m.group(1).capitalize() + m.group(2).rstrip()) + ":"
            body = m.group(3).strip()
        if not body:
            continue
        lines.append(dict(beat=beat or ("talk" if speaker else "idle"), speaker=speaker, label=label,
                          body=body, message=message,
                          spoken=(label + " " + body).strip()))
    if not lines:
        sys.exit("The robot script is empty.")
    return lines


# ------------------------------------------------------------------ story writer (free AI, draft only)

SAMPLE_STORY = Path(__file__).resolve().parent.parent / "scripts" / "robots-the-day-he-stopped-making-excuses.txt"


def story_prompt(topic, minutes=1.0):
    n = int(min(max(round(12 * minutes), 12), 120))
    words = int(145 * minutes)
    extra = "" if n <= 12 else f"""
- This is a longer story: keep each of the beats far, lift, climb and light in ONE contiguous block (they may take several lines each), and use excuses, talk, think, sad and idle for the other lines. Add small scenes (new complaints, Blue's questions, Red's doubts, small wins and setbacks) but keep one clear arc and no repeated sentences."""
    return f"""Write a {minutes:g}-minute animated story for a video in English. Two egg-shaped robots act it out on a night rooftop: RED (the young robot who changes) and BLUE (his wise friend). One narrator reads every line aloud.
Topic or message from the creator: {topic}

Return ONLY JSON: {{"lines": [{{"beat": "...", "label": "...", "text": "..."}}]}} with exactly {n} lines and about {words} words in total.
- "beat" is one of: excuses, talk, think, sad, far, lift, climb, light, cheer, idle.
- "label" is empty for plain narration, or a short label such as "Red said", "Blue replied", "Red whispered", "Red shrugged" when a robot speaks (the quote goes in "text", without quotation marks, and the label has no colon).
- Story shape (in proportion to the number of lines): first part beats "excuses" (Red complains about his circumstances), then "talk"/"think" (Blue challenges him, Red postpones); then beat "far" (a tiny gold robot with even less climbs a ladder and lights a lantern); then "sad"/"talk" (Red realises the truth, Blue states it); then beat "lift" (Red starts small, fails, tries again); then beat "climb" (small steps become habits); then beat "light" (Red lights his own light); the LAST line is beat "light" and is the closing message, one strong sentence.{extra}
- Short, simple sentences. Warm, hopeful, no violence, no real people, no brands. Adapt the details to the topic but keep the shape and the beats.
- Every line must be easy to read aloud in 2 to 6 seconds."""


def write_story(topic, offline, minutes=1.0):
    if offline or not mv.available_writers():
        if not offline:
            log("No script-writer key found, using the sample story.")
        return SAMPLE_STORY.read_text(encoding="utf-8")
    data = mv.ai_json(story_prompt(topic, minutes), 0.9)
    rows = data.get("lines") if isinstance(data, dict) else data
    out = []
    for i, r in enumerate(rows or []):
        text = " ".join(str(r.get("text", "")).split())
        if not text:
            continue
        beat = str(r.get("beat", "idle")).lower().strip()
        beat = beat if beat in BEATS else "idle"
        label = str(r.get("label", "")).strip().rstrip(":")
        if label and not re.match(r"^(red|blue)\b", label, re.I):
            label = ""
        last = i == len(rows) - 1
        body = ("MESSAGE: " if last else "") + (f"{label}: " if label else "") + text
        out.append(f"[{beat}] {body}")
    if len(out) < min(6, max(3, int(6 * minutes))):
        raise RuntimeError("The writer returned too few lines.")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ voice

def read_wav(p):
    with wave.open(str(p), "rb") as wf:
        return np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).copy()


def trim(pcm, pad=0.05):
    a = np.abs(pcm.astype(np.int32))
    idx = np.where(a > 350)[0]
    if len(idx) == 0:
        return pcm
    i0 = max(0, idx[0] - int(pad * SR))
    i1 = min(len(pcm), idx[-1] + int(pad * SR))
    return pcm[i0:i1]


def build_audio(lines, args, work):
    d = work / "tts"
    d.mkdir(parents=True, exist_ok=True)
    voice = mv.pick_voice(args.voice, "en")
    log(f"Narrator voice: {voice}")
    base = [d / f"l{i:02d}" for i in range(len(lines))]
    if args.offline_test:
        for i, ln in enumerate(lines):   # test mode: silent stand-in lasting about as long as speech would
            mv.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"anullsrc=r={SR}:cl=mono", "-t",
                    f"{max(1.2, len(ln['spoken'].split()) / 2.6):.2f}", "-sample_fmt", "s16", str(base[i].with_suffix(".wav"))])
    else:
        async def go():
            sem = asyncio.Semaphore(4)
            await asyncio.gather(*[mv._tts_one(ln["spoken"], voice, args.rate, base[i].with_suffix(".mp3"), sem)
                                   for i, ln in enumerate(lines)])
        asyncio.run(go())
        for i in range(len(lines)):
            mv.mp3_to_pcm(base[i].with_suffix(".mp3"), base[i].with_suffix(".wav"))
    t = args.lead
    pcm_parts, timing = [], []
    cursor = 0
    out = np.zeros(int((args.lead + 4) * SR), dtype=np.int16)
    for i, ln in enumerate(lines):
        pcm = trim(read_wav(base[i].with_suffix(".wav")))
        s = int(t * SR)
        need = s + len(pcm) + SR * 3
        if need > len(out):
            out = np.concatenate([out, np.zeros(need - len(out), dtype=np.int16)])
        out[s:s + len(pcm)] = pcm
        dur = len(pcm) / SR
        timing.append((t, t + dur))
        gap = args.gap + (0.25 if ln["message"] is False and i + 1 < len(lines) and lines[i + 1]["message"] else 0)
        t += dur + gap
    total = timing[-1][1] + args.tail
    out = out[:int(total * SR)]
    if len(out) < int(total * SR):
        out = np.concatenate([out, np.zeros(int(total * SR) - len(out), dtype=np.int16)])
    return out, timing, total


def write_wav(path, pcm):
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.astype(np.int16).tobytes())


# ------------------------------------------------------------------ shading primitives

YY, XX = np.mgrid[0:H, 0:W].astype(np.float32)
_L = np.array([-0.45, -0.60, 0.66], np.float32)
_L /= np.linalg.norm(_L)
_Hv = _L + np.array([0, 0, 1], np.float32)
_Hv /= np.linalg.norm(_Hv)


def blob(fr, cx, cy, rx, ry, col, rot=0.0, egg=0.0, p=2.0, gloss=0.55, rimk=0.55, emis=0.0, alpha=1.0, dark=0.0):
    """A softly lit 3D-looking ellipsoid (or rounded box with p>2) blended into frame fr."""
    rx, ry = max(rx, 0.8), max(ry, 0.8)
    ext = max(rx * (1 + egg), ry) * 1.08 + 3
    x0, x1 = max(int(cx - ext), 0), min(int(cx + ext) + 1, W)
    y0, y1 = max(int(cy - ext), 0), min(int(cy + ext) + 1, H)
    if x0 >= x1 or y0 >= y1:
        return
    dx = XX[y0:y1, x0:x1] + 0.5 - cx
    dy = YY[y0:y1, x0:x1] + 0.5 - cy
    if rot:
        c, s = math.cos(rot), math.sin(rot)
        dx, dy = c * dx + s * dy, -s * dx + c * dy
    u, v = dx / rx, dy / ry
    if egg:
        u = u / (1 + egg * np.clip(v, -0.95, 1))
    if p == 2.0:
        r = np.sqrt(u * u + v * v)
    else:
        r = (np.abs(u) ** p + np.abs(v) ** p) ** (1.0 / p)
    a = np.clip((1 - r) * min(rx, ry) * 0.85 + 0.5, 0, 1) * alpha
    if not a.any():
        return
    rr = np.minimum(r, 1)
    nz = np.sqrt(np.clip(1 - rr * rr, 0, 1))
    ln = np.sqrt(u * u + v * v + nz * nz) + 1e-6
    ndl = np.clip((u * _L[0] + v * _L[1] + nz * _L[2]) / ln, 0, 1)
    d = 0.30 + 0.70 * ndl
    col = np.array(col, np.float32) * 255
    img = col[None, None, :] * d[..., None] * (1 - dark)
    img += (1 - d)[..., None] * np.array([34, 10, 70], np.float32)           # purple shadow tint
    img += np.clip(v, 0, 1)[..., None] * (1 - nz)[..., None] * np.array([40, 20, 70], np.float32) * 0.5  # bounce
    spec = np.clip((u * _Hv[0] + v * _Hv[1] + nz * _Hv[2]) / ln, 0, 1) ** 26 * gloss
    img += spec[..., None] * 255
    rim = (1 - nz) ** 2.2 * np.clip(u * 0.75 + v * 0.45, 0, 1) * rimk
    img += rim[..., None] * np.array([140, 100, 255], np.float32)
    if emis:
        img += emis * col[None, None, :]
    np.clip(img, 0, 255, out=img)
    reg = fr[y0:y1, x0:x1]
    reg[:] = reg * (1 - a[..., None]) + img * a[..., None]


def glow(fr, cx, cy, rad, col, k=1.0):
    if k <= 0.003:
        return
    x0, x1 = max(int(cx - rad), 0), min(int(cx + rad) + 1, W)
    y0, y1 = max(int(cy - rad), 0), min(int(cy + rad) + 1, H)
    if x0 >= x1 or y0 >= y1:
        return
    dx = XX[y0:y1, x0:x1] - cx
    dy = YY[y0:y1, x0:x1] - cy
    g = np.exp(-(dx * dx + dy * dy) / (rad * rad * 0.16)) * k
    fr[y0:y1, x0:x1] += g[..., None] * (np.array(col, np.float32) * 255)[None, None, :]


def eye(fr, cx, cy, rx, ry, kind, col, side):
    ext = max(rx, ry) * 2.6
    x0, x1 = max(int(cx - ext), 0), min(int(cx + ext) + 1, W)
    y0, y1 = max(int(cy - ext), 0), min(int(cy + ext) + 1, H)
    if x0 >= x1 or y0 >= y1:
        return
    u = (XX[y0:y1, x0:x1] + 0.5 - cx) / rx
    v = (YY[y0:y1, x0:x1] + 0.5 - cy) / ry
    if kind == "blink":
        v = v / 0.13
    elif kind == "wide":
        u, v = u / 1.2, v / 1.25
    r = np.sqrt(u * u + v * v)
    a = np.clip((1 - r) * min(rx, ry) * 0.9 + 0.5, 0, 1)
    if kind == "happy":
        v2 = v - 0.55
        rr = np.sqrt(u * u + v2 * v2)
        a = np.clip((1 - rr) * min(rx, ry) * 0.9 + 0.5, 0, 1) * np.clip((rr - 0.55) * min(rx, ry) * 0.9 + 0.5, 0, 1) \
            * np.clip((-v2) * ry * 0.9 + 0.5, 0, 1)
        r = rr
    elif kind in ("sad", "determined"):
        slant = -side * u
        cut = (-0.1 - 0.9 * slant) if kind == "sad" else (-0.1 + 0.9 * slant)
        a = a * np.clip((v - cut) * ry * 0.7 + 0.5, 0, 1)
    colv = np.array(col, np.float32) * 255
    g = np.exp(-(r * r) * 1.5) * 0.5
    fr[y0:y1, x0:x1] += g[..., None] * colv[None, None, :] * 0.65
    reg = fr[y0:y1, x0:x1]
    reg[:] = reg * (1 - a[..., None]) + (colv * 0.35 + 255 * 0.65)[None, None, :] * a[..., None] * 0.9 + reg * 0


# ------------------------------------------------------------------ robot

def draw_robot(fr, spec, x, y, s, st):
    """x = foot centre (screen), y = foot y (screen), s = scale, st = pose dict."""
    sx, sy = s * st.get("sx", 1.0), s * st.get("sy", 1.0)
    lean = st.get("lean", 0.0) * s
    hop = st.get("hop", 0.0) * s

    def P(px, py):          # local (y up is negative) -> screen
        return x + px * sx + lean * (-py / 280.0), y + hop + py * sy

    base = spec["base"]
    # ground shadow
    glow_dark = np.zeros(3, np.float32)
    sh = fr[int(max(y - 20 * s, 0)):int(min(y + 26 * s, H)), :]
    if sh.size:
        yy = YY[int(max(y - 20 * s, 0)):int(min(y + 26 * s, H)), :]
        d = ((XX[int(max(y - 20 * s, 0)):int(min(y + 26 * s, H)), :] - x) / (105 * s)) ** 2 + ((yy - (y + 3 * s)) / (20 * s)) ** 2
        k = np.clip(1 - d, 0, 1) ** 1.2 * 0.55 * (1.0 - min(abs(hop) / (120 * s), 0.7))
        sh *= (1 - k)[..., None]
    # feet
    for fx in (-42, 42):
        px, py = P(fx, -12)
        blob(fr, px, py, 36 * sx, 19 * sy, (0.28, 0.28, 0.40), gloss=0.35)
    # arms behind? drawn after the body (hands in front)
    # body
    bx, by = P(0, -150)
    blob(fr, bx, by, 93 * sx, 130 * sy, base, egg=0.13, gloss=0.75, rimk=0.7)
    # belly plate + chest light
    px, py = P(0, -105)
    blob(fr, px, py, 50 * sx, 36 * sy, (0.98, 0.92, 0.88), gloss=0.4)
    cl = st.get("chest", 0.5)
    cx_, cy_ = P(0, -105)
    blob(fr, cx_, cy_, 14 * sx, 14 * sy, spec["eye"], emis=0.5 + cl, gloss=0.2)
    glow(fr, cx_, cy_, 46 * s, spec["eye"], 0.35 * cl)
    # side pods
    for sd in (-1, 1):
        px, py = P(sd * 91, -190)
        blob(fr, px, py, 15 * sx, 27 * sy, (0.30, 0.30, 0.42), gloss=0.4)
    # visor
    px, py = P(0, -192)
    blob(fr, px, py, 70 * sx, 45 * sy, (0.06, 0.06, 0.15), p=2.6, gloss=0.9, rimk=0.3)
    # eyes
    kind = st.get("eyes", "n")
    if st.get("blink"):
        kind = "blink"
    look = st.get("look", 0.0)
    for sd in (-1, 1):
        k = kind
        if kind == "think" and sd == 1:
            k = "n"
        ex, ey = P(sd * 27 + look * 9, -190 + (-6 if kind == "think" else 0) + st.get("lookv", 0) * 6)
        eye(fr, ex, ey, 13 * sx, 17 * sy, "n" if k == "think" else k, spec["eye"], sd)
    # mouth (only when a pose asks for one: the story videos open it with the voice)
    mo = st.get("mouth")
    if mo is not None:
        mx_, my_ = P(0, -156)
        blob(fr, mx_, my_, (13 + 7 * mo) * sx, (2.2 + 9.5 * mo) * sy, spec["eye"], emis=0.55, gloss=0.1, p=2.6)
        if mo > 0.22:
            blob(fr, mx_, my_ + 1.0 * sy, (9 + 5 * mo) * sx, (1.2 + 6.0 * mo) * sy, (0.05, 0.02, 0.1), gloss=0.0, p=2.6)
    # antenna
    ax0, ay0 = P(0, -276)
    ax1, ay1 = P(10 + st.get("lean", 0) * 0.08 + 6 * math.sin(st.get("t", 0) * 3.1), -322)
    for i in range(6):
        f = i / 5
        blob(fr, ax0 + (ax1 - ax0) * f, ay0 + (ay1 - ay0) * f, 3.6 * sx, 3.6 * sy, (0.3, 0.3, 0.4), gloss=0.3)
    blob(fr, ax1, ay1, 12 * sx, 12 * sy, spec["eye"], emis=0.6, gloss=0.5)
    glow(fr, ax1, ay1, 36 * s, spec["eye"], 0.35 + 0.15 * math.sin(st.get("t", 0) * 4))
    # arms
    for sd, ang in ((-1, st.get("armL", 12)), (1, st.get("armR", 12))):
        sh_x, sh_y = 86 * sd, -135
        a = math.radians(ang)
        L = 92
        hx, hy = sh_x + sd * L * math.sin(a), sh_y + L * math.cos(a)
        for i in range(13):
            f = i / 12
            px, py = P(sh_x + (hx - sh_x) * f, sh_y + (hy - sh_y) * f)
            blob(fr, px, py, 11.5 * sx, 11.5 * sx, (0.80, 0.82, 0.92), gloss=0.35)
        px, py = P(hx, hy)
        blob(fr, px, py, 20 * sx, 20 * sx, (0.96, 0.96, 1.0), gloss=0.7)
    st["hands"] = [P(86 * -1 + -1 * 92 * math.sin(math.radians(st.get("armL", 12))), -135 + 92 * math.cos(math.radians(st.get("armL", 12)))),
                   P(86 + 92 * math.sin(math.radians(st.get("armR", 12))), -135 + 92 * math.cos(math.radians(st.get("armR", 12))))]
    st["head"] = P(0, -330)
    return st


# ------------------------------------------------------------------ background layers

def build_layers():
    rng = np.random.RandomState(7)
    # sky (fixed)
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None]
    top, mid, hor = np.array([14, 6, 44], np.float32), np.array([66, 28, 112], np.float32), np.array([205, 84, 160], np.float32)
    t1 = np.clip(yy / 0.55, 0, 1)
    t2 = np.clip((yy - 0.35) / 0.30, 0, 1) ** 1.5
    sky = top[None, None] * (1 - t1[..., None]) + mid[None, None] * t1[..., None]
    sky = sky * (1 - t2[..., None]) + hor[None, None] * t2[..., None]
    sky = np.repeat(sky, W, axis=1).astype(np.float32)
    # moon
    moon = Image.new("RGBA", (W * 2, H * 2), (0, 0, 0, 0))
    md = ImageDraw.Draw(moon)
    mx, my, mr = MOON[0] * 2, MOON[1] * 2, 66 * 2
    md.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=(250, 240, 255, 255))
    for cx_, cy_, cr in ((-20, -14, 14), (18, 10, 18), (-8, 30, 9), (28, -26, 8)):
        md.ellipse([mx + cx_ * 2 - cr * 2, my + cy_ * 2 - cr * 2, mx + cx_ * 2 + cr * 2, my + cy_ * 2 + cr * 2], fill=(222, 210, 240, 255))
    moon = moon.resize((W, H), Image.LANCZOS)
    m = np.asarray(moon, np.float32)
    ma = m[..., 3:4] / 255
    sky = sky * (1 - ma) + m[..., :3] * ma
    gx = (XX - MOON[0]) ** 2 + (YY - MOON[1]) ** 2
    sky += (np.exp(-gx / (170.0 ** 2))[..., None] * np.array([120, 90, 190], np.float32)) * 0.55
    stars = [(rng.randint(0, W), rng.randint(0, 560), rng.uniform(0.4, 1.0), rng.uniform(0, 6.28)) for _ in range(95)]

    def city(seed, base_col, y_range, win_prob, factor_hint, haze):
        r = np.random.RandomState(seed)
        im = Image.new("RGBA", (WORLD, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        x = -20
        while x < WORLD:
            bw = r.randint(70, 150)
            top_y = r.randint(*y_range)
            d.rectangle([x, top_y, x + bw, H], fill=base_col + (255,))
            if r.rand() < 0.35:           # antenna
                ax_ = x + bw // 2
                d.line([ax_, top_y - r.randint(30, 80), ax_, top_y], fill=base_col + (255,), width=3)
            if r.rand() < 0.3:            # roof box
                d.rectangle([x + 10, top_y - 22, x + 10 + r.randint(24, 46), top_y], fill=base_col + (255,))
            for wy in range(top_y + 14, 880, 22):
                for wx in range(x + 8, x + bw - 10, 18):
                    if r.rand() < win_prob:
                        c = [(255, 214, 120), (255, 130, 190), (120, 225, 255), (255, 240, 200)][r.randint(0, 4)]
                        d.rectangle([wx, wy, wx + 8, wy + 11], fill=c + (int(120 + 100 * r.rand()),))
            x += bw + r.randint(-6, 8)
        return im, d

    far_im, _ = city(3, (96, 58, 150), (470, 640), 0.06, 0.3, 0)
    far = np.asarray(far_im, np.float32)
    far[..., :3] = far[..., :3] * 0.85 + np.array([60, 30, 110], np.float32) * 0.15
    mid_im, md2 = city(11, (44, 22, 84), (560, 760), 0.22, 0.6, 0)
    # the gold robot's tower building (layer coordinates)
    md2.rectangle([FAR_X - 190, FAR_ROOF, FAR_X + 120, H], fill=(46, 22, 88, 255))
    for wy in range(FAR_ROOF + 22, 880, 24):
        for wx in range(FAR_X - 175, FAR_X + 105, 22):
            if rng.rand() < 0.45:
                c = [(255, 214, 120), (255, 130, 190), (120, 225, 255)][rng.randint(0, 3)]
                md2.rectangle([wx, wy, wx + 9, wy + 12], fill=c + (200,))
    md2.rectangle([FAR_X - 190, FAR_ROOF - 7, FAR_X + 120, FAR_ROOF], fill=(78, 44, 128, 255))
    md2.line([FAR_X + 6, FAR_ROOF, FAR_X + 6, FAR_TOP - 22], fill=(90, 60, 140, 255), width=6)          # pole
    md2.line([FAR_X - 20, FAR_ROOF, FAR_X - 20, FAR_TOP + 4], fill=(150, 110, 90, 255), width=5)        # ladder rails
    md2.line([FAR_X - 56, FAR_ROOF, FAR_X - 56, FAR_TOP + 4], fill=(150, 110, 90, 255), width=5)
    for ry_ in range(FAR_TOP + 14, FAR_ROOF, 17):
        md2.line([FAR_X - 56, ry_, FAR_X - 20, ry_], fill=(150, 110, 90, 255), width=4)
    md2.rectangle([FAR_X - 4, FAR_TOP - 40, FAR_X + 16, FAR_TOP - 20], fill=(90, 70, 120, 255))   # lantern housing
    mid = np.asarray(mid_im, np.float32)
    # rooftop foreground
    fg_im = Image.new("RGBA", (WORLD, H), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fg_im)
    fd.rectangle([0, 856, WORLD, H], fill=(52, 30, 88, 255))
    for i, y0 in enumerate(range(856, H, 3)):
        k = (y0 - 856) / (H - 856)
        fd.line([0, y0, WORLD, y0], fill=(int(62 - 30 * k), int(36 - 20 * k), int(102 - 44 * k), 255))
    fd.rectangle([0, 836, WORLD, 858], fill=(126, 92, 170, 255))                 # parapet top
    fd.rectangle([0, 858, WORLD, 872], fill=(76, 48, 118, 255))                  # parapet face
    for gx_ in range(0, WORLD, 160):
        fd.line([gx_, 872, gx_ - 40, H], fill=(70, 42, 108, 255), width=2)
    for gy_ in (930, 1010, 1110):
        fd.line([0, gy_, WORLD, gy_], fill=(66, 40, 100, 255), width=2)
    # water tank
    fd.rectangle([54, 720, 62, 840], fill=(60, 40, 96, 255))
    fd.rectangle([152, 720, 160, 840], fill=(60, 40, 96, 255))
    fd.rounded_rectangle([40, 610, 176, 730], radius=22, fill=(88, 58, 134, 255))
    fd.polygon([(36, 612), (108, 568), (180, 612)], fill=(104, 70, 150, 255))
    for yb in (640, 668, 696):
        fd.line([40, yb, 176, yb], fill=(70, 44, 108, 255), width=3)
    # AC unit
    ac = WORLD - 170
    fd.rounded_rectangle([ac, 760, ac + 140, 842], radius=8, fill=(92, 66, 134, 255))
    fd.ellipse([ac + 24, 768, ac + 82, 826], fill=(40, 24, 70, 255))
    for k_ in range(6):
        ang = k_ * math.pi / 3
        fd.line([ac + 53, 797, ac + 53 + 26 * math.cos(ang), 797 + 26 * math.sin(ang)], fill=(110, 84, 150, 255), width=4)
    # antenna pole + string lights
    pole = WORLD - 30
    fd.line([pole, 380, pole, 840], fill=(70, 48, 108, 255), width=7)
    fd.line([pole - 20, 450, pole + 20, 450], fill=(70, 48, 108, 255), width=5)
    fd.line([pole - 14, 520, pole + 14, 520], fill=(70, 48, 108, 255), width=5)
    fd.line([8, 520, 8, 840], fill=(70, 48, 108, 255), width=7)
    # own ladder with an unlit lantern
    for rx_ in (LADDER_X - 36, LADDER_X + 36):
        fd.line([rx_, LADDER_TOP + 30, rx_ - (6 if rx_ < LADDER_X else -6), 868], fill=(164, 118, 92, 255), width=9)
    for ry_ in range(LADDER_TOP + 52, 856, 40):
        fd.line([LADDER_X - 34, ry_, LADDER_X + 34, ry_], fill=(150, 108, 84, 255), width=8)
    fd.rectangle([LADDER_X - 5, LADDER_TOP - 52, LADDER_X + 5, LADDER_TOP + 30], fill=(96, 70, 128, 255))
    fd.rounded_rectangle([LADDER_X - 20, LADDER_TOP - 78, LADDER_X + 20, LADDER_TOP - 40], radius=8, fill=(70, 50, 104, 255))
    fd.ellipse([LADDER_X - 11, LADDER_TOP - 70, LADDER_X + 11, LADDER_TOP - 48], fill=(92, 80, 120, 255))
    # string light cable
    pts = []
    for i in range(0, 41):
        f = i / 40
        pts.append((8 + (pole - 8) * f, 520 + 105 * math.sin(math.pi * f) * 1.0))
    fd.line(pts, fill=(40, 24, 66, 255), width=2)
    fg = np.asarray(fg_im, np.float32).copy()
    bulbs = []
    for i in range(2, 40, 3):
        px, py = pts[i]
        c = [(255, 120, 190), (255, 224, 130), (130, 230, 255)][(i // 3) % 3]
        bulbs.append((px, py + 7, c))
    lights = Image.new("RGBA", (WORLD, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lights)
    for px, py, c in bulbs:
        ld.ellipse([px - 5, py - 5, px + 5, py + 5], fill=c + (255,))
    lg = lights.filter(ImageFilter.GaussianBlur(9))
    lg2 = np.asarray(lg, np.float32)
    lg_rgb = lg2[..., :3] * 1.6
    lights_np = np.asarray(lights, np.float32)
    fg_rgb, fg_a = fg[..., :3], fg[..., 3:4] / 255
    la = lights_np[..., 3:4] / 255
    fg_rgb = fg_rgb * (1 - la) + lights_np[..., :3] * la
    # clouds layer
    cl = Image.new("RGBA", (WORLD + 900, 420), (0, 0, 0, 0))
    cd = ImageDraw.Draw(cl)
    for _ in range(9):
        cx_, cy_ = rng.randint(0, WORLD + 700), rng.randint(40, 380)
        for k in range(5):
            cd.ellipse([cx_ + k * 40, cy_ - rng.randint(8, 20), cx_ + k * 40 + rng.randint(120, 200), cy_ + rng.randint(10, 26)],
                       fill=(150, 90, 190, 60))
    cl = cl.filter(ImageFilter.GaussianBlur(14))
    clouds = np.asarray(cl, np.float32)
    vig = 1 - 0.38 * np.clip(((XX - W / 2) / (W * 0.75)) ** 2 + ((YY - H / 2) / (H * 0.7)) ** 2, 0, 1)
    return dict(sky=sky, stars=stars, far=(far[..., :3], far[..., 3:4] / 255), mid=(mid[..., :3], mid[..., 3:4] / 255),
                fg=(fg_rgb, fg_a), glow=lg_rgb, clouds=(clouds[..., :3], clouds[..., 3:4] / 255), vig=vig[..., None].astype(np.float32))


def paste(fr, layer, off, y0=0):
    rgb, a = layer
    off = int(round(off))
    h = rgb.shape[0]
    reg = fr[y0:y0 + h]
    reg[:] = reg * (1 - a[:, off:off + W]) + rgb[:, off:off + W] * a[:, off:off + W]


# ------------------------------------------------------------------ fonts and caption sprites

def get_font(size):
    try:
        fm = subprocess.run(["fc-match", "-f", "%{file}", "Montserrat:weight=800"], capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        fm = ""
    for p in (fm, "/usr/share/fonts/truetype/montserrat/Montserrat-ExtraBold.ttf", "/usr/share/fonts/opentype/montserrat/Montserrat-ExtraBold.otf",
              "/usr/share/fonts/truetype/montserrat/Montserrat-Bold.ttf",
              "/usr/share/fonts/truetype/google-fonts/ofl/montserrat/Montserrat[wght].ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        if p and Path(p).exists():
            f = ImageFont.truetype(p, size)
            try:
                f.set_variation_by_name("ExtraBold")
            except Exception:
                pass
            return f
    return ImageFont.load_default()


def wrap_text(font, text, maxw):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if cur and font.getlength(t) > maxw:
            lines.append(cur)
            cur = w
        else:
            cur = t
    if cur:
        lines.append(cur)
    return lines


_sprites = {}


def caption_sprite(label, chip, text, big=False):
    key = (label, text, big)
    if key in _sprites:
        return _sprites[key]
    size = int((54 if big else 46) * TS) if VERTICAL else int((46 if big else 40) * TS)
    f = get_font(size)
    lines = wrap_text(f, text, OW - 100) if text else []
    lh = int(size * 1.28)
    chip_h = int(52 * min(TS, 1.25)) if label else 0
    hh = chip_h + (10 if label else 0) + lh * len(lines) + 24
    im = Image.new("RGBA", (OW, max(hh, 4)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    y = 6
    if label:
        lf = get_font(int(30 * min(TS, 1.25)))
        tw = lf.getlength(label)
        cw = int(tw + 44)
        x0 = (OW - cw) // 2
        d.rounded_rectangle([x0, y, x0 + cw, y + chip_h], radius=26, fill=tuple(chip) + (255,), outline=(255, 255, 255, 255), width=3)
        d.text((OW / 2, y + chip_h / 2 + 1), label, font=lf, fill=(255, 255, 255, 255), anchor="mm")
        y += chip_h + 10
    for ln in lines:
        col = (255, 226, 110, 255) if big else (255, 255, 255, 255)
        d.text((OW / 2, y + lh / 2), ln, font=f, fill=col, anchor="mm", stroke_width=7, stroke_fill=(20, 8, 40, 255))
        y += lh
    _sprites[key] = im
    return im


def blit(fr, sprite, x, y, alpha=1.0):
    a = np.asarray(sprite, np.float32)
    h, w = a.shape[:2]
    FH, FW = fr.shape[:2]
    x, y = int(x), int(y)
    x0, y0 = max(x, 0), max(y, 0)
    x1, y1 = min(x + w, FW), min(y + h, FH)
    if x0 >= x1 or y0 >= y1:
        return
    s = a[y0 - y:y1 - y, x0 - x:x1 - x]
    al = s[..., 3:4] / 255 * alpha
    reg = fr[y0:y1, x0:x1]
    reg[:] = reg * (1 - al) + s[..., :3] * al


# ------------------------------------------------------------------ choreography (precomputed, frame by frame)

class Spring:
    def __init__(self, x, w):
        self.x, self.v, self.w = float(x), 0.0, w

    def step(self, target, dt):
        for _ in range(3):
            h = dt / 3
            self.v += (self.w * self.w * (target - self.x) - 2 * self.w * self.v) * h
            self.x += self.v * h
        return self.x


class Actor:
    def __init__(self, x):
        self.x = Spring(x, 3.4)
        self.y = Spring(0, 6)
        self.lean = Spring(0, 7)
        self.sy = Spring(1, 12)
        self.aL = Spring(12, 14)
        self.aR = Spring(12, 14)
        self.look = Spring(0, 8)
        self.phase = 0.0
        self.px = x


def ease(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def plan(lines, timing, total):
    n = int(math.ceil(total * FPS))
    starts = [a for a, b in timing]
    ends = [b for a, b in timing]
    # runs of consecutive lines with the same beat
    run = []
    i = 0
    while i < len(lines):
        j = i
        while j + 1 < len(lines) and lines[j + 1]["beat"] == lines[i]["beat"]:
            j += 1
        for k in range(i, j + 1):
            run.append((starts[i] - 0.4 if i else 0.0, ends[j] + 0.3))
        i = j + 1
    rng = np.random.RandomState(5)
    blinks = {"red": sorted(rng.uniform(1, total, 18)), "blue": sorted(rng.uniform(1, total, 18))}
    red, blue = Actor(STAGE["default"][0]), Actor(STAGE["default"][1])
    cam = Spring(0, 2.6)
    ex_amt, own_lit, far_lit = Spring(0, 5), 0.0, 0.0
    states = []
    dt = 1 / FPS
    lit_started = None
    for f in range(n):
        t = f * dt
        li = 0
        for k in range(len(lines)):
            if t >= starts[k] - 0.15:
                li = k
        pre = t < starts[0] - 0.15
        ln = lines[li]
        beat = "idle" if pre else ln["beat"]
        sp = None if pre else ln["speaker"]
        if t > ends[-1] + 0.3:
            beat, sp = "cheer", None
        r0, r1 = run[li]
        rp = ease((t - r0) / max(r1 - r0, 0.1)) if False else min(max((t - r0) / max(r1 - r0, 0.1), 0), 1)
        lt = t - starts[li]
        stage = STAGE.get(beat, STAGE["default"])
        talk_r, talk_b = sp == "red", sp == "blue"
        mood_r, mood_b = "n", "n"
        look_r, look_b = 0.8, -0.8
        rt = dict(x=stage[0], y=0, lean=0, sy=1, aL=12, aR=12)
        bt = dict(x=stage[1], y=0, lean=0, sy=1, aL=12, aR=12)
        ex_t = 0.0
        brick = None
        if beat == "excuses":
            ex_t = 1.0 if t > 3.0 else 0.0
            mood_r = "sad"
            rt["lean"] = 14
            rt["sy"] = 0.97
        elif beat == "sad":
            mood_r = "sad"
            rt["lean"] = 28
            rt["sy"] = 0.94
            rt["aL"], rt["aR"] = 4, 4
            bt["lean"] = -8
            look_r = 0.2
        elif beat == "think":
            mood_r = "think"
            rt["aR"] = 150
            rt["lean"] = -8
            look_r = -0.3
        elif beat == "far":
            mood_r = "wide"
            look_r, look_b = 1.0, 1.0
            rt["lean"], bt["lean"] = 10, 8
        elif beat == "lift":
            ph = ((t - r0) % 2.8) / 2.8
            if ph < 0.28:
                rt["aL"], rt["aR"] = 30, 30
                rt["lean"], rt["sy"] = 24, 0.93
                mood_r = "determined"
            elif ph < 0.60:
                q = ease((ph - 0.28) / 0.32)
                rt["aL"] = rt["aR"] = 30 + 175 * q
                rt["lean"], mood_r = 8 - 14 * q, "determined"
            elif ph < 0.76:
                rt["aL"] = rt["aR"] = 205
                rt["lean"] = 26 * math.sin((ph - 0.6) * 60)
                mood_r = "wide"
            else:
                rt["aL"] = rt["aR"] = 170
                q = ease((ph - 0.76) / 0.1)
                rt["lean"] = -95 * q
                rt["sy"] = 1 - 0.4 * q
                rt["y"] = 0
                mood_r = "sad"
            brick = ph
            bt["aL"] = bt["aR"] = 150 if ph > 0.76 else 12
            mood_b = "wide" if ph > 0.76 else "n"
            look_r = 1.0
        elif beat == "climb":
            q = 0.08 + 0.78 * ease(rp)
            rt["y"] = -(FLOOR - LADDER_TOP - 300) * q
            sw = math.sin(rp * 22)
            rt["aL"], rt["aR"] = 125 + 40 * sw, 125 - 40 * sw
            mood_r = "determined"
            look_r, look_b = 0.2, 0.9
            bt["aL"], bt["aR"] = 12, 100 + 30 * math.sin(t * 5)
            mood_b = "happy" if rp > 0.6 else "n"
        elif beat == "light":
            rt["y"] = -(FLOOR - LADDER_TOP - 300) * 1.0
            lit_started = r0 + 1.0 if lit_started is None else lit_started
            mood_r = "happy" if t > lit_started else "determined"
            rt["aL"], rt["aR"] = 160 + 20 * math.sin(t * 6), 160 - 20 * math.sin(t * 6)
            mood_b = "happy"
            bt["aL"], bt["aR"] = 150 + 25 * math.sin(t * 7), 150 - 25 * math.sin(t * 7)
            bt["y"] = -abs(math.sin(t * 5)) * 34
            look_b = 0.2
        elif beat == "cheer":
            mood_r = mood_b = "happy"
            rt["aL"], rt["aR"] = 150 + 25 * math.sin(t * 7), 150 - 25 * math.sin(t * 7)
            bt["aL"], bt["aR"] = 150 - 25 * math.sin(t * 7), 150 + 25 * math.sin(t * 7)
            rt["y"] = -abs(math.sin(t * 5)) * 36
            bt["y"] = -abs(math.sin(t * 5 + 1.2)) * 36
        # talking gestures (speaker only, beats that leave the arms free)
        free = beat in ("idle", "talk", "excuses", "think", "sad", "far")
        if talk_r and free and beat != "think":
            rt["aR"] = 70 + 34 * math.sin(t * 5.2)
            rt["aL"] = 14 + 8 * math.sin(t * 3.1)
        if talk_b and free:
            bt["aR"] = 75 + 30 * math.sin(t * 4.6 + 1)
            bt["aL"] = 14
        if beat == "think" and False:
            pass
        if talk_r:
            look_r = 0.6
        if talk_b:
            look_b = -0.6
        # listeners lean in a little
        if sp == "red":
            bt["lean"] += -10
        if sp == "blue" and beat not in ("sad",):
            rt["lean"] += 8
        # idle life
        for a_, tt, ph0 in ((rt, t, 0.0), (bt, t, 1.7)):
            a_["lean"] += 5 * math.sin(tt * 1.3 + ph0)
        cam.step(stage[2] * CAMK, dt)
        ex_a = ex_amt.step(ex_t, dt)
        for actor, tg, sp_name, ph0 in ((red, rt, "red", 0.0), (blue, bt, "blue", 1.7)):
            actor.x.step(tg["x"], dt)
            actor.y.step(tg["y"], dt)
            actor.lean.step(tg["lean"], dt)
            actor.sy.step(tg["sy"], dt)
            actor.aL.step(tg["aL"], dt)
            actor.aR.step(tg["aR"], dt)
            actor.look.step(look_r if sp_name == "red" else look_b, dt)
            speed = abs(actor.x.x - actor.px) / dt
            actor.px = actor.x.x
            actor.phase += speed * dt * 0.06
        far_p = 0.0
        if beat == "far" or (not pre and any(lines[k]["beat"] == "far" for k in range(li + 1)) and beat != "far"):
            pass
        # gold robot's climb progress follows the far beats
        far_idx = [k for k in range(len(lines)) if lines[k]["beat"] == "far"]
        if far_idx:
            fs, fe = starts[far_idx[0]] + 0.6, ends[far_idx[-1]]
            far_p = min(max((t - fs) / max(fe - fs, 0.1), 0), 1)
        own = 0.0
        light_idx = [k for k in range(len(lines)) if lines[k]["beat"] == "light"]
        if light_idx:
            own = min(max((t - (starts[light_idx[0]] + 1.0)) / 1.2, 0), 1)
        bl = lambda tt, lst: any(abs(tt - b) < 0.08 for b in lst)
        states.append(dict(t=t, li=-1 if pre else li, cam=cam.x, beat=beat, sp=sp, ex=ex_a, own=own, far_p=far_p, brick=brick,
                           mood=(mood_r, mood_b),
                           r=dict(x=red.x.x, y=red.y.x, lean=red.lean.x, sy=red.sy.x, aL=red.aL.x, aR=red.aR.x, look=red.look.x,
                                  phase=red.phase, blink=bl(t, blinks["red"]), talk=talk_r),
                           b=dict(x=blue.x.x, y=blue.y.x, lean=blue.lean.x, sy=blue.sy.x, aL=blue.aL.x, aR=blue.aR.x, look=blue.look.x,
                                  phase=blue.phase, blink=bl(t, blinks["blue"]), talk=talk_b)))
    return states


# ------------------------------------------------------------------ frame renderer

G = {}


def actor_state(s, who, t, mood):
    a = dict(s[who])
    moving = 0.0
    hop = abs(math.sin(a["phase"] * 3.1)) * 9 * min(1.0, abs(a.get("vx", 0)) + 0.0)
    bob = math.sin(t * 1.6 + (0 if who == "r" else 1.9)) * 2.0
    talk = 3.5 * abs(math.sin(t * 5.4)) if a["talk"] else 0
    hop = -(abs(math.sin(a["phase"] * 2.4)) * 10) + bob - talk
    kind = {"n": "n", "sad": "sad", "think": "think", "wide": "wide", "happy": "happy", "determined": "determined"}.get(mood, "n")
    return dict(sx=1 + (1 - a["sy"]) * 0.45, sy=a["sy"], lean=a["lean"], hop=hop + a["y"], armL=a["aL"], armR=a["aR"],
                look=a["look"], eyes=kind, blink=a["blink"], t=t, chest=0.45 + 0.25 * math.sin(t * 3), lookv=-1 if mood == "think" else 0)


def draw_particles(fr, t0, t, cx, cy, n=70, seed=3):
    if t < t0:
        return
    r = np.random.RandomState(seed)
    q = t - t0
    cols = [(255, 214, 90), (255, 120, 190), (120, 225, 255), (255, 255, 255), (170, 130, 255)]
    for i in range(n):
        ang = r.uniform(0, math.tau)
        sp = r.uniform(120, 420)
        px = cx + math.cos(ang) * sp * q * 0.9
        py = cy + math.sin(ang) * sp * q * 0.9 + 260 * q * q
        life = r.uniform(1.4, 2.6)
        if q > life:
            continue
        al = min(1.0, (life - q) / 0.6)
        c = np.array(cols[i % 5], np.float32)
        sz = 3 + int(r.rand() * 4)
        x0, y0 = int(px) - sz, int(py) - sz
        if 0 <= x0 < W - 2 * sz and 0 <= y0 < H - 2 * sz:
            reg = fr[y0:y0 + 2 * sz, x0:x0 + 2 * sz]
            reg[:] = reg * (1 - al) + c * al


def render(f):
    S = G["states"][f]
    L = G["layers"]
    lines, timing = G["lines"], G["timing"]
    t, cam = S["t"], S["cam"]
    fr = L["sky"].copy()
    # stars + clouds
    for sx_, sy_, br, ph in L["stars"]:
        v = 120 + 135 * br * (0.55 + 0.45 * math.sin(t * 1.7 + ph))
        fr[sy_, sx_] = v
        if br > 0.8:
            fr[sy_, min(sx_ + 1, W - 1)] = v * 0.6
    cr, ca = L["clouds"]
    off = int((t * 6) % 800)
    reg = fr[300:720]
    reg[:] = reg * (1 - ca[:, off:off + W]) + cr[:, off:off + W] * ca[:, off:off + W]
    paste(fr, L["far"], cam * 0.3)
    mo = int(round(cam * 0.6))
    paste(fr, L["mid"], mo)
    # gold robot + beacon on the mid layer
    fx = FAR_X - mo
    p = S["far_p"]
    lantern_y = FAR_TOP - 30
    if p > 0.93 or S["far_p"] >= 1:
        glow(fr, fx + 6, lantern_y, 190, (1.0, 0.82, 0.42), 0.85 * min(1, (p - 0.93) / 0.07 + 0.001) if p < 1 else 0.85)
        glow(fr, fx + 6, lantern_y, 60, (1.0, 0.95, 0.75), 0.9 if p >= 1 else 0.9 * min(1, (p - 0.93) / 0.07))
    walk = min(p / 0.12, 1)
    climb = min(max((p - 0.12) / 0.78, 0), 1)
    gx_ = (FAR_X - 120 + 100 * ease(walk)) - mo
    gy_ = FAR_ROOF
    if p > 0.12:
        gx_ = FAR_X - 38 - mo
        gy_ = FAR_ROOF - (FAR_ROOF - FAR_TOP - 12) * ease(climb)
    sw = math.sin(climb * 30)
    top = p > 0.9
    gst = dict(sx=1, sy=1, lean=0, hop=-abs(math.sin(t * 4)) * 5 if p < 0.12 else 0,
               armL=(150 + 30 * sw) if 0.12 < p < 0.9 else (160 + 20 * math.sin(t * 6) if top else 12),
               armR=(150 - 30 * sw) if 0.12 < p < 0.9 else (160 - 20 * math.sin(t * 6) if top else 12),
               look=0, eyes="happy" if top else ("determined" if p > 0.12 else "n"), blink=False, t=t, chest=0.5)
    if p > 0:
        draw_robot(fr, GOLD, gx_, gy_, 0.3, gst)
    # foreground
    paste(fr, L["fg"], cam)
    fr += L["glow"][:, int(cam):int(cam) + W] * (0.55 + 0.25 * math.sin(t * 2.3)) * 0.8
    # own lantern light
    ox = LADDER_X - cam
    own = S["own"]
    if own > 0:
        glow(fr, ox, LADDER_TOP - 58, 360, (1.0, 0.78, 0.42), 0.34 * own)
        glow(fr, ox, LADDER_TOP - 58, 120, (1.0, 0.96, 0.78), 0.95 * own)
    if S["own"] > 0.05:
        draw_particles(fr, G["lit_t"], t, ox, LADDER_TOP - 40)
    # actors
    st_r = actor_state(S, "r", t, S["mood"][0])
    st_b = actor_state(S, "b", t, S["mood"][1])
    rx_, bx_ = S["r"]["x"] - cam, S["b"]["x"] - cam
    # Blue first when he is further back
    order = [("b", BLUE, bx_, st_b), ("r", RED, rx_, st_r)] if bx_ < rx_ else [("r", RED, rx_, st_r), ("b", BLUE, bx_, st_b)]
    for who, spec, px, st in order:
        draw_robot(fr, spec, px, FLOOR, 1.0, st)
    # brick (setbacks)
    if S["brick"] is not None:
        ph = S["brick"]
        hl, hr = st_r["hands"]
        mx, my = (hl[0] + hr[0]) / 2, (hl[1] + hr[1]) / 2
        if ph < 0.77:
            bxy = (mx, my - 24 if ph > 0.3 else my - 6)
        else:
            q = (ph - 0.77) / 0.23
            sx0, sy0 = mx, my - 24
            bxy = (sx0 + 55 * q, min(sy0 + 480 * q * q * 2.2, FLOOR + 6))
        blob(fr, bxy[0], bxy[1], 38, 22, (0.82, 0.38, 0.26), p=4.0, gloss=0.35, rot=0.2 if ph > 0.77 else 0)
    # excuse clouds above Red's head
    if S["ex"] > 0.03:
        hx, hy = st_r_head(S, rx_)
        for i, word in enumerate(("NO MONEY", "NO SUPPORT", "NO LUCK")):
            ang = t * 1.1 + i * 2.1
            bx = hx + 120 * math.cos(ang) * (1 if i != 1 else 0.7)
            by = hy - 110 - 46 * i + 14 * math.sin(ang * 1.3)
            sp = bubble_sprite(word)
            blit(fr, sp, bx - sp.size[0] / 2, by - sp.size[1] / 2, S["ex"])
    # vignette
    fr *= L["vig"]
    if not VERTICAL:
        img = np.clip(fr[CROP[0]:CROP[1]], 0, 255).astype(np.uint8)
        fr = np.asarray(Image.fromarray(img).resize((OW, OH), Image.BILINEAR), np.float32).copy()
    # captions
    if 0 <= S["li"] < len(lines):
        ln = lines[S["li"]]
        a, b = timing[S["li"]]
        if a - 0.1 <= t <= b + 0.35:
            draw_caption(fr, ln, t, a, b)
    # title card
    if t < 3.4:
        al = min(1.0, t / 0.5) * min(1.0, (3.4 - t) / 0.6)
        blit(fr, G["title"], 0, 140 if VERTICAL else 60, al)
    if G.get("chan") is not None:
        blit(fr, G["chan"], 0, 30 if VERTICAL else 18, 0.85)
    # fade in/out
    tot = G["total"]
    k = min(1.0, t / 0.4) * min(1.0, (tot - t) / 0.7)
    if k < 1:
        fr *= k
    return np.clip(fr, 0, 255).astype(np.uint8).tobytes()


def st_r_head(S, rx_):
    return rx_ + S["r"]["lean"] * 1.2, FLOOR + S["r"]["y"] - 300


_bub = {}


def bubble_sprite(word):
    if word in _bub:
        return _bub[word]
    f = get_font(24)
    w = int(f.getlength(word) + 40)
    im = Image.new("RGBA", (w + 8, 62), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([4, 4, w + 3, 50], radius=22, fill=(88, 84, 112, 235), outline=(190, 186, 214, 255), width=3)
    d.ellipse([w // 2 - 6, 48, w // 2 + 2, 56], fill=(88, 84, 112, 235))
    d.text(((w + 8) / 2, 28), word, font=f, fill=(235, 232, 250, 255), anchor="mm")
    _bub[word] = im
    return im


def draw_caption(fr, ln, t, a, b):
    segs = []
    if ln["label"]:
        segs.append(("label", ln["label"]))
    for ch in G["chunks"][id_of(ln)]:
        segs.append(("text", ch))
    total = sum(len(s[1]) + 1 for s in segs)
    acc, cur = a, None
    spans = []
    for kind, s in segs:
        d_ = (b - a) * (len(s) + 1) / total
        spans.append((kind, s, acc, acc + d_))
        acc += d_
    shown = None
    for kind, s, s0, s1 in spans:
        if s0 - 0.02 <= t <= s1 + 0.01 or (kind == "text" and t > s1):
            shown = (kind, s, s0)
    if shown is None:
        shown = spans[0][:3]
    kind, s, s0 = shown
    chip = RED["chip"] if ln["speaker"] == "red" else BLUE["chip"]
    label = ln["label"]
    text = s if kind == "text" else ""
    sp = caption_sprite(label, chip, text, big=ln["message"])
    q = min(1.0, (t - s0 + 0.02) / 0.16)
    y = (958 if VERTICAL else OH - 26 - sp.size[1]) + (1 - ease(q)) * 14
    blit(fr, sp, 0, y, min(1.0, ease(q) + 0.05))


def id_of(ln):
    return id(ln)


def make_title(title):
    im = Image.new("RGBA", (OW, 330), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f = get_font(60 if VERTICAL else 52)
    lines = wrap_text(f, title.upper(), OW - 80)
    y = 30
    for l in lines:
        d.text((OW / 2, y + 36), l, font=f, fill=(255, 255, 255, 255), anchor="mm", stroke_width=8, stroke_fill=(40, 12, 80, 255))
        y += 76
    f2 = get_font(30)
    d.text((OW / 2, y + 28), "A ROBOT STORY", font=f2, fill=(255, 214, 90, 255), anchor="mm", stroke_width=5, stroke_fill=(40, 12, 80, 255))
    return im


def make_channel(name):
    im = Image.new("RGBA", (OW, 60), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((24, 10), name[:40], font=get_font(26), fill=(255, 255, 255, 235), stroke_width=4, stroke_fill=(30, 10, 60, 255))
    return im


# ------------------------------------------------------------------ main

def chunk(text, per=6):
    """Split into balanced caption pages of at most `per` words, preferring breaks after punctuation."""
    words = text.split()
    if len(words) <= per:
        return [text]
    n = math.ceil(len(words) / per)
    size = math.ceil(len(words) / n)
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        left = len(words) - i - 1
        if len(out) < n - 1 and (len(cur) >= size or (len(cur) >= max(3, size - 2) and re.search(r"[.,;:!?]$", w) and left >= 2)):
            out.append(" ".join(cur))
            cur = []
    if cur:
        out.append(" ".join(cur))
    return out


def srt_time(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def ambient(total, work):
    """Very quiet night pad (free, generated): a soft A-minor chord with slow tremolo."""
    p = work / "pad.wav"
    expr = "0.5*sin(2*PI*110*t)+0.35*sin(2*PI*164.8*t)+0.3*sin(2*PI*220*t)+0.2*sin(2*PI*261.6*t)"
    mv.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"aevalsrc='({expr})*(0.6+0.4*sin(2*PI*0.18*t))':s={SR}:d={total:.2f}",
            "-af", f"lowpass=f=900,afade=t=in:d=2,afade=t=out:st={max(total - 2, 0):.2f}:d=2,volume=0.05",
            "-ac", "1", "-sample_fmt", "s16", str(p)])
    return read_wav(p)


def main():
    ap = argparse.ArgumentParser(description="Robot story videos drawn by code.")
    ap.add_argument("--topic", default="The Day He Stopped Making Excuses", help="video title")
    ap.add_argument("--script-file", default="")
    ap.add_argument("--config", default="", help="JSON from the app: script, rate, music")
    ap.add_argument("--voice", default="auto")
    ap.add_argument("--rate", default="+4%")
    ap.add_argument("--music", default="yes")
    ap.add_argument("--channel", default="")
    ap.add_argument("--lead", type=float, default=0.9)
    ap.add_argument("--gap", type=float, default=0.38)
    ap.add_argument("--tail", type=float, default=1.6)
    ap.add_argument("--out", default="out")
    ap.add_argument("--work", default="work")
    ap.add_argument("--offline-test", action="store_true")
    ap.add_argument("--only-frames", default="", help="testing: comma-separated frame numbers to save as PNG, then stop")
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--format", default="vertical", help="vertical or horizontal")
    ap.add_argument("--text-size", default="normal", help="small, normal, large or xlarge captions")
    ap.add_argument("--minutes", type=float, default=1.0, help="length the story writer aims for")
    a = ap.parse_args()
    cfg = json.loads(a.config) if a.config.strip() else {}
    for k in ("rate", "music"):
        if cfg.get(k):
            setattr(a, k, str(cfg[k]))
    title = (a.topic or "Robot story").strip()
    vertical = str(a.format).lower() != "horizontal"
    set_layout(vertical, a.text_size)
    out, work = Path(a.out), Path(a.work)
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    script = mv.unpack_text(cfg.get("draft_text") or "") or cfg.get("script") or \
        (Path(a.script_file).read_text(encoding="utf-8") if a.script_file else "")
    if cfg.get("draft_only"):
        text = write_story(title, a.offline_test, min(max(a.minutes, 1.0), 10.0))
        (out / "draft.txt").write_text(text, encoding="utf-8")
        log("Story draft written. No video made.")
        return
    if not script.strip():
        sys.exit("No robot script given.")

    lines = parse_script(script)
    log(f"{len(lines)} script lines")
    pcm, timing, total = build_audio(lines, a, work)
    log(f"Narration ready: {total:.1f} s")
    if a.music.lower() not in ("no", "0", "false", "off"):
        pad = ambient(total, work)
        n = min(len(pcm), len(pad))
        pcm = pcm.copy()
        mixed = pcm[:n].astype(np.int32) + pad[:n].astype(np.int32)
        pcm[:n] = np.clip(mixed, -32768, 32767).astype(np.int16)
    wav = work / "audio.wav"
    write_wav(wav, pcm)

    log("Building the night city")
    G["layers"] = build_layers()
    G["lines"], G["timing"], G["total"] = lines, timing, total
    G["states"] = plan(lines, timing, total)
    G["title"] = make_title(title)
    G["chan"] = make_channel(a.channel) if a.channel.strip() else None
    light_idx = [k for k in range(len(lines)) if lines[k]["beat"] == "light"]
    G["lit_t"] = (timing[light_idx[0]][0] + 1.0 + 0.9) if light_idx else 1e9
    G["chunks"] = {id(ln): chunk(ln["body"], 6 if VERTICAL else 9) for ln in lines}
    n = len(G["states"])

    if a.only_frames:
        for fi in [int(x) for x in a.only_frames.split(",")]:
            raw = render(min(fi, n - 1))
            Image.frombytes("RGB", (OW, OH), raw).save(work / f"frame_{fi:05d}.png")
            log(f"saved frame {fi}")
        return

    video = work / "silent.mp4"
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{OW}x{OH}", "-r", str(FPS),
                            "-i", "-", "-i", str(wav), "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-maxrate", "1800k",
                            "-bufsize", "3600k", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-shortest",
                            "-movflags", "+faststart", str(out / "video.mp4")], stdin=subprocess.PIPE)
    workers = a.workers or max(1, os.cpu_count() or 1)
    t0 = time.time()
    log(f"Rendering {n} frames with {workers} worker(s)")
    with mp.get_context("fork").Pool(workers) as pool:
        for i, raw in enumerate(pool.imap(render, range(n), chunksize=6)):
            enc.stdin.write(raw)
            if i % 150 == 0:
                log(f"  frame {i}/{n} ({time.time() - t0:.0f}s)")
    enc.stdin.close()
    if enc.wait() != 0:
        sys.exit("ffmpeg failed to encode the video")
    # thumbnail and captions
    if cfg.get("speaker_photo") or str(cfg.get("subscribe_button", "")).lower() in ("yes", "true", "1", "on"):
        try:
            mv.set_format(vertical, "normal")
            fonts = Path(__file__).resolve().parent / "fonts"
            fonts.mkdir(exist_ok=True)
            mv.overlay_whole_video(out / "video.mp4", work, cfg.get("speaker_photo"), cfg.get("subscribe_button", "no"), "Montserrat", str(fonts))
        except Exception as e:  # the picture and button are extras; never lose the video over them
            log(f"Could not add the speaker picture / subscribe button: {e}")
    Image.frombytes("RGB", (OW, OH), render(min(int(timing[1][0] * FPS) + 20, n - 1))).save(out / "thumbnail.jpg", quality=88)
    with open(out / "captions.srt", "w", encoding="utf-8") as fh:
        for i, ln in enumerate(lines, 1):
            fh.write(f"{i}\n{srt_time(timing[i - 1][0])} --> {srt_time(timing[i - 1][1])}\n{ln['spoken']}\n\n")
    story = " ".join(l["spoken"] for l in lines)
    (out / "youtube.txt").write_text(f"TITLE: {title}\n\nDESCRIPTION:\n{story}\n\n#shorts #motivation #robots #mindset\n", encoding="utf-8")
    size = (out / "video.mp4").stat().st_size / 1e6
    (out / "summary.json").write_text(json.dumps({"title_es": title, "title_en": title, "format": "vertical" if vertical else "horizontal", "minutes": round(total / 60, 1),
                                                  "size_mb": round(size, 1), "requested_minutes": round(total / 60, 1), "problem": ""}, indent=2),
                                      encoding="utf-8")
    log(f"Done: {out / 'video.mp4'} - {total:.0f} s, {size:.1f} MB (took {(time.time() - t0) / 60:.1f} min)")


if __name__ == "__main__":
    main()
