#!/usr/bin/env python3
"""Robot story videos with several settings (night rooftop, road, workshop, mountain, storm, summit, stadium, city, classroom).

Two cartoon robots, Red and Blue, act out the story while a voice tells it. A robot's mouth opens and closes with the
sound of its own voice. Everything is drawn by code and every voice is a free Edge voice.

Script: one row per line,   [scene pose] Speaker: spoken text || English subtitle
   scenes: night road workshop mountain storm summit stadium city classroom (stays the same until you change it)
   poses : idle talk sad think shrug walk tired tinker fail success climb slip down getup reach cheer look point
   speaker: N (narrator, optional) R (Red) B (Blue). Red and Blue open their mouths when they speak.
The spoken text can be any language the voices cover (Spanish by default); the subtitles are the English part.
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
import story_scenes as ss  # noqa: E402
from make_video import log  # noqa: E402

FPS = 24
SR = mr.SR
POSES = {"idle", "talk", "sad", "think", "shrug", "walk", "tired", "tinker", "fail", "success", "climb", "slip", "down", "getup",
         "reach", "cheer", "look", "point"}
SCROLL = {"walk": 130.0, "tired": 70.0}
G = {}


def sm(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def lerp(a, b, k):
    return a + (b - a) * k


# ------------------------------------------------------------------ script

# words that tell which setting fits a line (English and Spanish); used only when the script has no scene tags at all
SCENE_WORDS = {
    "stadium": "football soccer stadium match goal goals trophy trophies league cup champions fans fan club united team players player coach referee"
               " fútbol futbol estadio partido gol goles copa campeón campeones aficionados equipo jugador entrenador",
    "church": "god lord jesus pray prayer faith church bible blessing blessed amen spirit holy heaven worship"
              " dios señor jesús jesus oración oracion fe iglesia biblia bendición bendicion espíritu espiritu cielo",
    "home": "family mother father mom dad home house wife husband children child kids parents brother sister love dinner"
            " familia madre padre mamá mama papá papa hogar casa esposa esposo hijos hijo hermano hermana cena",
    "office": "work job boss career business company money income salary customers sales manager office meeting invest"
              " trabajo jefe carrera negocio empresa dinero ingresos salario clientes ventas oficina reunión reunion invertir",
    "hospital": "sick illness hospital doctor pain cancer healing heal health hurt recovery grief loss died death funeral"
                " enfermo enfermedad hospital doctor dolor cáncer cancer sanar salud herida recuperación recuperacion pérdida perdida muerte",
    "classroom": "learn lesson school study student teacher class exam knowledge skill practice education read book"
                 " aprender lección leccion escuela estudiar estudiante maestro clase examen conocimiento habilidad práctica practica libro",
    "beach": "rest calm peace beach sea ocean wave vacation relax holiday sunrise fresh start new beginning"
             " descanso calma paz playa mar océano oceano ola vacaciones relajar amanecer nuevo comienzo",
    "workshop": "build create invent fix repair tool machine project design make"
                " construir crear inventar arreglar herramienta máquina maquina proyecto diseñar hacer",
    "storm": "storm crisis fear darkness struggle failure fail problem hard difficult trouble danger"
             " tormenta crisis miedo oscuridad lucha fracaso problema difícil dificil peligro",
    "mountain": "climb mountain challenge steps journey goal persist keep going never give up"
                " escalar montaña montana reto pasos viaje meta persistir seguir nunca rendirse",
    "summit": "victory win winner success achieve achieved dream comeback champion top peak celebrate"
              " victoria ganar éxito exito logro sueño sueno cumbre celebrar",
    "city": "city street people crowd traffic town world everyone"
            " ciudad calle gente multitud tráfico trafico mundo todos",
    "road": "road path walk way direction travel future"
            " camino sendero caminar dirección direccion viaje futuro",
    "night": "night dark alone think quiet reflect tonight sleep midnight"
             " noche oscuro solo pensar silencio reflexionar dormir medianoche",
}
_SCENE_INDEX = {}
for _sc, _ws in SCENE_WORDS.items():
    for _w in _ws.split():
        _SCENE_INDEX.setdefault(_w, []).append(_sc)


def auto_scene(text):
    """Best-fitting setting for a line, or None when nothing in it points to one."""
    score = {}
    for w in re.findall(r"[\wáéíóúüñ']+", (text or "").lower()):
        for sc in _SCENE_INDEX.get(w, ()):
            score[sc] = score.get(sc, 0) + 1
    if not score:
        return None
    best = max(score.values())
    for sc in SCENE_WORDS:            # ties go to the more specific setting listed first
        if score.get(sc) == best:
            return sc


SHOWS = []      # picture cards for podcast-style videos, filled by parse_script
BOARDS = []     # topic boards (headline + bullet points) for podcast-style videos


def parse_board(s):
    """'BOARD: Headline | bullet | bullet | bullet'   or   'BOARD: none'."""
    body = s.split(":", 1)[1].strip()
    if body.lower() in ("none", "off", "-", ""):
        return None
    parts = [x.strip() for x in body.split("|") if x.strip()]
    return dict(title=parts[0], bullets=parts[1:6])


def parse_show(s):
    """'SHOW: 3.jpg | Title | caption'  (picture file, title and caption are all optional)   or   'SHOW: none'."""
    body = s.split(":", 1)[1].strip()
    if body.lower() in ("none", "off", "-", ""):
        return None
    parts = [x.strip() for x in body.split("|")]
    parts += [""] * (3 - len(parts))
    img = "" if parts[0] in ("-", "none") else parts[0]
    return dict(img=img, title=parts[1], caption=parts[2])


def parse_script(text):
    SHOWS.clear()
    BOARDS.clear()
    cur_show = None
    cur_board = None
    lines, scene, pose = [], "night", "idle"
    auto = not any(tg in ss.NAMES for raw in text.splitlines() for m0 in [re.match(r"^\s*\[([^\]]*)\]", raw)] if m0
                   for tg in m0.group(1).lower().split())
    for raw in text.splitlines():
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        if s.upper().startswith("BOARD:"):
            bd = parse_board(s)
            if bd is None:
                cur_board = None
            else:
                BOARDS.append(bd)
                cur_board = len(BOARDS) - 1
            continue
        if s.upper().startswith("SHOW:"):
            sh = parse_show(s)
            if sh is None:
                cur_show = None
            else:
                SHOWS.append(sh)
                cur_show = len(SHOWS) - 1
            continue
        tags = []
        m = re.match(r"^\[([^\]]*)\]\s*(.*)$", s)
        if m:
            tags = m.group(1).lower().split()
            s = m.group(2)
        who = "N"
        m = re.match(r"^([NRB]):\s*(.*)$", s)
        if m:
            who, s = m.group(1), m.group(2)
        if "||" in s:
            spoken, sub = [x.strip() for x in s.split("||", 1)]
        else:
            spoken, sub = s.strip(), ""
        new_pose = None
        for tg in tags:
            if tg in ss.NAMES:
                scene = tg
            elif tg in POSES:
                new_pose = tg
        pose = new_pose or ("talk" if who != "N" else "idle")
        if auto and spoken:               # no scene tags anywhere: let the words choose the setting
            scene = auto_scene(spoken + " " + sub) or scene
        if spoken:
            lines.append(dict(scene=scene, pose=pose, who=who, spoken=spoken, sub=sub, show=cur_show, board=cur_board))
    if not lines:
        sys.exit("The script is empty.")
    return lines


# ------------------------------------------------------------------ voices
def voices(a):
    lang = a.language
    nar = mv.pick_voice(a.voice, lang)
    alt = {"es": ("jorge", "elvira"), "en": ("guy", "aria")}.get(lang)
    if alt is None:
        # other languages: use different voices of that language when the app has several
        cands = [k for k, v in mv.VOICES.items() if v.lower().startswith(lang + "-")]
        rest = [k for k in cands if mv.VOICES[k] != nar]
        # the app lists women first and men last, so Red takes the last (a man) and Blue the first
        alt = (rest[-1], rest[0]) if rest else ("auto", "auto")
    red = mv.pick_voice(alt[0], lang)
    blue = mv.pick_voice(alt[1], lang)
    return {"N": nar, "R": red, "B": blue}


def build_audio(lines, a, work):
    d = work / "tts"
    d.mkdir(parents=True, exist_ok=True)
    vc = voices(a)
    log(f"Voices: narrator {vc['N']}, Red {vc['R']}, Blue {vc['B']}")
    base = [d / f"l{i:02d}" for i in range(len(lines))]
    if a.offline_test:
        for i, ln in enumerate(lines):
            n = len(ln["spoken"].split())
            mv.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency={140 + 40 * (i % 3)}:sample_rate={SR}", "-af",
                    "tremolo=f=5:d=0.9,volume=0.2", "-t", f"{max(1.2, n / 2.5):.2f}", "-sample_fmt", "s16", "-ac", "1", str(base[i].with_suffix(".wav"))])
    else:
        async def go():
            sem = asyncio.Semaphore(4)
            await asyncio.gather(*[mv._tts_one(ln["spoken"], vc[ln["who"]], a.rate, base[i].with_suffix(".mp3"), sem)
                                   for i, ln in enumerate(lines)])
        asyncio.run(go())
        for i in range(len(lines)):
            mv.mp3_to_pcm(base[i].with_suffix(".mp3"), base[i].with_suffix(".wav"))
    t = a.lead
    out = np.zeros(int((a.lead + 4) * SR), dtype=np.int16)
    timing, pcms = [], []
    for i, ln in enumerate(lines):
        pcm = mr.trim(mr.read_wav(base[i].with_suffix(".wav")))
        s = int(t * SR)
        need = s + len(pcm) + SR * 3
        if need > len(out):
            out = np.concatenate([out, np.zeros(need - len(out), dtype=np.int16)])
        out[s:s + len(pcm)] = pcm
        dur = len(pcm) / SR
        timing.append((t, t + dur))
        pcms.append(pcm)
        nxt = lines[i + 1] if i + 1 < len(lines) else None
        gap = a.gap + (0.35 if nxt and nxt["scene"] != ln["scene"] else 0.0)
        t += dur + gap
    total = timing[-1][1] + a.tail
    out = out[:int(total * SR)]
    if len(out) < int(total * SR):
        out = np.concatenate([out, np.zeros(int(total * SR) - len(out), dtype=np.int16)])
    return out, timing, pcms, total


def mouth_curves(lines, timing, pcms, total):
    """Per-frame mouth opening (0..1) for Red and Blue, from the loudness of their own voice."""
    n = int(total * FPS) + 2
    cur = {"R": np.zeros(n, np.float32), "B": np.zeros(n, np.float32)}
    for ln, (t0, t1), pcm in zip(lines, timing, pcms):
        if ln["who"] not in cur or len(pcm) < 10:
            continue
        x = pcm.astype(np.float32) / 32768.0
        hop = SR / FPS
        k = int(len(x) / hop) + 1
        env = np.array([np.sqrt(np.mean(x[int(i * hop):int((i + 1) * hop + hop * 0.5)] ** 2) + 1e-9) if int(i * hop) < len(x) else 0.0 for i in range(k)], np.float32)
        env = np.nan_to_num(env)
        ref = np.percentile(env, 88) + 1e-6
        m = np.clip(env / ref, 0, 1.0) ** 0.8
        m[env < ref * 0.12] = 0.0
        m = np.convolve(m, [0.25, 0.5, 0.25], mode="same")
        f0 = int(round(t0 * FPS))
        cur[ln["who"]][f0:f0 + len(m)] = m[:max(0, n - f0)][:len(cur[ln["who"]][f0:f0 + len(m)])]
    return cur


# ------------------------------------------------------------------ acting
def act(pose, who, lt, p, t, name, speaking):
    """Pose of one robot. who: 'R' or 'B'. lt: seconds into the line, p: 0..1 through it, t: video time."""
    a = dict(lean=0.0, sy=1.0, hop=0.0, aL=12.0, aR=12.0, look=0.0, eyes="n", dx=0.0)
    sway = math.sin(t * 1.6 + (0 if who == "R" else 1.9)) * 2.0
    a["hop"] = sway
    a["look"] = 0.7 if who == "R" else -0.7
    if speaking:
        a["aR" if who == "B" else "aL"] = 28 + 24 * math.sin(t * 5.3)
        a["hop"] -= 3 * abs(math.sin(t * 5.4))
    hero = who == "R"
    if pose == "sad":
        if hero:
            a.update(lean=26, sy=0.94, eyes="sad", aL=6, aR=6, look=0.0)
        else:
            a.update(lean=-8, eyes="n", aR=70 + 6 * math.sin(t * 2), look=0.8)
    elif pose == "think":
        if hero:
            a.update(eyes="think", aR=125 + 8 * math.sin(t * 1.4), lean=6)
        else:
            a.update(look=0.9)
    elif pose == "shrug":
        a.update(aL=58 + 10 * math.sin(t * 3), aR=58 + 10 * math.sin(t * 3), sy=0.98, hop=a["hop"] + 3 * abs(math.sin(t * 3)))
    elif pose in ("walk", "tired"):
        tired = pose == "tired"
        sp = 3.6 if tired else 5.4
        sw = math.sin(t * sp)
        a.update(hop=-abs(math.sin(t * sp)) * (6 if tired else 10), aL=12 + 28 * sw, aR=12 - 28 * sw,
                 lean=(20 if tired and hero else 6), look=0.0, eyes="sad" if (tired and hero) else "n", sy=0.97 if tired and hero else 1.0)
    elif pose == "tinker":
        if hero:
            a.update(aL=70 + 40 * math.sin(t * 9), aR=60 + 40 * math.sin(t * 9 + 2), lean=10, look=0.0, eyes="determined")
        else:
            a.update(look=0.9, aR=40)
    elif pose == "fail":
        k = sm(lt / 0.25)
        if hero:
            a.update(sy=1 - 0.08 * k, hop=a["hop"] + 5 * math.sin(t * 40) * (1 - sm((lt - 0.6) / 0.8)), aL=120 * k + 12, aR=120 * k + 12,
                     eyes="wide", lean=-6)
        else:
            a.update(eyes="wide", aL=100 * k + 12, aR=100 * k + 12, lean=-10)
    elif pose == "success":
        k = sm(lt / 0.4)
        a.update(aL=12 + 150 * k, aR=12 + 150 * k, hop=-abs(math.sin(t * 6)) * 22 * k, eyes="happy")
    elif pose == "climb":
        sw = math.sin(t * 4.6)
        a.update(aL=95 + 55 * sw, aR=95 - 55 * sw, hop=-abs(math.sin(t * 4.6)) * 7, lean=-10 if hero else -10, eyes="determined" if hero else "n", look=0.0)
    elif pose == "slip":
        k = sm(lt / 1.1)
        if hero:
            a.update(lean=-30 * sm(lt / 0.35) + 118 * sm((lt - 0.35) / 0.8), sy=1 - 0.45 * k, aL=150 * (1 - k) + 40, aR=150 * (1 - k) + 40, eyes="wide")
        else:
            a.update(eyes="wide", aL=120, aR=120, lean=-12)
    elif pose == "down":
        if hero:
            a.update(lean=118, sy=0.55, eyes="sad", aL=30, aR=30, look=0.0)
        else:
            a.update(sy=0.84, lean=-14, aR=88 + 6 * math.sin(t * 2), eyes="n", look=0.9)
    elif pose == "getup":
        k = sm(p * 1.15)
        if hero:
            a.update(lean=118 * (1 - k), sy=0.55 + 0.45 * k, eyes="determined", aL=60, aR=60)
        else:
            a.update(sy=0.84 + 0.16 * k, aR=88, eyes="happy" if k > 0.8 else "n", lean=-12 * (1 - k))
    elif pose == "reach":
        if hero:
            a.update(lean=14, look=-0.8, eyes="sad", aR=70)
        else:
            a.update(aR=92 + 6 * math.sin(t * 2.5), lean=-14)
    elif pose == "cheer":
        a.update(aL=12 + 148 * sm(lt / 0.4), aR=12 + 148 * sm(lt / 0.4), hop=-abs(math.sin(t * 5 + (0 if hero else 1))) * 20, eyes="happy", look=0.0)
    elif pose == "look":
        a.update(look=0.9 if hero else 0.9, aR=10, eyes="n")
    elif pose == "point":
        if hero:
            a.update(aR=105 + 6 * math.sin(t * 2), look=0.9, eyes="determined")
        else:
            a.update(look=0.9)
    elif pose == "talk":
        pass
    # standing next to somebody who is sad / fallen: gentler eyes
    return a


def blend(a, b, k):
    out = {}
    for key in a:
        if isinstance(a[key], str):
            out[key] = b[key] if k > 0.35 else a[key]
        else:
            out[key] = lerp(a[key], b[key], k)
    return out


def layout(scene, who, name, rx, t, pose=""):
    """x position (design canvas) of a robot; the mountain uses the climbing progress rx."""
    if name == "mountain" or name == "storm":
        near = pose in ("reach", "getup", "down", "slip")
        return rx if who == "R" else rx - (120 if near else 240)
    pos = {"night": (700, 1040), "road": (800, 1060), "workshop": (880, 1190), "summit": (700, 1010),
           "stadium": (760, 1060), "city": (800, 1080), "classroom": (860, 1160),
           "home": (840, 1140), "church": (780, 1080), "office": (780, 1080), "beach": (800, 1100), "hospital": (700, 1000), "podcast": ((470, 1010) if ss.COMPACT else (330, 640))}[name]
    return pos[0] if who == "R" else pos[1]


# ------------------------------------------------------------------ plan: per frame states
def plan(lines, timing, total):
    n = int(total * FPS) + 2
    starts = [a for a, b in timing]
    ends = [b for a, b in timing]
    states = []
    scroll = 0.0
    rx = 380.0
    prev_scene = None
    scene_t0 = 0.0
    scene_u = []
    # scene intervals for the progress value u (used by the sunrise)
    spans = {}
    for i, ln in enumerate(lines):
        sc = ln["scene"]
        s0 = starts[i]
        j = i
        while j + 1 < len(lines) and lines[j + 1]["scene"] == sc:
            j += 1
        spans.setdefault(i, (s0, ends[j] + 0.4))
    run_start = {}
    for i, ln in enumerate(lines):
        if i == 0 or lines[i - 1]["scene"] != ln["scene"]:
            run_start[i] = i
        else:
            run_start[i] = run_start[i - 1]
    bulb_t = None
    for i, ln in enumerate(lines):
        if ln["scene"] == "workshop" and ln["pose"] == "success" and bulb_t is None:
            bulb_t = starts[i] + 0.2
    dt = 1.0 / FPS
    for f in range(n):
        t = f * dt
        li = 0
        for k in range(len(lines)):
            if t >= starts[k] - 0.2:
                li = k
        ln = lines[li]
        lt = max(0.0, t - starts[li])
        dur = max(ends[li] - starts[li], 0.5)
        p = min(lt / dur, 1.0)
        name = ln["scene"]
        if name != prev_scene:
            prev_scene = name
            rx = 380.0
            scene_t0 = t
        pose = ln["pose"]
        scroll += SCROLL.get(pose, 0.0) * dt if t >= starts[0] - 0.2 else 0.0
        if name in ("mountain", "storm") and pose == "climb":
            rx = min(rx + 52.0 * dt, 1480.0)
        elif name in ("mountain", "storm") and pose == "getup":
            rx = min(rx + 14.0 * dt, 1480.0)
        # who is talking now
        speaking = ln["who"] if (starts[li] - 0.05 <= t <= ends[li] + 0.1) else None
        cur = {}
        for who in ("R", "B"):
            cur[who] = act(pose, who, lt, p, t, name, speaking == who)
        # smooth change from the previous line's pose
        if li > 0:
            pl = lines[li - 1]
            pv = {w: act(pl["pose"], w, ends[li - 1] - starts[li - 1], 1.0, t, pl["scene"], False) for w in ("R", "B")}
            k = sm(lt / 0.5)
            for w in ("R", "B"):
                cur[w] = blend(pv[w], cur[w], k)
        sc_obj = ss.build(name)
        st = {}
        for w in ("R", "B"):
            x = layout(name, w, name, rx, t, pose)
            st[w] = dict(cur[w])
            st[w]["x"] = x
        # blend positions after a scene change
        if li > 0 and lines[li - 1]["scene"] != name:
            k = sm(lt / 0.6)
            oldn = lines[li - 1]["scene"]
            for w in ("R", "B"):
                st[w]["x"] = lerp(layout(oldn, w, oldn, 1300.0, t), st[w]["x"], k)
        u0, u1 = spans[run_start[li]] if run_start[li] in spans else (0, total)
        u = min(max((t - u0) / max(u1 - u0, 1.0), 0.0), 1.0)
        trans = None
        if li > 0 and lines[li - 1]["scene"] != name and lt < 0.8:
            trans = (lines[li - 1]["scene"], 1.0 - sm(lt / 0.8))
        states.append(dict(t=t, li=li, lt=lt, scene=name, pose=pose, scroll=scroll, u=u, st=st, trans=trans, speaking=speaking,
                           bulb=(0.0 if bulb_t is None else sm((t - bulb_t) / 0.7) if name == "workshop" else 0.0)))
    return states


# ------------------------------------------------------------------ rendering
_fonts = {}
_subs = {}


def outsize():
    return (720, 1280) if G.get("vert") else (mr.OW, mr.OH)


def sub_img(text):
    vert = bool(G.get("vert"))
    key = (text, vert)
    if key in _subs:
        return _subs[key]
    W = 720 if vert else 1280
    limit = 640 if vert else 1080
    f = mr.get_font(int(40 * G["TS"]))
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if cur and f.getlength(trial) > limit:
            lines.append(cur)
            cur = w
        else:
            cur = trial
    lines.append(cur)
    lh = int(48 * G["TS"])
    im = Image.new("RGBA", (W, lh * len(lines) + 20), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    y = 8
    for ln in lines:
        d.text((W // 2, y + lh / 2), ln, font=f, fill=(255, 255, 255, 255), anchor="mm", stroke_width=6, stroke_fill=(10, 8, 18, 255))
        y += lh
    _subs[key] = im
    return im


def draw_world(S, fr):
    sc = ss.build(S["scene"])
    base = sc.draw(S["t"], S["scroll"], S["u"])
    if S["trans"]:
        old = ss.build(S["trans"][0]).draw(S["t"], S["scroll"], 1.0)
        base = base * (1 - S["trans"][1]) + old * S["trans"][1]
    fr[:] = base
    if S["scene"] == "workshop" and S["bulb"] > 0:
        b = S["bulb"]
        mr.glow(fr, 980, 690, 420, (1.0, 0.86, 0.5), 0.8 * b)
        mr.blob(fr, 980, 700, 20, 26, (1.0, 0.95, 0.7), emis=0.9 * b, gloss=0.3)
        mr.blob(fr, 980, 730, 12, 12, (0.4, 0.4, 0.45))


# ------------------------------------------------------------------ extra animation: particles, confetti, subtitle pop, camera drift
def ambient(im, S, f):
    """Soft moving particles that fit each scene, plus confetti when a robot cheers."""
    d = ImageDraw.Draw(im, "RGBA")
    t, sc = S["t"], S["scene"]
    Wd, Hd = im.size
    if sc in ("night", "summit"):                       # fireflies / golden sparkles
        gold = (255, 236, 140) if sc == "night" else (255, 214, 120)
        for i in range(16):
            r = np.random.RandomState(100 + i)
            x = (r.rand() * Wd + 26 * math.sin(t * 0.5 + i) + t * 6 * (r.rand() - 0.5)) % Wd
            y = (r.rand() * Hd * 0.55 + Hd * 0.3 + 22 * math.sin(t * 0.7 + i * 2)) % Hd
            a = int(60 + 190 * max(0, math.sin(t * 1.6 + i * 1.7)))
            d.ellipse([x - 8, y - 8, x + 8, y + 8], fill=gold + (a // 6,))
            d.ellipse([x - 3, y - 3, x + 3, y + 3], fill=gold + (a,))
    elif sc == "mountain":                              # drifting snow
        for i in range(60):
            r = np.random.RandomState(200 + i)
            x = (r.rand() * Wd + 30 * math.sin(t * 0.6 + i) + t * 14) % Wd
            y = (r.rand() * Hd + t * (30 + 40 * r.rand())) % Hd
            rr = 1.5 + 2.5 * r.rand()
            d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=(255, 255, 255, 190))
    elif sc in ("road", "city"):                        # pollen and leaves drifting past
        for i in range(22):
            r = np.random.RandomState(300 + i)
            x = (r.rand() * Wd - t * (40 + 50 * r.rand())) % Wd
            y = (r.rand() * Hd * 0.6 + Hd * 0.25 + 18 * math.sin(t * 1.1 + i)) % Hd
            col = (255, 244, 190, 170) if i % 2 == 0 else (150, 200, 110, 190)
            d.ellipse([x - 3, y - 2, x + 3, y + 2], fill=col)
    elif sc == "workshop":                              # sparks rising from the bench
        for i in range(18):
            r = np.random.RandomState(400 + i)
            k = (t * (0.35 + 0.3 * r.rand()) + r.rand()) % 1.0
            x = Wd * 0.62 + 120 * (r.rand() - 0.5) + 26 * math.sin(k * 9 + i)
            y = Hd * 0.72 - k * Hd * 0.4
            d.ellipse([x - 2.5, y - 2.5, x + 2.5, y + 2.5], fill=(255, 190, 90, int(220 * (1 - k))))
    elif sc == "classroom":                             # paper planes of light: slow floating specks
        for i in range(14):
            r = np.random.RandomState(500 + i)
            x = (r.rand() * Wd + t * 8) % Wd
            y = (r.rand() * Hd * 0.5 + 30 * math.sin(t * 0.5 + i)) % Hd
            d.ellipse([x - 2, y - 2, x + 2, y + 2], fill=(255, 255, 230, 120))
    if S["pose"] in ("cheer", "success") and S["lt"] > 0.1:   # confetti
        cols = [(255, 90, 100), (255, 210, 70), (90, 200, 255), (130, 235, 130), (255, 150, 230)]
        for i in range(70):
            r = np.random.RandomState(600 + i)
            k = (S["lt"] * (0.45 + 0.4 * r.rand()) + r.rand()) % 1.0
            x = r.rand() * Wd + 40 * math.sin(S["lt"] * 3 + i)
            y = -20 + k * (Hd + 40)
            w_, h_ = 9 * (0.4 + abs(math.cos(S["lt"] * 6 + i))), 14
            d.rectangle([x - w_ / 2, y - h_ / 2, x + w_ / 2, y + h_ / 2], fill=cols[i % 5] + (230,))


def breathe(im, t):
    """Very slow camera push and drift so the picture is never completely still."""
    w, h = im.size
    z = 1.03 + 0.022 * math.sin(t * 0.33)
    cw, ch = int(w / z), int(h / z)
    cx = w / 2 + 9 * math.sin(t * 0.21)
    x0 = int(min(max(cx - cw / 2, 0), w - cw))
    y0 = int((h - ch) / 2 + 4 * math.sin(t * 0.17))
    y0 = min(max(y0, 0), h - ch)
    return im.crop((x0, y0, x0 + cw, y0 + ch)).resize((w, h), Image.BILINEAR)


def pop_sub(sp, t, a, b):
    """Subtitle that pops in (grows and fades up) and fades out at the end of its line."""
    age = t - (a - 0.1)
    k = min(max(age / 0.26, 0.0), 1.0)
    e = 1 - (1 - k) ** 3
    out_k = min(1.0, max(0.0, (b + 0.35 - t) / 0.22))
    al = e * out_k
    s = 0.88 + 0.12 * e + 0.04 * math.sin(min(k, 1.0) * math.pi)
    w, h = sp.size
    nw, nh = max(1, int(w * s)), max(1, int(h * s))
    im2 = sp.resize((nw, nh), Image.BILINEAR) if (nw, nh) != (w, h) else sp.copy()
    if al < 0.999:
        alpha = im2.getchannel("A").point(lambda v: int(v * al))
        im2.putalpha(alpha)
    return im2, (w - nw) // 2, (h - nh) // 2


# ------------------------------------------------------------------ podcast picture panel
_cards = {}


def _wrap(text, font, limit):
    out, cur = [], ""
    for w in text.split():
        trial = (cur + " " + w).strip()
        if cur and font.getlength(trial) > limit:
            out.append(cur)
            cur = w
        else:
            cur = trial
    if cur:
        out.append(cur)
    return out


def load_show_images(folder):
    """Load the picture files named in the SHOW rows (a missing file just means a name card instead)."""
    base = Path(str(folder).replace("repo:", "")) if folder else None
    for sh in SHOWS:
        sh["pil"] = None
        if sh["img"] and base:
            p = base / sh["img"]
            if p.exists():
                try:
                    sh["pil"] = Image.open(p).convert("RGB")
                except Exception as e:
                    log(f"Could not open {p}: {e}")
            else:
                log(f"Picture not found: {p} (using a name card)")


def _card_static(i, w, h, bar):
    """Frame, caption bar and rounded corners of a card; the picture area is added per frame."""
    from PIL import ImageFilter
    sh = SHOWS[i]
    card = Image.new("RGBA", (w, h), (18, 22, 36, 255))
    d = ImageDraw.Draw(card)
    ph = h - bar
    if not sh.get("pil"):
        for yy in range(ph):                                   # name card: gradient + monogram or big number
            k = yy / max(1, ph - 1)
            d.line([0, yy, w, yy], fill=(int(40 + 30 * k), int(52 + 40 * k), int(110 + 60 * k), 255))
        title = sh["title"]
        stat = len(title) <= 14 and any(ch.isdigit() for ch in title)
        if stat:
            fs = int(ph * 0.42)
            f = mr.get_font(fs)
            while fs > 28 and f.getlength(title) > w * 0.88:
                fs -= 4
                f = mr.get_font(fs)
            d.text((w // 2, ph // 2), title, font=f, fill=(255, 214, 90, 255), anchor="mm", stroke_width=5, stroke_fill=(10, 12, 30, 255))
        else:
            ini = "".join(x[0] for x in title.split()[:2]).upper() or "?"
            r = int(ph * 0.30)
            d.ellipse([w // 2 - r, ph // 2 - r, w // 2 + r, ph // 2 + r], fill=(255, 255, 255, 40), outline=(255, 214, 90, 255), width=6)
            d.text((w // 2, ph // 2), ini, font=mr.get_font(int(r * 0.95)), fill=(255, 255, 255, 255), anchor="mm")
    d.rectangle([0, ph, w, h], fill=(14, 18, 32, 255))
    d.rectangle([0, ph, w, ph + 6], fill=(255, 196, 60, 255))
    tsz = int(bar * 0.30)
    tf = mr.get_font(tsz)
    while tsz > 20 and len(_wrap(sh["title"], tf, w - 40)) > 1:       # keep the name on one line when it can fit
        tsz -= 2
        tf = mr.get_font(tsz)
    cf = mr.get_font(int(bar * 0.19))
    tl = _wrap(sh["title"], tf, w - 40)[:2] if sh["title"] and (sh.get("pil") or not (len(sh["title"]) <= 14 and any(ch.isdigit() for ch in sh["title"]))) else []
    cl = _wrap(sh["caption"], cf, w - 40)[:2] if sh["caption"] else []
    if len(tl) == 1:
        cl = cl[:2]
    elif len(tl) >= 2:
        cl = cl[:1]
    y = ph + 14
    for ln in tl:
        d.text((20, y), ln, font=tf, fill=(255, 255, 255, 255))
        y += int(bar * 0.34)
    for ln in cl:
        d.text((20, y), ln, font=cf, fill=(255, 214, 120, 255))
        y += int(bar * 0.23)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], 26, fill=255)
    return card, mask


def draw_panel(im, S, geom=None):
    """Picture card for whoever/whatever is being talked about; pops in when the topic changes."""
    li = S["li"]
    lines = G["lines"]
    sid = lines[li].get("show")
    if sid is None or sid >= len(SHOWS):
        return im
    j = li
    while j > 0 and lines[j - 1].get("show") == sid:
        j -= 1
    age = S["t"] - G["timing"][j][0]
    vert = bool(G.get("vert"))
    w, h, bar = (640, 540, 150) if vert else (550, 470, 140)
    x0, y0 = ((40, 36) if vert else (690, 56))
    if geom:
        x0, y0, w, h, bar = geom
    key = (sid, vert, w, h)
    if key not in _cards:
        _cards[key] = _card_static(sid, w, h, bar)
    card0, mask = _cards[key]
    card = card0.copy()
    sh = SHOWS[sid]
    if sh.get("pil"):
        ph = h - bar
        src = sh["pil"]
        z = 1.0 + 0.07 * min(1.0, max(0.0, age) / 8.0)             # slow zoom on the picture
        sw, sh_ = src.size
        r = max(w / sw, ph / sh_) * z
        cw, ch = w / r, ph / r
        cx = sw / 2
        cy = min(max(sh_ * 0.40, ch / 2), sh_ - ch / 2)             # keep heads: bias the crop upward
        box = (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2)
        card.paste(src.resize((w, ph), Image.BILINEAR, box=box), (0, 0))
    k = min(1.0, max(0.0, age) / 0.35)
    e = 1 - (1 - k) ** 3
    sc = 0.86 + 0.14 * e
    nw, nh = int(w * sc), int(h * sc)
    card.putalpha(mask)
    card = card.resize((nw, nh), Image.BILINEAR)
    if e < 0.999:
        card.putalpha(card.getchannel("A").point(lambda v: int(v * e)))
    ox = x0 + (w - nw) // 2
    oy = y0 + (h - nh) // 2 + int((1 - e) * 26)
    shadow = Image.new("RGBA", (nw + 24, nh + 24), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([12, 18, nw + 12, nh + 18], 26, fill=(0, 0, 0, int(110 * e)))
    from PIL import ImageFilter
    shadow = shadow.filter(ImageFilter.GaussianBlur(9))
    base = im.convert("RGBA")
    base.alpha_composite(shadow, (max(0, ox - 12), max(0, oy - 12)))
    base.alpha_composite(card, (ox, oy))
    ImageDraw.Draw(base).rounded_rectangle([ox, oy, ox + nw - 1, oy + nh - 1], 26, outline=(255, 255, 255, int(235 * e)), width=4)
    return base.convert("RGB")


# ------------------------------------------------------------------ podcast topic board
_boards = {}
BOARD_BOX = (100, 18, 1080, 372)      # x, y, w, h of the big screen on the studio wall
CARD_BOX = (800, 46, 290, 318, 124)    # picture card inside the board: x, y, w, h, caption-bar height


def _board_static(i, has_card):
    from PIL import ImageFilter
    bx, by, bw, bh = BOARD_BOX
    bd = BOARDS[i]
    im = Image.new("RGBA", (bw + 60, bh + 60), (0, 0, 0, 0))
    glow = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(glow).rounded_rectangle([20, 20, bw + 40, bh + 40], 30, outline=(255, 70, 90, 255), width=14)
    im.alpha_composite(glow.filter(ImageFilter.GaussianBlur(14)))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([30, 30, bw + 30, bh + 30], 24, fill=(10, 12, 26, 255), outline=(255, 90, 100, 255), width=5)
    for yy in range(bh - 16):
        k = yy / (bh - 17)
        d.line([40, 38 + yy, bw + 20, 38 + yy], fill=(int(14 + 16 * k), int(22 + 14 * k), int(60 + 50 * k), 255))
    d.rectangle([40, 38, bw + 20, 44], fill=(255, 196, 60, 255))
    text_w = (CARD_BOX[0] - bx - 40) if has_card else (bw - 70)
    fs = 58
    f = mr.get_font(fs)
    lines = _wrap(bd["title"].upper(), f, text_w)
    while len(lines) > 2 and fs > 34:
        fs -= 4
        f = mr.get_font(fs)
        lines = _wrap(bd["title"].upper(), f, text_w)
    y = 64
    for k, ln in enumerate(lines[:3]):
        d.text((60, y), ln, font=f, fill=(255, 255, 255, 255) if k == 0 else (255, 206, 70, 255), stroke_width=2, stroke_fill=(0, 0, 0, 255))
        y += int(fs * 1.12)
    return im, y + 14, text_w


def draw_board(im, S):
    """Big wall screen with the topic headline and bullet points that tick in one by one."""
    if G.get("vert") or not BOARDS:
        return im, False
    li = S["li"]
    lines = G["lines"]
    bid = lines[li].get("board")
    if bid is None or bid >= len(BOARDS):
        return im, False
    j = li
    while j > 0 and lines[j - 1].get("board") == bid:
        j -= 1
    age = S["t"] - G["timing"][j][0]
    has_card = lines[li].get("show") is not None
    key = (bid, has_card)
    if key not in _boards:
        _boards[key] = _board_static(bid, has_card)
    base0, y_b, text_w = _boards[key]
    base = base0.copy()
    d = ImageDraw.Draw(base)
    bf = mr.get_font(30)
    y = y_b
    for n, b in enumerate(BOARDS[bid]["bullets"]):
        t0 = 0.7 + 0.6 * n
        k = min(1.0, max(0.0, (age - t0) / 0.3))
        if k <= 0:
            y += 58
            continue
        e = 1 - (1 - k) ** 3
        cx, cy = 74, y + 20
        r = int(15 * (0.6 + 0.4 * e))
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(60, 200, 110, int(255 * e)))
        d.line([cx - 7, cy, cx - 2, cy + 6, cx + 8, cy - 7], fill=(255, 255, 255, int(255 * e)), width=4)
        off = int((1 - e) * 36)
        txt = _wrap(b, bf, text_w - 70)[:1]
        d.text((104 + off, y + 3), txt[0] if txt else b, font=bf, fill=(255, 255, 255, int(255 * e)))
        y += 58
    bx, by, bw, bh = BOARD_BOX
    k = min(1.0, max(0.0, age) / 0.4)
    e = 1 - (1 - k) ** 3
    sc = 0.92 + 0.08 * e
    nw, nh = int(base.size[0] * sc), int(base.size[1] * sc)
    base = base.resize((nw, nh), Image.BILINEAR)
    if e < 0.999:
        base.putalpha(base.getchannel("A").point(lambda v: int(v * e)))
    ox = bx - 30 + (bw + 60 - nw) // 2
    oy = by - 30 + (bh + 60 - nh) // 2
    canvas = im.convert("RGBA")
    canvas.alpha_composite(base, (ox, oy))
    return canvas.convert("RGB"), True


def render(f):
    S = G["states"][min(f, len(G["states"]) - 1)]
    fr = np.empty((mr.H, mr.W, 3), np.float32)
    draw_world(S, fr)
    sc = ss.build(S["scene"])
    # robots: Blue behind Red when Blue is further left, so they never hide each other badly
    order = ["B", "R"] if S["st"]["B"]["x"] < S["st"]["R"]["x"] else ["R", "B"]
    spec = {"R": mr.RED, "B": mr.BLUE}
    for w in order:
        s = S["st"][w]
        x = s["x"]
        fy = sc.ground_y(x) if S["scene"] in ("mountain", "storm") else sc.floor
        tilt = 0.0
        look = s["look"]
        if S["scene"] in ("mountain", "storm"):
            look = look * 0.5
        mo = G["mouth"][w][min(f, len(G["mouth"][w]) - 1)]
        st = dict(sx=1 + (1 - s["sy"]) * 0.45, sy=s["sy"], lean=s["lean"], hop=s["hop"], armL=s["aL"], armR=s["aR"], look=look,
                  eyes=s["eyes"], blink=(int(S["t"] * 3) % 11 == 0 and (S["t"] * 3) % 1 < 0.25), t=S["t"],
                  chest=0.45 + 0.25 * math.sin(S["t"] * 3), lookv=-1 if s["eyes"] == "think" else 0, mouth=float(mo))
        mr.draw_robot(fr, spec[w], x, fy, getattr(sc, "rscale", 1.0), st)
    if hasattr(sc, "fg"):
        sc.fg(fr, S["t"], [S["st"]["R"]["x"], S["st"]["B"]["x"]])
    if S["pose"] == "fail" and S["scene"] == "workshop":
        lt = S["lt"]
        for i in range(7):
            k = min(max((lt - 0.12 * i) / 1.6, 0), 1)
            if 0 < k < 1:
                mr.blob(fr, 900 + 16 * i - 40 + 22 * math.sin(i + lt * 3), 560 - 160 * k - 10 * i, 26 + 38 * k, 22 + 30 * k,
                        (0.42, 0.42, 0.46), alpha=0.6 * (1 - k), gloss=0.0)
    img = np.clip(fr[mr.CROP[0]:mr.CROP[1]], 0, 255).astype(np.uint8)
    im = Image.fromarray(img).resize((mr.OW, mr.OH), Image.BILINEAR)
    if S["scene"] == "storm":
        d = ImageDraw.Draw(im, "RGBA")
        rng = np.random.RandomState(f % 7)
        for _ in range(110):
            x, y = rng.randint(0, 1280), rng.randint(0, 720)
            d.line([x, y, x - 8, y + 26], fill=(200, 214, 240, 120), width=2)
    ambient(im, S, f)
    im = breathe(im, S["t"])
    # subtitles
    li = S["li"]
    a, b = G["timing"][li]
    sub = G["lines"][li]["sub"]
    t = S["t"]
    if G.get("vert"):
        # tall video: a 640 px wide slice around the two robots, enlarged, over a blurred copy of the whole picture
        from PIL import ImageFilter
        cx = (S["st"]["R"]["x"] + S["st"]["B"]["x"]) / 2 * 0.7739
        left = int(min(max(cx - 320, 0), 640))
        rgb = im.convert("RGB")
        bg = rgb.resize((2276, 1280), Image.BILINEAR).crop((778, 0, 1498, 1280)).filter(ImageFilter.GaussianBlur(26))
        bg = Image.blend(Image.new("RGB", bg.size, (0, 0, 0)), bg, 0.55)
        bg.paste(rgb.crop((left, 0, left + 640, 720)).resize((720, 810), Image.LANCZOS), (0, 190))
        im = bg
        if sub and a - 0.1 <= t <= b + 0.35:
            sp, ox, oy = pop_sub(sub_img(sub), t, a, b)
            im.paste(sp, (ox, 1030 + oy), sp)
    elif sub and a - 0.1 <= t <= b + 0.35:
        sp0 = sub_img(sub)
        sp, ox, oy = pop_sub(sp0, t, a, b)
        im.paste(sp, (ox, 718 - sp0.size[1] - 6 + oy), sp)
    im, on_board = draw_board(im, S)
    im = draw_panel(im, S, CARD_BOX if on_board else None)
    tot = G["total"]
    k = min(1.0, t / 0.5) * min(1.0, (tot - t) / 0.9)
    if k < 1:
        im = Image.blend(Image.new("RGB", im.size, (0, 0, 0)), im.convert("RGB"), k)
    return im.convert("RGB").tobytes()


# ------------------------------------------------------------------ sound
def make_sfx(lines, timing, states, total, music=True):
    import make_twist as mt
    n = int(total * SR)
    rng = np.random.RandomState(5)
    out = np.zeros(n, np.float32)
    mt_SR = mt.SR
    for i, ln in enumerate(lines):
        t0 = timing[i][0]
        pose = ln["pose"]
        if pose == "slip":
            k = int(0.6 * SR)
            tt = np.arange(k) / SR
            mt.put(out, (np.sin(2 * np.pi * 60 * tt) * np.exp(-tt / 0.18) * 0.45).astype(np.float32), t0 + 0.55)
        if pose == "fail":
            k = int(0.9 * SR)
            tt = np.arange(k) / SR
            mt.put(out, (mt.bandpass(rng.randn(k).astype(np.float32), 200, 2500) * np.exp(-tt / 0.2) * 0.30 +
                         np.sin(2 * np.pi * 80 * tt) * np.exp(-tt / 0.3) * 0.35).astype(np.float32), t0 + 0.05)
        if pose == "success":
            for j, fq in enumerate((784, 988, 1175, 1568)):
                mt.put(out, (mt.tone(fq, 0.5, "sine") * 0.10).astype(np.float32), t0 + 0.1 + 0.11 * j)
        if pose in ("walk", "tired", "climb"):
            step = 0.5 if pose != "tired" else 0.85
            e = timing[i][1]
            tt_ = t0
            while tt_ < e:
                k = int(0.12 * SR)
                x = np.arange(k) / SR
                mt.put(out, (mt.bandpass(rng.randn(k).astype(np.float32), 120, 900) * np.exp(-x / 0.03) * 0.12).astype(np.float32), tt_)
                tt_ += step
        if ln["scene"] == "storm":
            pass
    # rain and wind under the storm lines
    st = [i for i, ln in enumerate(lines) if ln["scene"] == "storm"]
    if st:
        a, b = timing[st[0]][0], timing[st[-1]][1]
        env = mt.env_curve(n, [(0, 0), (a - 0.5, 0), (a + 0.8, 1), (b, 1), (b + 1.0, 0), (total, 0)])
        x = rng.randn(n).astype(np.float32)
        out += mt.bandpass(x / (np.std(x) + 1e-6), 1500, 6000) * 0.05 * env
        out += mt.bandpass(x / (np.std(x) + 1e-6), 60, 300) * 0.05 * env
    if music:
        out += mt.make_music(total, None, None) * 0.9
    return out



# ------------------------------------------------------------------ subtitles
def translate_script(script, src, dst, offline=False):
    """Draft the subtitle half of every row ("voice || subtitle") with the free writer.
    The person edits the result before any video is made."""
    rows, jobs = [], []
    for raw in script.splitlines():
        s = raw.strip()
        if not s or s.startswith("#"):
            rows.append((raw, None, None, None))
            continue
        m = re.match(r"^((?:\[[^\]]*\]\s*)?(?:[NRB]:\s*)?)(.*)$", s)
        prefix, rest = m.group(1), m.group(2)
        spoken = rest.split("||", 1)[0].strip()
        rows.append((raw, prefix, spoken, len(jobs)))
        jobs.append(spoken)
    done = []
    for i in range(0, len(jobs), 20):
        chunk = jobs[i:i + 20]
        if offline:
            done += [f"[{dst}] {t}" for t in chunk]
            continue
        prompt = (f"Translate these {len(chunk)} lines from {mv.lang_name(src)} to {mv.lang_name(dst)} for video subtitles. "
                  "Keep the meaning and the tone, keep each line short and natural, do not merge or split lines. "
                  'Answer ONLY with JSON like {"lines": ["...", "..."]} with exactly '
                  f"{len(chunk)} strings in the same order.\n\n" + json.dumps(chunk, ensure_ascii=False))
        res = mv.ai_json(prompt, 0.2)
        got = res.get("lines") if isinstance(res, dict) else res
        if not isinstance(got, list) or len(got) != len(chunk):
            raise RuntimeError("The free writer returned the wrong number of lines")
        done += [str(x).strip() for x in got]
    out = []
    for raw, prefix, spoken, j in rows:
        out.append(raw if prefix is None else f"{prefix}{spoken} || {done[j]}")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description="Robot story videos with several settings.")
    ap.add_argument("--topic", default="")
    ap.add_argument("--script-file", default="")
    ap.add_argument("--config", default="")
    ap.add_argument("--voice", default="auto")
    ap.add_argument("--language", default="es")
    ap.add_argument("--rate", default="-3%")
    ap.add_argument("--music", default="yes")
    ap.add_argument("--channel", default="")
    ap.add_argument("--lead", type=float, default=0.8)
    ap.add_argument("--gap", type=float, default=0.35)
    ap.add_argument("--tail", type=float, default=3.0)
    ap.add_argument("--out", default="out")
    ap.add_argument("--work", default="work")
    ap.add_argument("--offline-test", action="store_true")
    ap.add_argument("--only-frames", default="")
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--format", default="horizontal")
    ap.add_argument("--text-size", default="normal")
    ap.add_argument("--minutes", type=float, default=5.0)
    a = ap.parse_args()
    cfg = json.loads(a.config) if a.config.strip() else {}
    for k in ("rate", "music", "language"):
        if cfg.get(k):
            setattr(a, k, str(cfg[k]))
    subs = str(cfg.get("subs") or "en").lower()
    out, work = Path(a.out), Path(a.work)
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    title = (a.topic or "Robot story").strip()
    script = mv.unpack_text(cfg.get("draft_text") or "") or cfg.get("script") or \
        (Path(a.script_file).read_text(encoding="utf-8") if a.script_file else "")
    if cfg.get("draft_only"):
        tr = cfg.get("translate") or {}
        if not script.strip():
            sys.exit("Write the story first.")
        try:
            text = translate_script(script, tr.get("from") or a.language, tr.get("to") or subs, a.offline_test)
        except Exception as e:
            sys.exit(f"Could not draft the subtitles: {e}. Try again, or write them yourself after ||.")
        (out / "draft.txt").write_text(text, encoding="utf-8")
        log("Subtitle draft written. No video made.")
        return
    if not script.strip():
        sys.exit("Give the story script (script or draft_text).")
    lines = parse_script(script)
    load_show_images(cfg.get("images") or "")
    ss.COMPACT = bool(BOARDS) and str(a.format).lower() != "vertical"
    for ln in lines:
        if subs == "none":
            ln["sub"] = ""
        elif not ln["sub"]:
            ln["sub"] = ln["spoken"]
    log(f"{len(lines)} story lines")
    mr.set_layout(False, a.text_size)
    pcm, timing, pcms, total = build_audio(lines, a, work)
    log(f"Narration ready: {total:.1f} s")
    states = plan(lines, timing, total)
    mouth = mouth_curves(lines, timing, pcms, total)
    sfx = make_sfx(lines, timing, states, total, music=str(a.music).lower() not in ("no", "0", "false", "off"))
    mixed = pcm.astype(np.float32) / 32768.0 * 0.95
    nn = min(len(mixed), len(sfx))
    mixed[:nn] += sfx[:nn]
    peak = float(np.max(np.abs(mixed))) or 1.0
    if peak > 0.97:
        mixed *= 0.97 / peak
    wav = work / "audio.wav"
    mr.write_wav(wav, (mixed * 32767).astype(np.int16))
    G["vert"] = str(a.format).lower() == "vertical"
    G.update(states=states, mouth=mouth, lines=lines, timing=timing, total=total, TS=mr.TS)
    frames = int(total * FPS) + 1
    if a.only_frames:
        for fi in [int(x) for x in a.only_frames.split(",")]:
            Image.frombytes("RGB", outsize(), render(min(fi, frames - 1))).save(work / f"frame_{fi:05d}.png")
            log(f"saved frame {fi}")
        return
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "x".join(map(str, outsize())), "-r", str(FPS),
                            "-i", "-", "-i", str(wav), "-c:v", "libx264", "-preset", "veryfast", "-crf", "27", "-maxrate", "2000k",
                            "-bufsize", "4000k", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "112k", "-shortest",
                            "-movflags", "+faststart", str(out / "video.mp4")], stdin=subprocess.PIPE)
    workers = a.workers or max(1, os.cpu_count() or 1)
    t0 = time.time()
    log(f"Rendering {frames} frames with {workers} worker(s)")
    with mp.get_context("fork").Pool(workers) as pool:
        for i, raw in enumerate(pool.imap(render, range(frames), chunksize=3)):
            enc.stdin.write(raw)
            if i % 240 == 0:
                log(f"  frame {i}/{frames} ({time.time() - t0:.0f}s)")
    enc.stdin.close()
    if enc.wait() != 0:
        sys.exit("ffmpeg failed to encode the video")
    Image.frombytes("RGB", outsize(), render(min(int(total * 0.55 * FPS), frames - 1))).save(out / "thumbnail.jpg", quality=88)
    with open(out / "captions.srt", "w", encoding="utf-8") as fh:
        for i, ln in enumerate(lines, 1):
            fh.write(f"{i}\n{mr.srt_time(timing[i - 1][0])} --> {mr.srt_time(timing[i - 1][1])}\n{ln['sub'] or ln['spoken']}\n\n")
    (out / "youtube.txt").write_text(f"TITLE: {title}\n\nDESCRIPTION:\n" + " ".join(l["spoken"] for l in lines) + "\n\n#motivacion #historia #superacion\n", encoding="utf-8")
    size = (out / "video.mp4").stat().st_size / 1e6
    (out / "summary.json").write_text(json.dumps({"title_es": title, "title_en": title, "format": "vertical" if G.get("vert") else "horizontal", "minutes": round(total / 60, 1),
                                                  "size_mb": round(size, 1), "requested_minutes": round(total / 60, 1), "problem": ""}, indent=2), encoding="utf-8")
    log(f"Done: {out / 'video.mp4'} - {total:.0f} s, {size:.1f} MB (took {(time.time() - t0) / 60:.1f} min)")


if __name__ == "__main__":
    main()
