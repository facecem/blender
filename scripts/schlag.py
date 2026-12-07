"""Stickman-Konter im flachen 2D-Look: Gegner schlägt, Held taucht ab, Uppercut.

Aufruf:  python3 scripts/schlag.py
Ergebnis: renders/schlag.mp4 und renders/schlag.gif

Hauptposen liegen auf einer Zeitleiste; jedes Bild wird neu gezeichnet ("auf
Einsen"), mit kräftigen Beschleunigungs-/Bremskurven, Bögen und nachziehenden
Armen. Der Schlag selbst bleibt kurz: ein Smear-Bild, dann der Treffer. Dazu:
  * gebogene, spitz zulaufende Glieder statt gerader Stäbe
  * Smear-Bild direkt vor dem Treffer (Pinselstriche + Geisterarme)
  * Hit-Stop + Kamera-Shake + Zoom-Punch
  * Impact: weißer Glow, rotes Fadenkreuz, rote Wirbel, Kratzlinien
  * Gegner fliegt in hohem Bogen mit Salto, prallt ab, rutscht aus
  * flache Staubwolken, Bewegungsschleier, Funken, Luftzug-Linien
Alles wird pro Bild als flaches 2D-Mesh mit Vertexfarben aufgebaut und mit
Cycles (nur Emission, orthografische Kamera) gerendert.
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
TORSO, NECK, SHOULDER = 0.42, 0.17, 0.36
UPPER, FORE = 0.27, 0.27
THIGH, SHIN = 0.40, 0.40
HEAD_R, LIMB_R, LIMB_END_R, BODY_R = 0.15, 0.062, 0.048, 0.07

HERO_COL = (0.13, 0.13, 0.13)
ENEMY_COL = (0.45, 0.45, 0.45)
HAIR_COL = (0.96, 0.96, 0.96)
DUST_COL = (0.86, 0.86, 0.86)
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


def bezier(a, c, b, n):
    return [add(add(mul(a, (1 - t) ** 2), mul(c, 2 * t * (1 - t))), mul(b, t * t))
            for t in (i / n for i in range(n + 1))]


# --- Zeichenfläche: sammelt Polygone mit Farbe/Alpha und Tiefe -----------------

class Canvas:
    def __init__(self):
        self.verts, self.faces, self.cols = [], [], []

    @staticmethod
    def _col(c, a):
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

    def stroke(self, pts, w0, w1, col, depth, alpha=1.0, caps=True):
        """Pinselstrich entlang einer Punktliste, Breite von w0 nach w1."""
        n = len(pts)
        left, right = [], []
        for i, p in enumerate(pts):
            d = sub(pts[min(i + 1, n - 1)], pts[max(i - 1, 0)])
            l = max(1e-6, length(d))
            w = lerp(w0, w1, i / (n - 1))
            nrm = (-d[1] / l * w, d[0] / l * w)
            left.append(add(p, nrm))
            right.append(sub(p, nrm))
        c = self._col(col, alpha)
        for i in range(n - 1):
            base = len(self.verts)
            for p in (left[i], left[i + 1], right[i + 1], right[i]):
                self.verts.append((p[0], depth, p[1]))
            self.faces.append([base, base + 1, base + 2, base + 3])
            self.cols += [c] * 4
        if caps:
            self.circle(pts[0], w0, col, depth, alpha, 16)
            self.circle(pts[-1], w1, col, depth, alpha, 16)


def circle_pts(c, r, n=24, rx=None):
    rx = r if rx is None else rx
    return [(c[0] + rx * math.cos(2 * math.pi * i / n),
             c[1] + r * math.sin(2 * math.pi * i / n)) for i in range(n)]


# --- Posen & Rig -------------------------------------------------------------

W, R = "w", "r"


def P(hip, torso, head, hand_l, hand_r, foot_l, foot_r, arch=0.0):
    """Pose: Hüfte (Welt), Rumpf-/Kopfwinkel (0 = aufrecht, + = nach vorn),
    Hände relativ zur Schulter (x = Blickrichtung), Füße ('w', x, y) in
    Weltkoordinaten oder ('r', x, y) relativ zur Hüfte. arch biegt den Rumpf."""
    return dict(hip=hip, torso=torso, head=head, hands=[hand_l, hand_r],
                feet=[foot_l, foot_r], arch=arch)


def spun(hip, spin, head, hands, feet, arch=0.0):
    """Pose aus einer aufrechten Grundhaltung, die als Ganzes gedreht wird."""
    pose = P(hip, spin, head, rot_cw(hands[0], spin), rot_cw(hands[1], spin),
             (R,) + rot_cw(feet[0], spin), (R,) + rot_cw(feet[1], spin), arch)
    pose["base"] = (hands, feet)  # für saubere Drehung zwischen zwei Posen
    return pose


def foot_rel(pose, i, facing):
    kind, x, y = pose["feet"][i]
    if kind == R:
        return (x, y)
    return ((x - pose["hip"][0]) * facing, y - pose["hip"][1])


def blend(p0, p1, u, facing, hip=None):
    """Zwischenpose. Gedrehte Posen werden über den Drehwinkel interpoliert."""
    if "base" in p0 and "base" in p1:
        (h0, f0), (h1, f1) = p0["base"], p1["base"]
        return spun(hip or lerp2(p0["hip"], p1["hip"], u), lerp(p0["torso"], p1["torso"], u),
                    lerp(p0["head"], p1["head"], u), [lerp2(h0[i], h1[i], u) for i in range(2)],
                    [lerp2(f0[i], f1[i], u) for i in range(2)], lerp(p0["arch"], p1["arch"], u))
    feet = []
    for i in range(2):
        if p0["feet"][i][0] == W and p1["feet"][i][0] == W:
            feet.append((W,) + lerp2(p0["feet"][i][1:], p1["feet"][i][1:], u))
        else:
            feet.append((R,) + lerp2(foot_rel(p0, i, facing), foot_rel(p1, i, facing), u))
    return dict(hip=hip or lerp2(p0["hip"], p1["hip"], u), torso=lerp(p0["torso"], p1["torso"], u),
                head=lerp(p0["head"], p1["head"], u), arch=lerp(p0["arch"], p1["arch"], u),
                hands=[lerp2(p0["hands"][i], p1["hands"][i], u) for i in range(2)], feet=feet)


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

    up = w((math.sin(a), math.cos(a)))
    neck = add(hip, mul(up, TORSO))
    ha = a + pose["head"]
    head = add(neck, mul(w((math.sin(ha), math.cos(ha))), NECK))
    shoulder = add(hip, mul(up, SHOULDER))
    elbow_pref = w(rot_cw((-0.4, -1.0), a))
    knee_pref = w(rot_cw((1.0, 0.1), a))
    arms, legs = [], []
    for i in range(2):
        el, hand = ik(shoulder, add(shoulder, w(pose["hands"][i])), UPPER, FORE, elbow_pref)
        arms.append((shoulder, el, hand))
        kind, fx, fy = pose["feet"][i]
        ft = (fx, fy) if kind == W else add(hip, w((fx, fy)))
        kn, foot = ik(hip, ft, THIGH, SHIN, knee_pref)
        legs.append((hip, kn, foot))
    perp = w((math.cos(a), -math.sin(a)))  # zeigt nach vorn
    spine_ctrl = add(mul(add(hip, neck), 0.5), mul(perp, pose["arch"]))
    return dict(hip=hip, neck=neck, head=head, head_ang=ha, arms=arms, legs=legs,
                spine=spine_ctrl, facing=facing)


def head_frame(sk, v):
    """Punkt im Kopf-Raum (x = Blickrichtung) -> Welt."""
    r = rot_cw(v, sk["head_ang"])
    return add(sk["head"], (r[0] * sk["facing"], r[1]))


HAIR = [(0.15, 0.02), (0.21, 0.07), (0.14, 0.09), (0.19, 0.15), (0.10, 0.13), (0.12, 0.22),
        (0.04, 0.15), (0.02, 0.25), (-0.03, 0.16), (-0.09, 0.24), (-0.10, 0.13),
        (-0.19, 0.18), (-0.15, 0.07), (-0.24, 0.06), (-0.155, 0.0), (-0.08, 0.05),
        (0.0, 0.065), (0.08, 0.05)]


def limb(cv, a, j, b, col, depth, alpha=1.0):
    """Gebogenes, spitz zulaufendes Glied (weiche Kurve statt Knick)."""
    mid = mul(add(a, b), 0.5)
    ctrl = add(j, mul(sub(j, mid), 0.5))
    cv.stroke(bezier(a, ctrl, b, 12), LIMB_R, LIMB_END_R, col, depth, alpha)


def draw_char(cv, sk, col, depth, hero=False, alpha=1.0, only_arm=None):
    if only_arm is not None:
        limb(cv, *sk["arms"][only_arm], col, depth, alpha)
        return
    for i, d in ((0, depth + 0.02), (1, depth - 0.02)):  # 0 = hinten, 1 = vorn
        limb(cv, *sk["legs"][i], col, d, alpha)
        limb(cv, *sk["arms"][i], col, d - 0.005, alpha)
    cv.stroke(bezier(sk["hip"], sk["spine"], sk["neck"], 10), BODY_R, BODY_R * 0.95,
              col, depth, alpha)
    cv.circle(sk["head"], HEAD_R, col, depth - 0.001, alpha, 32)
    if hero:
        cv.poly([head_frame(sk, (0, 0.07))] + [head_frame(sk, p) for p in HAIR],
                HAIR_COL, depth - 0.002, alpha)


# --- Hauptposen --------------------------------------------------------------

# Held (Blick nach rechts)
H_GUARD = P((-0.78, 0.64), 0.20, -0.05, (0.28, 0.10), (0.16, 0.04), (W, -0.45, 0), (W, -1.08, 0), 0.03)
H_GUARD2 = P((-0.78, 0.61), 0.23, -0.05, (0.27, 0.07), (0.15, 0.00), (W, -0.45, 0), (W, -1.08, 0), 0.04)
H_DUCK = P((-0.70, 0.42), 0.75, -0.35, (0.15, -0.05), (-0.05, -0.25), (W, -0.35, 0), (W, -0.98, 0), 0.08)
H_DUCK2 = P((-0.72, 0.40), 0.82, -0.40, (0.12, -0.02), (-0.14, -0.28), (W, -0.35, 0), (W, -0.98, 0), 0.10)
H_UPPER = P((-0.38, 0.50), 0.30, -0.40, (-0.12, -0.18), (0.334, 0.156), (W, -0.10, 0), (W, -0.95, 0), -0.05)
H_FOLLOW = P((-0.30, 0.68), 0.02, -0.45, (-0.12, -0.25), (0.10, 0.52), (W, -0.10, 0), (W, -0.72, 0.10), -0.08)
H_FOLLOW2 = P((-0.32, 0.70), 0.00, -0.25, (-0.10, -0.30), (0.18, 0.40), (W, -0.10, 0), (W, -0.65, 0), -0.04)
H_SETTLE = P((-0.35, 0.72), 0.05, 0.00, (-0.05, -0.48), (0.10, -0.45), (W, -0.10, 0), (W, -0.65, 0))
H_COOL = P((-0.35, 0.73), 0.03, 0.08, (-0.04, -0.50), (0.08, -0.50), (W, -0.10, 0), (W, -0.65, 0))

# Gegner (Blick nach links)
E_GUARD = P((0.35, 0.64), 0.18, 0.00, (0.26, 0.06), (0.14, 0.00), (W, 0.05, 0), (W, 0.62, 0), 0.03)
E_GUARD2 = P((0.35, 0.61), 0.21, 0.00, (0.25, 0.03), (0.13, -0.03), (W, 0.05, 0), (W, 0.62, 0), 0.04)
E_WIND = P((0.42, 0.62), -0.08, 0.10, (0.25, 0.12), (-0.18, -0.08), (W, 0.05, 0), (W, 0.62, 0), -0.06)
E_PUNCH = P((0.30, 0.60), 0.45, -0.10, (0.05, -0.10), (0.50, 0.22), (W, -0.10, 0), (W, 0.68, 0.03), 0.05)
E_PUNCH2 = P((0.33, 0.60), 0.50, -0.05, (0.08, -0.15), (0.52, 0.15), (W, -0.10, 0), (W, 0.68, 0.03), 0.06)

FLY_HANDS = [(0.35, 0.30), (-0.20, 0.35)]   # Arme rudern
FLY_FEET = [(0.38, -0.68), (-0.30, -0.72)]  # Beine im Y gespreizt
LIE_HANDS = [(-0.12, 0.50), (0.02, 0.46)]
LIE_FEET = [(-0.10, -0.78), (-0.12, -0.50)]
TURN = -2 * math.pi
# Flugbahn: großer Abstand beim Abheben, langsam am Scheitel, schnell beim Fallen
FLY = [((0.50, 1.00), -0.5), ((0.85, 1.55), -1.4), ((1.12, 1.90), -2.4), ((1.33, 2.05), -3.3),
       ((1.52, 1.95), -4.2), ((1.72, 1.65), -5.1), ((1.95, 1.15), -6.0), ((2.20, 0.55), -6.9)]
E_FLY = [spun(h, s, -0.6 if i else -0.9, FLY_HANDS, FLY_FEET, -0.06) for i, (h, s) in enumerate(FLY)]
E_LAND = spun((2.45, 0.17), TURN - 1.57, 0.1, [(0.3, 0.4), (-0.3, 0.45)], [(0.3, -0.6), (-0.2, -0.75)])
E_BOUNCE = spun((2.72, 0.42), TURN - 1.3, -0.3, [(0.30, 0.35), (-0.20, 0.40)], [(0.30, -0.70), (-0.25, -0.60)])
E_LAND2 = spun((2.92, 0.17), TURN - 1.57, 0.0, LIE_HANDS, [(-0.10, -0.78), (-0.05, -0.76)])
E_LIE = spun((3.05, 0.16), TURN - 1.57, 0.0, LIE_HANDS, LIE_FEET)


def chin(pose):
    return head_frame(skeleton(pose, -1), (0.06, -0.12))


IMPACT_C = chin(E_PUNCH2)

# --- Timing: Hauptposen auf einer Zeitleiste, jedes Bild neu ("auf Einsen") -----
# Zwischen den Hauptposen wird mit Beschleunigungs-/Bremskurven gerechnet.
# Hände und Kopf ziehen bei längeren Bewegungen leicht nach (Overlap).
# Flugbahnen laufen über einen Spline durch die Hauptposen (Bogen statt Ecken).

EASES = {
    "lin": lambda u: u,
    "io": lambda u: u * u * (3 - 2 * u),
    "in": lambda u: u * u * u,
    "out": lambda u: 1 - (1 - u) ** 3,
}


def catmull(p0, p1, p2, p3, u):
    return tuple(0.5 * (2 * b + (-a + c) * u + (2 * a - 5 * b + 4 * c - d) * u * u
                        + (-a + 3 * b - 3 * c + d) * u ** 3)
                 for a, b, c, d in zip(p0, p1, p2, p3))


class Track:
    def __init__(self, facing, keys):
        self.facing = facing
        self.keys = keys  # (t, pose, ease, arc)

    def __call__(self, t):
        ks = self.keys
        if t <= ks[0][0]:
            return ks[0][1]
        for i in range(len(ks) - 1):
            t0, p0, _, arc0 = ks[i]
            t1, p1, ease, arc1 = ks[i + 1]
            if t0 <= t <= t1:
                ur = (t - t0) / (t1 - t0)
                u = EASES[ease](ur)
                hip = None
                if arc0 and arc1:
                    hp = ks[i - 1][1]["hip"] if i > 0 else p0["hip"]
                    hn = ks[i + 2][1]["hip"] if i + 2 < len(ks) else p1["hip"]
                    hip = catmull(hp, p0["hip"], p1["hip"], hn, u)
                pose = blend(p0, p1, u, self.facing, hip)
                if t1 - t0 >= 4 and "base" not in pose:
                    ul = EASES[ease](max(0.0, (ur - 0.22) / 0.78))
                    lag = blend(p0, p1, ul, self.facing)
                    pose["hands"], pose["head"] = lag["hands"], lag["head"]
                return pose
        return ks[-1][1]


def K(t, pose, ease="io", arc=False):
    return (t, pose, ease, arc)


HERO = Track(1, [
    K(0, H_GUARD), K(8, H_GUARD2), K(16, H_GUARD), K(22, H_GUARD2),
    K(25, H_DUCK, "out"),            # taucht ab
    K(30, H_DUCK2),                  # lädt den Konter
    K(32, H_UPPER, "lin"),           # Uppercut: 1 Smear-Bild, dann Treffer
    K(35, H_FOLLOW, "out"), K(44, H_FOLLOW), K(52, H_FOLLOW2),
    K(56, dict(H_FOLLOW2, hands=[(-0.08, -0.38), (0.40, 0.05)])),  # Arm vorne runter
    K(62, H_SETTLE), K(72, H_COOL), K(96, H_COOL),
])

ENEMY = Track(-1, [
    K(0, E_GUARD), K(8, E_GUARD2), K(16, E_GUARD),
    K(21, E_WIND), K(22, E_WIND),    # ausholen, kurz halten
    K(24, E_PUNCH, "lin"),           # Schlag: 1 Smear-Bild
    K(27, E_PUNCH2, "out"), K(32, E_PUNCH2),
] + [K(33 + 2 * i, pose, "out" if i == 0 else "lin", True) for i, pose in enumerate(E_FLY)] + [
    K(49, E_LAND, "in", True),
    K(53, E_BOUNCE, "out"), K(57, E_LAND2, "in"), K(62, E_LIE, "out"), K(96, E_LIE),
])

T_END = 96
HIT_T, HIT_FRAMES = 32, 3
SMEAR = {23: ("E", 21), 31: ("H", 30)}  # Bild -> (Figur, Start der Bewegung)
EVENTS = {
    24: [("dust", -0.1, 0.7, -1)],
    25: [("dust", -0.6, 0.6, -1)],
    31: [("dust", -0.15, 0.9, 1)],
    33: [("sparks",)],
    49: [("dust", 2.4, 1.5, 1), ("shake", 0.06)],
    57: [("dust", 2.9, 1.0, 1), ("shake", 0.03)],
    62: [("dust", 3.1, 0.6, 1)],
}
WHOOSH = (24, 26)
FLY_T = (33, 50)

# --- Hintergrund & Effekte ---------------------------------------------------

BG_ROWS = [(-4, 0.66), (0.0, 0.69), (0.45, 0.70), (0.62, 0.64), (0.70, 0.60),
           (0.80, 0.66), (1.0, 0.76), (1.5, 0.80), (8, 0.81)]


def draw_background(cv):
    for (y0, c0), (y1, c1) in zip(BG_ROWS, BG_ROWS[1:]):
        base = len(cv.verts)
        cv.verts += [(-30, 20, y0), (30, 20, y0), (30, 20, y1), (-30, 20, y1)]
        cv.faces.append([base, base + 1, base + 2, base + 3])
        la, lb = cv._col((c0, c0, c0), 1), cv._col((c1, c1, c1), 1)
        cv.cols += [la, la, lb, lb]


def draw_shadow(cv, sk):
    h = max(0.0, sk["hip"][1] - 0.7)
    s = max(0.15, 1.0 - h * 0.6)
    xs = [p[0] for leg in sk["legs"] for p in leg] + [sk["neck"][0], sk["head"][0]]
    cx = (min(xs) + max(xs)) / 2
    w = max(0.3, (max(xs) - min(xs)) / 2 + 0.1) * s
    cv.poly(circle_pts((cx, -0.02), 0.06 * s, 32, rx=w), (0.25, 0.25, 0.25), 15, 0.35 * s)
    for leg in sk["legs"]:
        if leg[2][1] < 0.12:
            cv.poly(circle_pts((leg[2][0], -0.01), 0.035, 20, rx=0.12), (0.2, 0.2, 0.2), 14, 0.4)


def glow(cv, c, r, depth, strength=1.0):
    n = 40
    inner, mid, outer = circle_pts(c, r * 0.18, n), circle_pts(c, r * 0.5, n), circle_pts(c, r, n)
    pink = (1.0, 0.82, 0.82)
    cv.fan(c, inner, WHITE, strength, WHITE, strength * 0.95, depth)
    cv.band(inner, mid, WHITE, strength * 0.95, pink, strength * 0.55, depth)
    cv.band(mid, outer, pink, strength * 0.55, (1.0, 0.6, 0.6), 0.0, depth)


def taper_line(cv, a, b, w, col, depth, alpha=1.0):
    d = sub(b, a)
    l = max(1e-6, length(d))
    nrm = (-d[1] / l * w, d[0] / l * w)
    m = mul(add(a, b), 0.5)
    cv.poly([a, add(m, nrm), b, sub(m, nrm)], col, depth, alpha)


def arc_pts(c, r, a0, a1, n=18):
    return [(c[0] + r * math.cos(lerp(a0, a1, i / n)), c[1] + r * math.sin(lerp(a0, a1, i / n)))
            for i in range(n + 1)]


def arc(cv, c, r, a0, a1, w, col, depth, alpha=1.0, n=18):
    """Sichelförmiger Bogen (Wirbel um den Treffer)."""
    outer, inner = [], []
    for i in range(n + 1):
        u = i / n
        a = lerp(a0, a1, u)
        t = math.sin(math.pi * u) * w
        outer.append((c[0] + (r + t) * math.cos(a), c[1] + (r + t) * math.sin(a)))
        inner.append((c[0] + (r - t) * math.cos(a), c[1] + (r - t) * math.sin(a)))
    cv.poly(outer + inner[::-1], col, depth, alpha)


def scribble(cv, a, b, rng, col, depth, w=0.02, alpha=0.95):
    """Krakeliger, spitz zulaufender Pinselstrich von a nach b."""
    d = sub(b, a)
    l = max(1e-6, length(d))
    nrm = (-d[1] / l, d[0] / l)
    pts = [add(lerp2(a, b, i / 8), mul(nrm, rng.uniform(-0.015, 0.015) * math.sin(math.pi * i / 8)))
           for i in range(9)]
    cv.stroke(pts, w * 0.15, w, col, depth, alpha, caps=False)


def cloud(cv, c, r, rng, alpha, depth):
    """Flache Staubwolke mit welligem Rand und flacher Unterseite."""
    n = 28
    bumps = [rng.uniform(0.75, 1.15) for _ in range(7)]
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        k = bumps[int(i / n * 7)] * 0.5 + bumps[(int(i / n * 7) + 1) % 7] * 0.5
        p = (c[0] + math.cos(a) * r * 1.5 * k, c[1] + math.sin(a) * r * k)
        pts.append((p[0], max(p[1], -0.02)))
    cv.poly(pts, DUST_COL, depth, alpha)


class Particles:
    def __init__(self):
        self.items = []

    def dust(self, x, rng, power=1.0, direction=0.0):
        for _ in range(int(2 + 2 * power)):
            self.items.append(dict(kind="dust", p=(x + rng.uniform(-0.12, 0.12), 0.06),
                                   v=(rng.uniform(-0.04, 0.04) * power + direction * 0.05, 0.012),
                                   r=rng.uniform(0.06, 0.1) * power, age=0,
                                   life=rng.randint(6, 9), seed=rng.random()))

    def sparks(self, c, rng):
        for i in range(14):
            ang = rng.uniform(-0.2, 1.6)
            sp = rng.uniform(0.08, 0.18)
            self.items.append(dict(kind="spark" if i % 3 else "drop", p=c,
                                   v=(math.cos(ang) * sp, math.sin(ang) * sp),
                                   r=rng.uniform(0.012, 0.025), age=0, life=rng.randint(5, 9)))

    def step(self):
        for it in self.items:
            it["age"] += 1
            v = it["v"]
            if it["kind"] == "dust":
                it["v"] = (v[0] * 0.75, v[1] * 0.8)
                it["r"] *= 1.12
            else:
                it["v"] = (v[0] * 0.92, v[1] - 0.025)
            it["p"] = add(it["p"], it["v"])
        self.items = [it for it in self.items if it["age"] < it["life"] and it["p"][1] > -0.05]

    def draw(self, cv):
        for it in self.items:
            f = 1 - it["age"] / it["life"]
            if it["kind"] == "dust":
                cloud(cv, it["p"], it["r"], random.Random(it["seed"]), 0.7 * f ** 0.6, 0.6)
            else:
                tail = sub(it["p"], mul(it["v"], 1.6))
                col = WHITE if it["kind"] == "spark" else (0.6, 0.05, 0.07)
                cv.stroke([tail, it["p"]], it["r"] * 0.3, it["r"], col, 0.4, f)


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


def bounds(sks):
    pts = []
    for sk in sks:
        pts += [sk["head"], sk["hip"]] + [p for limb_ in sk["arms"] + sk["legs"] for p in limb_]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), max(xs), max(ys) + HEAD_R + 0.15


def camera_target(hero, enemy):
    """Kamera: beide im Bild, Boden immer am unteren Rand, eng am Geschehen."""
    x0, x1, top = bounds([hero, enemy])
    width = max(3.0, (x1 - x0) + 1.3, (top + 0.35) * 16 / 9)
    return (x0 + x1) / 2, width


# --- Bilder erzeugen ---------------------------------------------------------

if os.path.isdir(FRAMES_DIR):
    shutil.rmtree(FRAMES_DIR)
os.makedirs(FRAMES_DIR)

parts = Particles()
cam_x, cam_w = None, None
FRAMES = []  # (Animationszeit, Hit-Stop-Index oder None)
for t in range(T_END + 1):
    FRAMES += [(t, k) for k in range(HIT_FRAMES)] if t == HIT_T else [(t, None)]

for f, (t, hk) in enumerate(FRAMES):
    rng = random.Random(1000 + f)
    cv = Canvas()
    hit = hk is not None
    hero = skeleton(HERO(t), 1)
    if not hit or hk == 0:
        for ev in EVENTS.get(t, []):
            if ev[0] == "dust":
                parts.dust(ev[1], rng, ev[2], ev[3])
            elif ev[0] == "sparks":
                parts.sparks(IMPACT_C, rng)
    if not hit:
        parts.step()

    ep = ENEMY(t)
    if hit:  # Gegner zittert beim Treffer
        j = (rng.uniform(-1, 1) * 0.02, rng.uniform(-1, 1) * 0.012)
        ep = dict(ep, hip=add(ep["hip"], j), feet=[(R,) + foot_rel(ep, i, -1) for i in range(2)])
    enemy = skeleton(ep, -1)

    draw_background(cv)
    draw_shadow(cv, hero)
    draw_shadow(cv, enemy)

    # Bewegungsschleier hinter dem fliegenden Gegner
    if FLY_T[0] <= t <= FLY_T[1]:
        for dt, a in ((1.2, 0.18), (0.6, 0.32)):
            g = skeleton(ENEMY(t - dt), -1)
            draw_char(cv, g, ENEMY_COL, 1.6 + 0.1 * dt, alpha=a)

    # Smear: Geisterarme + krakelige Pinselstriche entlang des Schlagwegs
    if t in SMEAR:
        who, t0 = SMEAR[t]
        trk, col, dep = (HERO, HERO_COL, 1.03) if who == "H" else (ENEMY, ENEMY_COL, 1.53)
        for dt, a in ((0.66, 0.35), (0.33, 0.55)):
            draw_char(cv, skeleton(trk(t - dt), trk.facing), col, dep + 0.01 * dt,
                      alpha=a, only_arm=1)
        start = skeleton(trk(t0), trk.facing)["arms"][1][2]
        end = skeleton(trk(t + 0.6), trk.facing)["arms"][1][2]
        for s in range(7):
            o = (rng.uniform(-0.05, 0.05), rng.uniform(-0.12, 0.12))
            scribble(cv, add(start, o), add(end, mul(o, 0.3)), rng, col, dep - 0.02,
                     rng.uniform(0.012, 0.03))

    draw_char(cv, enemy, ENEMY_COL, 1.5)
    draw_char(cv, hero, HERO_COL, 1.0, hero=True)
    parts.draw(cv)

    # Luftzug über dem Kopf des Helden (Schlag geht ins Leere)
    if WHOOSH[0] <= t <= WHOOSH[1]:
        fade = 1 - (t - WHOOSH[0]) / (WHOOSH[1] - WHOOSH[0] + 1)
        sh = enemy["arms"][1][0]
        for r, a0 in ((0.52, 2.55), (0.6, 2.6), (0.45, 2.5)):
            pts = arc_pts(sh, r, a0 - 0.55, a0 + 0.05, 14)
            cv.stroke(pts, 0.003, 0.014, WHITE, 0.9, 0.85 * fade, caps=False)

    # Impact wie in der Vorlage
    if hit:
        k = hk
        glow(cv, IMPACT_C, 0.62 - 0.06 * k, 0.3, 1.0 - 0.15 * k)
        lv = 0.55 - 0.05 * k
        taper_line(cv, add(IMPACT_C, (0, -lv)), add(IMPACT_C, (0, lv)), 0.012, RED, 0.2)
        taper_line(cv, add(IMPACT_C, (-lv * 1.3, 0)), add(IMPACT_C, (lv * 1.3, 0)), 0.01, RED, 0.2)
        for s in range(4):
            a0 = rng.uniform(0, 2 * math.pi)
            arc(cv, IMPACT_C, rng.uniform(0.22, 0.42) + 0.04 * k, a0, a0 + rng.uniform(1.2, 2.0),
                rng.uniform(0.012, 0.03), RED, 0.21, 0.75 - 0.12 * k)
        for s in range(5):
            ang = rng.uniform(0.3, 1.5)
            r0 = rng.uniform(0.15, 0.25)
            p0 = add(IMPACT_C, (math.cos(ang) * r0, math.sin(ang) * r0))
            p1 = add(IMPACT_C, (math.cos(ang) * (r0 + 0.3), math.sin(ang) * (r0 + 0.3)))
            taper_line(cv, p0, p1, 0.012, WHITE, 0.19)
        cv.circle(IMPACT_C, 0.035, WHITE, 0.18)

    # Kamera: folgt eng (mit leichter Verzögerung), Zoom-Punch, Shake
    tx, tw = camera_target(hero, enemy)
    if cam_x is None:
        cam_x, cam_w = tx, tw
    cam_x, cam_w = lerp(cam_x, tx, 0.2), lerp(cam_w, tw, 0.45 if tw > cam_w else 0.12)
    cx, width, shake = cam_x, cam_w, 0.0
    if hit:
        width *= 0.8 + 0.04 * hk
        cx = lerp(cx, IMPACT_C[0], 0.3)
        shake = 0.07 * (1 - hk / 4)
    for te in (t, t - 1):
        for ev in EVENTS.get(te, []):
            if ev[0] == "shake":
                shake = ev[1] * (1 - (t - te) / 2)
    cy = -0.12 + width * 9 / 32  # Boden knapp über dem unteren Bildrand
    if hit:
        cy = lerp(cy, IMPACT_C[1], 0.2)
    cam.location = (cx + rng.uniform(-1, 1) * shake, -50, cy + rng.uniform(-1, 1) * shake)
    cam.rotation_euler = (math.pi / 2, rng.uniform(-1, 1) * shake * 0.15, 0)
    cam_data.ortho_scale = width

    show(cv)
    scene.render.filepath = os.path.join(FRAMES_DIR, "f_%04d.png" % f)
    bpy.ops.render.render(write_still=True)
    print("Bild %d/%d" % (f + 1, len(FRAMES)), flush=True)

pattern = os.path.join(FRAMES_DIR, "f_%04d.png")
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-framerate", str(FPS), "-i", pattern,
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", MP4_PATH], check=True)
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-framerate", str(FPS), "-i", pattern,
                "-vf", "scale=480:-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse",
                "-loop", "0", GIF_PATH], check=True)
print("Gespeichert:", MP4_PATH, GIF_PATH)
