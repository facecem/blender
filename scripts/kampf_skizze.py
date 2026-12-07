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

from kampf_choreo import (BEATS, HEAD_R, HIT_HOLD, HITS, T_END, add, contact_point, lerp,
                          rot_cw, skeleton, tracks)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRAMES_DIR = os.path.join(ROOT, "renders", "frames", "kampf_skizze")
MP4_PATH = os.path.join(ROOT, "renders", "kampf_skizze.mp4")
FPS = 24
RES_X, RES_Y = 960, 540
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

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


if os.path.isdir(FRAMES_DIR):
    shutil.rmtree(FRAMES_DIR)
os.makedirs(FRAMES_DIR)

font = ImageFont.truetype(FONT, 22)
font_b = ImageFont.truetype(FONT_B, 22)
font_s = ImageFont.truetype(FONT, 16)

HERO, ENEMY = tracks(smooth=False)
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
