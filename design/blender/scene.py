"""Nízkopolygónová izometrická stavba pre AI Construction Manager.

Spustenie:  python -I scene.py site  <vystup.png> [šírka výška vzorky]
            python -I scene.py icon:projects <vystup.png> [šírka výška vzorky]
            python -I scene.py glb <vystup.glb>      (stavba bez svetiel; fázy sú samostatné objekty)
            python -I scene.py blend <vystup.blend>
Etapy budovy: stage_1_zaklady, stage_2_skelet, stage_3_steny, stage_4_strecha.
"""
import math
import random
import sys

import bpy
from mathutils import Vector

random.seed(7)
MODE, OUT, *REST = sys.argv[1:]
W, H, SPP = [int(x) for x in (REST + ["1200", "1200", "64"][len(REST):])]

bpy.ops.wm.read_factory_settings(use_empty=True)
S = bpy.context.scene


def lin(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)


def mat(name, color, rough=0.65, metal=0.0, emit=0.0, alpha=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*lin(color), 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Alpha"].default_value = alpha
    if emit:
        b.inputs["Emission Color"].default_value = (*lin(color), 1)
        b.inputs["Emission Strength"].default_value = emit
    return m


ORANGE = mat("oranzova", "#F95704", 0.42)
ORANGE_D = mat("oranzova_tmava", "#C2410C", 0.5)
INK = mat("tmava", "#1B222C", 0.45)
INK_L = mat("tmava_svetla", "#3A424E", 0.5)
CONC = mat("beton", "#CFC8BC", 0.85)
CONC_D = mat("beton_tmavy", "#A59D90", 0.9)
WALL = mat("omietka", "#F6F1E8", 0.8)
GROUND = mat("zem", "#E4D8C5", 0.95)
SAND = mat("piesok", "#D3B98F", 0.95)
WOOD = mat("drevo", "#C98F56", 0.8)
LEAF = mat("listy", "#7E9A6B", 0.9)
LEAF_D = mat("listy_tmave", "#5F7D55", 0.9)
GLASS = mat("sklo", "#6FB7C4", 0.12, 0.25)
CYAN = mat("svetlo", "#58E0E8", 0.4, 0, 3.0)
BRICK = mat("tehla", "#C8623A", 0.85)

parent = None
THICK = 1.0  # ikony majú hrubšie nosníky, aby boli čitateľné aj v malej veľkosti


def finish(o, m, bevel=0.03, name=None):
    o.data.materials.append(m)
    if name:
        o.name = name
    if bevel:
        b = o.modifiers.new("hrany", "BEVEL")
        b.width = bevel
        b.segments = 2
        b.limit_method = "ANGLE"
    if parent:
        o.parent = parent
    return o


def box(x, y, z, sx, sy, sz, m, bevel=0.03, rz=0.0, name=None):
    """Kváder: x, y stred, z spodok."""
    bpy.ops.mesh.primitive_cube_add(size=1, location=(x, y, z + sz / 2), rotation=(0, 0, rz))
    o = bpy.context.object
    o.scale = (sx, sy, sz)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return finish(o, m, min(bevel, sx / 4, sy / 4, sz / 4), name)


def cyl(x, y, z, r, h, m, v=16, r2=None, bevel=0.02):
    bpy.ops.mesh.primitive_cone_add(vertices=v, radius1=r, radius2=r if r2 is None else r2, depth=h, location=(x, y, z + h / 2))
    return finish(bpy.context.object, m, bevel)


def beam(a, b, t, m):
    a, b = Vector(a), Vector(b)
    d = b - a
    bpy.ops.mesh.primitive_cube_add(size=1, location=(a + b) / 2)
    o = bpy.context.object
    o.scale = (t * THICK, t * THICK, d.length)
    o.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return finish(o, m, 0)


class group:
    def __init__(self, name, loc=(0, 0, 0)):
        self.name, self.loc = name, loc

    def __enter__(self):
        global parent
        self.old = parent
        e = bpy.data.objects.new(self.name, None)
        S.collection.objects.link(e)
        e.location = self.loc
        if parent:
            e.parent = parent
        parent = e
        return e

    def __exit__(self, *_):
        global parent
        parent = self.old


def truss(a, b, w, step, m, t=0.045, tri=False):
    """Priehradový nosník štvorcového alebo trojuholníkového prierezu medzi bodmi a, b."""
    a, b = Vector(a), Vector(b)
    d = (b - a).normalized()
    side = Vector((0, 0, 1)).cross(d) if abs(d.z) < 0.9 else Vector((1, 0, 0))
    side.normalize()
    up = d.cross(side).normalized()
    c = ([side * w / 2, -side * w / 2, up * w * 0.9] if tri else
         [(side + up) * w / 2, (side - up) * w / 2, (-side - up) * w / 2, (-side + up) * w / 2])
    for k in c:
        beam(a + k, b + k, t * 1.35, m)
    n = max(2, round((b - a).length / step))
    for i in range(n):
        p, q = a + (b - a) * i / n, a + (b - a) * (i + 1) / n
        for j in range(len(c)):
            u, v = c[j], c[(j + 1) % len(c)]
            beam(p + (u if i % 2 else v), q + (v if i % 2 else u), t, m)
            beam(q + u, q + v, t, m)


def crane(x, y, h=8.2, turn=0.0, jib=6.6, back=2.5):
    with group("zeriav", (x, y, 0)):
        box(0, 0, 0, 1.7, 1.7, 0.28, CONC_D, 0.05)
        box(0, 0, 0.28, 0.9, 0.9, 0.18, INK)
        truss((0, 0, 0.4), (0, 0, h), 0.56, 0.62, ORANGE, 0.055)
        cyl(0, 0, h, 0.46, 0.2, INK, 20)
        with group("zeriav_otoc", (0, 0, h + 0.2)) as top:
            box(0, 0, 0, 0.75, 0.75, 0.3, ORANGE)
            box(0.55, -0.38, -0.25, 0.62, 0.5, 0.72, WALL, 0.05)
            box(0.68, -0.38, 0.02, 0.42, 0.53, 0.32, GLASS, 0.03)
            truss((0.3, 0, 0.42), (jib, 0, 0.42), 0.46, 0.55, ORANGE, 0.045, True)
            truss((-0.3, 0, 0.42), (-back, 0, 0.42), 0.46, 0.55, ORANGE, 0.045, True)
            box(-back + 0.45, 0, -0.42, 0.75, 0.62, 0.75, INK, 0.05)
            for dx, dy in ((-.2, -.2), (.2, -.2), (-.2, .2), (.2, .2)):
                beam((dx, dy, 0.3), (0, 0, 1.75), 0.06, ORANGE)
            beam((0, 0, 1.75), (jib * 0.72, 0, 0.85), 0.032, INK)
            beam((0, 0, 1.75), (-back + 0.4, 0, 0.85), 0.032, INK)
            cyl(0, 0, 1.72, 0.08, 0.14, CYAN, 10, bevel=0)
            with group("macka", (jib * 0.62, 0, 0)):
                box(0, 0, 0.2, 0.5, 0.42, 0.16, INK)
                beam((-0.1, 0, 0.2), (-0.1, 0, -2.3), 0.022, INK)
                beam((0.1, 0, 0.2), (0.1, 0, -2.3), 0.022, INK)
                box(0, 0, -2.55, 0.28, 0.2, 0.28, ORANGE_D)
                for s in (-0.75, 0.75):
                    beam((0, 0, -2.5), (s, 0, -3.15), 0.022, INK)
                box(0, 0, -3.35, 2.1, 0.34, 0.22, CONC, 0.02)
            top.rotation_euler.z = turn


def building(x, y, w=4.2, d=3.4, floors=4, fh=1.12, bricks=True):
    """Vpredu dokončené podlažia, hore skelet: na jednej budove je vidno postup stavby."""
    with group("budova", (x, y, 0)):
        with group("stage_1_zaklady"):
            box(0, 0, 0, w + 0.7, d + 0.7, 0.16, CONC_D, 0.04)
            box(0, 0, 0.16, w + 0.2, d + 0.2, 0.14, CONC, 0.03)
        z0 = 0.3
        with group("stage_2_skelet"):
            for f in range(floors):
                z = z0 + f * fh
                for i in range(4):
                    for j in range(3):
                        box(-w / 2 + 0.16 + i * (w - 0.32) / 3, -d / 2 + 0.16 + j * (d - 0.32) / 2, z, 0.2, 0.2, fh - 0.14, CONC, 0.02)
                box(0, 0, z + fh - 0.14, w + 0.1, d + 0.1, 0.14, CONC, 0.025)
            for i in range(4):
                for j in range(3):
                    for k in (-.05, .05):
                        beam((-w / 2 + 0.16 + i * (w - 0.32) / 3 + k, -d / 2 + 0.16 + j * (d - 0.32) / 2, z0 + floors * fh),
                             (-w / 2 + 0.16 + i * (w - 0.32) / 3 + k, -d / 2 + 0.16 + j * (d - 0.32) / 2, z0 + floors * fh + 0.34), 0.022, ORANGE_D)
        with group("stage_3_steny"):
            for f in range(max(1, floors - 2)):
                z = z0 + f * fh
                for side in range(2):
                    n = 4 if side == 0 else 3
                    L = w if side == 0 else d
                    for i in range(n):
                        c = -L / 2 + L * (i + 0.5) / n
                        gw = L / n
                        def put(off, zz, a, hh, m, t=0.12, out=0.0):
                            if side == 0:
                                box(c + off, -d / 2 - out, zz, a, t, hh, m, 0.012)
                            else:
                                box(w / 2 + out, c + off, zz, t, a, hh, m, 0.012)
                        put(0, z, gw, fh * 0.27, WALL)
                        put(0, z + fh * 0.72, gw, fh * 0.28 - 0.145, WALL)
                        put(-gw * 0.4, z + 0.01, gw * 0.21, fh - 0.17, WALL, 0.13, 0.01)
                        put(gw * 0.4, z + 0.01, gw * 0.21, fh - 0.17, WALL, 0.13, 0.01)
                        put(0, z + fh * 0.27, gw * 0.64, fh * 0.46, GLASS, 0.05)
                        put(0, z + fh * 0.24, gw * 0.68, 0.05, ORANGE if f == 0 else INK_L, 0.2, 0.02)
                box(0, d / 2, z, w, 0.12, fh - 0.14, WALL, 0.012)
                box(-w / 2, 0, z, 0.12, d, fh - 0.14, WALL, 0.012)
            z = z0 + (floors - 2) * fh          # rozmurované podlažie
            for i in range(9 if bricks else 0):
                for r in range(max(1, 6 - abs(i - 2))):
                    box(-w / 2 + 0.3 + i * 0.42 + (r % 2) * 0.1, -d / 2, z + r * 0.13, 0.39, 0.16, 0.12, BRICK, 0.012)
            for i in range(6 if bricks else 0):
                for r in range(max(0, i)):
                    box(w / 2, -d / 2 + 0.5 + i * 0.42 + (r % 2) * 0.1, z + r * 0.13, 0.16, 0.39, 0.12, BRICK, 0.012)
        with group("stage_4_strecha"):
            z = z0 + floors * fh
            for i in range(5 if bricks else 0):
                box(-w / 2 + 0.55 + i * 0.32, d / 2 - 0.8, z + 0.0, 0.26, 1.1, 0.07, WOOD, 0.01)
            if bricks:
                box(w / 2 - 0.8, d / 2 - 0.7, z, 0.9, 0.8, 0.5, WALL)
                box(w / 2 - 0.8, d / 2 - 0.7, z + 0.5, 1.0, 0.9, 0.07, INK)


def scaffold(x, y, L, floors, fh, axis="x"):
    with group("lesenie", (x, y, 0.16)):
        def p(a, b, z):
            return (a, b, z) if axis == "x" else (b, a, z)
        n = 4
        for i in range(n + 1):
            for b in (-0.24, 0.24):
                beam(p(-L / 2 + i * L / n, b, 0), p(-L / 2 + i * L / n, b, floors * fh + 0.45), 0.04, INK_L)
        for f in range(1, floors + 1):
            z = f * fh
            a = p(0, 0, z)
            box(a[0], a[1], z - 0.05, *( (L, 0.46) if axis == "x" else (0.46, L)), 0.055, WOOD, 0.01)
            beam(p(-L / 2, -0.24, z + 0.4), p(L / 2, -0.24, z + 0.4), 0.035, ORANGE)
        for f in range(floors):
            beam(p(-L / 2 + (f % 2) * L / n, -0.24, f * fh), p(-L / 2 + ((f + 1) % 2) * L / n, -0.24, (f + 1) * fh), 0.03, INK_L)


def container(x, y, m, rz=0.0, z=0.12, door=True):
    with group("kontajner", (x, y, z)) as g:
        box(0, 0, 0, 2.3, 1.0, 0.98, m, 0.03)
        for i in range(9):
            box(-0.98 + i * 0.245, -0.51, 0.1, 0.06, 0.04, 0.78, m, 0)
        box(0, 0, 0.98, 2.36, 1.06, 0.06, INK_L, 0.01)
        if door:
            box(-0.6, -0.53, 0.02, 0.44, 0.05, 0.78, WALL, 0.01)
            box(0.45, -0.53, 0.38, 0.8, 0.05, 0.38, GLASS, 0.01)
        g.rotation_euler.z = rz


def tree(x, y, s=1.0):
    with group("strom", (x, y, 0.1)) as g:
        cyl(0, 0, 0, 0.08, 0.5, WOOD, 8)
        for i, (r, z) in enumerate(((0.52, 0.4), (0.42, 0.82), (0.28, 1.2))):
            cyl(0, 0, z, r, 0.62, LEAF if i % 2 else LEAF_D, 9, r * 0.3)
        g.scale = (s, s, s)


def truck(x, y, rz=0.0):
    with group("nakladne_auto", (x, y, 0.1)) as g:
        box(0, 0, 0.26, 2.5, 0.72, 0.14, INK, 0.02)
        box(0.95, 0, 0.4, 0.62, 0.84, 0.78, ORANGE, 0.06)
        box(1.06, 0, 0.74, 0.45, 0.87, 0.32, GLASS, 0.03)
        box(-0.36, 0, 0.42, 1.8, 0.9, 0.09, INK_L, 0.01)
        for s in (-0.43, 0.43):
            box(-0.36, s, 0.5, 1.8, 0.06, 0.42, ORANGE_D, 0.01)
        for s in (-1.24, 0.52):
            box(s, 0, 0.5, 0.06, 0.9, 0.42, ORANGE_D, 0.01)
        bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, radius=0.5, location=(-0.36, 0, 0.62))
        o = bpy.context.object
        o.scale = (1.55, 0.78, 0.62)
        finish(o, SAND, 0)
        for wx in (-0.95, -0.4, 0.92):
            for s in (-0.38, 0.38):
                bpy.ops.mesh.primitive_cylinder_add(vertices=18, radius=0.25, depth=0.2, location=(wx, s, 0.25), rotation=(math.pi / 2, 0, 0))
                finish(bpy.context.object, INK, 0.03)
                bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.11, depth=0.22, location=(wx, s, 0.25), rotation=(math.pi / 2, 0, 0))
                finish(bpy.context.object, CONC, 0)
        g.rotation_euler.z = rz


def pallet(x, y, m, nx=3, ny=2, nz=3, rz=0.0):
    with group("paleta", (x, y, 0.1)) as g:
        box(0, 0, 0, 0.95, 0.7, 0.09, WOOD, 0.01)
        for i in range(nx):
            for j in range(ny):
                for k in range(nz):
                    if k == nz - 1 and i == nx - 1:
                        continue
                    box(-0.3 + i * 0.3, -0.16 + j * 0.32, 0.1 + k * 0.17, 0.28, 0.3, 0.155, m, 0.015)
        g.rotation_euler.z = rz


def fence(a, b, n):
    a, b = Vector((*a, 0.1)), Vector((*b, 0.1))
    with group("plot"):
        for i in range(n):
            p, q = a + (b - a) * (i + 0.04) / n, a + (b - a) * (i + 0.96) / n
            c, d = (p + q) / 2, q - p
            box(c.x, c.y, 0.12, d.length, 0.05, 0.62, WALL if i % 2 else ORANGE, 0.012, math.atan2(d.y, d.x))
            box(p.x, p.y, 0.1, 0.09, 0.09, 0.78, INK_L, 0.01)


def cone(x, y):
    with group("kuzel", (x, y, 0.1)):
        box(0, 0, 0, 0.26, 0.26, 0.035, ORANGE_D, 0.01)
        cyl(0, 0, 0.03, 0.1, 0.13, ORANGE, 12, 0.07, 0)
        cyl(0, 0, 0.16, 0.07, 0.07, WALL, 12, 0.055, 0)
        cyl(0, 0, 0.23, 0.055, 0.1, ORANGE, 12, 0.025, 0)


def site():
    with group("stavba"):
        box(0, 0, -0.5, 13, 11.4, 0.5, CONC_D, 0.22)
        box(0, 0, -0.02, 12.7, 11.1, 0.12, GROUND, 0.08)
        box(0.2, -4.35, 0.09, 12.3, 1.7, 0.03, INK_L, 0.01)
        for i in range(8):
            box(-5.2 + i * 1.5, -4.35, 0.12, 0.7, 0.07, 0.012, WALL, 0)
        building(0.4, 0.9)
        scaffold(0.4, -1.42, 4.2, 3, 1.12)
        crane(-3.7, 1.5, 8.3, math.radians(-24))
        container(4.7, 3.2, ORANGE, math.radians(-90))
        container(4.7, 0.65, INK_L, math.radians(-90))
        container(4.7, 3.2, WALL, math.radians(-90), 1.18)
        truck(1.9, -4.3)
        pallet(-3.6, -2.2, BRICK)
        pallet(-2.3, -2.5, CONC, 3, 2, 2, 0.12)
        pallet(-4.9, -2.0, BRICK, 3, 2, 2, -0.1)
        for i in range(5):
            beam((-5.6, -0.6 + i * 0.13, 0.2), (-4.4, -0.2 + i * 0.13, 0.2), 0.09, WOOD)
        cyl(3.2, -2.5, 0.1, 0.85, 0.62, SAND, 14, 0.1, 0.03)
        cyl(4.35, -2.35, 0.1, 0.6, 0.42, CONC_D, 12, 0.08, 0.03)
        for x, y, s in ((-5.5, 4.6, 1.15), (-4.3, 4.9, .85), (-1.6, 4.9, 1.0), (2.9, 4.8, .95), (5.7, 4.95, 1.1), (-5.7, 3.1, .8)):
            tree(x, y, s)
        fence((-6.1, -3.2), (-0.9, -3.2), 6)
        fence((5.95, -3.2), (5.95, 4.0), 8)
        for x in (-0.4, 0.2):
            cone(x, -3.25)


def icon_projects():
    """Ikona modulu Projekty: rozostavaný dom na základoch so žeriavom."""
    global THICK
    THICK = 2.1
    with group("ikona"):
        box(0, 0, 0, 3.7, 3.3, 0.34, INK, 0.14)
        with group("dom", (0.45, -0.3, 0.34)):
            building(0, 0, 2.1, 1.9, 2, 0.95, False)
        with group("dvor", (-1.15, 0.7, 0.34)):
            crane(0, 0, 3.1, math.radians(34), 3.1, 1.0)


def light(loc, size, power, color, target=(0, 0, 1)):
    bpy.ops.object.light_add(type="AREA", location=loc)
    o = bpy.context.object
    o.data.size, o.data.energy, o.data.color = size, power, lin(color)
    o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()


def camera(scale, target):
    cam = bpy.data.objects.new("kamera", bpy.data.cameras.new("kamera"))
    S.collection.objects.link(cam)
    az, el, r = math.radians(-52), math.radians(29), 40
    t = Vector(target)
    cam.location = t + Vector((math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el))) * r
    cam.rotation_euler = (t - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.type, cam.data.ortho_scale = "ORTHO", scale
    S.camera = cam


if MODE.startswith("icon:"):
    {"projects": icon_projects}[MODE[5:]]()
    camera(7.0, (0.1, 0, 2.55))
    k = 0.35
else:
    site()
    camera(18.2, (0, 0, 3.7))
    k = 1.0

if MODE == "glb":
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.gltf(filepath=OUT, export_apply=True, export_cameras=False, export_lights=False)
    sys.exit()

light((9 * k, -13 * k, 17 * k), 5 * k, 5200 * k * k, "#FFE6C7")
light((-14 * k, -7 * k, 10 * k), 11 * k, 1500 * k * k, "#CFE3FF")
light((3 * k, 14 * k, 9 * k), 8 * k, 1300 * k * k, "#FFD0AA")
S.world = bpy.data.worlds.new("svet")
S.world.use_nodes = True
S.world.node_tree.nodes["Background"].inputs[0].default_value = (*lin("#FFF4E6"), 1)
S.world.node_tree.nodes["Background"].inputs[1].default_value = 0.55
S.render.engine = "CYCLES"
S.cycles.device, S.cycles.samples, S.cycles.use_denoising = "CPU", SPP, True
S.render.film_transparent = True
S.render.resolution_x, S.render.resolution_y = W, H
S.view_settings.view_transform = "Standard"  # presná oranžová značky
S.view_settings.exposure = -0.4
if MODE == "blend":
    bpy.ops.wm.save_as_mainfile(filepath=OUT)
else:
    S.render.image_settings.file_format = "PNG"
    S.render.image_settings.color_mode = "RGBA"
    S.render.filepath = OUT
    bpy.ops.render.render(write_still=True)
