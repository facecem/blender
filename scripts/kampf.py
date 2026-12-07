"""Langer Kampf im fertigen Stil (Choreo aus kampf_choreo.py, Stil aus stil.py).

Aufruf:  python3 scripts/kampf.py
Ergebnis: renders/kampf.mp4 und renders/kampf.gif

Jedes Bild wird neu gezeichnet ("auf Einsen") mit Easing, Bögen, nachziehenden
Armen und abhebenden Füßen. Automatisch dazu kommen:
  * Smear-Bild vor jedem Treffer (Geister + Pinselstriche) und Wischspur
  * Hit-Stop je nach Trefferart (Treffer, Block, Aufprall, Finisher)
  * Bewegungsschleier bei schnellen Bewegungen
  * Staub bei Landungen, Rutschen, Fußfeger und Energie-Aufladen
  * Kamera folgt eng, Zoom-Punch und Shake bei Treffern
"""
import math
import os
import random
import shutil
import subprocess

import bpy

from kampf_choreo import HIT_HOLD, HITS, T_END, contact_point, skeleton, tracks
from stil import (ENEMY_COL, HEAD_R, HERO_COL, RED, WHITE, Canvas, Particles, add, arc,
                  arc_pts, circle_pts, draw_background, draw_char, draw_shadow, glow, length,
                  lerp, mul, scribble, setup_scene, show, sub, taper_line)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRAMES_DIR = os.path.join(ROOT, "renders", "frames", "kampf")
MP4_PATH = os.path.join(ROOT, "renders", "kampf.mp4")
GIF_PATH = os.path.join(ROOT, "renders", "kampf.gif")
FPS = 24
RES_X, RES_Y = 960, 540

HERO, ENEMY = tracks(smooth=True)
CHARGE = (204, 224)      # Held lädt Energie (Hand vorn)
WHOOSH = (69, 72)        # Haken des Gegners geht über den Kopf
SLIDE = (111, 118)       # Held rutscht im Block zurück
SHAKE = {"hit": 0.06, "block": 0.03, "boden": 0.12, "finisher": 0.14}


def sk_at(t):
    return skeleton(HERO(t), 1), skeleton(ENEMY(t), -1)


# Trefferpunkte und welches Glied trifft (für Smear und Wischspur)
HIT_INFO = {}
for th, who, kind in HITS:
    hero, enemy = sk_at(th)
    att, dfd, trk = (hero, enemy, HERO) if who == "E" else (enemy, hero, ENEMY)
    c = contact_point(att, dfd)
    ends = [("arms", 0), ("arms", 1), ("legs", 0), ("legs", 1)]
    end = min(ends, key=lambda e: length(sub(att[e[0]][e[1]][2], c)))
    HIT_INFO[th] = dict(who=who, kind=kind, c=c, end=end, trk=trk)


def end_pos(trk, t, end):
    return skeleton(trk(t), trk.facing)[end[0]][end[1]][2]


def feet_y(sk):
    return [leg[2] for leg in sk["legs"]]


# --- Effekte -----------------------------------------------------------------

def fx_hit(cv, c, k, rng):
    """Treffer wie in der Vorlage: Glow, rotes Fadenkreuz, Wirbel, Kratzlinien."""
    glow(cv, c, 0.62 - 0.06 * k, 0.3, 1.0 - 0.15 * k)
    lv = 0.55 - 0.05 * k
    taper_line(cv, add(c, (0, -lv)), add(c, (0, lv)), 0.012, RED, 0.2)
    taper_line(cv, add(c, (-lv * 1.3, 0)), add(c, (lv * 1.3, 0)), 0.01, RED, 0.2)
    for _ in range(4):
        a0 = rng.uniform(0, 2 * math.pi)
        arc(cv, c, rng.uniform(0.22, 0.42) + 0.04 * k, a0, a0 + rng.uniform(1.2, 2.0),
            rng.uniform(0.012, 0.03), RED, 0.21, 0.75 - 0.12 * k)
    scratches(cv, c, rng, 5, 0.3)
    cv.circle(c, 0.035, WHITE, 0.18)


def scratches(cv, c, rng, n, ln, a_lo=0.0, a_hi=2 * math.pi):
    for _ in range(n):
        ang = rng.uniform(a_lo, a_hi)
        r0 = rng.uniform(0.12, 0.22)
        p0 = add(c, (math.cos(ang) * r0, math.sin(ang) * r0))
        p1 = add(c, (math.cos(ang) * (r0 + ln), math.sin(ang) * (r0 + ln)))
        taper_line(cv, p0, p1, 0.012, WHITE, 0.19)


def fx_block(cv, c, k, rng):
    """Block: kurzer weißer Blitz und Kratzlinien, kein Rot."""
    n = 32
    inner, outer = circle_pts(c, 0.08, n), circle_pts(c, 0.32 - 0.06 * k, n)
    cv.fan(c, inner, WHITE, 0.95, WHITE, 0.8, 0.3)
    cv.band(inner, outer, WHITE, 0.8, WHITE, 0.0, 0.3)
    scratches(cv, c, rng, 7, 0.28 - 0.06 * k)


def fx_ground(cv, c, k, rng):
    """Aufprall am Boden: flacher Schockwellen-Ring, Risse, Glow."""
    glow(cv, add(c, (0, 0.1)), 0.5 - 0.05 * k, 0.3, 0.8 - 0.2 * k)
    r = 0.45 + 0.3 * k
    ring_o = [(c[0] + math.cos(a) * r * 1.6, max(-0.05, c[1] * 0 + math.sin(a) * r * 0.25))
              for a in (2 * math.pi * i / 40 for i in range(40))]
    ring_i = [(c[0] + math.cos(a) * (r - 0.06) * 1.6, max(-0.05, math.sin(a) * (r - 0.06) * 0.25))
              for a in (2 * math.pi * i / 40 for i in range(40))]
    cv.band(ring_i, ring_o, WHITE, 0.9 - 0.25 * k, WHITE, 0.9 - 0.25 * k, 0.25)
    for _ in range(6):
        x0 = c[0] + rng.uniform(-0.2, 0.2)
        pts = [(x0, 0.0)]
        for s in range(4):
            pts.append((pts[-1][0] + rng.uniform(-0.18, 0.18), 0.0 - 0.015 * (s + 1)))
        cv.stroke(pts, 0.012, 0.003, (0.15, 0.15, 0.15), 14.5, 0.8, caps=False)


def fx_finisher(cv, c, k, rng):
    """Finisher: großer roter Glow, schwarze Splitter, weißer Stern."""
    glow(cv, c, 1.4 - 0.08 * k, 0.3, 1.0 - 0.1 * k)
    for _ in range(14 if k < 3 else 7):
        ang = rng.uniform(0, 2 * math.pi)
        d = (math.cos(ang), math.sin(ang))
        r0, r1 = rng.uniform(0.2, 0.4), rng.uniform(1.0, 2.2)
        w = rng.uniform(0.03, 0.07)
        nrm = (-d[1], d[0])
        p0, pm, p1 = add(c, mul(d, r0)), add(c, mul(d, lerp(r0, r1, 0.35))), add(c, mul(d, r1))
        cv.poly([add(p0, mul(nrm, w * 0.2)), add(pm, mul(nrm, w)), p1, sub(pm, mul(nrm, w)),
                 sub(p0, mul(nrm, w * 0.2))], (0.05, 0.05, 0.05), 0.25, 1.0 if k < 4 else 0.6)
    pts = []
    off = rng.random()
    for i in range(10):
        a = off + 2 * math.pi * i / 10
        ro = rng.uniform(0.35, 0.8) * (1 - 0.1 * k)
        for da, rr in ((-0.12, 0.08), (0, ro), (0.12, 0.08)):
            pts.append((c[0] + rr * math.cos(a + da), c[1] + rr * math.sin(a + da)))
    cv.fan(c, pts, WHITE, 1.0, WHITE, 1.0, 0.2)


def fx_charge(cv, hand, t, rng):
    """Energie in der Hand: wachsende rot-weiße Kugel mit knisternden Bögen."""
    u = (t - CHARGE[0]) / (CHARGE[1] - CHARGE[0])
    r = 0.12 + 0.3 * u + rng.uniform(-0.02, 0.02)
    glow(cv, hand, r * 1.3, 0.35, 0.5 + 0.4 * u)
    cv.circle(hand, r * 0.35, WHITE, 0.34)
    for _ in range(3):
        a0 = rng.uniform(0, 2 * math.pi)
        arc(cv, hand, r * rng.uniform(0.7, 1.2), a0, a0 + rng.uniform(1.0, 2.0),
            0.012, RED, 0.33, 0.8)


# --- Szene & Bilder ----------------------------------------------------------

scene, cam, mat, obj = setup_scene(RES_X, RES_Y, FPS)
cam_data = cam.data

if os.path.isdir(FRAMES_DIR):
    shutil.rmtree(FRAMES_DIR)
os.makedirs(FRAMES_DIR)

FRAMES = []  # (Animationszeit, Hit-Stop-Index oder None)
for t in range(T_END + 1):
    n = HIT_HOLD[HIT_INFO[t]["kind"]] if t in HIT_INFO else 0
    FRAMES += [(t, k) for k in range(n)] if n else [(t, None)]

parts = Particles()
cam_state = None
prev = sk_at(-1)

for f, (t, hk) in enumerate(FRAMES):
    rng = random.Random(7000 + f)
    cv = Canvas()
    hero, enemy = sk_at(t)
    hit = HIT_INFO.get(t) if hk is not None else None
    kind = hit["kind"] if hit else None

    # Staub & Partikel (nur wenn die Zeit läuft)
    if hk is None or hk == 0:
        for sk, psk in ((hero, prev[0]), (enemy, prev[1])):
            for ft, pft in zip(feet_y(sk), feet_y(psk)):
                if pft[1] > 0.18 and ft[1] <= 0.03:
                    parts.dust(ft[0], rng, 0.6, 0)
            if sk["hip"][1] < 0.3 and psk["hip"][1] >= 0.3:
                parts.dust(sk["hip"][0], rng, 1.4, 1)
                parts.dust(sk["hip"][0] + 0.4, rng, 1.0, 1)
        if SLIDE[0] <= t <= SLIDE[1] and t % 2 == 0:
            for ft in feet_y(hero):
                parts.dust(ft[0], rng, 0.7, 1)
        if t in (136, 138):
            parts.dust(hero["legs"][1][2][0], rng, 0.9, 1)
        if CHARGE[0] <= t <= CHARGE[1] and t % 3 == 0:
            parts.dust(hero["hip"][0] + rng.uniform(-0.4, 0.4), rng, 0.5, rng.uniform(-1, 1))
        if t - 1 in HIT_INFO and HIT_INFO[t - 1]["kind"] in ("hit", "finisher"):
            parts.sparks(HIT_INFO[t - 1]["c"], rng)
        if kind == "boden" and hk == 0:
            for dx in (-0.5, 0, 0.5):
                parts.dust(hit["c"][0] + dx, rng, 1.5, math.copysign(1, dx) if dx else 0)
    if hk is None:
        parts.step()

    inverted = kind == "finisher" and hk == 0
    draw_background(cv)
    if inverted:  # Finisher: ein Bild mit dunklem Grund
        base = len(cv.verts)
        cv.verts += [(-40, 19, -10), (40, 19, -10), (40, 19, 20), (-40, 19, 20)]
        cv.faces.append([base, base + 1, base + 2, base + 3])
        cv.cols += [cv._col((0.12, 0.03, 0.03), 1)] * 4
    else:
        draw_shadow(cv, hero)
        draw_shadow(cv, enemy)

    # Bewegungsschleier bei schnellen Bewegungen
    if hk is None:
        for trk, sk, col, dep in ((HERO, hero, HERO_COL, 1.1), (ENEMY, enemy, ENEMY_COL, 1.6)):
            speed = length(sub(sk["hip"], skeleton(trk(t - 1), trk.facing)["hip"]))
            if speed > 0.1:
                for dt, a in ((1.2, 0.16), (0.6, 0.3)):
                    draw_char(cv, skeleton(trk(t - dt), trk.facing), col, dep + 0.1 * dt,
                              hero=trk is HERO, alpha=a)

    # Smear-Bild direkt vor dem Treffer + Wischspur des treffenden Glieds
    for th, info in HIT_INFO.items():
        if info["kind"] == "block" and info["who"] == "H":
            continue  # Angriffe des Gegners, die geblockt werden: nur Wischspur
        if t == th - 1 and hk is None:
            trk = info["trk"]
            col, dep = (HERO_COL, 1.03) if trk is HERO else (ENEMY_COL, 1.53)
            for dt, a in ((0.66, 0.3), (0.33, 0.5)):
                draw_char(cv, skeleton(trk(t - dt), trk.facing), col, dep + 0.01 * dt,
                          hero=trk is HERO, alpha=a)
            start, end = end_pos(trk, t - 2, info["end"]), end_pos(trk, t + 0.6, info["end"])
            for _ in range(6):
                o = (rng.uniform(-0.05, 0.05), rng.uniform(-0.1, 0.1))
                scribble(cv, add(start, o), add(end, mul(o, 0.3)), rng, col, dep - 0.02,
                         rng.uniform(0.012, 0.028))
    for th, info in HIT_INFO.items():
        if th - 3 <= t <= th and hk is None:
            pts = [end_pos(info["trk"], t - 3 + i * 0.5, info["end"]) for i in range(7)]
            cv.stroke(pts, 0.004, 0.035, WHITE, 0.95, 0.75 * (1 - (th - t) / 4), caps=False)

    pal_hero, pal_enemy = (WHITE, WHITE) if inverted else (HERO_COL, ENEMY_COL)
    draw_char(cv, enemy, pal_enemy, 1.5)
    draw_char(cv, hero, pal_hero, 1.0, hero=True)
    if not inverted:
        parts.draw(cv)

    if WHOOSH[0] <= t <= WHOOSH[1]:
        fade = 1 - (t - WHOOSH[0]) / (WHOOSH[1] - WHOOSH[0] + 1)
        sh = enemy["arms"][1][0]
        for r, a0 in ((0.52, 2.55), (0.6, 2.6), (0.45, 2.5)):
            cv.stroke(arc_pts(sh, r, a0 - 0.55, a0 + 0.05, 14), 0.003, 0.014, WHITE, 0.9,
                      0.85 * fade, caps=False)

    if CHARGE[0] <= t <= CHARGE[1]:
        fx_charge(cv, hero["arms"][1][2], t, rng)

    if hit:
        {"hit": fx_hit, "block": fx_block, "boden": fx_ground,
         "finisher": fx_finisher}[kind](cv, hit["c"], hk, rng)

    # Kamera
    ex = min(enemy["hip"][0], hero["hip"][0] + 2.6)

    def high(sk):
        return max([sk["head"][1] + HEAD_R + 0.12] +
                   [p[1] for part in sk["arms"] + sk["legs"] for p in part])
    top = max(high(hero), min(high(enemy), 3.6)) + 0.4
    tw = max(3.6, abs(ex - hero["hip"][0]) + 2.2, (top + 0.12) * 16 / 9)
    tx = (hero["hip"][0] + ex) / 2
    if cam_state is None:
        cam_state = (tx, tw)
    kz = 0.85 if tw > cam_state[1] else 0.12
    cam_state = (lerp(cam_state[0], tx, 0.18), lerp(cam_state[1], tw, kz))
    cx, width = cam_state
    shake = 0.0
    if hit:
        width *= 0.82 + 0.04 * hk if kind != "finisher" else 0.9
        cx = lerp(cx, hit["c"][0], 0.3)
        shake = SHAKE[kind] * (1 - hk / (HIT_HOLD[kind] + 1))
    cy = -0.12 + width * 9 / 32
    cam.location = (cx + rng.uniform(-1, 1) * shake, -50, cy + rng.uniform(-1, 1) * shake)
    cam.rotation_euler = (math.pi / 2, rng.uniform(-1, 1) * shake * 0.15, 0)
    cam_data.ortho_scale = width

    show(obj, mat, cv)
    scene.render.filepath = os.path.join(FRAMES_DIR, "f_%04d.png" % f)
    bpy.ops.render.render(write_still=True)
    if hk is None or hk == HIT_HOLD[kind] - 1:
        prev = (hero, enemy)
    print("Bild %d/%d" % (f + 1, len(FRAMES)), flush=True)

pattern = os.path.join(FRAMES_DIR, "f_%04d.png")
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-framerate", str(FPS), "-i", pattern,
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", MP4_PATH], check=True)
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-framerate", str(FPS), "-i", pattern,
                "-vf", "fps=12,scale=480:-1:flags=lanczos,"
                "split[a][b];[a]palettegen[p];[b][p]paletteuse", "-loop", "0", GIF_PATH],
               check=True)
print("Gespeichert:", MP4_PATH, GIF_PATH)
