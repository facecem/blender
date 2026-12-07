"""Animatic (Skizze) für einen längeren Kampf: nur Posen, Timing und Treffer.

Aufruf:  python3 scripts/kampf_skizze.py
Ergebnis: renders/kampf_skizze.mp4

Absichtlich grob: gerade Striche, einfache Zwischenbilder, keine Effekte außer
Treffer-Markern. Unten stehen Beat-Nummer, Beschreibung und Zeitstempel, damit
man die Choreografie Beat für Beat prüfen und kommentieren kann.
Gezeichnet wird mit PIL (sehr schnell), nicht mit Blender.
"""
import math
import os
import shutil
import subprocess

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRAMES_DIR = os.path.join(ROOT, "renders", "frames", "kampf_skizze")
MP4_PATH = os.path.join(ROOT, "renders", "kampf_skizze.mp4")
FPS = 24
RES_X, RES_Y = 960, 540
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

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
    return dict(hip=hip, neck=neck, head=head, head_ang=ha, arms=arms, legs=legs, facing=facing)


class Track:
    """Schlüsselposen (Bild, Pose, Kurve) mit einfachen Zwischenbildern."""

    def __init__(self, keys):
        self.keys = sorted(keys, key=lambda k: k[0])

    def __call__(self, t):
        ks = self.keys
        if t <= ks[0][0]:
            return ks[0][1]
        for (t0, p0, _), (t1, p1, e) in zip(ks, ks[1:]):
            if t0 <= t <= t1:
                u = (t - t0) / (t1 - t0)
                u = u if e == "lin" else u * u * (3 - 2 * u)
                return blend(p0, p1, u)
        return ks[-1][1]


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

HERO = Track([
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
    (149, S("crouch", 0.1, 0.42), "io"), (153, S("tuck", 0.25, 1.5), "out"),
    (157, S("axeup", 0.3, 2.25), "io"), (161, S("axedown", 0.4, 2.15), "lin"),
    (166, S("tuck", 0.2, 1.3), "io"), (170, S("crouch", 0.1, 0.45), "lin"),
    (176, S("stand", -0.2), "io"), (182, S("stand", -0.4), "io"), (200, S("stand", -0.4), "io"),
    (206, S("charge", -0.4), "io"), (221, S("charge", -0.4, dy=-0.03), "io"),
    (224, S("finisher", -0.25), "lin"), (234, S("finisher", -0.25), "io"),
    (246, S("cool", -0.35), "io"), (275, S("cool", -0.35), "io"),
])

ENEMY = Track([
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
    (150, F(0.5, 1.8, -2.6), "out"), (156, F(0.55, 2.35, -3.4), "io"),
    (161, F(0.6, 2.3, -3.6), "io"), (164, F(0.85, 0.18, -1.57 - 2 * math.pi, LIE, 0), "in"),
    (180, F(0.85, 0.18, -1.57 - 2 * math.pi, LIE, 0), "io"),
    (188, S("kneel", 0.95), "io"), (194, S("kneel", 1.0), "io"),
    (200, S("wobbly", 1.3), "io"), (210, S("wobbly", 1.4), "io"),
    (213, S("crouch", 1.45), "io"), (217, S("run", 1.0), "lin"), (222, S("run", 0.55), "lin"),
    (224, S("recoil", 0.65), "lin"), (230, F(2.6, 1.1, -1.4), "out"), (236, F(4.5, 0.9, -2.2), "lin"),
    (275, F(6.0, 0.8, -2.5), "lin"),
])

HITS = [  # (Bild, wer trifft, Art)
    (50, "E", "block"), (56, "E", "block"), (76, "E", "hit"), (91, "E", "hit"),
    (111, "H", "block"), (124, "H", "block"), (129, "H", "block"), (138, "E", "hit"),
    (145, "E", "hit"), (161, "E", "hit"), (164, "E", "boden"), (224, "E", "finisher"),
]
HIT_HOLD = {"hit": 3, "block": 2, "boden": 3, "finisher": 6}
T_END = 275


# --- Zeichnen ----------------------------------------------------------------

def to_px(p, cam):
    cx, cy, width = cam
    s = RES_X / width
    return (RES_X / 2 + (p[0] - cx) * s, RES_Y / 2 - (p[1] - cy) * s), s


def draw_figure(d, sk, cam, col, hair=False):
    def P(p):
        return to_px(p, cam)[0]

    s = to_px((0, 0), cam)[1]
    lw = max(2, int(0.1 * s))
    for part in sk["legs"] + sk["arms"]:
        pts = [P(p) for p in part]
        d.line(pts, fill=col, width=lw, joint="curve")
        for q in pts:
            d.ellipse([q[0] - lw / 2, q[1] - lw / 2, q[0] + lw / 2, q[1] + lw / 2], fill=col)
    d.line([P(sk["hip"]), P(sk["neck"])], fill=col, width=int(lw * 1.2))
    h = P(sk["head"])
    r = HEAD_R * s
    d.ellipse([h[0] - r, h[1] - r, h[0] + r, h[1] + r], fill=col)
    if hair:
        a = sk["head_ang"]
        f = sk["facing"]
        spikes = []
        for i in range(9):
            ang = -1.4 + 2.8 * i / 8
            rr = 0.2 if i % 2 else 0.12
            v = rot_cw((math.sin(ang) * rr, math.cos(ang) * rr + 0.02), a)
            spikes.append(P(add(sk["head"], (v[0] * f, v[1]))))
        d.polygon([P(sk["head"])] + spikes, fill=(240, 240, 240), outline=(150, 150, 150))


def star(d, c, r, col, n=8):
    pts = []
    for i in range(2 * n):
        rr = r if i % 2 == 0 else r * 0.4
        a = math.pi * i / n
        pts.append((c[0] + rr * math.cos(a), c[1] + rr * math.sin(a)))
    d.polygon(pts, fill=col)


def contact_point(attacker, defender):
    """Ungefährer Trefferpunkt: Hand/Fuß des Angreifers, der dem Gegner am nächsten ist."""
    ends = [a[2] for a in attacker["arms"]] + [l[2] for l in attacker["legs"]]
    target = [defender["head"], defender["neck"], defender["hip"]]
    return min(ends, key=lambda e: min(math.hypot(e[0] - t[0], e[1] - t[1]) for t in target))


if os.path.isdir(FRAMES_DIR):
    shutil.rmtree(FRAMES_DIR)
os.makedirs(FRAMES_DIR)

font = ImageFont.truetype(FONT, 22)
font_b = ImageFont.truetype(FONT_B, 22)
font_s = ImageFont.truetype(FONT, 16)

frames = []
for t in range(T_END + 1):
    hit = next((h for h in HITS if h[0] == t), None)
    frames += [(t, hit, k) for k in range(HIT_HOLD[hit[2]] if hit else 1)]

cam = None
for f, (t, hit, k) in enumerate(frames):
    hero, enemy = skeleton(HERO(t), 1), skeleton(ENEMY(t), -1)

    # Kamera: beide im Bild (Gegner, der rausfliegt, wird nicht verfolgt)
    ex = min(enemy["hip"][0], hero["hip"][0] + 2.5)
    def high(sk):
        return max([sk["head"][1] + 0.25] + [p[1] for part in sk["arms"] + sk["legs"] for p in part])
    top = max(high(hero), min(high(enemy), 3.2)) + 0.2
    width = max(4.2, abs(ex - hero["hip"][0]) + 2.6, (top + 0.4) * 16 / 9)
    target = ((hero["hip"][0] + ex) / 2, -0.25 + width * 9 / 32, width)
    if cam is None:
        cam = target
    k = 0.5 if target[2] > cam[2] else 0.12  # rauszoomen schnell, reinzoomen langsam
    cam = (lerp(cam[0], target[0], 0.15), lerp(cam[1], target[1], k), lerp(cam[2], target[2], k))

    img = Image.new("RGB", (RES_X, RES_Y), (236, 234, 228))
    d = ImageDraw.Draw(img)
    gy = to_px((0, 0), cam)[0][1]
    d.rectangle([0, gy, RES_X, RES_Y], fill=(214, 212, 206))
    d.line([(0, gy), (RES_X, gy)], fill=(160, 158, 150), width=2)

    draw_figure(d, enemy, cam, (125, 125, 125))
    draw_figure(d, hero, cam, (30, 30, 30), hair=True)

    if hit:
        att, dfd = (hero, enemy) if hit[1] == "E" else (enemy, hero)
        c = to_px(contact_point(att, dfd), cam)[0]
        if hit[2] == "block":
            star(d, c, 26, (90, 140, 230))
            d.text((c[0] + 20, c[1] - 40), "BLOCK", font=font_b, fill=(60, 100, 200))
        else:
            big = {"hit": 40, "boden": 55, "finisher": 110}[hit[2]]
            star(d, c, big * (1 - 0.1 * k), (230, 60, 50), 10)
            star(d, c, big * 0.45, (255, 230, 120), 10)
            label = {"hit": "TREFFER", "boden": "AUFPRALL", "finisher": "FINISHER"}[hit[2]]
            d.text((c[0] + 25, c[1] - big - 10), label, font=font_b, fill=(200, 40, 30))

    # Beat-Beschriftung
    bi = max(i for i, (bt, _) in enumerate(BEATS) if bt <= t)
    d.rectangle([0, RES_Y - 46, RES_X, RES_Y], fill=(20, 20, 20))
    d.text((14, RES_Y - 36), "%2d" % (bi + 1), font=font_b, fill=(255, 200, 60))
    d.text((52, RES_Y - 36), BEATS[bi][1], font=font, fill=(240, 240, 240))
    sec = f / FPS
    d.text((RES_X - 150, 12), "%d:%05.2f  B%d" % (sec // 60, sec % 60, f), font=font_s,
           fill=(90, 90, 90))
    d.text((14, 12), "SKIZZE / ANIMATIC", font=font_s, fill=(150, 150, 150))
    img.save(os.path.join(FRAMES_DIR, "f_%04d.png" % f))

subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-framerate", str(FPS), "-i",
                os.path.join(FRAMES_DIR, "f_%04d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-crf", "20", MP4_PATH], check=True)
print("Gespeichert:", MP4_PATH, "(%d Bilder, %.1f s)" % (len(frames), len(frames) / FPS))
