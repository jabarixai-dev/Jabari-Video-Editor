"""Plot Twist Lab scenario: a small Lagos-inspired district, simulated and drawn entirely by code.

Free and offline: Python, Pillow and numpy only. No stock footage, no paid service, no 3D engine.

The world (units are about 0.25 m):  a lagoon on the north edge, two avenues (east-west), three streets
(north-south), traffic lights, 2.5D buildings, trees, yellow danfo buses, cars, trucks, motorbikes,
an ambulance, pedestrians and a ferry.  Traffic is a real car-following simulation (IDM) with traffic
lights, so queues, stops and jams are produced by the simulation, not by canned animation.
"""
import math
import random

import numpy as np
from PIL import Image, ImageDraw

# ------------------------------------------------------------------ geometry
HY = (230.0, 620.0)             # centre lines of the two avenues (east-west)
VX = (150.0, 480.0, 810.0)      # centre lines of the three streets (north-south)
RW = 24.0                       # half road width
SW = 12.0                       # sidewalk width
LANE = 11.0                     # lane centre offset from the road centre line
X0, X1 = -500.0, 1500.0         # east-west roads run from X0 to X1
Y0, Y1 = 30.0, 1500.0           # north-south roads run from Y0 to Y1
SHORE = 16.0                    # water is north of this y
JCT = (VX[1], HY[0])            # the junction used for most close shots

SPECS = {                       # length, width
    "car": (17.0, 9.0), "taxi": (17.0, 9.0), "danfo": (27.0, 11.0), "truck": (34.0, 12.0),
    "amb": (24.0, 10.0), "bike": (9.0, 4.2),
}
CAR_COLORS = [(236, 236, 232), (196, 200, 206), (56, 58, 64), (200, 48, 48), (52, 104, 190), (60, 140, 96),
              (232, 140, 48), (120, 72, 160), (170, 150, 120)]

GRASS = (128, 178, 104)
PLAZA = (214, 208, 196)
ASPHALT = (62, 66, 74)
ASPHALT_SH = (46, 49, 56)
SIDEWALK = (192, 186, 174)
WATER = (38, 128, 162)
ROOFS = [(236, 230, 218), (208, 122, 94), (126, 154, 194), (238, 194, 112), (152, 174, 152), (222, 154, 164), (184, 184, 194),
         (170, 120, 96), (110, 140, 160)]


def _clamp(x, a, b):
    return a if x < a else b if x > b else x


# ------------------------------------------------------------------ traffic lights
def light(kind, t, off):
    """Return 'g', 'y' or 'r' for an approach of the given kind ('H' or 'V') at time t."""
    p = (t + off) % 30.0
    if kind == "H":
        return "g" if p < 12 else "y" if p < 14 else "r"
    return "g" if 15 <= p < 27 else "y" if 27 <= p < 29 else "r"


def idm(v, v0, gap, dv, T=0.9, s0=4.0, a=13.0, b=18.0):
    sstar = s0 + max(0.0, v * T + v * dv / (2.0 * math.sqrt(a * b)))
    return a * (1.0 - (v / v0) ** 4 - (sstar / max(gap, 0.1)) ** 2)


# ------------------------------------------------------------------ the simulation
class Veh:
    __slots__ = ("id", "kind", "lane", "s", "v", "v0", "len", "wid", "color", "frozen", "brake", "alive", "hx", "hy", "amb_f")


class Sim:
    """Car-following traffic with lights, an optional 'everything stops' event, bikes and an ambulance swap.

    events: t_stop (seconds, or None), t_amb (seconds, or None), bike_times (list of seconds)
    """

    def __init__(self, fps, seed=7, rate=0.78):
        self.fps, self.dt = fps, 1.0 / fps
        self.rng = random.Random(seed)
        self.vehs = {}
        self.nid = 0
        self.lanes = []
        for r, y in enumerate(HY):
            for d in (1, -1):
                self.lanes.append(self._lane("H", y + LANE * d, d, r, rate))
        for c, x in enumerate(VX):
            for d in (1, -1):          # +1 = southbound (y grows), drives on the west side
                self.lanes.append(self._lane("V", x - LANE * d, d, c, rate))
        self.bikes = []
        self.t = 0.0

    def _lane(self, kind, fixed, d, idx, rate):
        a, b = (X0, X1) if kind == "H" else (Y0, Y1)
        start, end = (a, b) if d == 1 else (b, a)
        L = abs(end - start)
        stops = []
        cross = VX if kind == "H" else HY
        for ci, cx in enumerate(cross):
            lo, hi = cx - RW, cx + RW
            s_in, s_out = ((lo - start), (hi - start)) if d == 1 else ((start - hi), (start - lo))
            off = (ci * 11 + idx * 7) % 30 if kind == "H" else (idx * 11 + ci * 7) % 30
            stops.append(dict(s_line=s_in - 3.0, s_in=s_in, s_out=s_out, off=off))
        stops.sort(key=lambda q: q["s_in"])
        return dict(kind=kind, fixed=fixed, dir=d, start=start, L=L, veh=[], stops=stops, rate=rate * self.rng.uniform(0.85, 1.15),
                    next=self.rng.uniform(0, 2))

    # -- helpers
    def xy(self, lane, s):
        c = lane["start"] + lane["dir"] * s
        return (c, lane["fixed"]) if lane["kind"] == "H" else (lane["fixed"], c)

    def _new(self, lane, kind=None):
        r = self.rng.random()
        kind = kind or ("danfo" if r < 0.17 else "taxi" if r < 0.27 else "truck" if r < 0.34 else "car")
        ln, wd = SPECS[kind]
        v = Veh()
        v.id, v.kind, v.lane = self.nid, kind, lane
        self.nid += 1
        v.len, v.wid = ln, wd
        v.v0 = self.rng.uniform(27, 36) * (0.85 if kind in ("truck", "danfo") else 1.0)
        v.s, v.v = ln, min(v.v0, 30.0)
        v.color = (244, 196, 30) if kind in ("danfo", "taxi") else (74, 92, 112) if kind == "truck" else self.rng.choice(CAR_COLORS)
        v.frozen, v.brake, v.alive, v.amb_f = False, False, True, -1
        d = lane["dir"]
        v.hx, v.hy = ((d, 0.0) if lane["kind"] == "H" else (0.0, float(d)))
        self.vehs[v.id] = v
        return v

    def _accel(self, v, lead, lane, t):
        if lead is not None:
            a = idm(v.v, v.v0, (lead.s - lead.len) - v.s, v.v - lead.v)
        else:
            a = idm(v.v, v.v0, 1e4, 0.0)
        for sl in lane["stops"]:
            dist = sl["s_line"] - v.s
            if dist < -0.5:
                continue
            if dist > 120:
                break
            st = light(lane["kind"], t, sl["off"])
            must = st == "r" or (st == "y" and dist > v.v * v.v / 12.0 + 1.0)
            if not must and lead is not None and (lead.s - lead.len) < sl["s_out"] + 5.0:
                must = True
            if must:
                a = min(a, idm(v.v, v.v0, max(dist, 0.1), v.v))
            break
        return a

    def freeze_all(self):
        """Everything inside the district (and a margin around it) stops at once; cars further out keep rolling
        in and join the back of the queue, so the jam grows."""
        for ln in self.lanes:
            for v in ln["veh"]:
                x, y = self.xy(ln, v.s - v.len / 2)
                if -200 <= x <= 1200 and 0 <= y <= 1000:
                    v.frozen = True

    def step(self, t):
        dt = self.dt
        for lane in self.lanes:
            vs = lane["veh"]
            if t >= lane["next"]:
                if not vs or (vs[-1].s - vs[-1].len) > 13.0:
                    vs.append(self._new(lane))
                    lane["next"] = t + max(0.7, self.rng.expovariate(lane["rate"]))
                else:
                    lane["next"] = t + 0.15
            for k, v in enumerate(vs):
                lead = vs[k - 1] if k > 0 else None
                if v.frozen:
                    v.v = max(0.0, v.v - 26.0 * dt)
                    a = -30.0
                else:
                    a = self._accel(v, lead, lane, t)
                    v.v = max(0.0, v.v + a * dt)
                v.s += v.v * dt
                if lead is not None:
                    lim = lead.s - lead.len - 1.0
                    if v.s > lim:
                        v.s, v.v = lim, min(v.v, lead.v)
                v.brake = a < -2.5 or v.v < 0.6
            while vs and vs[0].s - vs[0].len > lane["L"] + 20:
                vs[0].alive = False
                vs.pop(0)
        for b in self.bikes:
            if b["alive"]:
                b["s"] += b["v"] * dt
                if b["s"] > b["L"]:
                    b["alive"] = False

    def add_bike(self, h_index, x_start, speed, row=0):
        v = Veh()
        v.id, v.kind, v.lane = self.nid, "bike", None
        self.nid += 1
        v.len, v.wid = SPECS["bike"]
        v.color = [(220, 60, 50), (50, 120, 220), (60, 170, 90), (240, 140, 40), (150, 90, 190)][row % 5]
        v.hx, v.hy, v.v, v.brake, v.frozen, v.alive, v.amb_f = 1.0, 0.0, speed, False, False, True, -1
        self.vehs[v.id] = v
        self.bikes.append(dict(v=speed, s=0.0, x0=x_start, y=HY[h_index] + (row % 3 - 1) * 1.6, L=900.0, alive=True, veh=v))

    def run(self, frames, t_stop=None, t_amb=None, bike_times=(), warm=65.0, hero_hint=None):
        """Warm up, then record `frames` frames. Returns a Track object."""
        warm_steps = int(warm * self.fps)
        t = -warm
        for ln in self.lanes:
            ln["next"] = t + self.rng.uniform(0, 2)
        for _ in range(warm_steps):
            self.step(t)
            t += self.dt
        fid, fx, fy, fv, ff = [], [], [], [], []
        bike_times = sorted(bike_times)
        bi = 0
        stopped = False
        amb_id = -1
        for f in range(frames):
            t = f * self.dt
            if t_stop is not None and not stopped and t >= t_stop:
                self.freeze_all()
                stopped = True
            if t_amb is not None and amb_id < 0 and t >= t_amb:
                amb_id = self._pick_amb()
                if amb_id >= 0:
                    self.vehs[amb_id].amb_f = f
            while bi < len(bike_times) and t >= bike_times[bi]:
                self.add_bike(0, JCT[0] - 150, 27 + 3 * (bi % 3), row=bi)
                bi += 1
            self.step(t)
            ids, xs, ys, vs, fl = [], [], [], [], []
            for lane in self.lanes:
                for v in lane["veh"]:
                    x, y = self.xy(lane, v.s - v.len / 2)
                    ids.append(v.id)
                    xs.append(x)
                    ys.append(y)
                    vs.append(v.v)
                    fl.append((1 if v.brake else 0) | (2 if v.frozen else 0))
            for b in self.bikes:
                if b["alive"]:
                    ids.append(b["veh"].id)
                    xs.append(b["x0"] + b["s"])
                    ys.append(b["y"])
                    vs.append(b["v"])
                    fl.append(4)
            fid.append(np.array(ids, np.int32))
            fx.append(np.array(xs, np.float32))
            fy.append(np.array(ys, np.float32))
            fv.append(np.array(vs, np.float32))
            ff.append(np.array(fl, np.uint8))
        info = {i: dict(kind=v.kind, len=v.len, wid=v.wid, color=v.color, hx=v.hx, hy=v.hy, amb_f=v.amb_f,
                        lane_kind=(v.lane["kind"] if v.lane else "H"), lane_dir=(v.lane["dir"] if v.lane else 1),
                        lane_fixed=(v.lane["fixed"] if v.lane else HY[0]))
                for i, v in self.vehs.items()}
        return Track(self.fps, fid, fx, fy, fv, ff, info, amb_id, self)

    def _pick_amb(self):
        """A car that joined the queue after the stop (so it sits bumper to bumper) becomes the trapped ambulance."""
        lane = self.lanes[0]       # eastbound on the first avenue
        vs = lane["veh"]
        tail = [i for i, v in enumerate(vs) if not v.frozen and v.v < 0.3 and v.kind in ("car", "taxi")]
        if len(tail) >= 4:
            return vs[tail[min(3, len(tail) - 1)]].id
        best, bd = -1, 1e9
        for v in vs:
            if v.kind in ("car", "taxi"):
                x, _ = self.xy(lane, v.s - v.len / 2)
                if abs(x - 330) < bd:
                    best, bd = v.id, abs(x - 330)
        return best


class Track:
    def __init__(self, fps, fid, fx, fy, fv, ff, info, amb_id, sim):
        self.fps, self.fid, self.fx, self.fy, self.fv, self.ff = fps, fid, fx, fy, fv, ff
        self.info, self.amb_id, self.n = info, amb_id, len(fid)
        self.hero = -1

    def pos(self, vid, f):
        f = min(max(f, 0), self.n - 1)
        k = np.where(self.fid[f] == vid)[0]
        if len(k):
            return float(self.fx[f][k[0]]), float(self.fy[f][k[0]])
        return None

    def pos_clamped(self, vid, f):
        """Position of a vehicle, searching nearby frames if it is not alive in this one."""
        for d in (0, 1, -1, 3, -3, 12, -12):
            p = self.pos(vid, f + d)
            if p:
                return p
        return None

    def pick_hero(self, f):
        f = min(max(f, 0), self.n - 1)
        best, bd = -1, 1e9
        for i, vid in enumerate(self.fid[f]):
            inf = self.info[int(vid)]
            if inf["kind"] == "danfo" and inf["lane_kind"] == "H" and self.fv[f][i] > 18:
                d = abs(self.fx[f][i] - 330) + abs(self.fy[f][i] - HY[0]) * 0.5
                if d < bd:
                    best, bd = int(vid), d
        if best < 0:
            for i, vid in enumerate(self.fid[f]):
                if self.info[int(vid)]["kind"] == "danfo":
                    best = int(vid)
                    break
        self.hero = best
        return best

    def counts(self, f):
        f = min(max(f, 0), self.n - 1)
        x, y, v, fl = self.fx[f], self.fy[f], self.fv[f], self.ff[f]
        m = ((fl & 4) == 0) & (x > -520) & (x < 1520) & (y > 0) & (y < 1520)      # the whole simulated map
        moving = int(np.count_nonzero(m & (v > 1.5)))
        return moving, int(np.count_nonzero(m)) - moving


# ------------------------------------------------------------------ pedestrians
PCOL = [(235, 235, 235), (230, 90, 70), (60, 120, 210), (250, 200, 60), (90, 170, 110), (170, 90, 190), (30, 30, 34), (240, 140, 50)]

class Peds:
    """People who climb out of stopped cars and walk along the sidewalks. Position is an exact function of time."""

    def __init__(self, track, t_start, rng_seed=11, share=0.7, spread=9.0):
        rng = random.Random(rng_seed)
        self.items = []
        fps = track.fps
        f_end = min(track.n - 1, int((t_start + spread) * fps))
        stop_t = {}
        for f in range(int(t_start * fps), f_end + 1):
            for i, vid in enumerate(track.fid[f]):
                vid = int(vid)
                if track.fv[f][i] < 0.4 and vid not in stop_t and not (track.ff[f][i] & 4):
                    stop_t[vid] = f / fps
        f = f_end
        for i, vid in enumerate(track.fid[f]):
            vid = int(vid)
            inf = track.info[vid]
            if vid not in stop_t or inf["kind"] == "bike" or rng.random() > share:
                continue
            cx, cy = float(track.fx[f][i]), float(track.fy[f][i])
            if inf["lane_kind"] == "H":
                road_y = min(HY, key=lambda y: abs(y - cy))
                side = 1 if cy > road_y else -1
                door = (cx, cy + side * (inf["wid"] / 2 + 1))
                walk = (cx, road_y + side * (RW + SW / 2))
                direction = (rng.choice((1.0, -1.0)), 0.0)
            else:
                road_x = min(VX, key=lambda x: abs(x - cx))
                side = 1 if cx > road_x else -1
                door = (cx + side * (inf["wid"] / 2 + 1), cy)
                walk = (road_x + side * (RW + SW / 2), cy)
                direction = (0.0, rng.choice((1.0, -1.0)))
            t0 = max(t_start + rng.random() * spread, stop_t[vid] + 0.6)
            color = rng.choice([(235, 235, 235), (230, 90, 70), (60, 120, 210), (250, 200, 60), (90, 170, 110), (170, 90, 190), (30, 30, 34)])
            self.items.append(dict(t0=t0, door=door, walk=walk, dir=direction, sp=rng.uniform(5.0, 7.0), color=color))
        self.items.sort(key=lambda q: q["t0"])
        # everyday walkers on the sidewalks (they exist before anything happens)
        self.everyday = []
        arng = random.Random(rng_seed + 1)
        for _ in range(130):
            if arng.random() < 0.6:
                y = arng.choice(HY) + arng.choice((-1, 1)) * (RW + SW / 2 + arng.uniform(-2, 2))
                self.everyday.append(dict(kind="H", fixed=y, p0=arng.uniform(X0, X1), dir=arng.choice((1, -1)), sp=arng.uniform(4.5, 6.5), color=arng.choice(PCOL)))
            else:
                x = arng.choice(VX) + arng.choice((-1, 1)) * (RW + SW / 2 + arng.uniform(-2, 2))
                self.everyday.append(dict(kind="V", fixed=x, p0=arng.uniform(Y0, Y1), dir=arng.choice((1, -1)), sp=arng.uniform(4.5, 6.5), color=arng.choice(PCOL)))

    def positions(self, t):
        out = []
        for e in self.everyday:
            if e["kind"] == "H":
                span = X1 - X0
                x = X0 + ((e["p0"] - X0 + e["dir"] * e["sp"] * (t + 70.0)) % span)
                out.append((x, e["fixed"], e["color"], x))
            else:
                span = Y1 - Y0
                y = Y0 + ((e["p0"] - Y0 + e["dir"] * e["sp"] * (t + 70.0)) % span)
                out.append((e["fixed"], y, e["color"], y))
        for p in self.items:
            if t < p["t0"]:
                break
            d = p["sp"] * (t - p["t0"])
            dx, dy = p["walk"][0] - p["door"][0], p["walk"][1] - p["door"][1]
            d1 = math.hypot(dx, dy)
            if d < d1:
                k = d / d1
                out.append((p["door"][0] + dx * k, p["door"][1] + dy * k, p["color"], d))
            else:
                e = d - d1
                out.append((p["walk"][0] + p["dir"][0] * e, p["walk"][1] + p["dir"][1] * e, p["color"], d))
        return out


# ------------------------------------------------------------------ static scenery
def build_scenery(seed=5):
    rng = random.Random(seed)
    xs = [(-700, VX[0] - RW - SW), (VX[0] + RW + SW, VX[1] - RW - SW), (VX[1] + RW + SW, VX[2] - RW - SW), (VX[2] + RW + SW, 1700)]
    ys = [(SHORE + 18, HY[0] - RW - SW), (HY[0] + RW + SW, HY[1] - RW - SW), (HY[1] + RW + SW, 1700)]
    blocks, buildings, trees = [], [], []
    for yi, (ya, yb) in enumerate(ys):
        for xi, (xa, xb) in enumerate(xs):
            blocks.append((xa, ya, xb, yb))
            park = (xi == 1 and yi == 1)
            plaza = (xi == 2 and yi == 0)
            if park:
                for _ in range(26):
                    trees.append((rng.uniform(xa + 8, xb - 8), rng.uniform(ya + 8, yb - 8), rng.uniform(6, 10)))
                continue
            cell = 95.0
            nx = max(1, int((xb - xa) / cell))
            ny = max(1, int((yb - ya) / cell))
            cw, ch = (xb - xa) / nx, (yb - ya) / ny
            for i in range(nx):
                for j in range(ny):
                    if plaza and rng.random() < 0.55:
                        trees.append((xa + (i + .5) * cw, ya + (j + .5) * ch, rng.uniform(6, 9)))
                        continue
                    if rng.random() < 0.12:
                        trees.append((xa + (i + .5) * cw, ya + (j + .5) * ch, rng.uniform(6, 9)))
                        continue
                    g = 7.0
                    bx0, by0 = xa + i * cw + g, ya + j * ch + g
                    bx1, by1 = xa + (i + 1) * cw - g, ya + (j + 1) * ch - g
                    ht = rng.choice([22, 28, 36, 48, 60, 78, 96, 120, 150])
                    buildings.append(dict(x0=bx0, y0=by0, x1=bx1, y1=by1, h=float(ht), roof=rng.choice(ROOFS)))
    # street trees along the sidewalk edges
    for y in HY:
        for x in np.arange(-480, 1480, 46):
            if not any(abs(x - v) < RW + 20 for v in VX):
                trees.append((float(x), y - RW - SW - 3, 4.5))
                trees.append((float(x), y + RW + SW + 3, 4.5))
    return dict(blocks=blocks, buildings=buildings, trees=trees)


_glow_cache = {}


def _glow(radius, color):
    key = (int(radius), color)
    g = _glow_cache.get(key)
    if g is None:
        r = max(2, int(radius))
        m = Image.radial_gradient("L").resize((r * 2, r * 2))
        m = m.point(lambda p: int(max(0, 255 - p) * 0.75))
        g = (Image.new("RGB", (r * 2, r * 2), color), m)
        _glow_cache[key] = g
    return g


# ------------------------------------------------------------------ the drawing
class Scene:
    def __init__(self, track, peds, fps, W, H, SS=2):
        self.track, self.peds, self.fps = track, peds, fps
        self.W, self.H, self.SS = W, H, SS
        self.Wc, self.Hc = W * SS, H * SS
        self.sc = build_scenery()
        self.hero_ring = True
        self.ferry_t0 = 0.0

    # coordinate helpers --------------------------------------------------------------
    def _setup(self, cam):
        cx, cy, vw = cam
        self.cx, self.cy, self.vw = cx, cy, vw
        self.k = self.Wc / vw
        self.hb = max(260.0, 200.0 + vw * 1.15)     # camera height for the 2.5D look

    def X(self, x):
        return (x - self.cx) * self.k + self.Wc / 2

    def Y(self, y):
        return (y - self.cy) * self.k + self.Hc / 2

    def vis(self, x0, y0, x1, y1, m=0.0):
        return not (self.X(x1) < -m or self.X(x0) > self.Wc + m or self.Y(y1) < -m or self.Y(y0) > self.Hc + m)

    def rect(self, d, x0, y0, x1, y1, fill):
        if self.vis(x0, y0, x1, y1):
            d.rectangle([self.X(x0), self.Y(y0), self.X(x1), self.Y(y1)], fill=fill)

    # main ------------------------------------------------------------------------------
    def render(self, cam, f, t, grade=1.0, hero=-1, ring_t=0.0):
        self._setup(cam)
        img = Image.new("RGB", (self.Wc, self.Hc), GRASS)
        d = ImageDraw.Draw(img)
        self._ground(d, t)
        glows = []
        self._vehicles(d, f, t, glows, hero, ring_t)
        self._people(d, t)
        self._buildings(d)
        self._trees(d)
        for g in glows:
            gx, gy, r, col, a = g
            sprite, mask = _glow(r, col)
            if a < 1.0:
                mask = mask.point(lambda p, a=a: int(p * a))
            img.paste(sprite, (int(gx - r), int(gy - r)), mask)
        return img.resize((self.W, self.H), Image.BOX)

    # ground, roads, water --------------------------------------------------------------
    def _ground(self, d, t):
        k = self.k
        for (x0, y0, x1, y1) in self.sc["blocks"]:
            self.rect(d, x0, y0, x1, y1, PLAZA)
        # water + promenade
        self.rect(d, -2000, -1600, 3000, SHORE, WATER)
        if self.vis(-2000, -1600, 3000, SHORE):
            top = max(0, self.Y(-1600))
            bot = self.Y(SHORE)
            step = max(14 * k, 10)
            y = ((self.Y(SHORE) - 4) % step)
            n = 0
            while y < bot and n < 140:
                if y > top:
                    pts = []
                    for i in range(0, self.Wc + 40, 40):
                        wy = y + math.sin(i * 0.011 + t * 1.6 + y * 0.02) * 3.0 * self.SS
                        pts.append((i, wy))
                    d.line(pts, fill=(88, 170, 198), width=max(1, int(1.2 * self.SS)))
                y += step
                n += 1
        self.rect(d, -2000, SHORE, 3000, SHORE + 18, (206, 200, 188))
        # roads
        for y in HY:
            self.rect(d, X0 - 400, y - RW - SW, X1 + 400, y + RW + SW, SIDEWALK)
        for x in VX:
            self.rect(d, x - RW - SW, Y0 - 14, x + RW + SW, Y1 + 400, SIDEWALK)
        for y in HY:
            self.rect(d, X0 - 400, y - RW, X1 + 400, y + RW, ASPHALT)
        for x in VX:
            self.rect(d, x - RW, Y0 - 14, x + RW, Y1 + 400, ASPHALT)
        # lane lines: double yellow centre, white edges
        lw = 0.9
        for y in HY:
            self.rect(d, X0 - 400, y - 1.3 - lw / 2, X1 + 400, y - 1.3 + lw / 2, (232, 190, 60))
            self.rect(d, X0 - 400, y + 1.3 - lw / 2, X1 + 400, y + 1.3 + lw / 2, (232, 190, 60))
            self.rect(d, X0 - 400, y - RW + 1.5, X1 + 400, y - RW + 2.4, (236, 234, 224))
            self.rect(d, X0 - 400, y + RW - 2.4, X1 + 400, y + RW - 1.5, (236, 234, 224))
        for x in VX:
            self.rect(d, x - 1.3 - lw / 2, Y0 - 14, x - 1.3 + lw / 2, Y1 + 400, (232, 190, 60))
            self.rect(d, x + 1.3 - lw / 2, Y0 - 14, x + 1.3 + lw / 2, Y1 + 400, (232, 190, 60))
            self.rect(d, x - RW + 1.5, Y0 - 14, x - RW + 2.4, Y1 + 400, (236, 234, 224))
            self.rect(d, x + RW - 2.4, Y0 - 14, x + RW - 1.5, Y1 + 400, (236, 234, 224))
        # junction boxes (clean) and zebra crossings
        for y in HY:
            for x in VX:
                self.rect(d, x - RW, y - RW, x + RW, y + RW, ASPHALT)
                for i in range(-int(RW) + 3, int(RW) - 2, 5):
                    for (a, b, c, e) in ((x - RW - 9, y + i, x - RW - 3, y + i + 2.6), (x + RW + 3, y + i, x + RW + 9, y + i + 2.6),
                                         (x + i, y - RW - 9, x + i + 2.6, y - RW - 3), (x + i, y + RW + 3, x + i + 2.6, y + RW + 9)):
                        self.rect(d, a, b, c, e, (232, 230, 222))
        # traffic light markers (state of each approach)
        if self.vw < 700:
            for ri, y in enumerate(HY):
                for ci, x in enumerate(VX):
                    off = (ci * 11 + ri * 7) % 30
                    sh = light("H", t, off)
                    sv = light("V", t, (ri * 11 + ci * 7) % 30)
                    col = {"g": (60, 220, 90), "y": (250, 200, 40), "r": (240, 60, 50)}
                    for (px, py, st) in ((x - RW - 4, y - RW - 3, sh), (x + RW + 4, y + RW + 3, sh),
                                         (x + RW + 3, y - RW - 4, sv), (x - RW - 3, y + RW + 4, sv)):
                        if self.vis(px - 3, py - 3, px + 3, py + 3):
                            r = max(2.0, 2.4 * k)
                            d.ellipse([self.X(px) - r, self.Y(py) - r, self.X(px) + r, self.Y(py) + r], fill=col[st], outline=(30, 30, 34))

    # vehicles --------------------------------------------------------------------------
    def _vehicles(self, d, f, t, glows, hero, ring_t):
        tr = self.track
        f = min(max(f, 0), tr.n - 1)
        ids, xs, ys, vs, fl = tr.fid[f], tr.fx[f], tr.fy[f], tr.fv[f], tr.ff[f]
        order = np.argsort(ys)
        m = 40.0
        x0, x1 = self.cx - self.vw / 2 - m, self.cx + self.vw / 2 + m
        vh = self.vw * self.Hc / self.Wc
        y0, y1 = self.cy - vh / 2 - m, self.cy + vh / 2 + m
        for i in order:
            x, y = float(xs[i]), float(ys[i])
            if x < x0 or x > x1 or y < y0 or y > y1:
                continue
            vid = int(ids[i])
            inf = tr.info[vid]
            kind = inf["kind"]
            if inf["amb_f"] >= 0 and f >= inf["amb_f"]:
                kind = "amb"
            self._draw_vehicle(d, kind, inf, x, y, float(vs[i]), int(fl[i]), t, glows)
            if vid == hero and ring_t > 0:
                r = (16 + 3 * math.sin(t * 6)) * self.k
                cxp, cyp = self.X(x), self.Y(y)
                d.ellipse([cxp - r, cyp - r, cxp + r, cyp + r], outline=(255, 255, 255), width=max(2, int(0.5 * self.k)))

    def _draw_vehicle(self, d, kind, inf, x, y, v, flags, t, glows):
        L, W = SPECS[kind]
        hx, hy = inf["hx"], inf["hy"]
        k = self.k

        def P(u, w):
            return (self.X(x + u * hx - w * hy), self.Y(y + u * hy + w * hx))

        def quad(u0, u1, w0, w1, col):
            d.polygon([P(u0, w0), P(u1, w0), P(u1, w1), P(u0, w1)], fill=col)

        if kind == "bike":
            quad(-L / 2, L / 2, -0.9, 0.9, (40, 40, 44))
            r = 2.0 * k
            px, py = P(-0.5, 0)
            d.ellipse([px - r, py - r, px + r, py + r], fill=inf["color"])
            hxp, hyp = P(0.5, 0)
            d.ellipse([hxp - r * .6, hyp - r * .6, hxp + r * .6, hyp + r * .6], fill=(236, 190, 150))
            return
        col = inf["color"] if kind != "amb" else (246, 246, 248)
        # shadow
        d.polygon([P(-L / 2 + 1.5, -W / 2 + 1.5), P(L / 2 + 1.5, -W / 2 + 1.5), P(L / 2 + 1.5, W / 2 + 1.5), P(-L / 2 + 1.5, W / 2 + 1.5)], fill=ASPHALT_SH)
        c = 2.0
        body = [(-L / 2 + c, -W / 2), (L / 2 - c, -W / 2), (L / 2, -W / 2 + c), (L / 2, W / 2 - c), (L / 2 - c, W / 2), (-L / 2 + c, W / 2),
                (-L / 2, W / 2 - c), (-L / 2, -W / 2 + c)]
        d.polygon([P(u, w) for u, w in body], fill=col)
        dark = (36, 44, 58)
        if kind in ("car", "taxi"):
            quad(L * .10, L * .30, -W * .38, W * .38, dark)           # windscreen
            quad(-L * .38, -L * .22, -W * .36, W * .36, dark)          # rear window
            roof = tuple(min(255, int(c_ * 1.08 + 8)) for c_ in col)
            quad(-L * .20, L * .08, -W * .38, W * .38, roof)
            if kind == "taxi":
                quad(-L * .06, L * .02, -W * .16, W * .16, (30, 30, 30))
        elif kind == "danfo":
            quad(L * .30, L * .45, -W * .40, W * .40, dark)
            quad(-L * .48, L * .28, -W * .5, -W * .38, (28, 28, 30))   # black side stripe
            quad(-L * .48, L * .28, W * .38, W * .5, (28, 28, 30))
            quad(-L * .42, L * .24, -W * .26, W * .26, (252, 214, 70))  # roof
            if k > 3:
                for i in range(5):
                    u = -L * .40 + i * L * .13
                    quad(u, u + 0.7, -W * .26, W * .26, (200, 150, 20))
        elif kind == "truck":
            quad(L * .22, L * .46, -W * .42, W * .42, dark)
            quad(-L * .48, L * .18, -W * .46, W * .46, (206, 210, 216))
            quad(-L * .48, L * .18, -W * .46, -W * .38, (170, 176, 184))
        elif kind == "amb":
            quad(L * .16, L * .34, -W * .40, W * .40, dark)
            quad(-L * .46, L * .12, -W * .12, W * .12, (216, 40, 44))
            quad(-L * .16, -L * .02, -W * .30, W * .30, (216, 40, 44))
            on = int(t * 4) % 2 == 0
            for sgn, cc in ((-1, (255, 60, 60)), (1, (70, 130, 255))):
                lx, ly = P(L * .22, sgn * W * .3)
                d.ellipse([lx - 1.4 * k, ly - 1.4 * k, lx + 1.4 * k, ly + 1.4 * k], fill=cc if (on == (sgn < 0)) else (60, 60, 66))
                if on == (sgn < 0):
                    glows.append((lx, ly, 14 * k, cc, 0.9))
        # lights
        braking = bool(flags & 1)
        tail = (255, 40, 40) if braking else (150, 28, 28)
        quad(-L / 2, -L / 2 + 1.5, -W * .42, -W * .22, tail)
        quad(-L / 2, -L / 2 + 1.5, W * .22, W * .42, tail)
        quad(L / 2 - 1.2, L / 2, -W * .42, -W * .24, (250, 246, 210))
        quad(L / 2 - 1.2, L / 2, W * .24, W * .42, (250, 246, 210))

    # people and boats -----------------------------------------------------------------
    def _people(self, d, t):
        k = self.k
        if self.peds is not None:
            vh = self.vw * self.Hc / self.Wc
            for (x, y, col, dist) in self.peds.positions(t):
                if abs(x - self.cx) > self.vw / 2 + 10 or abs(y - self.cy) > vh / 2 + 10:
                    continue
                sway = math.sin(dist * 0.9) * 0.5
                px, py = self.X(x), self.Y(y + sway)
                r = max(2.2, 3.5 * k, 4.2 if self.vw > 500 else 0)
                d.ellipse([px - r + k * .6, py - r + k * .6, px + r + k * .6, py + r + k * .6], fill=(70, 74, 80))
                d.ellipse([px - r, py - r, px + r, py + r], fill=col)
                hr = r * 0.62
                d.ellipse([px - hr, py - hr, px + hr, py + hr], fill=(226, 178, 140))
        # ferry on the lagoon
        self._ferry(d, t)

    def _ferry(self, d, t):
        k = self.k
        for (speed, y, sc, off) in ((24.0, -120.0, 1.0, 220.0), (30.0, -330.0, 0.5, 700.0)):
            x = (((t - self.ferry_t0) * speed + off + 800) % 3000) - 800
            L, W = 120 * sc, 34 * sc
            if not self.vis(x - L, y - W, x + L, y + W):
                continue
            hull = [(x - L / 2, y - W / 2), (x + L / 2 - 18 * sc, y - W / 2), (x + L / 2 + 6 * sc, y), (x + L / 2 - 18 * sc, y + W / 2), (x - L / 2, y + W / 2)]
            for dy in (-1, 1):                                     # wake
                d.line([(self.X(x - L / 2), self.Y(y + dy * W * .3)), (self.X(x - L / 2 - 90 * sc), self.Y(y + dy * W * .9))],
                       fill=(200, 232, 240), width=max(1, int(2.0 * k * sc)))
            d.polygon([(self.X(a), self.Y(b)) for a, b in hull], fill=(244, 244, 240))
            d.rectangle([self.X(x - L * .30), self.Y(y - W * .30), self.X(x + L * .20), self.Y(y + W * .30)], fill=(54, 120, 200))
            d.rectangle([self.X(x - L * .24), self.Y(y - W * .20), self.X(x + L * .14), self.Y(y + W * .20)], fill=(250, 250, 250))
            d.rectangle([self.X(x - L / 2), self.Y(y - W * .06), self.X(x + L / 2 - 20 * sc), self.Y(y + W * .06)], fill=(232, 70, 60))

    # buildings with a simple top-down perspective -------------------------------------
    def _buildings(self, d):
        cx, cy, hb = self.cx, self.cy, self.hb
        vh = self.vw * self.Hc / self.Wc
        items = []
        mx = self.vw * 0.35
        for b in self.sc["buildings"]:
            if b["x1"] < self.cx - self.vw / 2 - mx or b["x0"] > self.cx + self.vw / 2 + mx:
                continue
            if b["y1"] < self.cy - vh / 2 - mx or b["y0"] > self.cy + vh / 2 + mx:
                continue
            dist = abs((b["x0"] + b["x1"]) / 2 - cx) + abs((b["y0"] + b["y1"]) / 2 - cy)
            items.append((dist, b))
        items.sort(key=lambda q: -q[0])
        for _, b in items:
            f = 1.0 + b["h"] / hb
            base = [(self.X(b["x0"]), self.Y(b["y0"])), (self.X(b["x1"]), self.Y(b["y0"])), (self.X(b["x1"]), self.Y(b["y1"])), (self.X(b["x0"]), self.Y(b["y1"]))]
            sx, sy = self.Wc / 2, self.Hc / 2
            roof = [(sx + (px - sx) * f, sy + (py - sy) * f) for px, py in base]
            rc = b["roof"]
            walls = []
            if cx > b["x1"]:
                walls.append((1, 2, (int(rc[0] * .62), int(rc[1] * .62), int(rc[2] * .66))))          # east wall
            if cx < b["x0"]:
                walls.append((3, 0, (int(rc[0] * .5), int(rc[1] * .5), int(rc[2] * .56))))            # west wall
            if cy > b["y1"]:
                walls.append((2, 3, (int(rc[0] * .72), int(rc[1] * .72), int(rc[2] * .74))))          # south wall
            if cy < b["y0"]:
                walls.append((0, 1, (int(rc[0] * .56), int(rc[1] * .56), int(rc[2] * .6))))           # north wall
            for a, c, col in walls:
                d.polygon([base[a], base[c], roof[c], roof[a]], fill=col)
            d.polygon(roof, fill=rc)
            if self.k > 1.5:           # a little roof detail
                mx_, my_ = (roof[0][0] + roof[2][0]) / 2, (roof[0][1] + roof[2][1]) / 2
                w_ = abs(roof[1][0] - roof[0][0]) * .18
                h_ = abs(roof[2][1] - roof[1][1]) * .18
                d.rectangle([mx_ - w_, my_ - h_, mx_ + w_, my_ + h_], fill=tuple(int(c_ * .86) for c_ in rc))

    def _trees(self, d):
        vh = self.vw * self.Hc / self.Wc
        for (x, y, r) in self.sc["trees"]:
            if abs(x - self.cx) > self.vw / 2 + 12 or abs(y - self.cy) > vh / 2 + 12:
                continue
            px, py, rr = self.X(x), self.Y(y), r * self.k
            d.ellipse([px - rr + .4 * self.k, py - rr + .6 * self.k, px + rr + .4 * self.k, py + rr + .6 * self.k], fill=(78, 120, 70))
            d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=(70, 150, 78))
            d.ellipse([px - rr * .55, py - rr * .6, px + rr * .35, py + rr * .3], fill=(96, 176, 96))
