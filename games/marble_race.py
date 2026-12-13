#!/usr/bin/env python3
"""
Self-playing vertical marble race for background / livestream videos.
  python marble_race.py --out race.mp4 --seed 7 --level 1

Pure numpy + OpenCV + PIL + ffmpeg (no network). Sounds are synthesized, so there are no copyright claims.
"""
import argparse
import math
import subprocess
import wave
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 720, 1280, 30
SUB = 4                      # physics steps per frame
DT = 1.0 / (FPS * SUB)
WALL_L, WALL_R = 34, 686
R = 17                       # marble radius
COLORS = [(255, 82, 82), (255, 171, 64), (255, 235, 59), (105, 240, 174), (64, 196, 255),
          (124, 77, 255), (255, 64, 129), (200, 230, 80), (0, 229, 255), (255, 255, 255)]
NAMES = ["RUBY", "AMBER", "SUN", "MINT", "SKY", "VIOLET", "ROSE", "LIME", "ICE", "PEARL"]
FONT = "/usr/share/fonts/truetype/google-fonts/ofl/montserrat/Montserrat[wght].ttf"
SCALE = [0, 2, 4, 7, 9]      # major pentatonic


def font(size, weight="ExtraBold"):
    try:
        f = ImageFont.truetype(FONT, size)
        f.set_variation_by_name(weight)
        return f
    except Exception:
        pass
    import glob
    for pat in (f"/usr/share/fonts/**/Montserrat-{weight}.ttf", "/usr/share/fonts/**/Montserrat-Bold.ttf",
                "/usr/share/fonts/**/NotoSans-Bold.ttf", "/usr/share/fonts/**/DejaVuSans-Bold.ttf"):
        for path in glob.glob(pat, recursive=True):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


class Course:
    def __init__(self, rng, level):
        self.pegs = []       # x, y, r, restitution, id
        self.segs = []       # x1,y1,x2,y2
        self.bars = []       # cx, cy, half, omega, phase
        self.phases = {}     # name -> y where that section starts
        pid = 0
        y = 360
        self.phases["pegs"] = y
        # A: staggered pegs
        for row in range(14):
            off = 0 if row % 2 == 0 else 45
            for x in range(WALL_L + 50 + off, WALL_R - 20, 90):
                self.pegs.append((x + rng.uniform(-6, 6), y, 9, 0.55, pid)); pid += 1
            y += 78
        y += 60
        self.phases["ramps"] = y
        # B: zig-zag ramps with gaps
        for i in range(8):
            if i % 2 == 0:
                self.segs.append((WALL_L, y, WALL_R - 150, y + 90))
            else:
                self.segs.append((WALL_L + 150, y + 90, WALL_R, y))
            y += 190
        y += 40
        self.phases["bars"] = y
        # C: spinners
        for row in range(5):
            xs = [180, 360, 540] if row % 2 == 0 else [270, 450]
            for x in xs:
                self.bars.append((x, y, 92, rng.choice([-2.4, -1.8, 1.8, 2.4]), rng.uniform(0, 3)))
            y += 215
        y += 40
        self.phases["bumpers"] = y
        # D: bumpers
        for row in range(5):
            xs = [150, 330, 510] if row % 2 == 0 else [240, 420, 600]
            for x in xs:
                self.pegs.append((x + rng.uniform(-14, 14), y, 28, 1.05, pid)); pid += 1
            y += 190
        y += 80
        self.phases["funnel"] = y
        # E: funnel to the finish
        self.segs.append((WALL_L, y, 300, y + 160))
        self.segs.append((WALL_R, y, 420, y + 160))
        y += 160
        self.finish = y + 380
        self.length = self.finish + 260


def simulate(seed, level, n=10, gscale=1.0, drag=0.55, max_frames=FPS * 120, min_t=0.0, stop_first=False):
    rng = np.random.default_rng(seed)
    course = Course(rng, level)
    pos = np.zeros((n, 2)); vel = np.zeros((n, 2))
    for i in range(n):
        pos[i] = (WALL_L + 60 + (i % 5) * 130 + rng.uniform(-20, 20), 120 + (i // 5) * 60)
        vel[i] = (rng.uniform(-60, 60), 0)
    g = 900.0 * gscale
    pegs = np.array([(p[0], p[1], p[2], p[3]) for p in course.pegs])
    pids = [p[4] for p in course.pegs]
    frames, events, finished = [], [], {}
    t = 0.0
    for f in range(max_frames):
        for s in range(SUB):
            t += DT
            vel[:, 1] += g * DT
            vel *= (1 - drag * DT)
            sp = np.linalg.norm(vel, axis=1)
            fast = sp > 820
            vel[fast] *= (820 / sp[fast])[:, None]
            pos += vel * DT
            for i in range(n):
                x, y = pos[i]
                if x < WALL_L + R: pos[i, 0] = WALL_L + R; vel[i, 0] = abs(vel[i, 0]) * 0.5
                if x > WALL_R - R: pos[i, 0] = WALL_R - R; vel[i, 0] = -abs(vel[i, 0]) * 0.5
                # pegs
                near = np.nonzero(np.abs(pegs[:, 1] - y) < R + 40)[0]
                for k in near:
                    px, py, pr, e = pegs[k]
                    dx, dy = x - px, y - pos[i, 1] * 0 - py
                    d = math.hypot(dx, dy)
                    if d < R + pr and d > 1e-6:
                        nx, ny = dx / d, dy / d
                        pos[i] = (px + nx * (R + pr), py + ny * (R + pr))
                        vn = vel[i, 0] * nx + vel[i, 1] * ny
                        if vn < 0:
                            vel[i] -= (1 + e) * vn * np.array([nx, ny])
                            if -vn > 90: events.append((t, "peg", pids[k], min(1.0, -vn / 500)))
                        x, y = pos[i]
                # segments
                for (x1, y1, x2, y2) in course.segs:
                    if y < min(y1, y2) - R - 4 or y > max(y1, y2) + R + 4: continue
                    sx, sy = x2 - x1, y2 - y1
                    L2 = sx * sx + sy * sy
                    u = max(0.0, min(1.0, ((x - x1) * sx + (y - y1) * sy) / L2))
                    cx, cy = x1 + u * sx, y1 + u * sy
                    dx, dy = x - cx, y - cy
                    d = math.hypot(dx, dy)
                    if d < R + 3 and d > 1e-6:
                        nx, ny = dx / d, dy / d
                        pos[i] = (cx + nx * (R + 3), cy + ny * (R + 3))
                        vn = vel[i, 0] * nx + vel[i, 1] * ny
                        if vn < 0:
                            vel[i] -= 1.35 * vn * np.array([nx, ny])
                            if -vn > 120: events.append((t, "ramp", int(u * 5), min(1.0, -vn / 500)))
                        x, y = pos[i]
                # spinning bars
                for (bx, by, half, om, ph) in course.bars:
                    if abs(y - by) > half + R + 6: continue
                    ang = ph + om * t
                    ax, ay = bx - math.cos(ang) * half, by - math.sin(ang) * half
                    bx2, by2 = bx + math.cos(ang) * half, by + math.sin(ang) * half
                    sx, sy = bx2 - ax, by2 - ay
                    L2 = sx * sx + sy * sy
                    u = max(0.0, min(1.0, ((x - ax) * sx + (y - ay) * sy) / L2))
                    cx, cy = ax + u * sx, ay + u * sy
                    dx, dy = x - cx, y - cy
                    d = math.hypot(dx, dy)
                    if d < R + 5 and d > 1e-6:
                        nx, ny = dx / d, dy / d
                        pos[i] = (cx + nx * (R + 5), cy + ny * (R + 5))
                        svx, svy = -om * (cy - by), om * (cx - bx)   # surface velocity
                        rvx, rvy = vel[i, 0] - svx, vel[i, 1] - svy
                        vn = rvx * nx + rvy * ny
                        if vn < 0:
                            vel[i] -= 1.6 * vn * np.array([nx, ny])
                            if -vn > 120: events.append((t, "bar", int(u * 5), min(1.0, -vn / 500)))
                        x, y = pos[i]
            # marble vs marble
            for i in range(n):
                for j in range(i + 1, n):
                    d = pos[j] - pos[i]
                    dist = math.hypot(d[0], d[1])
                    if dist < 2 * R and dist > 1e-6:
                        nvec = d / dist
                        ov = 2 * R - dist
                        pos[i] -= nvec * ov / 2; pos[j] += nvec * ov / 2
                        rv = vel[j] - vel[i]
                        vn = rv[0] * nvec[0] + rv[1] * nvec[1]
                        if vn < 0:
                            imp = -(1 + 0.7) * vn / 2
                            vel[i] -= imp * nvec; vel[j] += imp * nvec
                            if -vn > 140: events.append((t, "ball", i + j, min(1.0, -vn / 400)))
            for i in range(n):
                if i not in finished and pos[i, 1] > course.finish:
                    finished[i] = t
        frames.append((pos.copy(), t))
        if stop_first and finished:
            break
        if min_t:
            if t >= min_t:
                break
            continue
        if len(finished) >= 3 and t - min(finished.values()) > 6.0:
            break
        if len(finished) == n:
            break
    return course, frames, events, finished


# ---------------------------------------------------------------- audio
def synth_audio(events, finished, duration, sr=44100, seed=3):
    rng = np.random.default_rng(seed)
    out = np.zeros(int(sr * (duration + 1)), dtype=np.float32)

    def add(t0, sig, vol):
        s = int(t0 * sr)
        if s < 0 or s >= len(out): return
        e = min(len(out), s + len(sig))
        out[s:e] += sig[: e - s] * vol

    def tone(freq, length=0.5, kind="bell"):
        t = np.arange(int(sr * length)) / sr
        env = np.exp(-t * (7.0 if kind == "bell" else 11.0))
        sig = np.sin(2 * np.pi * freq * t) + 0.35 * np.sin(2 * np.pi * freq * 2.01 * t) * np.exp(-t * 14)
        return (sig * env).astype(np.float32)

    last = {}
    for (t, kind, idx, strength) in events:
        key = (kind, idx)
        if t - last.get(key, -1) < 0.06: continue
        last[key] = t
        if kind == "peg":
            note = SCALE[idx % 5] + 12 * (idx // 5 % 3)
            f = 261.63 * 2 ** (note / 12)
            add(t, tone(f, 0.45), 0.10 + 0.20 * strength)
        elif kind == "ramp":
            add(t, tone(196 * 2 ** (SCALE[idx % 5] / 12), 0.3, "wood"), 0.10 + 0.12 * strength)
        elif kind == "bar":
            add(t, tone(329.63 * 2 ** (SCALE[idx % 5] / 12), 0.3, "wood"), 0.08 + 0.12 * strength)
        else:
            tt = np.arange(int(sr * 0.05)) / sr
            add(t, (np.sin(2 * np.pi * 900 * tt) * np.exp(-tt * 90)).astype(np.float32), 0.05 + 0.08 * strength)
    # finish fanfare for the winner, smaller for the next ones
    ft = sorted(finished.values())
    for rank, t0 in enumerate(ft[:3]):
        base = [523.25, 440.0, 392.0][rank]
        for k, semis in enumerate([0, 4, 7, 12]):
            add(t0 + k * 0.09, tone(base * 2 ** (semis / 12), 0.9), 0.28 if rank == 0 else 0.15)
    # soft ambient pad
    t = np.arange(len(out)) / sr
    pad = sum(np.sin(2 * np.pi * f * t) for f in (110.0, 164.81, 220.0)) * 0.015
    pad *= (0.7 + 0.3 * np.sin(2 * np.pi * 0.12 * t))
    pad *= np.minimum(1.0, t / 2.0) * np.minimum(1.0, (len(out) / sr - t) / 2.0)
    out += pad.astype(np.float32)
    out = np.tanh(out * 1.3) * 0.85
    return out, sr


def write_wav(path, data, sr):
    pcm = (np.clip(data, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(pcm.tobytes())


# ---------------------------------------------------------------- drawing
def make_background(course):
    h = int(course.length + 400)
    ys = np.linspace(0, 1, h)[:, None, None]
    top, bot = np.array([34, 14, 64]), np.array([12, 24, 70])
    bg = (top * (1 - ys) + bot * ys) * np.ones((1, W, 1))
    # faint vertical streaks for depth
    rng = np.random.default_rng(4)
    for _ in range(60):
        x = int(rng.integers(0, W)); y = int(rng.integers(0, h)); r = int(rng.integers(30, 110))
        cv2.circle(bg, (x, y), r, (bg[min(y, h - 1), 0] + 7).tolist(), -1, cv2.LINE_AA)
    bg = cv2.GaussianBlur(bg.astype(np.float32), (0, 0), 25)
    return np.clip(bg, 0, 255).astype(np.uint8)


def render(course, frames, finished, out_mp4, wav, level, seed, compact=False):
    n = len(frames[0][0])
    bg = make_background(course)
    f_title, f_small, f_big, f_rank = font(40), font(26, "Bold"), font(92), font(24, "Bold")
    f_win = font(64)
    ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                           "-i", "-", "-i", str(wav), "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-pix_fmt", "yuv420p",
                           "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(out_mp4)], stdin=subprocess.PIPE)
    cam = 0.0
    winner = None
    confetti = []
    rng = np.random.default_rng(9)
    for fi, (pos, t) in enumerate(frames):
        lead = pos[:, 1].max()
        target = min(lead - H * 0.42, course.length - H + 150)
        cam += (target - cam) * 0.08
        cam = max(0.0, cam)
        cy0 = int(cam)
        img = bg[cy0:cy0 + H].copy()
        if img.shape[0] < H:
            img = np.vstack([img, np.repeat(img[-1:], H - img.shape[0], 0)])
        ov = img.copy()
        # walls
        cv2.rectangle(ov, (0, 0), (WALL_L - 4, H), (60, 40, 110), -1)
        cv2.rectangle(ov, (WALL_R + 4, 0), (W, H), (60, 40, 110), -1)
        cv2.line(ov, (WALL_L - 4, 0), (WALL_L - 4, H), (190, 140, 255), 3, cv2.LINE_AA)
        cv2.line(ov, (WALL_R + 4, 0), (WALL_R + 4, H), (190, 140, 255), 3, cv2.LINE_AA)
        # finish line (checker)
        fy = int(course.finish - cy0)
        if -40 < fy < H + 40:
            for k in range(0, WALL_R - WALL_L, 22):
                col = (255, 255, 255) if (k // 22) % 2 == 0 else (20, 20, 20)
                cv2.rectangle(ov, (WALL_L + k, fy - 12), (WALL_L + k + 22, fy + 12), col, -1)
        for (x1, y1, x2, y2) in course.segs:
            cv2.line(ov, (int(x1), int(y1 - cy0)), (int(x2), int(y2 - cy0)), (255, 170, 80), 11, cv2.LINE_AA)
            cv2.line(ov, (int(x1), int(y1 - cy0)), (int(x2), int(y2 - cy0)), (255, 225, 160), 3, cv2.LINE_AA)
        for (px, py, pr, e, pid) in course.pegs:
            y = int(py - cy0)
            if -60 < y < H + 60:
                big = pr > 20
                cv2.circle(ov, (int(px), y), pr + 4, (150, 90, 255) if not big else (255, 90, 160), -1, cv2.LINE_AA)
                cv2.circle(ov, (int(px), y), pr, (235, 220, 255) if not big else (255, 200, 225), -1, cv2.LINE_AA)
        for (bx, by, half, om, ph) in course.bars:
            y = by - cy0
            if -120 < y < H + 120:
                ang = ph + om * t
                p1 = (int(bx - math.cos(ang) * half), int(y - math.sin(ang) * half))
                p2 = (int(bx + math.cos(ang) * half), int(y + math.sin(ang) * half))
                cv2.line(ov, p1, p2, (90, 220, 255), 12, cv2.LINE_AA)
                cv2.line(ov, p1, p2, (225, 250, 255), 4, cv2.LINE_AA)
                cv2.circle(ov, (int(bx), int(y)), 9, (255, 255, 255), -1, cv2.LINE_AA)
        img = cv2.addWeighted(ov, 0.96, img, 0.04, 0)
        # marbles (back to front)
        order = np.argsort(pos[:, 1])
        for i in order:
            x, y = int(pos[i, 0]), int(pos[i, 1] - cy0)
            if -40 < y < H + 40:
                col = COLORS[i][::-1] if False else COLORS[i]
                cv2.circle(img, (x + 4, y + 6), R, (10, 8, 25), -1, cv2.LINE_AA)
                cv2.circle(img, (x, y), R + 2, (255, 255, 255), -1, cv2.LINE_AA)
                cv2.circle(img, (x, y), R, col, -1, cv2.LINE_AA)
                cv2.circle(img, (x - 5, y - 6), 6, tuple(min(255, c + 90) for c in col), -1, cv2.LINE_AA)
                cv2.circle(img, (x - 6, y - 7), 3, (255, 255, 255), -1, cv2.LINE_AA)
        # winner confetti
        done = sorted(finished.items(), key=lambda kv: kv[1])
        if done and t >= done[0][1]:
            winner = done[0][0]
            if len(confetti) < 160 and fi % 1 == 0:
                for _ in range(5):
                    confetti.append([rng.uniform(0, W), -10, rng.uniform(-40, 40), rng.uniform(140, 320), COLORS[int(rng.integers(0, len(COLORS)))]])
            for c in confetti:
                c[0] += c[2] / FPS; c[1] += c[3] / FPS; c[3] += 4
                cv2.rectangle(img, (int(c[0]), int(c[1])), (int(c[0]) + 8, int(c[1]) + 12), c[4], -1)
        pil = Image.fromarray(img)
        d = ImageDraw.Draw(pil, "RGBA")
        # header
        if compact:   # leave the top-right corner free for the speaker picture
            d.rounded_rectangle((24, 22, 470, 112), 22, fill=(10, 6, 30, 170))
            d.text((247, 50), f"MARBLE RACE  -  LEVEL {level}", font=f_rank, fill=(255, 255, 255), anchor="mm")
            d.text((247, 86), "WHO WILL WIN?", font=f_small, fill=(255, 214, 102), anchor="mm")
        else:
            d.rounded_rectangle((24, 22, W - 24, 112), 22, fill=(10, 6, 30, 170))
            d.text((W // 2, 50), f"MARBLE RACE  -  LEVEL {level}", font=f_title, fill=(255, 255, 255), anchor="mm")
            d.text((W // 2, 92), "WHO WILL REACH THE FINISH FIRST?", font=f_small, fill=(255, 214, 102), anchor="mm")
        # live ranking (top 5)
        done_ids = [k for k, _ in done]
        live = sorted([i for i in range(n) if i not in finished], key=lambda i: -pos[i, 1])
        rank = done_ids + live
        d.rounded_rectangle((24, 126, 214, 126 + 8 + 5 * 34), 18, fill=(10, 6, 30, 170))
        for r, i in enumerate(rank[:5]):
            yy = 146 + r * 34
            d.ellipse((38, yy - 10, 58, yy + 10), fill=COLORS[i] + (255,))
            d.text((72, yy), f"{r + 1}. {NAMES[i]}", font=f_rank, fill=(255, 255, 255), anchor="lm")
        # progress bar
        prog = max(0.0, min(1.0, lead / course.finish))
        top_y, bot_y = (330, H - 300) if compact else (140, H - 140)
        d.rounded_rectangle((W - 46, top_y, W - 30, bot_y), 8, fill=(255, 255, 255, 50))
        d.rounded_rectangle((W - 46, int(bot_y - (bot_y - top_y) * prog), W - 30, bot_y), 8, fill=(255, 214, 102, 230))
        if winner is not None:
            k = min(1.0, (t - done[0][1]) / 0.6)
            d.rounded_rectangle((60, 500, W - 60, 760), 30, fill=(10, 6, 30, int(215 * k)))
            d.text((W // 2, 570), "WINNER", font=f_big, fill=(255, 214, 102, int(255 * k)), anchor="mm")
            d.ellipse((W // 2 - 26, 640 - 26, W // 2 + 26, 640 + 26), fill=COLORS[winner] + (int(255 * k),), outline=(255, 255, 255, int(255 * k)), width=4)
            d.text((W // 2, 715), NAMES[winner], font=f_win, fill=(255, 255, 255, int(255 * k)), anchor="mm")
        ff.stdin.write(np.asarray(pil).tobytes())
    ff.stdin.close()
    ff.wait()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="marble_race.mp4")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--level", type=int, default=1)
    ap.add_argument("--gscale", type=float, default=0.55)
    ap.add_argument("--drag", type=float, default=0.9)
    a = ap.parse_args()
    course, frames, events, finished = simulate(a.seed, a.level, gscale=a.gscale, drag=a.drag)
    t_end = frames[-1][1]
    first = min(finished.values()) if finished else None
    print(f"frames {len(frames)}  race {t_end:.1f}s  first finish {first}  finished {len(finished)}  events {len(events)}")
    audio, sr = synth_audio(events, finished, t_end)
    wav = Path(a.out).with_suffix(".wav")
    write_wav(wav, audio, sr)
    render(course, frames, finished, a.out, wav, a.level, a.seed)
    wav.unlink(missing_ok=True)
    print("wrote", a.out)


if __name__ == "__main__":
    main()
