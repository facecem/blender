"""Choreografie des langen Kampfes: Rig, Posen-Bibliothek, Zeitleisten, Treffer.

Wird von kampf_skizze.py (Animatic) und kampf.py (fertiger Stil) benutzt, damit
beide immer dieselbe Choreo zeigen. Zeiten sind Bilder bei 24 fps.
"""
import math

TORSO, NECK, SHOULDER = 0.42, 0.17, 0.36
UPPER, FORE, THIGH, SHIN = 0.27, 0.27, 0.40, 0.40
HEAD_R = 0.15


# --- Rig (wie in schlag.py, aber Füße immer relativ zur Hüfte) ----------------

def lerp(a, b, u):
    return a + (b - a) * u


def lerp2(a, b, u):
    return (lerp(a[0], b[0], u), lerp(a[1], b[1], u))


def add(a, b):
    return (a[0] + b[0], a[1] + b[1])


def mul(a, s):
    return (a[0] * s, a[1] * s)


def rot_cw(v, ang):
    c, s = math.cos(ang), math.sin(ang)
    return (v[0] * c + v[1] * s, -v[0] * s + v[1] * c)


def ik(root, target, l1, l2, pref):
    d = (target[0] - root[0], target[1] - root[1])
    dist = max(1e-5, math.hypot(*d))
    reach = l1 + l2 - 1e-4
    if dist > reach:
        target = add(root, mul(d, reach / dist))
        dist = reach
    base = math.atan2(d[1], d[0])
    off = math.acos(max(-1, min(1, (l1 * l1 + dist * dist - l2 * l2) / (2 * l1 * dist))))
    cands = [(root[0] + l1 * math.cos(base + s * off), root[1] + l1 * math.sin(base + s * off))
             for s in (1, -1)]
    j = max(cands, key=lambda c: (c[0] - root[0]) * pref[0] + (c[1] - root[1]) * pref[1])
    return j, target


# Posen-Bibliothek: Rumpf, Kopf, Hand hinten/vorn (rel. Schulter), Fuß hinten/vorn
# (rel. Hüfte), Hüfthöhe. x zeigt immer in Blickrichtung.
LIB = {
    "stand":    (0.20, -0.05, (0.28, 0.10), (0.16, 0.04), (0.33, -0.64), (-0.30, -0.64), 0.64),
    "bob":      (0.23, -0.05, (0.27, 0.07), (0.15, 0.00), (0.33, -0.61), (-0.30, -0.61), 0.61),
    "crouch":   (0.35, -0.15, (0.26, 0.05), (0.14, -0.02), (0.38, -0.48), (-0.35, -0.48), 0.48),
    "dash":     (0.60, -0.35, (-0.05, -0.30), (-0.25, -0.20), (0.45, -0.42), (-0.55, -0.30), 0.50),
    "jab":      (0.30, -0.05, (0.54, 0.08), (0.14, 0.00), (0.38, -0.60), (-0.32, -0.62), 0.62),
    "cross":    (0.40, -0.05, (0.10, -0.05), (0.54, 0.10), (0.40, -0.58), (-0.42, -0.55), 0.60),
    "wind":     (-0.08, 0.10, (0.25, 0.12), (-0.18, -0.08), (0.30, -0.62), (-0.32, -0.62), 0.62),
    "hook":     (0.45, -0.10, (0.05, -0.10), (0.50, 0.22), (0.40, -0.60), (-0.38, -0.58), 0.60),
    "block":    (0.05, 0.10, (0.18, 0.26), (0.12, 0.20), (0.28, -0.65), (-0.36, -0.60), 0.64),
    "parryL":   (0.15, 0.00, (0.30, 0.38), (0.15, 0.05), (0.33, -0.62), (-0.32, -0.62), 0.62),
    "parryR":   (0.15, 0.00, (0.18, 0.10), (0.30, 0.38), (0.33, -0.62), (-0.32, -0.62), 0.62),
    "slide":    (0.30, 0.05, (0.15, 0.22), (0.10, 0.18), (0.40, -0.55), (-0.45, -0.50), 0.56),
    "duck":     (0.75, -0.35, (0.15, -0.05), (-0.05, -0.25), (0.35, -0.42), (-0.30, -0.42), 0.42),
    "body":     (0.55, -0.10, (0.12, 0.00), (0.50, -0.20), (0.42, -0.50), (-0.45, -0.45), 0.52),
    "recoil":   (-0.35, -0.50, (0.25, 0.20), (0.05, 0.30), (0.35, -0.60), (-0.25, -0.66), 0.66),
    "doubled":  (0.95, 0.30, (0.05, -0.35), (0.10, -0.40), (0.15, -0.62), (-0.20, -0.62), 0.62),
    "chamber":  (-0.30, 0.00, (0.20, 0.10), (-0.10, 0.00), (-0.05, -0.72), (0.35, -0.20), 0.72),
    "highkick": (-0.55, 0.20, (0.15, 0.15), (-0.20, -0.10), (0.00, -0.72), (0.75, 0.25), 0.72),
    "flykick":  (-0.40, 0.10, (0.20, 0.20), (-0.20, 0.00), (-0.10, -0.45), (0.78, -0.05), 1.00),
    "sweep":    (0.60, -0.20, (-0.10, -0.30), (0.20, -0.10), (-0.15, -0.33), (0.72, -0.33), 0.35),
    "upkick":   (-0.25, -0.10, (-0.10, -0.10), (0.20, 0.20), (0.00, -0.55), (0.45, 0.62), 0.55),
    "tuck":     (0.20, -0.10, (0.20, 0.20), (0.10, 0.30), (-0.20, -0.40), (0.25, -0.35), 1.00),
    "axeup":    (-0.20, 0.00, (0.10, 0.25), (-0.15, 0.20), (-0.10, -0.60), (0.30, 0.72), 1.00),
    "axedown":  (0.40, -0.10, (0.10, 0.10), (-0.15, 0.10), (-0.20, -0.55), (0.60, -0.35), 1.00),
    "kneel":    (0.30, 0.20, (0.30, -0.35), (0.25, -0.30), (-0.60, -0.40), (0.30, -0.45), 0.45),
    "wobbly":   (0.10, 0.25, (0.20, -0.20), (0.10, -0.30), (0.30, -0.64), (-0.28, -0.64), 0.64),
    "run":      (0.50, -0.20, (0.30, 0.00), (-0.30, -0.15), (0.40, -0.48), (-0.45, -0.45), 0.55),
    "charge":   (0.10, 0.00, (0.30, 0.00), (-0.25, -0.20), (0.45, -0.55), (-0.45, -0.55), 0.56),
    "finisher": (0.40, -0.05, (-0.10, -0.15), (0.54, 0.05), (0.50, -0.50), (-0.60, -0.42), 0.52),
    "cool":     (0.03, 0.08, (-0.04, -0.50), (0.08, -0.50), (0.18, -0.71), (-0.18, -0.71), 0.73),
}
FLAIL = ((0.35, 0.30), (-0.20, 0.35), (0.38, -0.68), (-0.30, -0.72))
LIE = ((-0.12, 0.50), (0.02, 0.46), (-0.10, -0.78), (-0.12, -0.55))


def S(name, x, y=None, dy=0.0):
    t, h, hl, hr, fl, fr, hy = LIB[name]
    return dict(hip=(x, (hy if y is None else y) + dy), torso=t, head=h, hands=[hl, hr],
                feet=[fl, fr], spin=None)


def F(x, y, spin, base=FLAIL, head=-0.5):
    """Gedrehter Körper (Flug, Liegen). spin = Drehung, -1.57 = auf dem Rücken."""
    return dict(hip=(x, y), torso=spin, head=head, hands=list(base[:2]),
                feet=list(base[2:]), spin=spin)


def unspin(p):
    """Gedrehte Pose in normale umrechnen (für Übergänge Flug <-> Stand)."""
    a = p["torso"]
    wa = (a + math.pi) % (2 * math.pi) - math.pi
    return dict(hip=p["hip"], torso=wa, head=p["head"], spin=None,
                hands=[rot_cw(v, a) for v in p["hands"]], feet=[rot_cw(v, a) for v in p["feet"]])


def blend(p0, p1, u):
    if (p0["spin"] is None) != (p1["spin"] is None):
        p0, p1 = (unspin(p) if p["spin"] is not None else p for p in (p0, p1))
    return dict(hip=lerp2(p0["hip"], p1["hip"], u), torso=lerp(p0["torso"], p1["torso"], u),
                head=lerp(p0["head"], p1["head"], u),
                hands=[lerp2(p0["hands"][i], p1["hands"][i], u) for i in range(2)],
                feet=[lerp2(p0["feet"][i], p1["feet"][i], u) for i in range(2)],
                spin=None if p0["spin"] is None or p1["spin"] is None else 0)


def skeleton(pose, facing):
    hip, a = pose["hip"], pose["torso"]

    def w(v):
        return (v[0] * facing, v[1])

    def body(v):  # bei gedrehten Posen Hände/Füße mitdrehen
        return rot_cw(v, a) if pose["spin"] is not None else v

    up = w((math.sin(a), math.cos(a)))
    neck = add(hip, mul(up, TORSO))
    ha = a + pose["head"]
    head = add(neck, mul(w((math.sin(ha), math.cos(ha))), NECK))
    sh = add(hip, mul(up, SHOULDER))
    arms, legs = [], []
    for i in range(2):
        el, hand = ik(sh, add(sh, w(body(pose["hands"][i]))), UPPER, FORE, w(rot_cw((-0.4, -1), a)))
        arms.append((sh, el, hand))
        kn, ft = ik(hip, add(hip, w(body(pose["feet"][i]))), THIGH, SHIN, w(rot_cw((1, 0.1), a)))
        legs.append((hip, kn, ft))
    arch = max(-0.08, min(0.08, -0.06 * math.sin(a)))
    perp = w((math.cos(a), -math.sin(a)))
    spine = add(mul(add(hip, neck), 0.5), mul(perp, arch))
    return dict(hip=hip, neck=neck, head=head, head_ang=ha, arms=arms, legs=legs, facing=facing,
                spine=spine)


def catmull(p0, p1, p2, p3, u):
    return tuple(0.5 * (2 * b + (-a + c) * u + (2 * a - 5 * b + 4 * c - d) * u * u
                        + (-a + 3 * b - 3 * c + d) * u ** 3)
                 for a, b, c, d in zip(p0, p1, p2, p3))


EASES = {
    "lin": lambda u: u,
    "io": lambda u: u * u * (3 - 2 * u),
    "in": lambda u: u * u * u,
    "out": lambda u: 1 - (1 - u) ** 3,
}


def clamp01(u):
    return max(0.0, min(1.0, u))


class Track:
    """Schlüsselposen (Bild, Pose, Kurve).

    smooth=False: einfache Zwischenbilder (Skizze).
    smooth=True:  Bögen für Flugphasen, nachziehende Hände/Kopf bei längeren
                  Bewegungen und Füße, die beim Schritt abheben statt zu rutschen.
    """

    def __init__(self, keys, facing, smooth=False):
        self.keys = sorted(keys, key=lambda k: k[0])
        self.facing = facing
        self.smooth = smooth

    def __call__(self, t):
        ks = self.keys
        if t <= ks[0][0]:
            return ks[0][1]
        if t >= ks[-1][0]:
            return ks[-1][1]
        i = max(j for j in range(len(ks) - 1) if ks[j][0] <= t)
        (t0, p0, _), (t1, p1, e) = ks[i], ks[i + 1]
        ur = (t - t0) / (t1 - t0)
        if not self.smooth:
            return blend(p0, p1, ur if e == "lin" else EASES["io"](ur))
        u = EASES[e](ur)
        pose = blend(p0, p1, u)
        if p0["spin"] is not None and p1["spin"] is not None:
            hp = ks[i - 1][1]["hip"] if i > 0 and ks[i - 1][1]["spin"] is not None else p0["hip"]
            hn = ks[i + 2][1]["hip"] if i + 2 < len(ks) and ks[i + 2][1]["spin"] is not None else p1["hip"]
            pose["hip"] = catmull(hp, p0["hip"], p1["hip"], hn, u)
            return pose
        if pose["spin"] is not None:
            return pose
        if t1 - t0 >= 4:  # Overlap: Hände und Kopf ziehen nach
            lag = blend(p0, p1, EASES[e](clamp01((ur - 0.22) / 0.78)))
            pose["hands"], pose["head"] = lag["hands"], lag["head"]
        if p0["spin"] is None and p1["spin"] is None:
            self._step_feet(p0, p1, u, pose)
        return pose

    def _step_feet(self, p0, p1, u, pose):
        f = self.facing
        dx = (p1["hip"][0] - p0["hip"][0]) * f
        lead = 0 if dx >= 0 else 1
        for i in range(2):
            w0 = (p0["hip"][0] + f * p0["feet"][i][0], p0["hip"][1] + p0["feet"][i][1])
            w1 = (p1["hip"][0] + f * p1["feet"][i][0], p1["hip"][1] + p1["feet"][i][1])
            if w0[1] > 0.05 or w1[1] > 0.05:
                continue  # Fuß in der Luft: normal interpolieren
            ui = clamp01(u / 0.7) if i == lead else clamp01((u - 0.3) / 0.7)
            ui = EASES["io"](ui)
            wx = lerp(w0[0], w1[0], ui)
            lift = 0.12 * math.sin(math.pi * ui) if abs(w1[0] - w0[0]) > 0.06 else 0.0
            pose["feet"][i] = ((wx - pose["hip"][0]) * f, lerp(w0[1], w1[1], ui) + lift - pose["hip"][1])


# --- Choreografie ------------------------------------------------------------
# Beats: (Startbild, Titel). Keys: (Bild, Pose, Kurve). Treffer: (Bild, Ort, Art).

BEATS = [
    (0, "Abtasten: beide in Kampfhaltung, kommen näher"),
    (36, "Held sprintet rein"),
    (47, "Jab, Jab - Gegner blockt beide"),
    (60, "Gegner kontert mit Haken - Held duckt drunter weg"),
    (73, "Konter: Körpertreffer, Gegner klappt zusammen"),
    (84, "Highkick an den Kopf, Gegner taumelt zurück"),
    (100, "Gegner springt mit Flugtritt rein - Held blockt, rutscht zurück"),
    (118, "Schlagabtausch: Gegner schlägt 2x, Held pariert beide"),
    (133, "Fußfeger - Gegner hebt waagerecht ab"),
    (143, "Kick nach oben: Gegner fliegt hoch"),
    (149, "Held springt hinterher, Axtkick schmettert ihn in den Boden"),
    (174, "Gegner rappelt sich wackelig auf"),
    (204, "Held lädt Energie, Gegner stürmt los - Finisher"),
    (236, "Abgang"),
]

HERO_KEYS = [
    (0, S("stand", -1.6), "io"), (8, S("bob", -1.6), "io"), (16, S("stand", -1.5), "io"),
    (24, S("bob", -1.4), "io"), (36, S("stand", -1.4), "io"),
    (38, S("crouch", -1.45), "io"), (42, S("dash", -0.4), "lin"), (47, S("stand", 0.5), "io"),
    (50, S("jab", 0.55), "lin"), (53, S("stand", 0.5), "io"), (56, S("jab", 0.55), "lin"),
    (59, S("stand", 0.5), "io"), (66, S("stand", 0.48), "io"),
    (69, S("duck", 0.45), "lin"), (73, S("duck", 0.45), "io"),
    (76, S("body", 0.6), "lin"), (84, S("stand", 0.35), "io"),
    (88, S("chamber", 0.3), "io"), (91, S("highkick", 0.3), "lin"), (96, S("stand", 0.3), "io"),
    (106, S("block", 0.3), "io"), (111, S("block", 0.25), "io"), (118, S("slide", -0.6), "lin"),
    (121, S("stand", -0.6), "io"), (124, S("parryL", -0.6), "lin"), (127, S("stand", -0.6), "io"),
    (129, S("parryR", -0.6), "lin"), (133, S("stand", -0.6), "io"),
    (135, S("crouch", -0.55), "io"), (138, S("sweep", -0.55), "lin"),
    (142, S("crouch", -0.25, 0.5), "io"), (145, S("upkick", -0.1), "lin"),
    (149, S("crouch", 0.1, 0.42), "io"), (153, S("tuck", 0.2, 1.9), "out"),
    (157, S("axeup", 0.25, 2.6), "io"), (161, S("axedown", 0.2, 2.45), "lin"),
    (166, S("tuck", 0.2, 1.3), "io"), (170, S("crouch", 0.1, 0.45), "lin"),
    (176, S("stand", -0.2), "io"), (182, S("stand", -0.4), "io"), (200, S("stand", -0.4), "io"),
    (206, S("charge", -0.4), "io"), (221, S("charge", -0.4, dy=-0.03), "io"),
    (224, S("finisher", -0.25), "lin"), (234, S("finisher", -0.25), "io"),
    (246, S("cool", -0.35), "io"), (275, S("cool", -0.35), "io"),
]

ENEMY_KEYS = [
    (0, S("stand", 1.6), "io"), (8, S("bob", 1.6), "io"), (16, S("stand", 1.5), "io"),
    (24, S("bob", 1.4), "io"), (40, S("stand", 1.4), "io"),
    (46, S("block", 1.4), "io"), (60, S("block", 1.4), "io"),
    (63, S("stand", 1.35), "io"), (66, S("wind", 1.35), "io"), (69, S("hook", 1.22), "lin"),
    (73, S("hook", 1.2), "io"),
    (76, S("hook", 1.25), "io"), (78, S("doubled", 1.4), "lin"), (88, S("doubled", 1.35), "io"),
    (91, S("doubled", 1.35), "io"), (94, S("recoil", 1.7), "lin"), (100, S("wobbly", 1.75), "io"),
    (104, S("crouch", 1.7), "io"), (108, S("flykick", 1.0), "out"), (111, S("flykick", 0.75, 0.9), "lin"),
    (115, S("crouch", 0.7), "in"), (119, S("stand", 0.35), "io"),
    (121, S("stand", 0.35), "io"), (124, S("jab", 0.32), "lin"), (127, S("stand", 0.35), "io"),
    (129, S("cross", 0.3), "lin"), (133, S("stand", 0.35), "io"), (137, S("stand", 0.35), "io"),
    (141, F(0.35, 0.6, -1.5), "lin"), (144, F(0.4, 0.75, -1.6), "io"),
    (150, F(0.55, 1.45, -2.6), "out"), (156, F(0.7, 1.85, -3.4), "io"),
    (161, F(0.72, 1.8, -3.6), "io"), (164, F(0.85, 0.18, -1.57 - 2 * math.pi, LIE, 0), "in"),
    (180, F(0.85, 0.18, -1.57 - 2 * math.pi, LIE, 0), "io"),
    (188, S("kneel", 0.95), "io"), (194, S("kneel", 1.0), "io"),
    (200, S("wobbly", 1.3), "io"), (210, S("wobbly", 1.4), "io"),
    (213, S("crouch", 1.45), "io"), (217, S("run", 1.0), "lin"), (222, S("run", 0.55), "lin"),
    (224, S("recoil", 0.65), "lin"), (230, F(2.6, 1.1, -1.4), "out"), (236, F(4.5, 0.9, -2.2), "lin"),
    (275, F(6.0, 0.8, -2.5), "lin"),
]

HITS = [  # (Bild, wer trifft, Art)
    (50, "E", "block"), (56, "E", "block"), (76, "E", "hit"), (91, "E", "hit"),
    (111, "H", "block"), (124, "H", "block"), (129, "H", "block"), (138, "E", "hit"),
    (145, "E", "hit"), (161, "E", "hit"), (164, "E", "boden"), (224, "E", "finisher"),
]
HIT_HOLD = {"hit": 3, "block": 2, "boden": 3, "finisher": 6}
T_END = 275




def tracks(smooth):
    return Track(HERO_KEYS, 1, smooth), Track(ENEMY_KEYS, -1, smooth)


def contact_point(attacker, defender):
    """Trefferpunkt: Hand/Fuß des Angreifers, der dem Gegner am nächsten ist."""
    ends = [a[2] for a in attacker["arms"]] + [l[2] for l in attacker["legs"]]
    target = [defender["head"], defender["neck"], defender["hip"]]
    return min(ends, key=lambda e: min(math.hypot(e[0] - t[0], e[1] - t[1]) for t in target))
