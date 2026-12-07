"""Zeichenstil der Stickman-Animationen: flache 2D-Formen, Effekte, Blender-Szene.

Alles wird als Canvas (Polygone mit Farbe/Alpha und Tiefe) gesammelt und pro Bild
als Mesh mit Vertexfarben gerendert (Cycles, nur Emission, orthografisch).
"""
import math
import random

import bpy

HEAD_R, LIMB_R, LIMB_END_R, BODY_R = 0.15, 0.062, 0.048, 0.07

HERO_COL = (0.13, 0.13, 0.13)
ENEMY_COL = (0.45, 0.45, 0.45)
HAIR_COL = (0.96, 0.96, 0.96)
DUST_COL = (0.86, 0.86, 0.86)
WHITE = (0.98, 0.98, 0.98)
RED = (0.95, 0.15, 0.15)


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


def setup_scene(res_x, res_y, fps, samples=16):
    """Cycles-Szene: nur Emission, Vertexfarben mit Alpha, orthografische Kamera."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 0
    scene.cycles.transparent_max_bounces = 64
    scene.render.resolution_x, scene.render.resolution_y = res_x, res_y
    scene.render.resolution_percentage = 100
    scene.render.fps = fps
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
    return scene, cam, mat, obj


def show(obj, mat, cv):
    """Canvas als Mesh ins Bildobjekt setzen (altes Mesh wird gelöscht)."""
    old = obj.data
    me = bpy.data.meshes.new("Bild")
    me.from_pydata(cv.verts, [], cv.faces)
    attr = me.color_attributes.new("Col", "FLOAT_COLOR", "CORNER")
    attr.data.foreach_set("color", [c for col in cv.cols for c in col])
    me.materials.append(mat)
    obj.data = me
    bpy.data.meshes.remove(old)
