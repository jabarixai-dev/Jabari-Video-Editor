#!/usr/bin/env python3
"""Plot Twist Lab: animated simulation stories with a surprising ending, drawn entirely by code.

Free and self-contained: Python, Pillow, numpy and ffmpeg only (no paid service, no stock footage, no 3D engine).
One narrator voice (a free Edge neural voice) explains what the viewer sees. The pictures are a real little
traffic simulation (see twist_traffic.py): the narration beats choose the camera shot and trigger the events.

Script format (one line = one narrated line):
    [beat] Narration text...
    CARD: BIG TEXT | small text        (optional, belongs to the line above, shown as a big title card)
    MESSAGE: closing sentence          (the last line; shown big)
Beats:
    wide      establishing aerial view          fly       dive towards the junction
    bus       follow the yellow danfo bus       junction  medium shot of the junction
    stop      EVERY CAR STOPS (at 60% of the line)          queue     the queue behind the stopped cars
    pullback  huge aerial view of the spreading jam         siren     an ambulance stuck in the queue
    people    drivers climb out and walk        bikes     motorbikes weave through the gaps
    lagoon    a ferry on the lagoon, unaffected twist     the big reveal        end   final pull-up

Completely separate from the Spanish pipeline and from the Robots mode: it only borrows voice names and the
text-to-speech helper from make_video.py and the audio builder from make_robots.py.
"""
import argparse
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
import twist_traffic as tt  # noqa: E402
from make_video import log  # noqa: E402

FPS = 24
SR = mr.SR
BEATS = {"wide", "fly", "bus", "junction", "stop", "queue", "pullback", "siren", "people", "bikes", "lagoon", "twist", "end"}
SAMPLE = Path(__file__).resolve().parent.parent / "scripts" / "plot-twist-lagos.txt"

# camera anchors: (centre x, centre y, view width in world units) for the vertical layout
ANCH = {
    "wide": (480, 470, 1000), "fly": (480, 232, 340), "junction": (480, 230, 270), "stop": (480, 230, 215),
    "queue": (480, 420, 560), "pullback": (480, 520, 1700), "people": (480, 230, 300), "bikes": (480, 232, 250),
    "lagoon": (420, 10, 600), "twist": (480, 330, 800), "end": (480, 620, 2000),
}
FOLLOW = {"bus": ("hero", 110), "siren": ("amb", 150)}
TRANS = {"stop": 0.7, "people": 2.6, "siren": 2.6, "lagoon": 3.0, "twist": 3.2, "end": 4.5, "pullback": 3.6, "bus": 2.0, "fly": 3.0}

G = {}


# ------------------------------------------------------------------ script
def parse_script(text):
    lines = []
    for raw in text.splitlines():
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        m = re.match(r"^card\s*:\s*(.*)$", s, re.I)
        if m and lines:
            parts = [p.strip() for p in m.group(1).split("|")]
            lines[-1]["card"] = (parts[0], parts[1] if len(parts) > 1 else "")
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
        if not s:
            continue
        lines.append(dict(beat=beat or (lines[-1]["beat"] if lines else "wide"), body=s, spoken=s, message=message, label="", card=None))
    if not lines:
        sys.exit("The Plot Twist script is empty.")
    return lines


def story_prompt(topic, minutes):
    n = int(min(max(round(9 * minutes), 14), 40))
    words = int(150 * minutes)
    return f"""Write a {minutes:g}-minute narrated animated simulation story in English. The pictures are a small Lagos-inspired city district seen from above (roads, junctions, traffic lights, a yellow danfo bus, cars, an ambulance, motorbikes, people, a lagoon with a ferry). A simulation shows what happens in the scenario and ends with a PLOT TWIST.
Topic from the creator: {topic}

Return ONLY JSON: {{"lines": [{{"beat": "...", "text": "...", "card": ""}}]}} with exactly {n} lines and about {words} words in total.
- "beat" is one of: wide, fly, bus, junction, stop, queue, pullback, siren, people, bikes, lagoon, twist, end.
- Structure in this exact beat order: HOOK (wide, fly) then SETUP (bus, junction) then ONE short line with beat "stop" (the moment everything stops, for example "Now. Stop.") then SIMULATION and ESCALATION (queue, pullback, siren) then people, bikes, lagoon then the PLOT TWIST (twist, 2 to 3 lines) then CONCLUSION (end, 2 lines, the very last line is the memorable takeaway). Several lines may share a beat; keep beats in this order.
- The plot twist must be logical and relevant to the scenario, not random.
- "card" is empty except on one twist line, where it is "BIG TEXT | small text".
- Conversational, clear, short sentences, each readable in 2 to 7 seconds. It explains what the viewer sees. No invented statistics, no real people, no brands. Say it is a simulation or imagination when needed."""


def write_script(topic, offline, minutes):
    if offline or not mv.available_writers():
        if not offline:
            log("No script-writer key found, using the sample script.")
        return SAMPLE.read_text(encoding="utf-8")
    data = mv.ai_json(story_prompt(topic, minutes), 0.9)
    rows = data.get("lines") if isinstance(data, dict) else data
    out = []
    for i, r in enumerate(rows or []):
        text = " ".join(str(r.get("text", "")).split())
        if not text:
            continue
        beat = str(r.get("beat", "wide")).lower().strip()
        beat = beat if beat in BEATS else "wide"
        last = i == len(rows) - 1
        out.append(f"[{beat}] {'MESSAGE: ' if last else ''}{text}")
        card = str(r.get("card", "") or "").strip()
        if card:
            out.append(f"CARD: {card}")
    if len([o for o in out if o.startswith("[")]) < 10:
        raise RuntimeError("The writer returned too few lines.")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ plan: events, camera
def first(lines, timing, beat):
    for i, ln in enumerate(lines):
        if ln["beat"] == beat:
            return i, timing[i]
    return None, None


def plan(lines, timing, total):
    ev = {}
    i, tm = first(lines, timing, "stop")
    if tm:
        ev["stop"] = tm[0] + max(0.5, 0.6 * (tm[1] - tm[0]))
    i, tm = first(lines, timing, "siren")
    if tm:
        ev["amb"] = max(0.0, tm[0] - 0.8)
        ev["siren"] = tm[0]
    i, tm = first(lines, timing, "people")
    if tm:
        ev["people"] = tm[0] + 0.4
    i, tm = first(lines, timing, "bikes")
    if tm:
        ev["bikes"] = [tm[0] + 0.3 + 1.5 * k for k in range(6)]
    i, tm = first(lines, timing, "lagoon")
    if tm:
        ev["lagoon"] = tm[0]
    i, tm = first(lines, timing, "twist")
    if tm:
        ev["twist"] = tm[0]
    i, tm = first(lines, timing, "bus")
    ev["bus"] = tm[0] if tm else 1.0
    return ev


def ease(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


class Camera:
    def __init__(self, lines, timing, ev, track, vwm):
        self.lines, self.timing, self.ev, self.tr, self.vwm = lines, timing, ev, track, vwm
        self.specs = []
        for ln in lines:
            b = ln["beat"]
            self.specs.append(("follow",) + FOLLOW[b] if b in FOLLOW else ("fix", ANCH.get(b, ANCH["wide"])))
        self.bike_id = None
        for vid, inf in track.info.items():
            if inf["kind"] == "bike":
                self.bike_id = vid
                break

    def pose(self, spec, t):
        if spec[0] == "fix":
            cx, cy, vw = spec[1]
            return cx, cy, vw * self.vwm
        who, vw = spec[1], spec[2]
        vid = self.tr.hero if who == "hero" else self.tr.amb_id
        p = self.tr.pos_clamped(vid, int(t * FPS)) if vid is not None and vid >= 0 else None
        if not p:
            return ANCH["junction"][0], ANCH["junction"][1], ANCH["junction"][2] * self.vwm
        return p[0], p[1], vw * self.vwm

    def at(self, t):
        ts = [tm[0] for tm in self.timing]
        i = 0
        for k, s in enumerate(ts):
            if t >= s:
                i = k
        cur = self.specs[i]
        if i == 0:
            cx, cy, vw = self.pose(cur, t)
        else:
            T = TRANS.get(self.lines[i]["beat"], 2.2)
            w = ease((t - ts[i]) / T)
            a = self.pose(self.specs[i - 1], t)
            b = self.pose(cur, t)
            cx = a[0] + (b[0] - a[0]) * w
            cy = a[1] + (b[1] - a[1]) * w
            vw = math.exp(math.log(a[2]) + (math.log(b[2]) - math.log(a[2])) * w)
        cx += 0.012 * vw * math.sin(0.35 * t + 1.0)
        cy += 0.010 * vw * math.cos(0.29 * t)
        if "stop" in self.ev:
            dt = t - self.ev["stop"]
            if 0 <= dt < 1.6:
                amp = math.exp(-dt / 0.45)
                cx += 0.010 * vw * amp * math.sin(dt * 55)
                cy += 0.008 * vw * amp * math.cos(dt * 47)
                vw *= 1 - 0.05 * amp
        return cx, cy, vw


# ------------------------------------------------------------------ sound effects and music (generated, free)
def bandpass(x, lo, hi):
    n = len(x)
    spec = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, 1.0 / SR)
    mask = np.clip((f - lo * 0.7) / max(lo * 0.3, 1.0), 0, 1) * np.clip((hi * 1.3 - f) / max(hi * 0.3, 1.0), 0, 1)
    return np.fft.irfft(spec * mask, n)


def env_curve(n, keys):
    """Piecewise-linear envelope from [(t, value), ...] seconds."""
    t = np.arange(n) / SR
    ks = sorted(keys)
    return np.interp(t, [k[0] for k in ks], [k[1] for k in ks]).astype(np.float32)


def tone(freq, dur, kind="sine", decay=None, attack=0.01):
    n = int(dur * SR)
    t = np.arange(n) / SR
    ph = 2 * np.pi * freq * t
    if kind == "square":
        w = np.sign(np.sin(ph))
    elif kind == "saw":
        w = 2 * ((freq * t) % 1.0) - 1
    elif kind == "tri":
        w = 2 * np.abs(2 * ((freq * t) % 1.0) - 1) - 1
    else:
        w = np.sin(ph)
    e = np.minimum(t / max(attack, 1e-3), 1.0) * (np.exp(-t / decay) if decay else np.minimum((dur - t) / 0.05, 1.0))
    return (w * e).astype(np.float32)


def put(out, x, at, gain=1.0):
    i = int(at * SR)
    if i >= len(out) or i + len(x) <= 0:
        return
    a = max(0, -i)
    j = min(len(x), len(out) - i)
    out[i + a:i + j] += x[a:j] * gain


def make_sfx(total, ev, timing, lines, music=True):
    n = int(total * SR)
    rng = np.random.RandomState(4)
    out = np.zeros(n, np.float32)
    t_stop = ev.get("stop")

    def noise():
        x = rng.randn(n).astype(np.float32)
        return x / (np.std(x) + 1e-6)

    # traffic bed: engines and tyre hiss until the stop, near silence after it
    if t_stop is not None:
        flow = env_curve(n, [(0, 0), (1.0, 1.0), (t_stop - 0.02, 1.0), (t_stop + 0.25, 0.0), (total, 0.0)])
    else:
        flow = env_curve(n, [(0, 0), (1.0, 1.0), (total - 2, 1.0), (total, 0)])
    out += bandpass(noise(), 40, 260) * 0.10 * flow
    out += bandpass(noise(), 700, 3200) * 0.012 * flow
    out += (tone(55, total, "saw") * 0.0)[:n] if False else 0
    # horns
    horns = []
    pre_end = t_stop if t_stop is not None else total * 0.4
    for _ in range(3):
        horns.append(rng.uniform(1.5, max(2.0, pre_end - 1.0)))
    if t_stop is not None:
        horns += list(t_stop + 0.25 + rng.uniform(0, 3.5, 12))
        end_busy = ev.get("people", total * 0.7)
        horns += list(rng.uniform(t_stop + 4.0, max(t_stop + 5.0, end_busy + 6.0), 18))
    for h in horns:
        f1 = rng.choice([392, 415, 440, 466])
        d = rng.uniform(0.18, 0.5)
        x = (tone(f1, d, "square") + 0.8 * tone(f1 * 1.26, d, "square")) * 0.05
        put(out, x, h)
    out += 0.0
    # the stop: brakes screech, a low thud
    if t_stop is not None:
        k = int(1.2 * SR)
        tt_ = np.arange(k) / SR
        scr = bandpass(rng.randn(k).astype(np.float32), 1800, 6500) * np.exp(-tt_ / 0.45) * 0.16
        put(out, scr, t_stop - 0.05)
        thud = np.sin(2 * np.pi * 52 * tt_) * np.exp(-tt_ / 0.35) * 0.45
        put(out, thud.astype(np.float32), t_stop + 0.05)
    # siren (wail) while the ambulance is stuck
    if "siren" in ev:
        s0 = ev["siren"] - 0.5
        s1 = ev.get("people", s0 + 12) + 3.0
        k = int((s1 - s0) * SR)
        tt_ = np.arange(k) / SR
        fr = 650 + 450 * (0.5 + 0.5 * np.sin(2 * np.pi * 0.55 * tt_))
        ph = 2 * np.pi * np.cumsum(fr) / SR
        w = np.sin(ph) + 0.35 * np.sin(2 * ph) + 0.15 * np.sin(3 * ph)
        e = np.minimum(tt_ / 0.8, 1) * np.minimum((s1 - s0 - tt_) / 1.5, 1)
        put(out, (w * e * 0.055).astype(np.float32), s0)
    # people murmur
    if "people" in ev:
        env = env_curve(n, [(0, 0), (ev["people"], 0), (ev["people"] + 2.5, 1.0), (total - 2.5, 0.8), (total, 0)])
        out += bandpass(noise(), 250, 1300) * 0.028 * env * (0.7 + 0.3 * np.sin(2 * np.pi * 0.4 * np.arange(n) / SR)).astype(np.float32)
    # motorbikes
    if "bikes" in ev:
        b0 = ev["bikes"][0]
        k = int(13 * SR)
        tt_ = np.arange(k) / SR
        f = 78 + 8 * np.sin(2 * np.pi * 7 * tt_) + 12 * np.sin(2 * np.pi * 0.23 * tt_)
        ph = 2 * np.pi * np.cumsum(f) / SR
        w = (2 * ((ph / (2 * np.pi)) % 1.0) - 1) + 0.4 * np.sin(2 * ph)
        e = np.minimum(tt_ / 1.0, 1) * np.minimum((13 - tt_) / 2.0, 1)
        put(out, (w * e * 0.035).astype(np.float32), b0 - 0.5)
    # ferry horn and water
    if "lagoon" in ev:
        t0 = ev["lagoon"] + 0.8
        x = (tone(98, 1.7, "tri") + 0.8 * tone(147, 1.7, "tri")) * 0.12
        put(out, x, t0)
        env = env_curve(n, [(0, 0), (ev["lagoon"], 0), (ev["lagoon"] + 1.5, 1), (ev["lagoon"] + 9, 0.0), (total, 0)])
        out += bandpass(noise(), 200, 900) * 0.02 * env
    # the twist: riser, then a boom
    if "twist" in ev:
        t0 = ev["twist"]
        k = int(1.2 * SR)
        tt_ = np.arange(k) / SR
        fr = 300 * (1500 / 300) ** (tt_ / 1.2)
        ph = 2 * np.pi * np.cumsum(fr) / SR
        put(out, (np.sin(ph) * (tt_ / 1.2) ** 2 * 0.07).astype(np.float32), t0 - 1.2)
        kk = int(1.6 * SR)
        t2 = np.arange(kk) / SR
        boom = np.sin(2 * np.pi * 46 * t2) * np.exp(-t2 / 0.6) * 0.5 + bandpass(rng.randn(kk).astype(np.float32), 100, 1200) * np.exp(-t2 / 0.2) * 0.12
        put(out, boom.astype(np.float32), t0)
    # music bed
    if music:
        out += make_music(total, t_stop, ev.get("twist"))
    return out


def make_music(total, t_stop, t_twist):
    n = int(total * SR)
    out = np.zeros(n, np.float32)
    note = lambda m: 440.0 * 2 ** ((m - 69) / 12)
    major = [[48, 52, 55, 59], [45, 48, 52, 55], [41, 45, 48, 52], [43, 47, 50, 55]]       # Cmaj7 Am7 Fmaj7 G
    minor = [[45, 48, 52], [41, 45, 48], [40, 43, 47], [45, 48, 52]]                         # Am F Em Am (low)
    sections = []
    t_stop = t_stop if t_stop is not None else total
    t_twist = t_twist if t_twist is not None else total
    sections.append((0.0, t_stop, "bright"))
    if t_stop < total:
        sections.append((t_stop, min(t_twist, total), "tense"))
    if t_twist < total:
        sections.append((t_twist, total, "bright"))
    for a, b, kind in sections:
        bar = 4.0
        k = 0
        t = a
        while t < b:
            seg = min(bar, b - t)
            if kind == "bright":
                ch = major[k % 4]
                for m in ch:
                    x = tone(note(m), seg + 0.6, "sine", attack=0.5) * 0.018
                    put(out, x, t)
                step = 0.5
                j = 0
                while j * step < seg:
                    m = ch[[0, 2, 3, 2, 1, 3, 2, 1][j % 8]] + 12
                    put(out, tone(note(m), 0.7, "sine", decay=0.22) * 0.05, t + j * step)
                    j += 1
            else:
                ch = minor[k % 4]
                for m in ch:
                    put(out, tone(note(m - 12), seg + 0.8, "sine", attack=0.9) * 0.026, t)
                j = 0
                while j < seg:
                    put(out, tone(55, 0.5, "sine", decay=0.12) * 0.12, t + j)
                    j += 1.0
            t += bar
            k += 1
    fade = env_curve(n, [(0, 0), (1.5, 1.0), (total - 2.0, 1.0), (total, 0.0)])
    return out * fade


# ------------------------------------------------------------------ overlays
_fonts = {}


def font(size):
    if size not in _fonts:
        _fonts[size] = mr.get_font(size)
    return _fonts[size]


def pages_for(ln, tm, per):
    pages = mr.chunk(ln["body"], per)
    lens = [max(len(p), 4) for p in pages]
    tot = sum(lens)
    out, t = [], tm[0]
    for p, L in zip(pages, lens):
        d = (tm[1] - tm[0]) * L / tot
        out.append((t, t + d, p))
        t += d
    return out


_cap_cache = {}


def caption_img(text, big):
    key = (text, big, G["OW"])
    if key in _cap_cache:
        return _cap_cache[key]
    OW = G["OW"]
    size = int((52 if big else 44) * G["TS"]) if G["vertical"] else int((46 if big else 40) * G["TS"])
    f = font(size)
    lines = mr.wrap_text(f, text, OW - 110)
    lh = int(size * 1.26)
    im = Image.new("RGBA", (OW, lh * len(lines) + 24), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    y = 8
    for l in lines:
        d.text((OW / 2, y + lh / 2), l, font=f, fill=(255, 226, 110, 255) if big else (255, 255, 255, 255), anchor="mm",
               stroke_width=7, stroke_fill=(10, 14, 28, 255))
        y += lh
    _cap_cache[key] = im
    return im


def card_img(big, small):
    key = ("card", big, small, G["OW"])
    if key in _cap_cache:
        return _cap_cache[key]
    OW = G["OW"]
    fb = font(int((66 if G["vertical"] else 58) * G["TS"]))
    fs = font(int((34 if G["vertical"] else 30) * G["TS"]))
    bl = mr.wrap_text(fb, big, OW - 150)
    lh = int(fb.size * 1.22)
    sl = mr.wrap_text(fs, small, OW - 150) if small else []
    sh = int(fs.size * 1.3)
    h = lh * len(bl) + sh * len(sl) + 70
    im = Image.new("RGBA", (OW - 60, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, OW - 61, h - 1], radius=30, fill=(8, 12, 30, 215), outline=(255, 214, 90, 255), width=4)
    y = 30
    for l in bl:
        d.text(((OW - 60) / 2, y + lh / 2), l, font=fb, fill=(255, 255, 255, 255), anchor="mm")
        y += lh
    y += 4
    for l in sl:
        d.text(((OW - 60) / 2, y + sh / 2), l, font=fs, fill=(255, 214, 90, 255), anchor="mm")
        y += sh
    _cap_cache[key] = im
    return im


def title_img(title):
    OW = G["OW"]
    im = Image.new("RGBA", (OW, 380), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.text((OW / 2, 30), "PLOT TWIST LAB", font=font(30), fill=(255, 214, 90, 255), anchor="mm", stroke_width=5, stroke_fill=(10, 14, 28, 255))
    f = font(58 if G["vertical"] else 50)
    y = 80
    for l in mr.wrap_text(f, title.upper(), OW - 90):
        d.text((OW / 2, y + 34), l, font=f, fill=(255, 255, 255, 255), anchor="mm", stroke_width=8, stroke_fill=(10, 14, 28, 255))
        y += 74
    return im


def paste_alpha(base, sprite, x, y, alpha=1.0):
    if alpha < 1.0:
        sprite = sprite.copy()
        a = sprite.getchannel("A").point(lambda p: int(p * alpha))
        sprite.putalpha(a)
    base.alpha_composite(sprite, (int(x), int(y)))


def render(f):
    t = f / FPS
    sc, tr, cam = G["scene"], G["track"], G["cam"]
    OW, OH = G["OW"], G["OH"]
    ev = G["ev"]
    hero = tr.hero
    ring = 1.0 if (G["bus_t"] is not None and G["bus_t"][0] <= t <= G["bus_t"][1]) else 0.0
    img = sc.render(cam.at(t), f, t, hero=hero, ring_t=ring)
    arr = np.asarray(img, dtype=np.float32)
    # colour grade: golden hour creeps in, a shock desaturation at the stop, vignette
    prog = min(max(t / G["total"], 0.0), 1.0)
    gold = 0.55 * ease((prog - 0.15) / 0.85)
    arr = arr * np.array([1.0 + 0.04 * gold, 1.0 - 0.07 * gold, 1.0 - 0.30 * gold], np.float32)
    if "stop" in ev:
        dt = t - ev["stop"]
        if 0 <= dt < 2.2:
            gray = arr.mean(axis=2, keepdims=True)
            k = 0.65 * math.exp(-dt / 0.9)
            arr = arr * (1 - k) + gray * k
        if "twist" in ev and ev["twist"] <= t < ev["twist"] + 3.0:
            k = 0.25 * math.exp(-(t - ev["twist"]) / 1.2)
            arr = arr * (1 + k)
    arr = arr * G["vig"]
    if "stop" in ev and 0 <= t - ev["stop"] < 0.3:
        a = 0.6 * (1 - (t - ev["stop"]) / 0.3)
        arr = arr * (1 - a) + 255 * a
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).convert("RGBA")
    ov = Image.new("RGBA", (OW, OH), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    vert = G["vertical"]
    # title card
    if t < 3.6:
        a = min(t / 0.4, 1.0) * min((3.6 - t) / 0.6, 1.0)
        paste_alpha(ov, G["title"], 0, int(OH * (0.14 if vert else 0.10)), a)
    # HUD
    if t > 0.5:
        hx, hy = 24, int(OH * 0.035)
        d.rounded_rectangle([hx, hy, hx + 330, hy + 92], radius=18, fill=(8, 12, 30, 175))
        pulse = 0.6 + 0.4 * math.sin(t * 6)
        d.ellipse([hx + 16, hy + 14, hx + 34, hy + 32], fill=(255, int(60 * pulse), int(60 * pulse), 255))
        d.text((hx + 46, hy + 24), "LIVE SIMULATION", font=font(22), fill=(255, 255, 255, 255), anchor="lm")
        mv_, st_ = tr.counts(f)
        d.text((hx + 16, hy + 64), f"MOVING {mv_}", font=font(21), fill=(120, 230, 140, 255), anchor="lm")
        d.text((hx + 176, hy + 64), f"STOPPED {st_}", font=font(21), fill=(255, 130, 110, 255), anchor="lm")
    # card
    for ci, (c0, c1, big, small) in enumerate(G["cards"]):
        if c0 <= t <= c1 + 1.5:
            a = min((t - c0) / 0.35, 1.0) * min((c1 + 1.5 - t) / 0.5, 1.0)
            im = card_img(big, small)
            paste_alpha(ov, im, 30, int(OH * (0.36 if vert else 0.30) + (1 - a) * 24), a)
    # caption
    for (p0, p1, text, big) in G["pages"]:
        if p0 <= t < p1 + 0.08:
            im = caption_img(text, big)
            paste_alpha(ov, im, 0, int(OH * (0.725 if vert else 0.76)))
            break
    # disclaimer and channel
    d.text((OW / 2, OH - 34), "Illustrative simulation. Not real data.", font=font(21), fill=(255, 255, 255, 170), anchor="mm",
           stroke_width=3, stroke_fill=(10, 14, 28, 150))
    if G["chan"]:
        d.text((OW - 22, OH - 70), G["chan"][:36], font=font(22), fill=(255, 255, 255, 215), anchor="rm", stroke_width=4, stroke_fill=(10, 14, 28, 255))
    out = Image.alpha_composite(img, ov).convert("RGB")
    return out.tobytes()


def make_vignette(W, H):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
    return (1.0 - 0.28 * np.clip(r - 0.55, 0, 1) ** 1.5)[..., None].astype(np.float32)


def write_wav(path, pcm):
    mr.write_wav(path, pcm)


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description="Plot Twist Lab: animated simulation stories.")
    ap.add_argument("--topic", default="What If Every Car in Lagos Suddenly Stopped Moving?")
    ap.add_argument("--script-file", default="")
    ap.add_argument("--config", default="", help="JSON from the app: draft_text, rate, music, scenario")
    ap.add_argument("--voice", default="auto")
    ap.add_argument("--rate", default="+4%")
    ap.add_argument("--music", default="yes")
    ap.add_argument("--channel", default="")
    ap.add_argument("--lead", type=float, default=1.0)
    ap.add_argument("--gap", type=float, default=0.42)
    ap.add_argument("--tail", type=float, default=2.2)
    ap.add_argument("--out", default="out")
    ap.add_argument("--work", default="work")
    ap.add_argument("--offline-test", action="store_true")
    ap.add_argument("--only-frames", default="", help="testing: comma-separated frame numbers to save as PNG, then stop")
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--format", default="vertical")
    ap.add_argument("--text-size", default="normal")
    ap.add_argument("--minutes", type=float, default=2.5)
    a = ap.parse_args()
    cfg = json.loads(a.config) if a.config.strip() else {}
    for k in ("rate", "music"):
        if cfg.get(k):
            setattr(a, k, str(cfg[k]))
    title = (a.topic or "Plot Twist Lab").strip()
    vertical = str(a.format).lower() != "horizontal"
    OW, OH = (720, 1280) if vertical else (1280, 720)
    out, work = Path(a.out), Path(a.work)
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    script = mv.unpack_text(cfg.get("draft_text") or "") or cfg.get("script") or \
        (Path(a.script_file).read_text(encoding="utf-8") if a.script_file else "")
    if cfg.get("draft_only"):
        (out / "draft.txt").write_text(write_script(title, a.offline_test, min(max(a.minutes, 1.5), 4.0)), encoding="utf-8")
        log("Script draft written. No video made.")
        return
    if not script.strip():
        script = write_script(title, a.offline_test, min(max(a.minutes, 1.5), 4.0))
    lines = parse_script(script)
    log(f"{len(lines)} script lines")
    a.lead = max(a.lead, 1.0)
    pcm, timing, total = mr.build_audio(lines, a, work)
    log(f"Narration ready: {total:.1f} s")
    ev = plan(lines, timing, total)
    log("Events: " + ", ".join(f"{k}={v:.1f}" if not isinstance(v, list) else f"{k}={v[0]:.1f}.." for k, v in ev.items()))
    frames = int(total * FPS) + 1
    log("Running the traffic simulation")
    sim = tt.Sim(FPS)
    track = sim.run(frames, t_stop=ev.get("stop"), t_amb=ev.get("amb"), bike_times=ev.get("bikes", ()))
    track.pick_hero(int(ev["bus"] * FPS))
    peds = tt.Peds(track, ev["people"]) if "people" in ev else tt.Peds(track, total + 100)
    log(f"Simulation ready: {len(track.info)} vehicles, {len(peds.items)} people")

    mixed = pcm.astype(np.float32) / 32768.0 * 0.95
    sfx = make_sfx(total, ev, timing, lines, music=a.music.lower() not in ("no", "0", "false", "off"))
    n = min(len(mixed), len(sfx))
    mixed[:n] += sfx[:n]
    peak = float(np.max(np.abs(mixed))) or 1.0
    if peak > 0.97:
        mixed *= 0.97 / peak
    wav = work / "audio.wav"
    write_wav(wav, (mixed * 32767).astype(np.int16))

    vwm = 1.0 if vertical else 1.7
    SS = 2
    G.update(scene=tt.Scene(track, peds, FPS, OW, OH, SS), track=track, ev=ev, total=total, OW=OW, OH=OH, vertical=vertical,
             TS={"normal": 1.0, "large": 1.2, "xlarge": 1.4, "small": 0.85}.get(str(a.text_size), 1.0),
             vig=make_vignette(OW, OH), chan=a.channel.strip(), title=None)
    G["cam"] = Camera(lines, timing, ev, track, vwm)
    G["scene"].ferry_t0 = ev.get("lagoon", 0.0)
    G["title"] = title_img(title)
    per = 5 if vertical else 8
    pages = []
    cards = []
    for i, ln in enumerate(lines):
        for (p0, p1, txt) in pages_for(ln, timing[i], per):
            pages.append((p0, p1, txt, ln["message"]))
        if ln["card"]:
            cards.append((timing[i][0] + 0.6, timing[i][1], ln["card"][0], ln["card"][1]))
    G["pages"], G["cards"] = pages, cards
    bi, bt = first(lines, timing, "bus")
    G["bus_t"] = (bt[0] + 0.3, bt[1]) if bt else None

    if a.only_frames:
        for fi in [int(x) for x in a.only_frames.split(",")]:
            raw = render(min(fi, frames - 1))
            Image.frombytes("RGB", (OW, OH), raw).save(work / f"frame_{fi:05d}.png")
            log(f"saved frame {fi}")
        return

    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{OW}x{OH}", "-r", str(FPS),
                            "-i", "-", "-i", str(wav), "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-maxrate", "1800k",
                            "-bufsize", "3600k", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "112k", "-shortest",
                            "-movflags", "+faststart", str(out / "video.mp4")], stdin=subprocess.PIPE)
    workers = a.workers or max(1, os.cpu_count() or 1)
    t0 = time.time()
    log(f"Rendering {frames} frames with {workers} worker(s)")
    with mp.get_context("fork").Pool(workers) as pool:
        for i, raw in enumerate(pool.imap(render, range(frames), chunksize=6)):
            enc.stdin.write(raw)
            if i % 240 == 0:
                log(f"  frame {i}/{frames} ({time.time() - t0:.0f}s)")
    enc.stdin.close()
    if enc.wait() != 0:
        sys.exit("ffmpeg failed to encode the video")
    cfgd = cfg
    if cfgd.get("speaker_photo") or str(cfgd.get("subscribe_button", "")).lower() in ("yes", "true", "1", "on"):
        try:
            mv.set_format(vertical, "normal")
            fonts = Path(__file__).resolve().parent / "fonts"
            fonts.mkdir(exist_ok=True)
            mv.overlay_whole_video(out / "video.mp4", work, cfgd.get("speaker_photo"), cfgd.get("subscribe_button", "no"), "Montserrat", str(fonts))
        except Exception as e:
            log(f"Could not add the speaker picture / subscribe button: {e}")
    twist_t = ev.get("twist", total * 0.7)
    Image.frombytes("RGB", (OW, OH), render(min(int((ev.get("stop", 6) + 9) * FPS), frames - 1))).save(out / "thumbnail.jpg", quality=88)
    with open(out / "captions.srt", "w", encoding="utf-8") as fh:
        for i, ln in enumerate(lines, 1):
            fh.write(f"{i}\n{mr.srt_time(timing[i - 1][0])} --> {mr.srt_time(timing[i - 1][1])}\n{ln['spoken']}\n\n")
    story = " ".join(l["spoken"] for l in lines)
    (out / "youtube.txt").write_text(f"TITLE: {title}\n\nDESCRIPTION:\nAn illustrative simulation (not real data).\n\n{story}\n\n#shorts #whatif #simulation #plottwist\n", encoding="utf-8")
    size = (out / "video.mp4").stat().st_size / 1e6
    (out / "summary.json").write_text(json.dumps({"title_es": title, "title_en": title, "format": "vertical" if vertical else "horizontal",
                                                  "minutes": round(total / 60, 1), "size_mb": round(size, 1),
                                                  "requested_minutes": round(total / 60, 1), "problem": ""}, indent=2), encoding="utf-8")
    log(f"Done: {out / 'video.mp4'} - {total:.0f} s, {size:.1f} MB (took {(time.time() - t0) / 60:.1f} min)")


if __name__ == "__main__":
    main()
