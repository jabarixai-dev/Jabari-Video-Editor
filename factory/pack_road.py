"""Scene pack "road": a road that gets upgraded, one problem and one fix at a time (top-down, drawn by code).

Stages (the beat tags used in the script): narrow, two, wait, turn, busy, four, light, fly, stuck, round, heavy, lift, end.
A small traffic simulation (lanes, queues, traffic lights, a roundabout that can saturate) drives the cars,
so jams and flows are real, not canned. Everything is fictional and illustrative.
"""
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

SAMPLE = Path(__file__).resolve().parent.parent / "scripts" / "build-road.txt"
ORDER = ["narrow", "two", "wait", "turn", "busy", "four", "light", "fly", "stuck", "round", "heavy", "lift", "end"]
BEATS = set(ORDER)
SS = 2
LW = 34.0                      # lane width
CL, CW = 50.0, 24.0            # car length / width
RR, RIN, ROUT = 118.0, 92.0, 144.0     # roundabout lane radius, island radius, outer radius
VMAX = 118.0
PAL = [(231, 76, 60), (52, 152, 219), (241, 196, 15), (46, 204, 113), (155, 89, 182), (236, 240, 241), (230, 126, 34),
       (26, 188, 156), (52, 73, 94), (233, 30, 99), (0, 150, 136), (255, 112, 67)]


def smooth(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def lerp(a, b, k):
    return a + (b - a) * k


class Car:
    __slots__ = ("id", "kind", "col", "s", "v", "len", "lane", "mode", "intent", "x", "y", "ang", "elev", "blink", "brake",
                 "path", "ps", "th", "need", "exitlane", "dead", "fade", "tj", "hold", "t0", "ang0", "yielded")

    def __init__(self, cid, kind, col, lane, intent):
        self.id, self.kind, self.col, self.lane, self.intent = cid, kind, col, lane, intent
        self.len = {"car": CL, "truck": 86.0, "bus": 78.0, "taxi": CL}[kind]
        self.s = 0.0
        self.v = 0.0
        self.mode = "lane"
        self.x = self.y = self.ang = 0.0
        self.elev = 0.0
        self.blink = 0
        self.brake = False
        self.path = None
        self.ps = 0.0
        self.th = 0.0
        self.need = 0.0
        self.exitlane = None
        self.dead = False
        self.fade = 1.0
        self.tj = 0.0
        self.hold = False
        self.t0 = 0.0
        self.ang0 = 0.0
        self.yielded = False


def poly_len(pts):
    return sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1))


def poly_at(pts, s):
    for i in range(len(pts) - 1):
        d = math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
        if s <= d or i == len(pts) - 2:
            k = min(max(s / max(d, 1e-6), 0.0), 1.0)
            x = lerp(pts[i][0], pts[i + 1][0], k)
            y = lerp(pts[i][1], pts[i + 1][1], k)
            return x, y, math.atan2(pts[i + 1][1] - pts[i][1], pts[i + 1][0] - pts[i][0])
        s -= d
    return pts[-1][0], pts[-1][1], 0.0


def bez(p0, p1, p2, n=14):
    return [((1 - u) ** 2 * p0[0] + 2 * (1 - u) * u * p1[0] + u * u * p2[0], (1 - u) ** 2 * p0[1] + 2 * (1 - u) * u * p1[1] + u * u * p2[1])
            for u in [i / n for i in range(n + 1)]]


# ============================================================================== the pack
class Pack:
    def __init__(self, lines, timing, total, OW, OH, vertical, fps):
        self.OW, self.OH, self.vertical, self.fps, self.total = OW, OH, vertical, fps, total
        self.vwm = 1.0 if vertical else 1.75
        st = {}
        for b in ORDER:
            for i, ln in enumerate(lines):
                if ln["beat"] == b:
                    st[b] = timing[i][0]
                    break
        # beats missing from the script start when the next present beat starts
        self.T = {}
        nxt = 1e9
        for b in reversed(ORDER):
            if b in st:
                nxt = st[b]
            self.T[b] = nxt
        first = min(st.values()) if st else 0.0
        self.T0 = 0.0
        self.end_of = {}
        for b in ORDER:
            later = [self.T[c] for c in ORDER[ORDER.index(b) + 1:] if self.T[c] < 1e8]
            self.end_of[b] = min(later) if later else total
        self.rng = np.random.RandomState(12)
        self.build_world()
        self.simulate(int(total * fps) + 2)

    # ---- timeline helpers
    def at(self, b, t, ramp=1.0):
        return smooth((t - self.T[b]) / ramp) if self.T[b] < 1e8 else 0.0

    def stage_val(self, t, vals, ramp=1.3):
        """Smooth step through values given as {beat: value}; the first beat's value applies before it."""
        out = None
        for b in ORDER:
            if b in vals:
                if out is None:
                    out = vals[b]
                else:
                    out = lerp(out, vals[b], self.at(b, t, ramp))
        return out

    # ---- world
    def build_world(self):
        rng = np.random.RandomState(3)
        self.blocks = []
        for gy in range(-30, 31):
            for side in (-1, 1):
                if rng.rand() < 0.18:
                    continue
                y = gy * 92 + rng.uniform(-8, 8)
                w = rng.uniform(46, 74)
                h = rng.uniform(46, 74)
                x = side * (96 + w / 2 + rng.uniform(4, 30))
                # keep the EW street corridor and the roundabout area clear
                if abs(y) < 215:
                    continue
                col = [(214, 190, 160), (200, 160, 140), (225, 205, 170), (170, 180, 200), (205, 120, 100), (160, 190, 170)][rng.randint(6)]
                self.blocks.append((x, y, w, h, col))
        for gx in range(-30, 31):
            for side in (-1, 1):
                if rng.rand() < 0.2:
                    continue
                x = gx * 92 + rng.uniform(-8, 8)
                w = rng.uniform(46, 74)
                h = rng.uniform(46, 74)
                y = side * (60 + h / 2 + rng.uniform(4, 30))
                if abs(x) < 215:
                    continue
                col = [(214, 190, 160), (200, 160, 140), (225, 205, 170), (170, 180, 200), (205, 120, 100), (160, 190, 170)][rng.randint(6)]
                self.blocks.append((x, y, w, h, col))
        self.trees = []
        for _ in range(520):
            x = rng.uniform(-1500, 1500)
            y = rng.uniform(-1500, 1500)
            if abs(x) < 105 or abs(y) < 62:
                continue
            if any(abs(x - bx) < bw / 2 + 12 and abs(y - by) < bh / 2 + 12 for bx, by, bw, bh, _c in self.blocks):
                continue
            self.trees.append((x, y, rng.uniform(9, 16)))

    # ---- lane geometry
    def lane_x(self, lane, t):
        v = {
            "SBo": {"narrow": 0.0, "two": -17.0, "turn": -34.0, "four": -51.0},
            "NBo": {"narrow": 0.0, "two": 17.0, "turn": 34.0, "four": 51.0},
            "SBi": {"narrow": -17.0, "four": -17.0},
            "NBi": {"narrow": 17.0, "four": 17.0},
        }[lane]
        return self.stage_val(t, v, 1.4)

    def road_w(self, t):
        return self.stage_val(t, {"narrow": 46.0, "two": 68.0, "turn": 102.0, "four": 136.0}, 1.6)

    def ew_halves(self, t):
        """(west half-width, east half-width) of the cross street."""
        west = self.stage_val(t, {"narrow": 0.0, "light": 34.0}, 1.8)
        east = self.stage_val(t, {"narrow": 20.0, "light": 34.0}, 1.8)
        return west, east

    def light_state(self, t):
        """'NS' or 'EW' green, with phase 'g','y','r' for the green road."""
        if self.T["light"] > 1e8 or t < self.T["light"]:
            return None
        cyc = 12.0
        ns_g = 4.5
        if self.T["stuck"] < 1e8 and self.T["stuck"] <= t < self.T["round"]:
            cyc, ns_g = 14.0, 2.2
        u = (t - self.T["light"]) % cyc
        half = cyc / 2
        if u < ns_g:
            return ("NS", "g")
        if u < ns_g + 1.0:
            return ("NS", "y")
        if u < half:
            return (None, "r")
        u2 = u - half
        if u2 < 4.5:
            return ("EW", "g")
        if u2 < 5.5:
            return ("EW", "y")
        return (None, "r")

    def deck_b(self, t):
        return self.at("fly", t, 3.0)

    def ring_b(self, t):
        return self.at("round", t, 2.2)

    def lift_b(self, t):
        return self.at("lift", t, 3.2)

    # ---- simulation
    def simulate(self, frames):
        fps = self.fps
        dt = 1.0 / fps
        rng = self.rng
        self.cars = []
        self.nid = 0
        L = 2900.0
        self.lanes = {}
        for name, dr in (("SBo", 1), ("SBi", 1), ("NBi", -1), ("NBo", -1)):
            self.lanes[name] = dict(dir=dr, cars=[], next=0.0, npass=0.0, vert=True)
        for name, dr in (("EWE", 1), ("EWW", -1)):
            self.lanes[name] = dict(dir=dr, cars=[], next=0.0, npass=0.0, vert=False)
        self.ring = []
        self.pcars = []
        self.frames_data = []
        self.scripted = []
        self.build_vignette()
        for f in range(frames):
            t = f * dt
            self.step(t, dt)
            self.frames_data.append(self.snapshot(t))

    def lane_pos(self, name, s, t):
        ln = self.lanes[name]
        if ln["vert"]:
            y = -1450.0 + s if ln["dir"] > 0 else 1450.0 - s
            return self.lane_x(name, t), y, (math.pi / 2 if ln["dir"] > 0 else -math.pi / 2)
        x = -1450.0 + s if ln["dir"] > 0 else 1450.0 - s
        return x, (17.0 if ln["dir"] > 0 else -17.0), (0.0 if ln["dir"] > 0 else math.pi)

    def coord(self, name, s):
        """position along the travel axis (y for vertical lanes, x for horizontal) for stop-line comparisons."""
        ln = self.lanes[name]
        return (-1450.0 + s) if ln["dir"] > 0 else (1450.0 - s)

    def s_of(self, name, c):
        ln = self.lanes[name]
        return (c + 1450.0) if ln["dir"] > 0 else (1450.0 - c)

    def rate(self, name, t):
        T = self.T
        r = 0.0
        if name in ("SBo", "NBo"):
            if t >= T["two"] + 0.8:
                r = 0.13
            if t >= T["wait"]:
                r = 0.30
            if t >= T["turn"]:
                r = 0.30
            if t >= T["busy"]:
                r = 0.85
            if t >= T["four"]:
                r = 0.55
            if t >= T["light"]:
                r = 0.50
            if t >= T["fly"]:
                r = 0.20
            if t >= T["stuck"]:
                r = 0.12
            if t >= T["round"]:
                r = 0.30
            if t >= T["heavy"]:
                r = 0.62
            if t >= T["lift"]:
                r = 0.38
        elif name in ("SBi", "NBi"):
            if t >= T["four"] - 1.0:
                r = 0.55
            if t >= T["light"]:
                r = 0.50
            if t >= T["fly"]:
                r = 0.55
        else:
            if t >= T["light"]:
                r = 0.42
            if t >= T["round"]:
                r = 0.30
            if t >= T["heavy"]:
                r = 0.62
            if t >= T["lift"]:
                r = 0.38
        # nothing arrives before the first scripted vignette is over
        if t < T["two"] + 0.8:
            r = 0.0
        return r

    def active(self, name, t):
        if name in ("SBo", "NBo"):
            return t >= self.T["two"] + 0.8
        if name in ("SBi", "NBi"):
            return t >= self.T["four"] - 1.0
        return t >= self.T["light"] + 0.5

    def new_car(self, lane, t, intent="through"):
        self.nid += 1
        k = self.rng.rand()
        kind = "truck" if k < 0.08 else ("bus" if k < 0.16 else ("taxi" if k < 0.30 else "car"))
        col = (250, 200, 30) if kind in ("bus", "taxi") else PAL[self.rng.randint(len(PAL))]
        c = Car(self.nid, kind, col, lane, intent)
        c.v = VMAX * 0.8
        return c

    def stop_for(self, name, t):
        """Where (as 'coord') a car in this lane has to stop for the light, or None."""
        ls = self.light_state(t)
        if ls is None:
            return None
        if self.T["round"] < 1e8 and t >= self.T["round"]:
            return None
        west, east = self.ew_halves(t)
        w = self.road_w(t) / 2
        green = ls[0]
        phase = ls[1]
        if name in ("SBo", "SBi", "NBo", "NBi"):
            if name in ("SBi", "NBi") and self.deck_b(t) > 0.85:
                return None
            if green == "NS":
                return None
            sgn = -1 if name.startswith("SB") else 1
            return sgn * (max(west, east) + 16)
        if green == "EW":
            return None
        sgn = -1 if name == "EWE" else 1
        return sgn * (w + 16)

    def step(self, t, dt):
        T = self.T
        L = 2900.0
        rng = self.rng
        # scripted vignette cars are handled in snapshot via self.scripted
        # --- spawning
        for name, ln in self.lanes.items():
            if not self.active(name, t):
                continue
            r = self.rate(name, t)
            if r > 0 and t >= ln["next"]:
                last = ln["cars"][0] if ln["cars"] else None
                if last is None or last.s > last.len + 26:
                    it = "through"
                    if name in ("SBo", "NBo", "EWE", "EWW") and t >= T["fly"]:
                        it = "turn"
                        if name in ("EWE", "EWW") and t >= T["lift"]:
                            it = "turn" if rng.rand() < 0.3 else "through"
                    c = self.new_car(name, t, it)
                    c.s = -10.0
                    if last is not None:
                        c.v = min(c.v, max(last.v, 20.0))
                    ln["cars"].insert(0, c)
                    ln["next"] = t + rng.exponential(1.0 / r)
                else:
                    ln["next"] = t + 0.3
        # --- the car at the head of the south-bound queue is the one waiting to turn left
        if T["wait"] + 1.0 <= t < T["turn"] + 0.6:
            ln = self.lanes["SBo"]
            if ln["cars"] and not any(c.blink for c in ln["cars"]):
                head = max(ln["cars"], key=lambda c: c.s)
                head.blink = 1
        # --- lane cars
        for name, ln in self.lanes.items():
            cars = ln["cars"]
            cars.sort(key=lambda c: -c.s)
            stopc = self.stop_for(name, t)
            blocked = self.blocker(name, t)
            for i, c in enumerate(list(cars)):
                if c.mode != "lane":
                    continue
                if c.fade < 1.0:
                    c.fade -= dt * 1.2
                    if c.fade <= 0:
                        c.dead = True
                lead_gap = 1e9
                lead_v = VMAX
                if i > 0:
                    pv = cars[i - 1]
                    if pv.mode == "lane":
                        lead_gap = pv.s - pv.len - c.s
                        lead_v = pv.v
                cc = self.coord(name, c.s)
                sgn = ln["dir"]
                # light stop
                if stopc is not None and not c.hold:
                    front = cc + sgn * c.len / 2
                    gap_s = (stopc - front) * sgn
                    if -6 < gap_s < lead_gap:
                        lead_gap, lead_v = gap_s, 0.0
                if blocked is not None:
                    front = cc + sgn * c.len / 2
                    gap_s = (blocked - front) * sgn
                    if -6 < gap_s < lead_gap:
                        lead_gap, lead_v = gap_s, 0.0
                # roundabout yield line
                if self.T["round"] < 1e8 and t >= T["round"] + 1.5 and self.uses_ring(c, t):
                    yl = self.yield_coord(name)
                    if yl is not None:
                        front = cc + sgn * c.len / 2
                        gap_s = (yl - front) * sgn
                        if -6 < gap_s < lead_gap:
                            if gap_s < 4 and self.ring_gap(name, t) and not c.yielded:
                                self.enter_ring(c, name, t)
                                continue
                            lead_gap, lead_v = gap_s, 0.0
                # bottleneck gate (the junction can only pass so many cars)
                g = self.gate(name, t)
                if g is not None and not c.yielded:
                    gc, per = g
                    front = cc + sgn * c.len / 2
                    gap_s = (gc - front) * sgn
                    if gap_s > -1.0:
                        if t < ln["npass"] and gap_s < lead_gap:
                            lead_gap, lead_v = gap_s, 0.0
                        elif gap_s <= 1.0:
                            ln["npass"] = t + per
                            c.yielded = True
                # follow
                want = VMAX if lead_gap > 140 else max(0.0, min(VMAX, (lead_gap - 6.0) / 0.55))
                if lead_gap < 12:
                    want = min(want, max(0.0, lead_v))
                dv = want - c.v
                c.brake = dv < -4
                c.v += max(-260 * dt, min(130 * dt, dv))
                c.v = max(c.v, 0.0)
                c.s += c.v * dt
                if c.s > L + 100 or c.dead:
                    c.dead = True
            ln["cars"] = [c for c in cars if not c.dead]
        # --- turners and ring cars
        self.step_paths(t, dt)
        self.step_ring(t, dt)
        # --- the junction fades out the cars standing inside when the roundabout appears
        if t >= T["round"] and t < T["round"] + 1.5:
            for name, ln in self.lanes.items():
                for c in ln["cars"]:
                    x, y, _a = self.lane_pos(name, c.s, t)
                    if math.hypot(x, y) < ROUT + 40 and c.fade == 1.0:
                        c.fade = 0.999

    def gate(self, name, t):
        T = self.T
        if name in ("SBo", "NBo", "SBi", "NBi"):
            sgn = -1 if name.startswith("SB") else 1
            if T["busy"] <= t < T["four"]:
                return sgn * 30.0, 3.2
            if T["wait"] <= t < T["busy"] and name in ("SBo", "NBo"):
                return None
        return None

    def blocker(self, name, t):
        """The car waiting to turn left holds up its whole lane (stage 'wait')."""
        T = self.T
        if name == "SBo" and T["wait"] <= t < T["turn"] + 1.0:
            return -30.0
        return None

    # ---- turning vehicles (after the flyover, at the light) -------------------------------------------
    def turn_path(self, name, side):
        if name == "SBo":
            return [(-51, -50), (-52, -30), (-80, -17), (-200, -17), (-1450, -17)] if side == "R" else \
                [(-51, -50), (-50, -10), (-30, 10), (0, 17), (60, 17), (1450, 17)]
        if name == "NBo":
            return [(51, 50), (52, 30), (80, 17), (200, 17), (1450, 17)] if side == "R" else \
                [(51, 50), (50, 10), (30, -10), (0, -17), (-60, -17), (-1450, -17)]
        return None

    def uses_ring(self, c, t):
        if c.intent == "turn":
            return True
        if t < self.T["lift"]:
            return c.lane in ("SBo", "NBo", "EWE", "EWW")
        return False

    def step_paths(self, t, dt):
        T = self.T
        # detach the car waiting to turn left once the middle lane exists (stage "turn")
        if T["turn"] + 0.5 <= t < T["turn"] + 0.5 + 0.05 + 1.0 / self.fps:
            ln = self.lanes["SBo"]
            for c in ln["cars"]:
                if c.blink:
                    x, y, _a = self.lane_pos("SBo", c.s, t)
                    self.start_path(c, "SBo", [(x, y), (x * 0.4, y + 18), (0.0, y + 36), (1.0, -14), (16.0, 5), (60.0, 10.0), (1500.0, 10.0)], 62.0)
                    break
        for name in ("SBo", "NBo"):
            if not (T["fly"] <= t < T["round"] + 1.0):
                break
            ln = self.lanes[name]
            for c in ln["cars"]:
                if c.mode == "lane" and c.intent == "turn" and not c.hold:
                    cc = self.coord(name, c.s)
                    if abs(cc) <= 44 and self.stop_for(name, t) is None:
                        x, y, _a = self.lane_pos(name, c.s, t)
                        pts = self.turn_path(name, "R" if (c.id % 2) else "L")
                        pts = [(x, y)] + pts[1:]
                        self.start_path(c, name, pts, 78.0)
        # advance path cars
        keep = []
        for c in self.pcars:
            c.ps += c.v * dt
            if c.ps >= poly_len(c.path):
                end = c.path[-1]
                if abs(end[0]) > 1400 or abs(end[1]) > 1400:
                    if c.path[-1][1] in (17.0, -17.0) and self.T["light"] < 1e8 and t > self.T["light"]:
                        nm = "EWE" if end[0] > 0 else "EWW"
                        c.mode = "lane"
                        c.lane = nm
                        c.s = 1450.0 + (-1450.0 if nm == "EWE" else -1450.0)
                    continue
                continue
            keep.append(c)
        self.pcars = keep

    def start_path(self, c, name, pts, speed):
        ln = self.lanes[name]
        if c in ln["cars"]:
            ln["cars"].remove(c)
        c.mode = "path"
        c.path = pts
        c.ps = 0.0
        c.v = speed
        c.blink = 1
        self.pcars.append(c)

    def yield_coord(self, name):
        sgn = {"SBo": -1, "NBo": 1, "EWE": -1, "EWW": 1}.get(name)
        if sgn is None:
            return None
        return sgn * (ROUT + 18.0)

    def ring_xy(self, th, rr=RR):
        return RR * 0 + rr * math.cos(th), rr * math.sin(th)

    def entry_angle(self, name):
        pts = {"SBo": (-51, -math.sqrt(RR ** 2 - 51 ** 2)), "NBo": (51, math.sqrt(RR ** 2 - 51 ** 2)),
               "EWE": (-math.sqrt(RR ** 2 - 17 ** 2), 17.0), "EWW": (math.sqrt(RR ** 2 - 17 ** 2), -17.0)}[name]
        return math.atan2(pts[1], pts[0])

    def exit_angle(self, name):
        pts = {"SBo": (-51, math.sqrt(RR ** 2 - 51 ** 2)), "NBo": (51, -math.sqrt(RR ** 2 - 51 ** 2)),
               "EWE": (math.sqrt(RR ** 2 - 17 ** 2), 17.0), "EWW": (-math.sqrt(RR ** 2 - 17 ** 2), -17.0)}[name]
        return math.atan2(pts[1], pts[0])

    def ring_gap(self, name, t):
        te = self.entry_angle(name)
        for c in self.ring:
            d = (c.th - te + math.pi) % (2 * math.pi) - math.pi      # >0: the car is "behind" (will arrive); ring runs to smaller th
            if -0.30 < d < 0.62:
                return False
        return True

    def enter_ring(self, c, name, t):
        ln = self.lanes[name]
        if c in ln["cars"]:
            ln["cars"].remove(c)
        c.mode = "ring"
        c.th = self.entry_angle(name)
        c.tj = 0.0
        c.v = 48.0
        arms = ["SBo", "NBo", "EWE", "EWW"]
        arms.remove(name)
        # exit arm choice: right / straight / left in the proportions 35 / 40 / 25 (opposite arm = straight)
        opp = {"SBo": "NBo", "NBo": "SBo", "EWE": "EWW", "EWW": "EWE"}[name]
        right = {"SBo": "EWW", "NBo": "EWE", "EWE": "SBo", "EWW": "NBo"}[name]
        left = [a for a in arms if a not in (opp, right)][0]
        r = self.rng.rand()
        ex = right if r < 0.35 else (opp if r < 0.75 else left)
        c.exitlane = ex
        c.need = (c.th - self.exit_angle(ex)) % (2 * math.pi)
        if c.need < 0.4:
            c.need += 2 * math.pi
        c.ps = 0.0
        c.t0 = t
        self.ring.append(c)

    def step_ring(self, t, dt):
        cars = self.ring
        if not cars:
            return
        cars.sort(key=lambda c: c.th)
        n = len(cars)
        for i, c in enumerate(list(cars)):
            lead_gap = 1e9
            lead_v = VMAX
            best = None
            for o in cars:
                if o is c:
                    continue
                d = (c.th - o.th) % (2 * math.pi)       # o is ahead of c when its th is smaller (ring runs to smaller th)
                if 0 < d < 1.6 and (best is None or d < best):
                    best = d
                    lead_v = o.v
            if best is not None:
                lead_gap = best * RR - CL
            want = 62.0 if lead_gap > 90 else max(0.0, min(62.0, (lead_gap - 8.0) / 0.45))
            if lead_gap < 14:
                want = min(want, lead_v)
            c.brake = want < c.v - 3
            c.v += max(-220 * dt, min(110 * dt, want - c.v))
            c.v = max(c.v, 0.0)
            dth = c.v * dt / RR
            c.th -= dth
            c.ps += dth
            c.tj += dt
            if c.ps >= c.need:
                cars.remove(c)
                ex = c.exitlane
                c.mode = "lane"
                c.lane = ex
                ln = self.lanes[ex]
                c.s = self.s_of(ex, self.exit_coord(ex)) + 2.0
                c.hold = False
                c.yielded = True
                c.ang0 = None
                c.t0 = t
                c.intent = "through"
                ln["cars"].append(c)
                ln["cars"].sort(key=lambda q: -q.s)

    def exit_coord(self, name):
        sgn = {"SBo": 1, "NBo": -1, "EWE": 1, "EWW": -1}[name]
        a = {"SBo": 51, "NBo": 51, "EWE": 17, "EWW": 17}[name]
        return sgn * math.sqrt(RR ** 2 - a ** 2)

    # ---- the opening vignette: a car and a truck meet head on on a narrow road ------------------------
    def build_vignette(self):
        pass

    def vignette_cars(self, t):
        T = self.T
        out = []
        t0, t1 = T["narrow"], T["two"]
        if t >= T["two"] + 7.0:
            return out
        dur = max(t1 - t0, 3.0)
        # car A: south-bound (screen down) in the left half, truck B: north-bound
        meet = t0 + dur * 0.40
        horn = meet + dur * 0.22
        wide = T["two"] + 1.2
        if t < t0 - 2:
            return out
        # car A
        ya = -430.0 + 125.0 * max(0.0, t - (t0 - 2.0))
        yb = 430.0 - 105.0 * max(0.0, t - (t0 - 2.0))
        ay_stop = -CL / 2 - 6
        by_stop = 86.0 / 2 + 6
        if t < wide:
            ya = min(ya, ay_stop)
            yb = max(yb, by_stop)
            if t > horn:                                   # A backs up
                ya = ay_stop - 52.0 * (t - horn) ** 1.0 if (t - horn) < 3.0 else ay_stop - 156.0 - 0
                ya = min(ya, ay_stop)
            xa = 0.0
            xb = 0.0
            ang_a, ang_b = math.pi / 2, -math.pi / 2
            ba = t > horn and t < horn + 3.0
            out.append(("car", (52, 152, 219), xa, ya, ang_a, 0.0, ba, 0))
            out.append(("truck", (231, 76, 60), xb, yb, ang_b, 0.0, False, 0))
        else:
            u = t - wide
            xa = lerp(0.0, self.lane_x("SBo", t), smooth(u / 1.0))
            xb = lerp(0.0, self.lane_x("NBo", t), smooth(u / 1.0))
            ya0 = ay_stop - 156.0
            yb0 = by_stop
            ya = ya0 + 112.0 * u
            yb = yb0 - 100.0 * u
            if u < 0:
                ya, yb = ya0, yb0
            out.append(("car", (52, 152, 219), xa, ya, math.pi / 2, 0.0, False, 0))
            out.append(("truck", (231, 76, 60), xb, yb, -math.pi / 2, 0.0, False, 0))
        return out

    # ---- per-frame state ---------------------------------------------------------------------------------
    def snapshot(self, t):
        T = self.T
        cars = []
        for c in self.vignette_cars(t):
            cars.append(c)
        db = self.deck_b(t)
        rb = self.lift_b(t)
        for name, ln in self.lanes.items():
            for c in ln["cars"]:
                if c.mode != "lane":
                    continue
                x, y, a = self.lane_pos(name, c.s, t)
                elev = 0.0
                if name in ("SBi", "NBi"):
                    e = smooth((330 - abs(y)) / 195.0)
                    elev = db * e
                if t >= T["lift"] and name in ("SBo", "NBo", "EWE", "EWW") and c.intent != "through" and rb > 0:
                    dd = abs(y) if name in ("SBo", "NBo") else abs(x)
                    elev = max(elev, 0.5 * rb * smooth((ROUT + 150 - dd) / 130.0)) if dd < ROUT + 150 else elev
                # a car that just left the ring straightens out smoothly
                if c.ang0 is None and c.t0:
                    pass
                blink = 1 if c.blink else 0
                cars.append(("car" if c.kind == "taxi" else c.kind, c.col, x, y, a, elev, c.brake, blink, c.fade if c.fade < 1 else 1.0))
        for c in self.pcars:
            x, y, a = poly_at(c.path, c.ps)
            cars.append(("car" if c.kind == "taxi" else c.kind, c.col, x, y, a, 0.0, False, 1, 1.0))
        for c in self.ring:
            x, y = RR * math.cos(c.th), RR * math.sin(c.th)
            a = math.atan2(math.cos(c.th), -math.sin(c.th)) * 1.0
            a = c.th - math.pi / 2                                   # ring runs to smaller th
            a = math.atan2(-math.cos(c.th), math.sin(c.th))
            j = max(0.0, 1.0 - c.ps / 0.35)
            if j > 0:
                arm = {"SBo": (0, -1), "NBo": (0, 1), "EWE": (-1, 0), "EWW": (1, 0)}
            elev = 0.5 * rb
            cars.append(("car" if c.kind == "taxi" else c.kind, c.col, x, y, a, elev, c.brake, 0, 1.0))
        return cars


# ---- drawing, camera and sound live in pack_road_draw.py
import pack_road_draw as _prd  # noqa: E402

Pack.camera = _prd.camera
Pack.render = _prd.render
make_sfx = _prd.make_sfx
