"""Stickman-Schlag im flachen 2D-Look (Ausholen, Smear, Hit-Stop, Impact, Flug).

Aufruf:  python3 scripts/schlag.py
Ergebnis: renders/schlag.mp4 und renders/schlag.gif

Alles wird pro Bild als flaches 2D-Mesh mit Vertexfarben neu aufgebaut und mit
Cycles (nur Emission, orthografische Kamera) gerendert. So lassen sich die
typischen Tricks von Hand-Animationen direkt steuern:
  * gemischtes Timing (Ruhe "auf Zweien", Action "auf Einsen")
  * Smear-Frames (mehrfach gezeichneter Arm im schnellsten Moment)
  * Hit-Stop (Bild friert beim Treffer ein) + Kamera-Shake + Zoom-Punch
  * Impact-Frame (invertierte Farben), Sternblitz, Glow, Schockwelle
  * Staub, Speedlines, Funken, nachschwingendes Stirnband
"""
import math
import os
import random
import shutil
import subprocess

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRAMES_DIR = os.path.join(ROOT, "renders", "frames", "schlag")
MP4_PATH = os.path.join(ROOT, "renders", "schlag.mp4")
GIF_PATH = os.path.join(ROOT, "renders", "schlag.gif")

FPS = 24
RES_X, RES_Y = 960, 540
SAMPLES = 16

# Körpermaße (Meter)
TORSO, NECK = 0.52, 0.2
UPPER, FORE = 0.32, 0.30
THIGH, SHIN = 0.46, 0.46
HEAD_R, LIMB_R, BODY_R, FIST_R = 0.15, 0.045, 0.06, 0.058

HERO_COL = (0.08, 0.08, 0.09)
ENEMY_COL = (0.42, 0.42, 0.44)
BAND_COL = (0.86, 0.10, 0.13)
WHITE = (0.98, 0.98, 0.98)
RED = (0.95, 0.15, 0.15)


# --- Hilfsfunktionen ---------------------------------------------------------

def srgb_to_lin(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def lerp(a, b, u):
    return a + (b - a) * u


def lerp2(a, b, u):
    return (lerp(a[0], b[0], u), lerp(a[1], b[1], u))


def add(a, b):
    return (a[0] + b[0], a[1] + b[1])


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def mul(a, s):
    return (a[0] * s, a[1] * s)


def length(a):
    return math.hypot(a[0], a[1])


def rot_cw(v, ang):
    """Vektor im Uhrzeigersinn drehen (Winkel 0 = nach oben, + = nach vorn)."""
    c, s = math.cos(ang), math.sin(ang)
    return (v[0] * c + v[1] * s, -v[0] * s + v[1] * c)


EASES = {
    "lin": lambda u: u,
    "io": lambda u: u * u * (3 - 2 * u),
    "in": lambda u: u ** 3,
    "out": lambda u: 1 - (1 - u) ** 3,
}


# --- Zeichenfläche: sammelt Polygone mit Farbe/Alpha und Tiefe -----------------

class Canvas:
    def __init__(self):
        self.verts, self.faces, self.cols = [], [], []
        self.palette = None  # optionaler Farbtausch (Impact-Frame)

    def _col(self, c, a):
        if self.palette:
            c = self.palette(c)
        return (srgb_to_lin(c[0]), srgb_to_lin(c[1]), srgb_to_lin(c[2]), a)

    def poly(self, pts, col, depth, alpha=1.0):
        base = len(self.verts)
        self.verts += [(p[0], depth, p[1]) for p in pts]
        self.faces.append(list(range(base, base + len(pts))))
        self.cols += [self._col(col, alpha)] * len(pts)

    def fan(self, center, ring, c_in, a_in, c_out, a_out, depth):
        """Dreiecksfächer mit Farbverlauf von der Mitte zum Rand."""
        base = len(self.verts)
        self.verts.append((center[0], depth, center[1]))
        self.verts += [(p[0], depth, p[1]) for p in ring]
        n = len(ring)
        ci, co = self._col(c_in, a_in), self._col(c_out, a_out)
        for i in range(n):
            self.faces.append([base, base + 1 + i, base + 1 + (i + 1) % n])
            self.cols += [ci, co, co]

    def band(self, inner, outer, c_in, a_in, c_out, a_out, depth):
        """Ring/Streifen aus Vierecken zwischen zwei gleich langen Punktlisten."""
        n = len(inner)
        ci, co = self._col(c_in, a_in), self._col(c_out, a_out)
        for i in range(n):
            j = (i + 1) % n
            base = len(self.verts)
            for p in (inner[i], outer[i], outer[j], inner[j]):
                self.verts.append((p[0], depth, p[1]))
            self.faces.append([base, base + 1, base + 2, base + 3])
            self.cols += [ci, co, co, ci]

    def circle(self, c, r, col, depth, alpha=1.0, n=24):
        self.poly(circle_pts(c, r, n), col, depth, alpha)

    def capsule(self, a, b, r, col, depth, alpha=1.0, r2=None):
        self.poly(capsule_pts(a, b, r, r if r2 is None else r2), col, depth, alpha)


def circle_pts(c, r, n=24, rx=None):
    rx = r if rx is None else rx
    return [(c[0] + rx * math.cos(2 * math.pi * i / n),
             c[1] + r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def capsule_pts(a, b, ra, rb, n=8):
    d = sub(b, a)
    ang = math.atan2(d[1], d[0])
    pts = []
    for i in range(n + 1):  # Halbkreis um b
        t = ang - math.pi / 2 + math.pi * i / n
        pts.append((b[0] + rb * math.cos(t), b[1] + rb * math.sin(t)))
    for i in range(n + 1):  # Halbkreis um a
        t = ang + math.pi / 2 + math.pi * i / n
        pts.append((a[0] + ra * math.cos(t), a[1] + ra * math.sin(t)))
    return pts


# --- Posen & Rig -------------------------------------------------------------

def P(hip, torso, head, hand_l, hand_r, foot_l, foot_r, ease="io"):
    """Pose: Hüfte (Welt), Rumpf-/Kopfwinkel, Hände relativ zum Hals (Blickrichtung
    = +x), Füße ('w', x, y) in Weltkoordinaten oder ('r', x, y) relativ zur Hüfte."""
    return dict(hip=hip, torso=torso, head=head, hands=[hand_l, hand_r],
                feet=[foot_l, foot_r], ease=ease)


def foot_rel(pose, i, facing):
    kind, x, y = pose["feet"][i]
    if kind == "r":
        return (x, y)
    return ((x - pose["hip"][0]) * facing, y - pose["hip"][1])


def pose_at(keys, t, facing):
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, k0), (t1, k1) in zip(keys, keys[1:]):
        if t0 <= t <= t1:
            u = EASES[k1["ease"]]((t - t0) / (t1 - t0))
            feet = []
            for i in range(2):
                if k0["feet"][i][0] == "w" and k1["feet"][i][0] == "w":
                    p = lerp2(k0["feet"][i][1:], k1["feet"][i][1:], u)
                    feet.append(("w",) + p)
                else:
                    p = lerp2(foot_rel(k0, i, facing), foot_rel(k1, i, facing), u)
                    feet.append(("r",) + p)
            return dict(hip=lerp2(k0["hip"], k1["hip"], u),
                        torso=lerp(k0["torso"], k1["torso"], u),
                        head=lerp(k0["head"], k1["head"], u),
                        hands=[lerp2(k0["hands"][i], k1["hands"][i], u) for i in range(2)],
                        feet=feet, ease="lin")
    return keys[-1][1]


def ik(root, target, l1, l2, pref):
    """2-Knochen-IK in 2D; pref wählt die Seite, in die das Gelenk knickt."""
    d = sub(target, root)
    dist = max(1e-5, length(d))
    reach = l1 + l2 - 1e-4
    if dist > reach:
        target = add(root, mul(d, reach / dist))
        dist = reach
    base = math.atan2(d[1], d[0])
    off = math.acos(max(-1, min(1, (l1 * l1 + dist * dist - l2 * l2) / (2 * l1 * dist))))
    best = None
    for s in (1, -1):
        j = (root[0] + l1 * math.cos(base + s * off), root[1] + l1 * math.sin(base + s * off))
        score = (j[0] - root[0]) * pref[0] + (j[1] - root[1]) * pref[1]
        if best is None or score > best[0]:
            best = (score, j)
    return best[1], target


def skeleton(pose, facing):
    hip = pose["hip"]
    a = pose["torso"]

    def w(v):  # Blickrichtungs-Raum -> Welt
        return (v[0] * facing, v[1])

    neck = add(hip, w(mul((math.sin(a), math.cos(a)), TORSO)))
    ha = a + pose["head"]
    head = add(neck, w(mul((math.sin(ha), math.cos(ha)), NECK)))
    elbow_pref = w(rot_cw((-0.4, -1.0), a))
    knee_pref = w(rot_cw((1.0, 0.1), a))
    arms, legs = [], []
    for i in range(2):
        tgt = add(neck, w(pose["hands"][i]))
        el, hand = ik(neck, tgt, UPPER, FORE, elbow_pref)
        arms.append((neck, el, hand))
        kind, fx, fy = pose["feet"][i]
        ft = (fx, fy) if kind == "w" else add(hip, w((fx, fy)))
        kn, foot = ik(hip, ft, THIGH, SHIN, knee_pref)
        legs.append((hip, kn, foot))
    return dict(hip=hip, neck=neck, head=head, head_ang=ha, arms=arms, legs=legs,
                facing=facing)


def head_frame(sk, v):
    """Punkt im Kopf-Raum (x = Blickrichtung) -> Welt."""
    r = rot_cw(v, sk["head_ang"])
    return add(sk["head"], (r[0] * sk["facing"], r[1]))


HAIR = [(-0.14, 0.06), (-0.30, 0.10), (-0.13, 0.11), (-0.25, 0.25), (-0.05, 0.15),
        (-0.03, 0.29), (0.05, 0.15), (0.13, 0.20), (0.13, 0.06)]


def draw_char(cv, sk, col, depth, hero=False, alpha=1.0, only_arm=None):
    if only_arm is not None:
        sh, el, ha = sk["arms"][only_arm]
        cv.capsule(sh, el, LIMB_R, col, depth, alpha)
        cv.capsule(el, ha, LIMB_R, col, depth, alpha)
        cv.circle(ha, FIST_R, col, depth, alpha, 16)
        return
    far, near = depth + 0.02, depth - 0.02
    for i, d in ((0, far), (1, near)):  # 0 = hinteres, 1 = vorderes Glied
        hip, kn, ft = sk["legs"][i]
        cv.capsule(hip, kn, LIMB_R, col, d)
        cv.capsule(kn, ft, LIMB_R, col, d)
        sh, el, ha = sk["arms"][i]
        cv.capsule(sh, el, LIMB_R, col, d - 0.005)
        cv.capsule(el, ha, LIMB_R, col, d - 0.005)
        cv.circle(ha, FIST_R, col, d - 0.005, 1.0, 16)
    cv.capsule(sk["hip"], sk["neck"], BODY_R, col, depth, 1.0, BODY_R * 1.15)
    cv.circle(sk["head"], HEAD_R, col, depth - 0.001)
    if hero:
        cv.poly([head_frame(sk, (0, 0))] + [head_frame(sk, p) for p in HAIR], col, depth - 0.001)
        cv.capsule(head_frame(sk, (-0.155, 0.03)), head_frame(sk, (0.155, 0.03)),
                   0.032, BAND_COL, depth - 0.003)


# --- Choreografie ------------------------------------------------------------

W, R = "w", "r"
HERO_KEYS = [
    (0,  P((-1.00, 0.86), 0.12, -0.05, (0.30, 0.00), (0.14, -0.06), (W, -0.72, 0), (W, -1.28, 0))),
    (8,  P((-1.00, 0.83), 0.14, -0.05, (0.29, -0.03), (0.13, -0.09), (W, -0.72, 0), (W, -1.28, 0))),
    (16, P((-1.00, 0.86), 0.12, -0.05, (0.30, 0.00), (0.14, -0.06), (W, -0.72, 0), (W, -1.28, 0))),
    # Ausholen: tief, Gewicht nach hinten, Faust zurück
    (22, P((-1.12, 0.78), -0.08, 0.12, (0.34, 0.06), (-0.16, -0.14), (W, -0.72, 0), (W, -1.28, 0), "io")),
    # Ausfallschritt (Smear-Phase)
    (25, P((-0.70, 0.76), 0.28, 0.0, (0.20, -0.02), (0.30, 0.10), (W, -0.40, 0.16), (W, -1.18, 0), "in")),
    # Kontakt
    (27, P((-0.42, 0.72), 0.40, -0.05, (0.04, -0.12), (0.52, 0.33), (W, -0.05, 0), (W, -1.02, 0.02), "lin")),
    (31, P((-0.38, 0.71), 0.44, -0.05, (0.02, -0.14), (0.55, 0.30), (W, -0.05, 0), (W, -1.02, 0.02), "out")),
    (36, P((-0.45, 0.80), 0.25, 0.00, (0.25, 0.00), (0.30, 0.05), (W, -0.05, 0), (W, -0.85, 0.12), "io")),
    (40, P((-0.50, 0.86), 0.12, 0.00, (0.28, 0.02), (0.15, -0.10), (W, -0.05, 0), (W, -0.75, 0), "io")),
    (52, P((-0.45, 0.88), 0.06, 0.05, (-0.03, -0.58), (0.06, -0.58), (W, -0.05, 0), (W, -0.75, 0), "io")),
    (64, P((-0.45, 0.885), 0.06, 0.05, (-0.03, -0.58), (0.06, -0.58), (W, -0.05, 0), (W, -0.75, 0), "io")),
]

ENEMY_KEYS = [
    (0,  P((0.30, 0.86), 0.05, 0.0, (0.18, -0.30), (0.06, -0.35), (W, 0.08, 0), (W, 0.55, 0))),
    (10, P((0.30, 0.84), 0.07, 0.05, (0.17, -0.33), (0.05, -0.38), (W, 0.08, 0), (W, 0.55, 0))),
    (20, P((0.30, 0.86), 0.05, 0.0, (0.18, -0.30), (0.06, -0.35), (W, 0.08, 0), (W, 0.55, 0))),
    (25, P((0.30, 0.85), 0.02, 0.10, (0.22, -0.15), (0.12, -0.20), (W, 0.08, 0), (W, 0.55, 0))),
    (27, P((0.30, 0.85), 0.02, 0.10, (0.22, -0.15), (0.12, -0.20), (W, 0.08, 0), (W, 0.55, 0))),
    # Kopf schnappt zurück, Körper hebt ab und rotiert nach hinten
    (28, P((0.45, 0.90), -0.45, -0.70, (0.35, 0.15), (0.20, 0.30), (R, 0.35, -0.85), (R, -0.05, -0.88), "out")),
    (30, P((0.80, 1.05), -0.85, -0.50, (0.40, 0.25), (0.15, 0.45), (R, 0.55, -0.70), (R, 0.30, -0.82), "lin")),
    (34, P((1.50, 1.18), -1.30, -0.30, (0.50, 0.10), (0.35, 0.35), (R, 0.75, -0.35), (R, 0.70, -0.05), "lin")),
    (38, P((2.10, 0.85), -1.60, -0.20, (0.45, 0.20), (0.30, 0.40), (R, 0.85, 0.05), (R, 0.80, 0.30), "in")),
    # Aufprall, Abprall, Rutschen
    (41, P((2.55, 0.16), -1.60, 0.10, (0.10, 0.45), (-0.20, 0.40), (R, 0.85, 0.25), (R, 0.75, 0.50), "in")),
    (44, P((2.85, 0.32), -1.45, -0.20, (-0.40, 0.25), (-0.30, 0.40), (R, 0.80, 0.45), (R, 0.65, 0.70), "out")),
    (48, P((3.10, 0.13), -1.60, 0.00, (-0.60, -0.04), (-0.55, 0.02), (R, 0.90, -0.04), (R, 0.86, 0.00), "in")),
    (52, P((3.17, 0.12), -1.60, 0.00, (-0.60, -0.04), (-0.55, 0.02), (R, 0.90, -0.05), (R, 0.80, 0.14), "out")),
    (64, P((3.17, 0.12), -1.60, 0.00, (-0.60, -0.04), (-0.55, 0.02), (R, 0.90, -0.05), (R, 0.80, 0.14), "io")),
]

IMPACT_T = 27

# Ausgabe-Timeline: (Animationszeit, Tag). Ruhe auf Zweien, Action auf Einsen.
TIMELINE = []
for t in range(0, 23, 2):
    TIMELINE += [(t, "")] * 2
TIMELINE += [(22, "")] * 2                       # kurz halten vor dem Losschlagen
TIMELINE += [(24.5, "smear"), (26.0, "smear")]   # Ausfallschritt mit Smear
TIMELINE += [(27, "invert")]                     # Impact-Frame
TIMELINE += [(27, "hit%d" % i) for i in range(4)]  # Hit-Stop
TIMELINE += [(t, "") for t in range(28, 49)]     # Flug auf Einsen
for t in range(50, 64, 2):
    TIMELINE += [(t, "")] * 2
TIMELINE += [(64, "")] * 10

CAM_KEYS = [  # Animationszeit, Mitte x, Mitte y, Bildbreite
    (0, -0.35, 1.05, 4.6), (22, -0.45, 1.0, 4.2), (27, -0.05, 1.2, 3.7),
    (36, 1.1, 1.05, 5.6), (48, 1.45, 1.0, 5.9), (64, 1.45, 1.0, 5.9),
]


def camera_at(t):
    for (t0, *a), (t1, *b) in zip(CAM_KEYS, CAM_KEYS[1:]):
        if t0 <= t <= t1:
            u = EASES["io"]((t - t0) / (t1 - t0))
            return [lerp(x, y, u) for x, y in zip(a, b)]
    return CAM_KEYS[-1][1:]


# --- Hintergrund & Effekte ---------------------------------------------------

BG_ROWS = [(-4, 0.70), (0.0, 0.74), (0.75, 0.74), (0.95, 0.66), (1.05, 0.62),
           (1.2, 0.70), (1.6, 0.79), (6, 0.81)]


def draw_background(cv, dark=False):
    for (y0, c0), (y1, c1) in zip(BG_ROWS, BG_ROWS[1:]):
        if dark:
            a, b = (0.10, 0.03, 0.03), (0.10, 0.03, 0.03)
        else:
            a, b = (c0, c0, c0 + 0.005), (c1, c1, c1 + 0.005)
        base = len(cv.verts)
        cv.verts += [(-30, 20, y0), (30, 20, y0), (30, 20, y1), (-30, 20, y1)]
        cv.faces.append([base, base + 1, base + 2, base + 3])
        la = (srgb_to_lin(a[0]), srgb_to_lin(a[1]), srgb_to_lin(a[2]), 1)
        lb = (srgb_to_lin(b[0]), srgb_to_lin(b[1]), srgb_to_lin(b[2]), 1)
        cv.cols += [la, la, lb, lb]


def draw_shadow(cv, sk, ground_h):
    h = max(0.0, sk["hip"][1] - ground_h)
    s = max(0.25, 1.0 - h * 0.7)
    xs = [p[0] for leg in sk["legs"] for p in leg] + [sk["neck"][0]]
    cx = (min(xs) + max(xs)) / 2
    w = max(0.35, (max(xs) - min(xs)) / 2 + 0.12) * s
    cv.poly(circle_pts((cx, -0.01), 0.05 * s, 28, rx=w), (0, 0, 0), 15, 0.16 * s)


def starburst(cv, c, rng, r_in, r_out, n, col, depth, alpha=1.0, spread=0.18):
    pts = []
    off = rng.random() * math.pi
    for i in range(n):
        a = off + 2 * math.pi * i / n
        ro = r_out * rng.uniform(0.5, 1.0)
        pts.append((c[0] + r_in * math.cos(a - spread), c[1] + r_in * math.sin(a - spread)))
        pts.append((c[0] + ro * math.cos(a), c[1] + ro * math.sin(a)))
        pts.append((c[0] + r_in * math.cos(a + spread), c[1] + r_in * math.sin(a + spread)))
    cv.fan(c, pts, col, alpha, col, alpha, depth)


def glow(cv, c, r, depth, strength=1.0):
    n = 32
    inner = circle_pts(c, r * 0.25, n)
    mid = circle_pts(c, r * 0.55, n)
    outer = circle_pts(c, r, n)
    cv.fan(c, inner, WHITE, strength, (1.0, 0.85, 0.85), strength * 0.9, depth)
    cv.band(inner, mid, (1.0, 0.85, 0.85), strength * 0.9, RED, strength * 0.45, depth)
    cv.band(mid, outer, RED, strength * 0.45, RED, 0.0, depth)


def shard(cv, c, ang, r0, r1, width, col, depth, alpha=1.0):
    d = (math.cos(ang), math.sin(ang))
    nrm = (-d[1], d[0])
    p0 = add(c, mul(d, r0))
    pm = add(c, mul(d, lerp(r0, r1, 0.35)))
    p1 = add(c, mul(d, r1))
    cv.poly([add(p0, mul(nrm, width * 0.2)), add(pm, mul(nrm, width)), p1,
             sub(pm, mul(nrm, width)), sub(p0, mul(nrm, width * 0.2))], col, depth, alpha)


class Particles:
    def __init__(self):
        self.items = []

    def dust(self, x, rng, n=9, power=1.0, direction=0.0):
        for _ in range(n):
            vx = rng.uniform(-1, 1) * 0.05 * power + direction * 0.04
            self.items.append(dict(kind="dust", p=(x + rng.uniform(-0.15, 0.15), rng.uniform(0.02, 0.12)),
                                   v=(vx, rng.uniform(0.005, 0.02) * power),
                                   r=rng.uniform(0.07, 0.14) * power, age=0,
                                   life=rng.randint(9, 15)))

    def sparks(self, c, rng):
        for i in range(16):
            ang = rng.uniform(-0.9, 1.1)
            sp = rng.uniform(0.06, 0.16)
            self.items.append(dict(kind="spark" if i % 3 else "drop", p=c,
                                   v=(math.cos(ang) * sp, math.sin(ang) * sp),
                                   r=rng.uniform(0.012, 0.025), age=0, life=rng.randint(8, 16)))

    def step(self):
        for it in self.items:
            it["age"] += 1
            p, v = it["p"], it["v"]
            if it["kind"] == "dust":
                it["v"] = (v[0] * 0.85, v[1] * 0.9)
                it["r"] *= 1.06
            else:
                it["v"] = (v[0] * 0.95, v[1] - 0.012)
            it["p"] = add(p, it["v"])
        self.items = [it for it in self.items if it["age"] < it["life"] and it["p"][1] > -0.05]

    def draw(self, cv):
        for it in self.items:
            f = 1 - it["age"] / it["life"]
            if it["kind"] == "dust":
                cv.circle(it["p"], it["r"], (0.90, 0.90, 0.90), 0.6, 0.85 * f, 18)
            else:
                tail = sub(it["p"], mul(it["v"], 1.6))
                col = WHITE if it["kind"] == "spark" else (0.6, 0.05, 0.07)
                cv.capsule(tail, it["p"], it["r"] * 0.5, col, 0.4, f, it["r"])


class Ribbon:
    """Stirnband-Enden: einfache Verlet-Kette, die dem Kopf hinterherschwingt."""

    def __init__(self, anchor, n=6, seg=0.075):
        self.seg = seg
        self.p = [(anchor[0] - i * seg, anchor[1] - i * 0.01) for i in range(n)]
        self.prev = list(self.p)

    def step(self, anchor, wind):
        new = [anchor]
        for i in range(1, len(self.p)):
            v = sub(self.p[i], self.prev[i])
            new.append(add(add(self.p[i], mul(v, 0.86)), (wind[0], wind[1] - 0.006)))
        self.prev = self.p
        for _ in range(3):
            new[0] = anchor
            for i in range(1, len(new)):
                d = sub(new[i], new[i - 1])
                l = max(1e-6, length(d))
                new[i] = add(new[i - 1], mul(d, self.seg / l))
        self.p = new

    def draw(self, cv, depth, offset=0.0):
        pts = [add(p, (0, offset * i * 0.4)) for i, p in enumerate(self.p)]
        for i in range(len(pts) - 1):
            r = 0.028 * (1 - i / len(pts)) + 0.008
            cv.capsule(pts[i], pts[i + 1], r, BAND_COL, depth)


# --- Blender-Szene -----------------------------------------------------------

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = SAMPLES
scene.cycles.use_denoising = False
scene.cycles.max_bounces = 0
scene.cycles.transparent_max_bounces = 64
scene.render.resolution_x, scene.render.resolution_y = RES_X, RES_Y
scene.render.resolution_percentage = 100
scene.render.fps = FPS
scene.view_settings.view_transform = "Standard"
scene.render.image_settings.file_format = "PNG"

mat = bpy.data.materials.new("Flat")
mat.use_nodes = True
nt = mat.node_tree
nt.nodes.clear()
n_attr = nt.nodes.new("ShaderNodeAttribute")
n_attr.attribute_name = "Col"
n_emit = nt.nodes.new("ShaderNodeEmission")
n_transp = nt.nodes.new("ShaderNodeBsdfTransparent")
n_mix = nt.nodes.new("ShaderNodeMixShader")
n_out = nt.nodes.new("ShaderNodeOutputMaterial")
nt.links.new(n_attr.outputs["Color"], n_emit.inputs["Color"])
nt.links.new(n_attr.outputs["Alpha"], n_mix.inputs["Fac"])
nt.links.new(n_transp.outputs[0], n_mix.inputs[1])
nt.links.new(n_emit.outputs[0], n_mix.inputs[2])
nt.links.new(n_mix.outputs[0], n_out.inputs["Surface"])

cam_data = bpy.data.cameras.new("Kamera")
cam_data.type = "ORTHO"
cam_data.clip_end = 200
cam = bpy.data.objects.new("Kamera", cam_data)
cam.rotation_euler = (math.pi / 2, 0, 0)
scene.collection.objects.link(cam)
scene.camera = cam

obj = bpy.data.objects.new("Bild", bpy.data.meshes.new("Bild"))
scene.collection.objects.link(obj)


def show(cv):
    old = obj.data
    me = bpy.data.meshes.new("Bild")
    me.from_pydata(cv.verts, [], cv.faces)
    attr = me.color_attributes.new("Col", "FLOAT_COLOR", "CORNER")
    attr.data.foreach_set("color", [c for col in cv.cols for c in col])
    me.materials.append(mat)
    obj.data = me
    bpy.data.meshes.remove(old)


# --- Bilder erzeugen ---------------------------------------------------------

def first_frame_at(t):
    return next(i for i, (tt, _) in enumerate(TIMELINE) if tt >= t)


impact_sk = skeleton(pose_at(ENEMY_KEYS, IMPACT_T, -1), -1)
IMPACT_C = add(impact_sk["head"], (-0.08, -0.04))
F_IMPACT = first_frame_at(IMPACT_T)
EVENTS = {
    first_frame_at(23): ("dust", -1.25, 0.8, -1.0),
    first_frame_at(26.5): ("dust", -0.05, 1.0, 1.0),
    F_IMPACT + 5: ("sparks",),
    first_frame_at(41): ("dust", 2.5, 1.4, 1.0),
    first_frame_at(48): ("dust", 3.15, 0.8, 1.0),
}
SHAKE = {first_frame_at(41): 0.05, first_frame_at(41) + 1: 0.03}

if os.path.isdir(FRAMES_DIR):
    shutil.rmtree(FRAMES_DIR)
os.makedirs(FRAMES_DIR)

parts = Particles()
hero0 = skeleton(pose_at(HERO_KEYS, 0, 1), 1)
ribbons = [Ribbon(head_frame(hero0, (-0.155, 0.03))), Ribbon(head_frame(hero0, (-0.155, 0.0)))]
last_t = None
last_anchor = head_frame(hero0, (-0.155, 0.03))

for f, (t, tag) in enumerate(TIMELINE):
    rng = random.Random(1000 + f)
    cv = Canvas()
    inverted = tag == "invert"
    hitstop = tag.startswith("hit")
    if inverted:
        cv.palette = lambda c: WHITE if c in (HERO_COL, ENEMY_COL, BAND_COL) else c

    hero = skeleton(pose_at(HERO_KEYS, t, 1), 1)
    enemy = skeleton(pose_at(ENEMY_KEYS, t, -1), -1)
    if hitstop:  # Gegner zittert beim Treffer
        j = (rng.uniform(-1, 1) * 0.025, rng.uniform(-1, 1) * 0.015)
        enemy = skeleton(dict(pose_at(ENEMY_KEYS, t, -1),
                              hip=add(pose_at(ENEMY_KEYS, t, -1)["hip"], j),
                              feet=[(R,) + foot_rel(pose_at(ENEMY_KEYS, t, -1), i, -1)
                                    for i in range(2)]), -1)

    # Ereignisse & Partikel
    ev = EVENTS.get(f)
    if ev and ev[0] == "dust":
        parts.dust(ev[1], rng, n=int(9 * ev[2]), power=ev[2], direction=ev[3])
    elif ev and ev[0] == "sparks":
        parts.sparks(IMPACT_C, rng)
    if not hitstop and not inverted:
        parts.step()

    # Stirnband nur bewegen, wenn sich die Zeichnung ändert (passt zu "auf Zweien")
    anchor = head_frame(hero, (-0.155, 0.03))
    if t != last_t:
        vel = sub(anchor, last_anchor)
        for k, rb in enumerate(ribbons):
            rb.step(head_frame(hero, (-0.155, 0.03 - 0.03 * k)),
                    (-0.012 - vel[0] * 0.25, 0.002 * (1 - k) - vel[1] * 0.25))
        last_anchor, last_t = anchor, t

    draw_background(cv, dark=inverted)
    if not inverted:
        draw_shadow(cv, hero, 0.86)
        draw_shadow(cv, enemy, 0.86)

    # Speedlines hinter dem fliegenden Gegner
    if 28 <= t <= 39:
        for k in range(7):
            y = enemy["hip"][1] + rng.uniform(-0.5, 0.6)
            x0 = enemy["hip"][0] - rng.uniform(0.3, 0.7)
            ln = rng.uniform(0.6, 1.4) * (1 - (t - 28) / 14)
            cv.capsule((x0 - ln, y), (x0, y), 0.006, WHITE, 3, 0.8, 0.012)

    # Smear: Arm mehrfach entlang des Weges zeichnen
    if tag == "smear":
        for k in range(1, 5):
            ghost = skeleton(pose_at(HERO_KEYS, t - 0.45 * k, 1), 1)
            draw_char(cv, ghost, HERO_COL, 1.03 + 0.001 * k, only_arm=1)
            draw_char(cv, ghost, HERO_COL, 1.03 + 0.001 * k, only_arm=0)
        for k in range(6):
            a = skeleton(pose_at(HERO_KEYS, t - 2.2, 1), 1)["arms"][1][2]
            b = hero["arms"][1][2]
            o = (0, rng.uniform(-0.12, 0.12))
            cv.capsule(add(a, o), add(b, mul(o, 0.3)), 0.004, HERO_COL, 1.05, 0.8, 0.012)
    if t in (28, 29):  # Kopf-Smear beim Zurückschnappen
        for k in range(1, 4):
            g = skeleton(pose_at(ENEMY_KEYS, t - 0.3 * k, -1), -1)
            cv.circle(g["head"], HEAD_R * (1 - 0.08 * k), ENEMY_COL, 1.55 + 0.01 * k, 0.6)

    draw_char(cv, enemy, ENEMY_COL, 1.5)
    for k, rb in enumerate(ribbons):
        rb.draw(cv, 1.04 + 0.001 * k)
    draw_char(cv, hero, HERO_COL, 1.0, hero=True)
    parts.draw(cv)

    # Impact-Effekte
    if inverted:
        glow(cv, IMPACT_C, 1.6, 0.2, 1.0)
        for k in range(14):
            ang = rng.uniform(0, 2 * math.pi)
            shard(cv, IMPACT_C, ang, 0.15, rng.uniform(1.2, 3.0), rng.uniform(0.02, 0.06), WHITE, 0.1)
    if hitstop:
        i = int(tag[3:])
        glow(cv, IMPACT_C, 0.75 + 0.25 * i, 0.3, 1.0 - 0.18 * i)
        starburst(cv, IMPACT_C, rng, 0.07, 0.75 - 0.08 * i, 9, WHITE, 0.2)
        if i < 2:
            for k in range(7):
                ang = rng.uniform(-1.0, 1.3)
                shard(cv, IMPACT_C, ang, rng.uniform(0.3, 0.5), rng.uniform(0.9, 1.6),
                      rng.uniform(0.025, 0.05), (0.05, 0.05, 0.05), 0.25)
        r0 = 0.25 + 0.22 * i
        cv.band(circle_pts(IMPACT_C, r0, 40), circle_pts(IMPACT_C, r0 + 0.05 - 0.01 * i, 40),
                WHITE, 0.9, WHITE, 0.9, 0.22)

    # Kamera: Fahrt, Zoom-Punch und Shake
    cx, cy, width = camera_at(t)
    shake = 0.0
    if inverted or hitstop:
        i = 0 if inverted else int(tag[3:]) + 1
        width *= 0.86 + 0.03 * i
        cx, cy = lerp(cx, IMPACT_C[0], 0.25), lerp(cy, IMPACT_C[1], 0.2)
        shake = 0.07 * (1 - i / 5)
    shake = max(shake, SHAKE.get(f, 0.0))
    cam.location = (cx + rng.uniform(-1, 1) * shake, -50, cy + rng.uniform(-1, 1) * shake)
    cam.rotation_euler = (math.pi / 2, rng.uniform(-1, 1) * shake * 0.15, 0)
    cam_data.ortho_scale = width

    show(cv)
    scene.render.filepath = os.path.join(FRAMES_DIR, "f_%04d.png" % f)
    bpy.ops.render.render(write_still=True)
    print("Bild %d/%d" % (f + 1, len(TIMELINE)), flush=True)

pattern = os.path.join(FRAMES_DIR, "f_%04d.png")
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-framerate", str(FPS), "-i", pattern,
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", MP4_PATH], check=True)
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-framerate", str(FPS), "-i", pattern,
                "-vf", "scale=480:-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse",
                "-loop", "0", GIF_PATH], check=True)
print("Gespeichert:", MP4_PATH, GIF_PATH)
