"""Builds the homepage hero animation: upload button -> click -> three uploads -> each photo lands on the playmat.

    blender -b --factory-startup -P build.py -- [--layout desktop|mobile] [--save FILE.blend]
        [--frames 1,60,200 | --range 1:432[:step]] [--out DIR] [--force] [--width 1440] [--spp 32]
        [--noise .035] [--prefilter FAST|ACCURATE] [--engine cycles|eevee]

render.sh runs this for both layouts and encodes the result for the page.

Everything is generated here (geometry, materials, lights, keyframes); only the flat artwork and the lettering are
textures. Lengths are in inches unless a comment says otherwise, 1 Blender unit = 10 inches. The interface is laid out
in pixels of the original 1800 x 1208 hero render, which is also where the camera and the mat's pose were measured.
"""
import math, os, random, sys, time
import bpy
import numpy as np
from mathutils import Euler, Matrix, Quaternion, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
TEX = os.path.join(HERE, 'textures')
ARGV = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []


def opt(name, default=None):
    return ARGV[ARGV.index(name) + 1] if name in ARGV else default


LAYOUT = opt('--layout', 'desktop')
ENGINE = opt('--engine', 'cycles')
SPP = int(opt('--spp', 32))
S = 0.1                       # Blender units per inch
FPS = 30

# --- Layouts ------------------------------------------------------------------------------------------------------
# `ui` scales the interface around its anchor; phones get a taller frame and much larger controls.
L = {
    'desktop': dict(w=1800, h=1208, shift=0, ui=1.0, ui_y=1052, btn_y=1058, depth=35.0),   # near enough that the floor never cuts it
    'mobile': dict(w=1800, h=1400, shift=-52, ui=1.92, ui_y=1158, btn_y=1160, depth=35.0),
}[LAYOUT]
WIDTH = int(opt('--width', 1440 if LAYOUT == 'desktop' else 1080))

# --- Timeline (seconds) -------------------------------------------------------------------------------------------
T = dict(
    cursor_in=(0.30, 1.34), hover=0.92, press=(1.44, 1.54), release=1.66,
    button_out=(1.64, 1.86), cards=(1.72, 0.075), cursor_out=(1.98, 2.72),
    upload=2.18, done=(3.2, 3.68, 4.12),
    lift=(4.36, 7.18, 10.0), fly=0.92, spread=0.64,
    reset=13.0, end=14.4,
)
N = round(T['end'] * FPS)      # frames in the loop


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ramp(t, a, b):
    return clamp((t - a) / (b - a)) if b > a else float(t >= a)


def smooth(u):
    return u * u * (3 - 2 * u)


def io3(u):
    return 4 * u ** 3 if u < .5 else 1 - (-2 * u + 2) ** 3 / 2


def out3(u):
    return 1 - (1 - u) ** 3


def in2(u):
    return u * u


def out_back(u, s=1.7):
    return 1 + (s + 1) * (u - 1) ** 3 + s * (u - 1) ** 2


def in_back(u, s=1.7):
    return (s + 1) * u ** 3 - s * u ** 2


def mix(a, b, u):
    return a + (b - a) * u


def spring(t, freq=2.1, damp=4.6):
    """0 before t=0, then a decaying swing that starts from rest."""
    return math.exp(-damp * t) * math.sin(2 * math.pi * freq * t) if t > 0 else 0.0


LAND = [a + T['fly'] for a in T['lift']]
FULL = [a + T['spread'] for a in LAND]


def loop(t, cycles, phase=0.0):
    return math.sin(2 * math.pi * (cycles * t / T['end'] + phase))


# --- Scene reset --------------------------------------------------------------------------------------------------
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.fps = FPS
scene.frame_start, scene.frame_end = 1, N


def collection(name):
    c = bpy.data.collections.new(name)
    scene.collection.children.link(c)
    return c


C_SET, C_MAT, C_UI, C_FX, C_LIGHT = (collection(n) for n in ('Set', 'Playmat', 'Interface', 'Particles', 'Lights'))


def srgb(h, k=1.0):
    h = h.lstrip('#')
    v = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple((x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4) * k for x in v) + (1.0,)


# --- Keyframe baking ----------------------------------------------------------------------------------------------
def channelbag(idb):
    ad = idb.animation_data_create()
    if ad.action is None:
        act = bpy.data.actions.new(idb.name)
        slot = act.slots.new(id_type=idb.id_type, name=idb.name)
        act.layers.new('Layer').strips.new(type='KEYFRAME')
        ad.action, ad.action_slot = act, slot
    return ad.action.layers[0].strips[0].channelbag(ad.action_slot, ensure=True)


def bake(idb, path, fn, constant=False):
    """Samples fn(seconds) on every frame and keeps only the keys that matter."""
    rows = []
    for f in range(1, N + 1):
        v = fn((f - 1) / FPS)
        rows.append(tuple(v) if hasattr(v, '__len__') else (float(v),))
    A = np.array(rows, dtype=np.float64)
    single = not hasattr(fn(0.0), '__len__')
    bag = channelbag(idb)
    for i in range(A.shape[1]):
        y = A[:, i]
        keep = np.ones(N, bool)
        if constant:
            keep[1:] = np.abs(np.diff(y)) > 1e-9
        elif N > 2:
            keep[1:-1] = np.abs(y[:-2] - 2 * y[1:-1] + y[2:]) > 1e-7
        x = np.arange(1, N + 1)[keep]
        y = y[keep]
        fc = bag.fcurves.new(path, index=0 if single else i)
        fc.keyframe_points.add(len(x))
        fc.keyframe_points.foreach_set('co', np.c_[x, y].ravel())
        fc.keyframe_points.foreach_set('interpolation', [0 if constant else 1] * len(x))
        fc.update()


# --- Node helpers -------------------------------------------------------------------------------------------------
class Nodes:
    def __init__(self, tree):
        self.t = tree
        self.n = 0

    def add(self, kind, **props):
        n = self.t.nodes.new(kind)
        self.n += 1
        n.location = ((self.n % 14) * 190 - 1500, -(self.n // 14) * 260)
        for k, v in props.items():
            setattr(n, k, v)
        return n

    def link(self, a, b):
        self.t.links.new(a, b)

    def put(self, sock, v):
        if isinstance(v, bpy.types.NodeSocket):
            self.link(v, sock)
        elif v is not None:
            sock.default_value = v

    def m(self, op, a, b=None, c=None, clamp=False):
        n = self.add('ShaderNodeMath', operation=op, use_clamp=clamp)
        for s, v in zip(n.inputs, (a, b, c)):
            self.put(s, v)
        return n.outputs[0]

    def value(self, name, v=0.0):
        n = self.add('ShaderNodeValue', name=name, label=name)
        n.outputs[0].default_value = v
        return n.outputs[0]

    def rgb(self, c):
        n = self.add('ShaderNodeRGB')
        n.outputs[0].default_value = c
        return n.outputs[0]

    def mixc(self, f, a, b, blend='MIX'):
        n = self.add('ShaderNodeMix', data_type='RGBA', blend_type=blend, clamp_factor=True)
        self.put(n.inputs[0], f)
        self.put(n.inputs[6], a)
        self.put(n.inputs[7], b)
        return n.outputs[2]

    def scale(self, col, k):
        n = self.add('ShaderNodeVectorMath', operation='SCALE')
        self.put(n.inputs[0], col)
        self.put(n.inputs[3], k)
        return n.outputs[0]

    def addv(self, a, b):
        n = self.add('ShaderNodeVectorMath', operation='ADD')
        self.put(n.inputs[0], a)
        self.put(n.inputs[1], b)
        return n.outputs[0]

    def xyz(self, v):
        n = self.add('ShaderNodeSeparateXYZ')
        self.put(n.inputs[0], v)
        return n.outputs[0], n.outputs[1], n.outputs[2]

    def vec(self, x, y, z=0.0):
        n = self.add('ShaderNodeCombineXYZ')
        for s, v in zip(n.inputs, (x, y, z)):
            self.put(s, v)
        return n.outputs[0]

    def image(self, name, vec, ext='EXTEND', data=False):
        img = bpy.data.images.get(name) or bpy.data.images.load(os.path.join(TEX, name))
        if data:
            img.colorspace_settings.name = 'Non-Color'
        n = self.add('ShaderNodeTexImage', image=img, extension=ext, interpolation='Cubic')
        self.put(n.inputs[0], vec)
        return n.outputs[0], n.outputs[1]

    def rr(self, x, y, cx, cy, hw, hh, r):
        """Signed distance to a rounded rectangle, negative inside."""
        m = self.m
        qx = m('ADD', m('SUBTRACT', m('ABSOLUTE', m('SUBTRACT', x, cx)), hw), r)
        qy = m('ADD', m('SUBTRACT', m('ABSOLUTE', m('SUBTRACT', y, cy)), hh), r)
        ox, oy = m('MAXIMUM', qx, 0.0), m('MAXIMUM', qy, 0.0)
        out = m('SQRT', m('ADD', m('MULTIPLY', ox, ox), m('MULTIPLY', oy, oy)))
        return m('SUBTRACT', m('ADD', out, m('MINIMUM', m('MAXIMUM', qx, qy), 0.0)), r)

    def inside(self, d, aa):
        return self.m('SUBTRACT', 0.5, self.m('DIVIDE', d, aa), clamp=True)


def material(name):
    mt = bpy.data.materials.new(name)
    mt.use_nodes = True
    mt.node_tree.nodes.clear()
    mt.cycles.emission_sampling = 'NONE'                           # real lights do the lighting; glow is only seen
    nd = Nodes(mt.node_tree)
    nd.out = nd.add('ShaderNodeOutputMaterial')
    return mt, nd


def principled(nd, **kw):
    p = nd.add('ShaderNodeBsdfPrincipled')
    for k, v in kw.items():
        nd.put(p.inputs[k.replace('_', ' ')], v)
    return p


# --- Camera -------------------------------------------------------------------------------------------------------
F_PX, PITCH, CAM_H = 3471.0, math.radians(5), 11.5
cam_data = bpy.data.cameras.new('Camera')
cam = bpy.data.objects.new('Camera', cam_data)
scene.collection.objects.link(cam)
scene.camera = cam
cam.location = (0, 0, CAM_H * S)
cam.rotation_euler = (math.pi / 2 - PITCH, 0, 0)
cam_data.sensor_width, cam_data.sensor_fit = 36, 'HORIZONTAL'
cam_data.lens = F_PX / 1800 * 36
cam_data.shift_y = (L['shift'] - (L['h'] - 1208) / 2) / 1800      # grow the frame downwards only
cam_data.clip_end = 100
CAM = Matrix.Translation(cam.location) @ cam.rotation_euler.to_matrix().to_4x4()
CAM_R, CAM_INV = CAM.to_3x3(), CAM.inverted()

# --- Playmat geometry ---------------------------------------------------------------------------------------------
HX, HY, RAD, THICK = 12.0, 7.0, 0.8, 0.11
FA, FB = np.array([4.75, -7.0]), np.array([12.0, 1.75])           # where the fold leaves the bottom and right edges
FE = (FB - FA) / np.linalg.norm(FB - FA)
FN = np.array([FE[1], -FE[0]])
FLEN = np.linalg.norm(FB - FA)


def curl(P, phi_max, lam0, lam1, power=1.55):
    """Rolls the bottom-right corner over a cone-shaped fold. P is (n, 3): x, y and the offset along the normal."""
    xy, z = P[:, :2], P[:, 2]
    d = (xy - FA) @ FN
    s = np.clip((xy - FA) @ FE / FLEN, -.3, 1.3)
    lam = np.maximum(lam0 + (lam1 - lam0) * s, .15)
    u = np.linspace(0, 40, 24001)
    ph = phi_max * (1 - np.exp(-u ** power))
    du = u[1] - u[0]
    Aa = np.concatenate([[0], np.cumsum((np.cos(ph[1:]) + np.cos(ph[:-1])) / 2 * du)])
    Hh = np.concatenate([[0], np.cumsum((np.sin(ph[1:]) + np.sin(ph[:-1])) / 2 * du)])
    q = np.maximum(d, 0) / lam
    a, h, p = np.interp(q, u, Aa) * lam, np.interp(q, u, Hh) * lam, np.interp(q, u, ph)
    bent = d > 0
    base = xy - np.maximum(d, 0)[:, None] * FN
    out = np.zeros_like(P)
    out[:, :2] = base + a[:, None] * FN - (np.sin(p) * z)[:, None] * FN * bent[:, None]
    out[:, 2] = h + np.cos(p) * z
    nrm = np.c_[-np.sin(p)[:, None] * FN, np.cos(p)]
    return out, nrm


def sheet_grid(nx=250, ny=150):
    """Rows across a rounded rectangle; rows bunch up near the corners so the arcs stay smooth."""
    k = 16
    arc = RAD * (1 - np.cos(np.linspace(0, math.pi / 2, k)))
    ys = np.concatenate([-HY + arc, np.linspace(-HY + RAD, HY - RAD, ny - 2 * k + 2)[1:-1], HY - arc[::-1]])
    ov = np.maximum(np.abs(ys) - (HY - RAD), 0)
    xm = HX - RAD + np.sqrt(np.maximum(RAD ** 2 - ov ** 2, 0))
    c = np.linspace(-1, 1, nx)
    X = xm[:, None] * c[None]
    Y = np.repeat(ys[:, None], nx, 1)
    i = np.arange(len(ys) * nx).reshape(len(ys), nx)
    quads = np.stack([i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]], -1).reshape(-1, 4)
    return X.ravel(), Y.ravel(), quads


def rim_path(n=1500, inset=0.13):
    """Points and outward normals along the rounded outline."""
    hx, hy, r = HX - inset, HY - inset, RAD - inset
    segs = [('l', (-hx + r, -hy), (hx - r, -hy)), ('a', (hx - r, -hy + r), -90), ('l', (hx, -hy + r), (hx, hy - r)),
            ('a', (hx - r, hy - r), 0), ('l', (hx - r, hy), (-hx + r, hy)), ('a', (-hx + r, hy - r), 90),
            ('l', (-hx, hy - r), (-hx, -hy + r)), ('a', (-hx + r, -hy + r), 180)]
    lens = [math.dist(s[1], s[2]) if s[0] == 'l' else math.pi / 2 * r for s in segs]
    tot = sum(lens)
    pts, nor, dist = [], [], []
    for q in np.linspace(0, tot, n, endpoint=False):
        acc = 0
        for s, ln in zip(segs, lens):
            if q <= acc + ln + 1e-9:
                k = (q - acc) / ln
                if s[0] == 'l':
                    a, b = np.array(s[1]), np.array(s[2])
                    e = (b - a) / np.linalg.norm(b - a)
                    pts.append(a + (b - a) * k)
                    nor.append((e[1], -e[0]))
                else:
                    an = math.radians(s[2] + 90 * k)
                    nor.append((math.cos(an), math.sin(an)))
                    pts.append(np.array(s[1]) + r * np.array(nor[-1]))
                break
            acc += ln
        dist.append(q)
    return np.array(pts), np.array(nor), np.array(dist), tot


gx, gy, quads = sheet_grid()
ng = len(gx)
top = np.c_[gx, gy, np.zeros(ng)]
bot = np.c_[gx, gy, np.full(ng, -THICK)]
rp, rn, rd, rtot = rim_path()
K = 14                                                             # points around the stitched edge
ang = np.linspace(0, 2 * math.pi, K, endpoint=False)
sq = lambda v: np.sign(v) * np.abs(v) ** .8
rim = np.concatenate([np.c_[rp + rn * (sq(math.cos(a)) * .155), np.full(len(rp), -THICK / 2 + sq(math.sin(a)) * .108)] for a in ang])
nr = len(rp)
ri = np.arange(nr * K).reshape(K, nr)
rq = np.stack([ri, np.roll(ri, -1, 1), np.roll(np.roll(ri, -1, 0), -1, 1), np.roll(ri, -1, 0)], -1).reshape(-1, 4)
FLAT = np.concatenate([top, bot, rim])


def shape(phi=165, lam0=1.55, lam1=.62, wave=None, sag=0.0):
    P, n = curl(FLAT, math.radians(phi), lam0, lam1)
    x, y = FLAT[:, 0], FLAT[:, 1]
    dz = np.zeros(len(FLAT))
    if wave is not None:
        dz += .16 * np.sin(.30 * x + .16 * y + wave) * (.35 + .65 * np.abs(x) / 12)
    if sag:
        dz -= sag * np.exp(-(((x + 1) / 6.5) ** 2 + (y / 4.2) ** 2))
    return (P + n * dz[:, None]) * S


base = shape()
mesh = bpy.data.meshes.new('Playmat')
faces = np.concatenate([quads, quads[:, ::-1] + ng, rq + 2 * ng])
mesh.from_pydata(base.tolist(), [], faces.tolist())
uv = mesh.uv_layers.new(name='UV')
flat_uv = np.c_[(FLAT[:, 0] + HX) / (2 * HX), (FLAT[:, 1] + HY) / (2 * HY)]
lv = np.empty(len(mesh.loops), int)
mesh.loops.foreach_get('vertex_index', lv)
luv = flat_uv[lv]
r0 = (len(quads) * 2) * 4                                          # rim loops: u = inches along, v = turn around
rk = np.repeat(np.arange(K), nr)
rj = np.tile(np.arange(nr), K)
step = rtot / nr
luv[r0:] = np.stack([np.stack([rj * step, rk / K], -1), np.stack([(rj + 1) * step, rk / K], -1),
                     np.stack([(rj + 1) * step, (rk + 1) / K], -1), np.stack([rj * step, (rk + 1) / K], -1)], 1).reshape(-1, 2)
uv.data.foreach_set('uv', luv.ravel())
mesh.polygons.foreach_set('material_index', np.repeat([0, 1, 2], [len(quads), len(quads), len(rq)]))
mesh.polygons.foreach_set('use_smooth', np.ones(len(faces), bool))
mesh.update()
playmat = bpy.data.objects.new('Playmat', mesh)
C_MAT.objects.link(playmat)
playmat.shape_key_add(name='Basis')
for name, kw in dict(CurlOpen=dict(phi=140, lam0=1.8, lam1=.8), CurlTight=dict(phi=178, lam0=1.35, lam1=.52),
                     WaveA=dict(wave=0.0), WaveB=dict(wave=math.pi / 2), Sag=dict(sag=.55)).items():
    kb = playmat.shape_key_add(name=name)
    kb.data.foreach_set('co', shape(**kw).ravel())
    kb.slider_min = -2
    kb.slider_max = 2


# The stitches bite into the print with little teeth: painted once as a mask.
def stitch_mask(w=2304, h=1344):
    x = (np.arange(w) + .5) / w * 24 - 12
    y = (np.arange(h) + .5) / h * 14 - 7
    X, Y = np.meshgrid(x, y)
    qx, qy = np.abs(X) - HX + RAD, np.abs(Y) - HY + RAD
    d = -(np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - RAD)
    along = np.where(qx > qy, Y, X)
    tooth = .245 + .035 * np.sign(np.sin(2 * np.pi * along / .115))
    a = np.clip((tooth - d) * 60 + .5, 0, 1)
    img = bpy.data.images.new('stitch-mask.png', w, h, is_data=True)
    img.pixels.foreach_set(np.repeat(a[..., None], 4, -1).astype(np.float32).ravel())
    img.pack()
    return img


stitch_mask()

# --- Playmat materials --------------------------------------------------------------------------------------------
GLOW = srgb('#8fd8ff')


def print_material():
    mt, nd = material('Print')
    m = nd.m
    uvn = nd.add('ShaderNodeUVMap', uv_map='UV').outputs[0]
    u, v, _ = nd.xyz(uvn)
    X = m('MULTIPLY', m('SUBTRACT', u, .5), 24.0)
    Y = m('MULTIPLY', m('SUBTRACT', v, .5), 14.0)
    blank, _ = nd.image('blank.png', uvn)
    col, glow = blank, None
    for i, art in enumerate(('dragon', 'bloom', 'grove'), 1):
        cx, cy, s = (nd.value(f'p{i}_{k}', d) for k, d in (('x', 0.0), ('y', 0.0), ('s', 1.0)))
        on, edge, gl = (nd.value(f'p{i}_{k}') for k in ('on', 'edge', 'glow'))
        lx, ly = m('DIVIDE', m('SUBTRACT', X, cx), s), m('DIVIDE', m('SUBTRACT', Y, cy), s)
        img, _ = nd.image(f'{art}.png', nd.vec(m('ADD', m('DIVIDE', lx, 24.0), .5), m('ADD', m('DIVIDE', ly, 14.0), .5)))
        d = nd.rr(lx, ly, 0.0, 0.0, 12.0, 7.0, 1.35)               # in the photo's own inches
        img = nd.mixc(m('MULTIPLY', edge, nd.inside(m('MULTIPLY', m('ADD', d, .42), -1.0), .05)), img, (.9, .9, .9, 1))
        col = nd.mixc(m('MULTIPLY', on, nd.inside(d, .04)), col, img)
        w = m('MULTIPLY', d, s)                                    # glow line: constant width on the mat
        g = m('MULTIPLY', gl, m('EXPONENT', m('MULTIPLY', m('ABSOLUTE', w), -8.0)))
        glow = g if glow is None else m('ADD', glow, g)
    wipe = nd.value('wipe', -1.0)                                  # angled wipe back to the blank mat
    wd = m('SUBTRACT', m('ADD', u, m('MULTIPLY', m('SUBTRACT', v, .5), -.22)), wipe)
    col = nd.mixc(nd.inside(wd, .002), col, blank)
    glow = m('ADD', glow, m('MULTIPLY', nd.value('wipe_glow'), m('EXPONENT', m('MULTIPLY', m('ABSOLUTE', wd), -90.0))))
    stitch, _ = nd.image('stitch-mask.png', uvn)
    thread = nd.xyz(stitch)[0]
    body = nd.mixc(thread, col, (.006, .0065, .008, 1))
    keep = m('SUBTRACT', 1.0, thread)
    emit = nd.addv(nd.scale(body, .34), nd.scale(GLOW[:3], m('MULTIPLY', m('MULTIPLY', glow, keep), 1.05)))
    noise = nd.add('ShaderNodeTexNoise', noise_dimensions='2D')
    nd.put(noise.inputs['Vector'], nd.vec(X, Y))
    noise.inputs['Scale'].default_value = 9.0
    noise.inputs['Detail'].default_value = 3.0
    bump = nd.add('ShaderNodeBump')
    bump.inputs['Strength'].default_value = .07
    bump.inputs['Distance'].default_value = .01
    nd.put(bump.inputs['Height'], noise.outputs[0])
    p = principled(nd, Base_Color=body, Roughness=.72, Emission_Color=emit, Emission_Strength=1.0, Normal=bump.outputs[0])
    p.inputs['Specular IOR Level'].default_value = .22
    nd.link(p.outputs[0], nd.out.inputs[0])
    return mt


def rubber_material():
    mt, nd = material('Rubber backing')
    m = nd.m
    u, v, _ = nd.xyz(nd.add('ShaderNodeUVMap', uv_map='UV').outputs[0])
    X, Y = m('MULTIPLY', u, 24.0), m('MULTIPLY', v, 14.0)
    c, s = math.cos(math.radians(38)), math.sin(math.radians(38))
    a = m('ADD', m('MULTIPLY', X, c), m('MULTIPLY', Y, s))
    b = m('SUBTRACT', m('MULTIPLY', Y, c), m('MULTIPLY', X, s))
    row = m('FLOOR', m('DIVIDE', b, .068))
    fa = m('SUBTRACT', m('FRACT', m('ADD', m('DIVIDE', a, .136), m('MULTIPLY', row, .37))), .5)
    fb = m('SUBTRACT', m('FRACT', m('DIVIDE', b, .068)), .5)
    knot = m('SUBTRACT', 1.0, m('ADD', m('MULTIPLY', m('MULTIPLY', fa, fa), 3.4), m('MULTIPLY', m('MULTIPLY', fb, fb), 3.6)), clamp=True)
    bump = nd.add('ShaderNodeBump')
    bump.inputs['Strength'].default_value = .85
    bump.inputs['Distance'].default_value = .0028
    nd.put(bump.inputs['Height'], knot)
    col = nd.mixc(knot, (.006, .007, .009, 1), (.046, .052, .066, 1))
    p = principled(nd, Base_Color=col, Roughness=.52, Normal=bump.outputs[0])
    p.inputs['Specular IOR Level'].default_value = .42
    nd.link(p.outputs[0], nd.out.inputs[0])
    return mt


def thread_material():
    mt, nd = material('Stitched edge')
    m = nd.m
    u, v, _ = nd.xyz(nd.add('ShaderNodeUVMap', uv_map='UV').outputs[0])
    w = m('SINE', m('MULTIPLY', m('ADD', m('DIVIDE', u, .1), m('MULTIPLY', v, 1.0)), 2 * math.pi))
    h = m('MULTIPLY', m('ADD', w, 1.0), .5)
    bump = nd.add('ShaderNodeBump')
    bump.inputs['Strength'].default_value = .8
    bump.inputs['Distance'].default_value = .004
    nd.put(bump.inputs['Height'], h)
    col = nd.mixc(h, (.004, .004, .005, 1), (.022, .023, .027, 1))
    p = principled(nd, Base_Color=col, Roughness=.55, Normal=bump.outputs[0])
    p.inputs['Specular IOR Level'].default_value = .35
    nd.link(p.outputs[0], nd.out.inputs[0])
    return mt


M_PRINT = print_material()
for mt in (M_PRINT, rubber_material(), thread_material()):
    mesh.materials.append(mt)

# --- Playmat motion -----------------------------------------------------------------------------------------------
_x = Vector((.8891, -.1293, .4391)).normalized()
_y = Vector((.3559, .7985, -.4856))
_y = (_y - _x * _y.dot(_x)).normalized()
_z = _x.cross(_y)
POSE_R = CAM_R @ Matrix((_x, _y, _z)).transposed()
POSE_T = CAM @ (Vector((-.267, 1.308, -58.319)) * S)


def impact(t):
    return sum(spring(t - a) for a in LAND)


def mat_matrix(t):
    k = impact(t)
    lift = .30 * loop(t, 2, .1) - .52 * k
    rx = .55 * loop(t, 2, .3) - 1.1 * k
    ry = .55 * loop(t, 1, .55) + .35 * k
    rz = .40 * loop(t, 1, .2)
    r = POSE_R @ Euler([math.radians(a) for a in (rx, ry, rz)]).to_matrix()
    return Matrix.Translation(POSE_T + Vector((0, 0, lift * S))) @ r.to_4x4()


playmat.rotation_mode = 'QUATERNION'
bake(playmat, 'location', lambda t: mat_matrix(t).to_translation())
bake(playmat, 'rotation_quaternion', lambda t: mat_matrix(t).to_quaternion())
KEYS = mesh.shape_keys
flap = lambda t: .32 + .30 * loop(t, 2, .62) + 1.15 * sum(spring(t - a - .03, 1.7, 3.6) for a in LAND)
bake(KEYS, 'key_blocks["CurlOpen"].value', lambda t: max(flap(t), 0))
bake(KEYS, 'key_blocks["CurlTight"].value', lambda t: max(-flap(t), 0))
bake(KEYS, 'key_blocks["WaveA"].value', lambda t: .5 * loop(t, 2, 0))
bake(KEYS, 'key_blocks["WaveB"].value', lambda t: .5 * loop(t, 2, .25))
bake(KEYS, 'key_blocks["Sag"].value', lambda t: sum(max(spring(t - a, 2.1, 5.5), -.3) for a in LAND))

# The photo touches down left of centre, clear of the flap, then grows until it covers the mat.
SPOT, S0 = Vector((-1.35, .1)), .37
pt = M_PRINT.node_tree


def node_bake(tree, name, fn, constant=False):
    bake(tree, f'nodes["{name}"].outputs[0].default_value', fn, constant)


for i in range(3):
    grow = lambda t, i=i: io3(ramp(t, LAND[i] + .03, FULL[i])) ** .9
    node_bake(pt, f'p{i + 1}_x', lambda t, g=grow: SPOT.x * (1 - g(t)))
    node_bake(pt, f'p{i + 1}_y', lambda t, g=grow: SPOT.y * (1 - g(t)))
    node_bake(pt, f'p{i + 1}_s', lambda t, g=grow: mix(S0, 1.012, g(t)))
    node_bake(pt, f'p{i + 1}_on', lambda t, i=i: float(t >= LAND[i] - 1e-6), True)
    node_bake(pt, f'p{i + 1}_edge', lambda t, i=i: 1 - ramp(t, LAND[i] + .08, LAND[i] + .34))
    node_bake(pt, f'p{i + 1}_glow', lambda t, i=i: smooth(ramp(t, LAND[i] - .02, LAND[i] + .12)) * (1 - smooth(ramp(t, FULL[i] - .10, FULL[i] + .16))))
node_bake(pt, 'wipe', lambda t: mix(-.2, 1.2, io3(ramp(t, T['reset'], T['reset'] + .78))))
node_bake(pt, 'wipe_glow', lambda t: 1.0 if T['reset'] < t < T['reset'] + .78 else 0.0)


# --- Set: stone floor and back wall -------------------------------------------------------------------------------
def plane(name, sx, sy, matrix, mat, coll):
    me = bpy.data.meshes.new(name)
    me.from_pydata([(-sx / 2, -sy / 2, 0), (sx / 2, -sy / 2, 0), (sx / 2, sy / 2, 0), (-sx / 2, sy / 2, 0)], [], [(0, 1, 2, 3)])
    me.uv_layers.new(name='UV')
    ob = bpy.data.objects.new(name, me)
    ob.matrix_world = matrix
    me.materials.append(mat)
    coll.objects.link(ob)
    return ob


# The set fades into the page behind it: the hero's own background on desktop, its flat navy on phones.
OVAL = {'desktop': (900, 545, 1010, 610, .34), 'mobile': (900, 560, 1010, 760, .34)}[LAYOUT]   # centre, radii, solid part


def backdrop_image():
    img = bpy.data.images.load(os.path.join(TEX, 'backdrop.png'))
    w, h = img.size
    a = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(a)
    a = a.reshape(h, w, 4)
    if LAYOUT == 'mobile':
        a[..., :3] = [int(c, 16) / 255 for c in ('08', '0d', '18')]
    k = np.exp(-(np.arange(-9, 10) / 3.5) ** 2 / 2)
    k /= k.sum()
    for ax in (0, 1):                                               # smooths away the 8-bit steps
        pad = np.pad(a, [(9, 9) if i == ax else (0, 0) for i in range(3)], mode='edge')
        a = np.apply_along_axis(lambda v: np.convolve(v, k, 'valid'), ax, pad)
    soft = bpy.data.images.new('Page backdrop', w, h, float_buffer=True)
    soft.colorspace_settings.name = 'Linear Rec.709'
    rgb = a[..., :3]
    a[..., :3] = np.where(rgb <= .04045, rgb / 12.92, ((rgb + .055) / 1.055) ** 2.4)
    soft.pixels.foreach_set(a.astype(np.float32).ravel())
    soft.pack()
    bpy.data.images.remove(img)
    return soft


BACKDROP = backdrop_image()


def melt(nd, shader, haze, extra=None):
    """Lit surface in the middle of the frame, the page's background towards its edges and along the horizon."""
    m = nd.m
    win = nd.add('ShaderNodeTexCoord').outputs['Window']
    wx, wy, _ = nd.xyz(win)
    px, py = m('MULTIPLY', wx, 1800.0), m('MULTIPLY', m('SUBTRACT', 1.0, wy), float(L['h']))
    dx, dy = m('DIVIDE', m('SUBTRACT', px, OVAL[0]), OVAL[2]), m('DIVIDE', m('SUBTRACT', py, OVAL[1]), OVAL[3])
    r = m('SQRT', m('ADD', m('MULTIPLY', dx, dx), m('MULTIPLY', dy, dy)))
    u = m('DIVIDE', m('SUBTRACT', 1.0, r), 1 - OVAL[4], clamp=True)
    f = m('MULTIPLY', m('MULTIPLY', m('MULTIPLY', u, u), m('SUBTRACT', 3.0, m('MULTIPLY', u, 2.0))), m('SUBTRACT', 1.0, haze))
    n = nd.add('ShaderNodeTexImage', image=BACKDROP, extension='EXTEND', interpolation='Cubic')
    nd.put(n.inputs[0], win)
    e = nd.add('ShaderNodeEmission')
    nd.put(e.inputs[0], n.outputs[0])
    mx = nd.add('ShaderNodeMixShader')
    nd.put(mx.inputs[0], f)
    nd.link(e.outputs[0], mx.inputs[1])
    nd.link(shader, mx.inputs[2])
    out = mx.outputs[0]
    if extra:
        x, y, w, h, col, power = extra
        gx_, gy_ = m('DIVIDE', m('SUBTRACT', px, x), w), m('DIVIDE', m('SUBTRACT', py, y), h)
        g = m('EXPONENT', m('MULTIPLY', m('ADD', m('MULTIPLY', gx_, gx_), m('MULTIPLY', gy_, gy_)), -1.0))
        e2 = nd.add('ShaderNodeEmission')
        nd.put(e2.inputs[0], col)
        nd.put(e2.inputs[1], m('MULTIPLY', g, power))
        ad = nd.add('ShaderNodeAddShader')
        nd.link(out, ad.inputs[0])
        nd.link(e2.outputs[0], ad.inputs[1])
        out = ad.outputs[0]
    nd.link(out, nd.out.inputs[0])


def stone_material():
    mt, nd = material('Stone floor')
    m = nd.m
    co = nd.add('ShaderNodeTexCoord').outputs['Object']

    def noise(scale, detail=6.0, rough=.55, vec=co, dist=0.0):
        n = nd.add('ShaderNodeTexNoise')
        nd.put(n.inputs['Vector'], vec)
        for k, v in (('Scale', scale), ('Detail', detail), ('Roughness', rough), ('Distortion', dist)):
            n.inputs[k].default_value = v
        return n.outputs[0]

    big, mid, fine = noise(1.1), noise(5.5, 8, .62, dist=.4), noise(34, 5, .6)
    wn = nd.add('ShaderNodeTexNoise')
    nd.put(wn.inputs['Vector'], co)
    wn.inputs['Scale'].default_value, wn.inputs['Detail'].default_value = 2.6, 6.0
    crack = nd.add('ShaderNodeTexVoronoi', feature='DISTANCE_TO_EDGE')
    nd.put(crack.inputs['Vector'], nd.addv(co, nd.scale(wn.outputs[1], .85)))
    crack.inputs['Scale'].default_value = .5
    line = m('SUBTRACT', 1.0, m('DIVIDE', crack.outputs[0], .0045), clamp=True)
    line = m('MULTIPLY', line, m('MULTIPLY', m('SUBTRACT', big, .47), 7.0, clamp=True))
    tone = m('ADD', m('MULTIPLY', big, .6), m('MULTIPLY', mid, .55))
    col = nd.mixc(m('SUBTRACT', tone, .12, clamp=True), (.010, .011, .013, 1), (.105, .108, .115, 1))
    col = nd.mixc(m('MULTIPLY', line, .75), col, (.002, .002, .003, 1))
    height = m('ADD', m('ADD', m('MULTIPLY', mid, .75), m('MULTIPLY', fine, .24)), m('MULTIPLY', line, -.35))
    bump = nd.add('ShaderNodeBump')
    bump.inputs['Strength'].default_value = .62
    bump.inputs['Distance'].default_value = .05
    nd.put(bump.inputs['Height'], height)
    p = principled(nd, Base_Color=col, Roughness=m('ADD', .40, m('MULTIPLY', mid, .28)), Normal=bump.outputs[0])
    far = nd.xyz(nd.add('ShaderNodeNewGeometry').outputs['Position'])[1]
    haze = m('MULTIPLY', m('DIVIDE', m('SUBTRACT', far, 7.6), 2.7, clamp=True), .92)
    k = L['ui']
    under = (900, L['btn_y'] + 44 * k, 330 * k ** .5, 62 * k ** .5, nd.scale(srgb('#2f6dff')[:3], m('ADD', .25, tone)), nd.value('button glow'))
    melt(nd, p.outputs[0], haze, under)
    return mt


def wall_material():
    mt, nd = material('Back wall')
    m = nd.m
    co = nd.add('ShaderNodeTexCoord').outputs['Object']
    vals = []
    for sc, de, di in ((.38, 7, .9), (1.7, 8, .3)):
        n = nd.add('ShaderNodeTexNoise')
        nd.put(n.inputs['Vector'], co)
        for k, v in (('Scale', sc), ('Detail', de), ('Roughness', .6), ('Distortion', di)):
            n.inputs[k].default_value = v
        vals.append(n.outputs[0])
    f = m('MULTIPLY', m('SUBTRACT', m('ADD', m('MULTIPLY', vals[0], .8), m('MULTIPLY', vals[1], .25)), .37), 2.7, clamp=True)
    p = principled(nd, Base_Color=nd.mixc(f, (.012, .013, .015, 1), (.23, .23, .235, 1)), Roughness=.9)
    up = nd.xyz(nd.add('ShaderNodeNewGeometry').outputs['Position'])[2]
    melt(nd, p.outputs[0], m('MULTIPLY', m('SUBTRACT', 1.0, m('DIVIDE', up, 1.7, clamp=True)), .92))
    return mt


M_STONE = stone_material()
plane('Stone floor', 26, 26, Matrix.Translation((0, 5, 0)), M_STONE, C_SET)
WALL_Y = 10.5
plane('Back wall', 26, 14, Matrix.Translation((0, WALL_Y, 5)) @ Matrix.Rotation(math.pi / 2, 4, 'X'), wall_material(), C_SET)

# --- Lights -------------------------------------------------------------------------------------------------------
THEMES = {   # wall wash, back light on the floor and the mat's right edge
    'blank': ('#3f86c4', '#5aa2ea'), 'dragon': ('#2f8fd8', '#46a8f4'),
    'bloom': ('#b8508f', '#f06cb4'), 'grove': ('#1f9f8a', '#42d8ae'),
}
ORDER = ['blank', 'dragon', 'bloom', 'grove', 'blank']


def theme(t, k):
    c = Vector(srgb(THEMES['blank'][k])[:3])
    for name, a in zip(ORDER[1:], [LAND[0], LAND[1], LAND[2], T['reset'] + .1]):
        c = c.lerp(Vector(srgb(THEMES[name][k])[:3]), smooth(ramp(t, a, a + .75)))
    return c


def look(loc, target):
    return (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_matrix().to_4x4()


def light(name, kind, loc, target, power, color='#ffffff', size=(1, 1), linked=None, blocker=None, **kw):
    d = bpy.data.lights.new(name, kind)
    d.energy = power
    d.color = srgb(color)[:3]
    if kind == 'AREA':
        d.shape, d.size, d.size_y = 'RECTANGLE', size[0], size[1]
    for k, v in kw.items():
        setattr(d, k, v)
    o = bpy.data.objects.new(name, d)
    o.matrix_world = Matrix.Translation(loc) @ look(loc, target)
    C_LIGHT.objects.link(o)
    if linked:
        o.light_linking.receiver_collection = linked
    return o


LIT = bpy.data.collections.new('Lit by key')                        # the print and the photos share one key light
for o in (playmat,):
    LIT.objects.link(o)
centre = POSE_T
key_pos = centre + (CAM_R @ Vector((-2.0, 3.1, 3.4)))
light('Key (print)', 'AREA', key_pos, centre, 132, '#fffaf4', (3.4, 2.4), linked=LIT)
light('Warm pool', 'SPOT', (-2.5, 7.2, 1.0), (-1.0, 6.25, 0), 120, '#ff8f38', spot_size=math.radians(76), spot_blend=1.0, shadow_soft_size=.25)
wall = light('Wall wash', 'AREA', (.9, 8.1, 2.9), (.7, WALL_Y, 2.35), 150, size=(1.9, .7))
back = light('Back light', 'AREA', (3.5, 7.7, 2.7), (1.0, 5.8, .1), 120, size=(1.3, .8), spread=math.radians(110))
light('Fill', 'AREA', (-.8, 1.4, 3.4), (0, 5.2, .2), 9, '#9db8e8', (4, 2))
light('Floor light', 'AREA', (-.2, 7.2, 4.4), (.1, 6.7, 0), 46, '#a9bcdc', (.9, .7), linked=C_SET, spread=math.radians(62))
bake(wall.data, 'color', lambda t: theme(t, 0))
bake(back.data, 'color', lambda t: theme(t, 1))
world = bpy.data.worlds.new('World')
world.use_nodes = True
world.node_tree.nodes['Background'].inputs[0].default_value = (.012, .02, .045, 1)
world.node_tree.nodes['Background'].inputs[1].default_value = .22
scene.world = world

# --- Interface ----------------------------------------------------------------------------------------------------
UI_DEPTH = L['depth']
PX = UI_DEPTH / F_PX * S                                           # Blender units per layout pixel at that depth
ui = bpy.data.objects.new('Interface', None)
ui.matrix_world = CAM @ Matrix.Translation((0, 0, -UI_DEPTH * S)) @ Matrix.Scale(PX, 4)
C_UI.objects.link(ui)
UI_W = ui.matrix_world.copy()
K_UI = L['ui']


def at(px, py):
    """Layout pixel -> interface coordinates."""
    return Vector((px - 900, 604 - py, 0))


def rr_points(w, h, r, k=10):
    pts = []
    for cx, cy, a0 in ((w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90), (-w / 2 + r, -h / 2 + r, 180), (w / 2 - r, -h / 2 + r, 270)):
        for i in range(k + 1):
            a = math.radians(a0 + 90 * i / k)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def slab(name, pts, depth, bevel, mat, parent=ui, offset=0.0, coll=C_UI):
    """An extruded, softly bevelled outline; its front face sits at z = 0."""
    cu = bpy.data.curves.new(name, 'CURVE')
    cu.dimensions, cu.fill_mode = '2D', 'BOTH'
    cu.extrude, cu.bevel_depth, cu.bevel_resolution, cu.offset = depth / 2 - bevel, bevel, 4, offset - bevel
    sp = cu.splines.new('POLY')
    sp.points.add(len(pts) - 1)
    for p, q in zip(sp.points, pts):
        p.co = (q[0], q[1], 0, 1)
    sp.use_cyclic_u = True
    tmp = bpy.data.objects.new(name, cu)
    me = bpy.data.meshes.new_from_object(tmp)
    bpy.data.objects.remove(tmp)
    bpy.data.curves.remove(cu)
    me.name = name
    me.transform(Matrix.Translation((0, 0, -depth / 2)))
    me.materials.clear()
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    if parent:
        ob.parent = parent
    return ob


def quad(name, w, h, mat, parent, z=.6, coll=C_UI):
    me = bpy.data.meshes.new(name)
    me.from_pydata([(-w / 2, -h / 2, 0), (w / 2, -h / 2, 0), (w / 2, h / 2, 0), (-w / 2, h / 2, 0)], [], [(0, 1, 2, 3)])
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    ob.location.z = z
    ob.parent = parent
    ob.visible_shadow = False
    coll.objects.link(ob)
    return ob


def visible(ob, fn):
    bake(ob, 'hide_render', lambda t: float(not fn(t)), True)
    bake(ob, 'hide_viewport', lambda t: float(not fn(t)), True)


def overlay(nd, color, alpha, strength=1.0):
    """Unlit paint with transparency."""
    e = nd.add('ShaderNodeEmission')
    nd.put(e.inputs[0], color)
    nd.put(e.inputs[1], strength)
    tr = nd.add('ShaderNodeBsdfTransparent')
    mx = nd.add('ShaderNodeMixShader')
    nd.put(mx.inputs[0], alpha)
    nd.link(tr.outputs[0], mx.inputs[1])
    nd.link(e.outputs[0], mx.inputs[2])
    nd.link(mx.outputs[0], nd.out.inputs[0])


# Upload button
BTN_W, BTN_H = 452, 116
mt_btn, nd = material('Button')
hot = nd.value('hot')
blue = nd.mixc(hot, srgb('#2563eb'), srgb('#3b7bff'))
p = principled(nd, Base_Color=blue, Roughness=.34, Emission_Color=blue, Emission_Strength=nd.m('ADD', .72, nd.m('MULTIPLY', hot, .22)))
p.inputs['Coat Weight'].default_value = .35
nd.link(p.outputs[0], nd.out.inputs[0])
button = slab('Upload button', rr_points(BTN_W, BTN_H, 24), 30, 5, mt_btn)
mt_lab, nd = material('Button label')
co = nd.add('ShaderNodeTexCoord').outputs['Object']
x, y, _ = nd.xyz(co)
c_, a_ = nd.image('button.png', nd.vec(nd.m('ADD', nd.m('DIVIDE', x, BTN_W), .5), nd.m('ADD', nd.m('DIVIDE', y, BTN_H), .5)), 'CLIP')
overlay(nd, (1, 1, 1, 1), a_, 1.0)
quad('Button label', BTN_W, BTN_H, mt_lab, button, .7)

b0, b1 = T['button_out']
b2 = T['reset'] + .62


def btn_scale(t):
    if t < b0:
        dip = ramp(t, *T['press']) - ramp(t, T['press'][1], T['release'])
        return 1 + .018 * smooth(ramp(t, T['hover'], T['hover'] + .16)) - .055 * smooth(clamp(dip))
    if t < b2:
        return max(1.018 * (1 - in_back(ramp(t, b0, b1), 2.2)), 0)
    return max(out_back(ramp(t, b2, b2 + .46), 1.5), 0)


hover = lambda t: smooth(ramp(t, T['hover'], T['hover'] + .16)) * (1 - ramp(t, b1, b1 + .05))
press = lambda t: smooth(clamp(ramp(t, *T['press']) - ramp(t, T['press'][1], T['release'])))
btn_at = at(900, L['btn_y'])
bake(button, 'location', lambda t: (btn_at.x, btn_at.y, 10 * hover(t) - 24 * press(t) + 2.2 * loop(t, 4)))
bake(button, 'scale', lambda t: (max(btn_scale(t), 1e-3) * K_UI,) * 3)
visible(button, lambda t: t < b1 or t > b2)
visible(bpy.data.objects['Button label'], lambda t: t < b1 or t > b2)
node_bake(mt_btn.node_tree, 'hot', lambda t: hover(t) - .35 * press(t))

# The blue the button throws on the stone
node_bake(M_STONE.node_tree, 'button glow', lambda t: .30 / K_UI ** .5 * clamp(btn_scale(t)) * (1 + .5 * hover(t)))

# Click ripple
mt_rip, nd = material('Click ripple')
x, y, _ = nd.xyz(nd.add('ShaderNodeTexCoord').outputs['Object'])
r_, a_ = nd.value('r', 1.0), nd.value('a')
dist = nd.m('SQRT', nd.m('ADD', nd.m('MULTIPLY', x, x), nd.m('MULTIPLY', y, y)))
ring = nd.m('EXPONENT', nd.m('MULTIPLY', nd.m('ABSOLUTE', nd.m('SUBTRACT', dist, r_)), -.22))
overlay(nd, srgb('#cfe8ff'), nd.m('MULTIPLY', ring, a_, clamp=True), 1.5)
ripple = quad('Click ripple', 420, 420, mt_rip, ui)
CLICK = Vector((900 + 118 * K_UI, L['btn_y'] + 26 * K_UI))
ripple.location = at(*CLICK) + Vector((0, 0, 26))
ripple.scale = (K_UI,) * 3
t0 = T['press'][1]
node_bake(mt_rip.node_tree, 'r', lambda t: 6 + 84 * out3(ramp(t, t0, t0 + .5)))
node_bake(mt_rip.node_tree, 'a', lambda t: .95 * (1 - ramp(t, t0, t0 + .5)) ** 1.3 if t >= t0 else 0.0)
visible(ripple, lambda t: t0 - .02 <= t <= t0 + .62)

# Photo cards
CW, CH, GAP = 250, 250 * 14 / 24, 34
ARTS = ['dragon', 'bloom', 'grove']
SLOTS = [at(900 + (i - 1) * (CW + GAP) * (1 if K_UI == 1 else .0) + (0 if K_UI == 1 else (i - 1) * (CW * K_UI + 40)), L['ui_y']) for i in range(3)]


def photo_material(name, art, dimmable):
    mt, nd = material(name)
    m = nd.m
    x, y, z = nd.xyz(nd.add('ShaderNodeTexCoord').outputs['Object'])
    img, _ = nd.image(f'{art}.png', nd.vec(m('ADD', m('DIVIDE', x, CW), .5), m('ADD', m('DIVIDE', y, CH), .5)))
    if dimmable:
        dim, sat = nd.value('dim', 1.0), nd.value('sat', 1.0)
        hsv = nd.add('ShaderNodeHueSaturation')
        nd.put(hsv.inputs['Color'], img)
        nd.put(hsv.inputs['Saturation'], sat)
        img = nd.scale(hsv.outputs[0], dim)
    d = nd.rr(x, y, 0.0, 0.0, CW / 2, CH / 2, 15.0)
    edge = nd.inside(m('MULTIPLY', m('ADD', d, 4.4), -1.0), 1.0)
    front = m('GREATER_THAN', z, -1.5)
    col = nd.mixc(m('MAXIMUM', edge, m('SUBTRACT', 1.0, front)), img, (.9, .9, .9, 1))
    p = principled(nd, Base_Color=nd.scale(col, .66) if dimmable else col, Roughness=.5, Emission_Color=col, Emission_Strength=.62 if dimmable else m('ADD', .34, nd.value('gain')))
    p.inputs['Specular IOR Level'].default_value = .25
    nd.link(p.outputs[0], nd.out.inputs[0])
    return mt


def status_material(i):
    """Progress bar, percentage and selection ring, drawn over one card (pixels, origin at the card's centre)."""
    mt, nd = material(f'Upload status {i + 1}')
    m = nd.m
    x, y, _ = nd.xyz(nd.add('ShaderNodeTexCoord').outputs['Object'])
    prog, bar, num, ring = nd.value('progress'), nd.value('bar'), nd.value('number'), nd.value('ring')
    n = nd.value('percent')
    by, bw = -CH / 2 - 22, CW / 2 - 2
    track = nd.inside(nd.rr(x, y, 0.0, by, bw, 6.0, 6.0), 1.0)
    fw = m('MAXIMUM', m('MULTIPLY', prog, bw), 6.0)
    fill = nd.inside(nd.rr(x, y, m('ADD', -bw, fw), by, fw, 6.0, 6.0), 1.0)
    tw, th = 156.0, 78.0
    col_i, row_i = m('MODULO', n, 10.0), m('FLOOR', m('DIVIDE', m('ADD', n, .01), 10.0))
    tu = m('ADD', m('DIVIDE', x, tw), .5)
    tv = m('ADD', m('DIVIDE', y, th), .5)
    inb = m('MULTIPLY', m('LESS_THAN', m('ABSOLUTE', x), tw / 2 - 2), m('LESS_THAN', m('ABSOLUTE', y), th / 2 - 2))
    _, digit = nd.image('pct.png', nd.vec(m('DIVIDE', m('ADD', col_i, tu), 10.0), m('SUBTRACT', 1.0, m('DIVIDE', m('ADD', row_i, m('SUBTRACT', 1.0, tv)), 11.0))), 'CLIP')
    digit = m('MULTIPLY', m('MULTIPLY', digit, inb), num)
    sel = nd.inside(m('SUBTRACT', m('ABSOLUTE', m('SUBTRACT', nd.rr(x, y, 0.0, 0.0, CW / 2, CH / 2, 15.0), 9.5)), 2.9), 1.0)
    sel = m('MULTIPLY', sel, ring)
    col = nd.mixc(fill, (.75, .85, 1, 1), nd.mixc(m('ADD', m('DIVIDE', x, CW), .5), srgb('#2f7bff'), srgb('#7fd2ff')))
    col = nd.mixc(digit, col, (1, 1, 1, 1))
    col = nd.mixc(sel, col, srgb('#70c5ff'))
    alpha = m('MAXIMUM', m('MAXIMUM', digit, sel), m('MULTIPLY', bar, m('MAXIMUM', m('MULTIPLY', track, .26), fill)))
    overlay(nd, col, alpha, 1.0)
    return mt


def progress(i, t):
    """Uneven, like a real connection: quick start, a stall, then the rest."""
    a, b = T['upload'] + .05 * i, T['done'][i]
    u = ramp(t, a, b)
    k = (.34, .58, .46)[i]
    h = (.52, .40, .62)[i]
    return h * smooth(clamp(u / k)) if u < k else mix(h, 1, smooth((u - k) / (1 - k)) ** 1.15)


c0, stag = T['cards']
RESET = T['reset']
ACTIVE = [(T['lift'][0], T['lift'][1]), (T['lift'][1], T['lift'][2]), (T['lift'][2], RESET)]
mt_check, nd = material('Check badge')
p = principled(nd, Base_Color=srgb('#16a34a'), Roughness=.35, Emission_Color=srgb('#22c55e'), Emission_Strength=.75)
nd.link(p.outputs[0], nd.out.inputs[0])
mt_white, nd = material('White')
p = principled(nd, Base_Color=(.92, .92, .92, 1), Roughness=.4, Emission_Color=(1, 1, 1, 1), Emission_Strength=.55)
nd.link(p.outputs[0], nd.out.inputs[0])

for i, art in enumerate(ARTS):
    mtp = photo_material(f'Photo {i + 1}', art, True)
    card = slab(f'Photo {i + 1}', rr_points(CW, CH, 15), 9, 1.6, mtp)
    st = quad(f'Status {i + 1}', CW + 60, CH + 110, status_material(i), card, 1.6)
    badge = slab(f'Check {i + 1}', rr_points(44, 44, 21.9, 14), 9, 2, mt_check, parent=card)
    tick = slab(f'Tick {i + 1}', [(-10.5, .5), (-7.3, 3.7), (-2.9, -.7), (7.4, 9.6), (10.6, 6.4), (-2.9, -7.2)], 3, .7, mt_white, parent=badge)
    tick.location = (0, -1.2, 2.4)
    a = c0 + stag * i
    z = RESET + .10 + .06 * (2 - i)

    def pop(t, a=a, z=z):
        return out_back(ramp(t, a, a + .52), 1.9) if t < z else 1 - in_back(ramp(t, z, z + .36), 1.4)

    def place(t, i=i, a=a, z=z):
        k = out_back(ramp(t, a, a + .56), 1.25) if t < z else 1 - in2(ramp(t, z, z + .36))
        p = btn_at.lerp(SLOTS[i], k)
        up = 26 * K_UI * math.sin(math.pi * ramp(t, a, a + .5))
        nudge = -10 * K_UI * math.sin(math.pi * ramp(t, T['lift'][i] - .1, T['lift'][i] + .24))
        return (p.x, p.y + up + 2.4 * loop(t, 4, .12 * i) + nudge, 2 + 1.5 * i)

    bake(card, 'location', place)
    bake(card, 'scale', lambda t, f=pop: (max(f(t), 1e-3) * K_UI,) * 3)
    bake(card, 'rotation_euler', lambda t, i=i, a=a: (0, 0, math.radians((-14, 6, 15)[i]) * (1 - out_back(ramp(t, a, a + .6), 2.2))))
    on = lambda t, a=a, z=z: a < t < z + .36
    for o in (card, st):
        visible(o, on)
    show = lambda t, i=i: t > T['done'][i] - .01 and t < z + .36
    for o in (badge, tick):
        visible(o, show)
    badge.location = (CW / 2 - 10, CH / 2 - 8, 6)
    bake(badge, 'scale', lambda t, i=i: (max(out_back(ramp(t, T['done'][i], T['done'][i] + .36), 2.6), 1e-3),) * 3)
    tr = mtp.node_tree
    seen = lambda t, i=i: smooth(ramp(t, T['done'][i] - .02, T['done'][i] + .22))
    act = lambda t, i=i: smooth(ramp(t, ACTIVE[i][0] - .12, ACTIVE[i][0] + .1)) * (1 - smooth(ramp(t, ACTIVE[i][1] - .12, ACTIVE[i][1] + .1)))
    node_bake(tr, 'dim', lambda t, s=seen, i=i: mix(mix(.26, .42, progress(i, t)), 1.0, s(t)))
    node_bake(tr, 'sat', lambda t, s=seen: mix(.45, 1.0, s(t)))
    tr = st.data.materials[0].node_tree
    node_bake(tr, 'progress', lambda t, i=i: progress(i, t))
    node_bake(tr, 'percent', lambda t, i=i: float(round(100 * progress(i, t))), True)
    node_bake(tr, 'bar', lambda t, i=i: smooth(ramp(t, T['upload'] - .12, T['upload'] + .1)) * (1 - smooth(ramp(t, T['done'][i] + .12, T['done'][i] + .4))))
    node_bake(tr, 'number', lambda t, i=i: smooth(ramp(t, T['upload'] - .1, T['upload'] + .1)) * (1 - smooth(ramp(t, T['done'][i], T['done'][i] + .14))))
    node_bake(tr, 'ring', act)

    # The copy that leaves the tray and lands on the mat
    mtf = photo_material(f'Flying photo {i + 1}', art, False)
    fly = slab(f'Flying photo {i + 1}', rr_points(CW, CH, 15), 7, 1.4, mtf, parent=None)
    LIT.objects.link(fly)
    fly.rotation_mode = 'QUATERNION'
    t0_, t1_ = T['lift'][i], LAND[i]
    A = UI_W @ Matrix.Translation(Vector(place(t0_)) + Vector((0, 0, 12))) @ Matrix.Scale(K_UI, 4)
    k_end = S0 * 24 * S / CW
    B = mat_matrix(t1_) @ Matrix.Translation(Vector((SPOT.x, SPOT.y, .10)) * S) @ Matrix.Scale(k_end, 4)
    pa, qa, sa = A.decompose()
    pb, qb, sb = B.decompose()
    nb = (B.to_3x3() @ Vector((0, 0, 1))).normalized()
    c1 = pa + CAM_R @ Vector((0.02 * (i - 1), .30, .16))
    c2 = pb + nb * .62 + CAM_R @ Vector((0, .10, 0))

    def path(t, P=(pa, c1, c2, pb), Q=(qa, qb), Z=(sa.x, sb.x), w=(t0_, t1_), i=i):
        r = ramp(t, *w)
        u = io3(r) * .82 + smooth(r) * .18
        v = 1 - u
        pos = P[0] * v ** 3 + P[1] * 3 * v * v * u + P[2] * 3 * v * u * u + P[3] * u ** 3
        q = Q[0].slerp(Q[1], smooth(u))
        swing = math.sin(math.pi * u)
        q = q @ Euler((math.radians(-13) * swing, math.radians((9, 0, -9)[i]) * swing, math.radians((-4, 3, 5)[i]) * swing)).to_quaternion()
        s = Z[0] * (Z[1] / Z[0]) ** (u ** 1.05)
        # Stay in front of the tray until the copy has cleared its own card: same place on screen, only nearer.
        c, c_a = CAM_INV @ pos, CAM_INV @ P[0]
        rise = (c.y / -c.z - c_a.y / -c_a.z) * F_PX / (CH * K_UI)
        front = UI_DEPTH * S - PX * (12 + 48 * K_UI * smooth(ramp(u, 0, .05)))
        near = mix(min(-c.z, front), -c.z, smooth(ramp(rise, 1.0, 1.55))) / -c.z
        return CAM @ (c * near), q, s * near

    bake(fly, 'location', lambda t, f=path: f(t)[0])
    bake(fly, 'rotation_quaternion', lambda t, f=path: f(t)[1])
    bake(fly, 'scale', lambda t, f=path: (f(t)[2],) * 3)
    node_bake(mtf.node_tree, 'gain', lambda t, w=(t0_, t1_): .215 * (1 - smooth(ramp(t, mix(*w, .3), mix(*w, .85)))))   # as bright as the tray, then as the mat
    visible(fly, lambda t, w=(t0_, t1_): w[0] - 1e-6 <= t < w[1] - 1e-6)

# Cursor
ARROW = [(0, 0), (0, -17.2), (4.05, -13.35), (6.75, -19.6), (9.5, -18.4), (6.85, -12.3), (12.4, -12.3)]
ARROW = [(x * 4.7, y * 4.7) for x, y in ARROW]
cursor = slab('Cursor', ARROW, 9, 2.0, mt_white, offset=1.0)
mt_dark, nd = material('Cursor outline')
p = principled(nd, Base_Color=(.004, .005, .009, 1), Roughness=.5)
nd.link(p.outputs[0], nd.out.inputs[0])
rimc = slab('Cursor outline', ARROW, 9, 2.0, mt_dark, parent=cursor, offset=6.0)
rimc.location.z = -2.6
P0, P1, P2 = Vector((1620, L['h'] + 54)), CLICK, Vector((1480, L['h'] + 90))


def cur(t):
    if t < T['cursor_out'][0]:
        u = 1 - (1 - ramp(t, *T['cursor_in'])) ** 2.6                # quick start, careful arrival
        c = Vector((1480, P1.y - 84 * K_UI))
        p = P0 * (1 - u) ** 2 + c * 2 * u * (1 - u) + P1 * u * u
    else:
        u = in2(ramp(t, *T['cursor_out']))
        c = Vector((P1.x + 120, P1.y - 20))
        p = P1 * (1 - u) ** 2 + c * 2 * u * (1 - u) + P2 * u * u
    return p


cur_k = min(K_UI, 1.6)
bake(cursor, 'location', lambda t: (*at(*cur(t)).xy, 46 - 20 * press(t)))
bake(cursor, 'scale', lambda t: ((1 - .1 * press(t)) * cur_k,) * 3)
bake(cursor, 'rotation_euler', lambda t: (0, 0, math.radians(-7) * math.sin(math.pi * ramp(t, *T['cursor_in'])) + math.radians(4) * press(t)))
for o in (cursor, rimc):
    visible(o, lambda t: T['cursor_in'][0] < t < T['cursor_out'][1])

# A soft front light so the interface reads as solid objects
UIL = bpy.data.collections.new('Lit by interface light')
for o in C_UI.objects:
    if o.type == 'MESH' and not o.name.startswith('Flying'):
        UIL.objects.link(o)
lp = UI_W @ Vector((-420, 760, 900))
light('Interface light', 'AREA', lp, UI_W @ at(900, 1060), 7.5, '#f2f6ff', (1.0, .5), linked=UIL)

# --- Particles ----------------------------------------------------------------------------------------------------
random.seed(11)


def emissive(name, color, strength):
    mt, nd = material(name)
    e = nd.add('ShaderNodeEmission')
    e.inputs[0].default_value = srgb(color)
    e.inputs[1].default_value = strength
    nd.link(e.outputs[0], nd.out.inputs[0])
    return mt


def ball(name, mat):
    me = bpy.data.meshes.new(name)
    import bmesh
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    return me


def petal_mesh():
    n, m_ = 9, 5
    vs, fs = [], []
    for i in range(n):
        u = i / (n - 1)
        w = math.sin(math.pi * min(u * 1.02, 1)) ** .7 * (.42 + .18 * u)
        for j in range(m_):
            q = j / (m_ - 1) * 2 - 1
            notch = .12 * (1 - abs(q)) if i == n - 1 else 0
            vs.append((q * w, u * 1.3 - .65 - notch, .22 * q * q * w + .22 * (u - .5) ** 2))
    for i in range(n - 1):
        for j in range(m_ - 1):
            a = i * m_ + j
            fs.append((a, a + 1, a + m_ + 1, a + m_))
    me = bpy.data.meshes.new('Petal')
    me.from_pydata(vs, [], fs)
    me.polygons.foreach_set('use_smooth', [True] * len(fs))
    mt, nd = material('Petal')
    p = principled(nd, Base_Color=srgb('#ffc2d9'), Roughness=.55, Emission_Color=srgb('#ff9cc4'), Emission_Strength=.42)
    p.inputs['Subsurface Weight'].default_value = 0
    nd.link(p.outputs[0], nd.out.inputs[0])
    me.materials.append(mt)
    return me


def window(t, a, b, fade=.7):
    return smooth(ramp(t, a, a + fade)) * (1 - smooth(ramp(t, b, b + fade)))


def drift(name, me, box, n, size, show, speed, spin=False, stretch=1.0):
    """Particles that rise or fall through a camera-space box and repeat exactly once per loop."""
    for j in range(n):
        o = bpy.data.objects.new(f'{name} {j + 1}', me)
        C_FX.objects.link(o)
        o.visible_shadow = False
        px, py = random.uniform(*box[0]), random.uniform(*box[1])
        dep = random.uniform(*box[2])
        r = random.uniform(*size) * S
        turns = random.choice((1, 2))
        ph, wob, w2 = random.random(), random.uniform(14, 46), random.random()
        rng = speed * random.uniform(.7, 1.3)
        base_e = Euler([random.uniform(0, 6.28) for _ in range(3)])
        rot = [random.choice((-1, 1)) * random.choice((1, 2, 3)) for _ in range(3)]

        def pos(t, px=px, py=py, dep=dep, ph=ph, turns=turns, wob=wob, w2=w2, rng=rng):
            u = (t / T['end'] * turns + ph) % 1.0
            X = px + wob * math.sin(2 * math.pi * (u + w2)) + (u - .5) * wob * 1.5
            Y = py - (u - .5) * rng
            return CAM @ (Vector(((X - 900) / F_PX * dep, (604 - Y) / F_PX * dep, -dep)) * S)

        def life(t, ph=ph, turns=turns, r=r):
            u = (t / T['end'] * turns + ph) % 1.0
            return r * math.sin(math.pi * u) ** .6 * show(t)

        step_ = 3                                                   # sparse keys: slow motion, straight segments
        bag = channelbag(o)
        fr = np.arange(1, N + step_, step_)
        P = np.array([pos((f - 1) / FPS) for f in fr])
        Z = np.array([max(life((f - 1) / FPS), 1e-5) for f in fr])
        for ax in range(3):
            for path_, ys in (('location', P[:, ax]), ('scale', Z * (stretch if ax == 2 else 1))):
                fc = bag.fcurves.new(path_, index=ax)
                fc.keyframe_points.add(len(fr))
                fc.keyframe_points.foreach_set('co', np.c_[fr, ys].ravel())
                fc.keyframe_points.foreach_set('interpolation', [1] * len(fr))
                fc.update()
        o.rotation_euler = base_e
        if spin:
            bake(o, 'rotation_euler', lambda t, b=base_e, q=rot: [b[k] + q[k] * 2 * math.pi * t / T['end'] for k in range(3)])


H_ = L['h']
always = lambda t: 1.0
drift('Ember', ball('Ember', emissive('Ember', '#ff8a2a', 14)), ((60, 640), (380, 860), (66, 92)), 26, (.032, .095), always, 280, stretch=1.7)
drift('Ember near', bpy.data.meshes['Ember'], ((30, 400), (900, 1090), (46, 54)), 9, (.02, .05), always, 190, stretch=1.6)
drift('Ember far', ball('Ember far', emissive('Ember far', '#ff9a45', 8)), ((500, 1100), (60, 420), (70, 96)), 8, (.02, .045), always, 160)
drift('Spark', ball('Spark', emissive('Spark', '#58b9ff', 10)), ((1080, 1760), (90, 820), (64, 94)), 26, (.022, .065),
      lambda t: 1 - window(t, LAND[1], T['reset'], .6), 200)
drift('Petal', petal_mesh(), ((90, 1720), (120, 1000), (42, 70)), 30, (.26, .5), lambda t: window(t, LAND[1] - .05, LAND[2] - .1, .75), -420, spin=True)
drift('Firefly', ball('Firefly', emissive('Firefly', '#a6ff6a', 12)), ((90, 1740), (120, 960), (46, 86)), 40, (.022, .06),
      lambda t: window(t, LAND[2] - .05, T['reset'], .7), 190)

# --- Compositing --------------------------------------------------------------------------------------------------
# A little bloom.
ng_ = bpy.data.node_groups.new('Hero grade', 'CompositorNodeTree')
scene.compositing_node_group = ng_
ng_.interface.new_socket('Image', in_out='OUTPUT', socket_type='NodeSocketColor')
nd = Nodes(ng_)
rl = nd.add('CompositorNodeRLayers')
gl = nd.add('CompositorNodeGlare')
nd.link(rl.outputs['Image'], gl.inputs['Image'])
gl.inputs['Type'].default_value = 'Bloom'
gl.inputs['Quality'].default_value = 'High'
gl.inputs['Threshold'].default_value = 1.15
gl.inputs['Strength'].default_value = .22
gl.inputs['Size'].default_value = .42
gl.inputs['Maximum'].default_value = 6.0
gl.inputs['Clamp'].default_value = True
go = nd.add('NodeGroupOutput')
nd.link(gl.outputs['Image'], go.inputs[0])

# --- Render settings ----------------------------------------------------------------------------------------------
r = scene.render
r.resolution_x, r.resolution_y, r.resolution_percentage = WIDTH, 2 * round(WIDTH * L['h'] / 1800 / 2), 100
r.image_settings.file_format, r.image_settings.color_mode, r.image_settings.color_depth = 'PNG', 'RGB', '16'
r.image_settings.compression = 15
r.dither_intensity = 1.0
r.use_motion_blur, r.motion_blur_shutter = True, .26
r.use_persistent_data = True
scene.view_settings.view_transform = 'Standard'
scene.view_settings.look = 'None'
if ENGINE == 'cycles':
    r.engine = 'CYCLES'
    cy = scene.cycles
    pr = bpy.context.preferences.addons['cycles'].preferences
    pr.compute_device_type = 'OPTIX'
    pr.get_devices()
    for d in pr.devices:
        d.use = d.type == 'OPTIX'
    cy.device = 'GPU'
    cy.samples = SPP
    cy.use_adaptive_sampling, cy.adaptive_threshold, cy.adaptive_min_samples = True, float(opt('--noise', .035)), 10
    cy.use_denoising, cy.denoiser = True, 'OPENIMAGEDENOISE'
    cy.denoising_use_gpu = True
    cy.denoising_input_passes, cy.denoising_prefilter = 'RGB_ALBEDO_NORMAL', opt('--prefilter', 'FAST')
    cy.max_bounces, cy.diffuse_bounces, cy.glossy_bounces, cy.transmission_bounces, cy.transparent_max_bounces = 3, 1, 2, 0, 8
    cy.caustics_reflective = cy.caustics_refractive = False
    cy.sample_clamp_indirect = 3.0
    cy.sample_clamp_direct = 0.0
    cy.use_light_tree = True
    cy.seed = 7
else:
    r.engine = 'BLENDER_EEVEE'
    scene.eevee.taa_render_samples = SPP
    scene.eevee.use_raytracing = True

if opt('--save'):
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(opt('--save')), compress=True)
    print('SAVED', opt('--save'))

frames = []
if opt('--frames'):
    frames = [int(f) for f in opt('--frames').split(',')]
elif opt('--range'):
    q = [int(v) for v in opt('--range').split(':')]
    frames = list(range(q[0], q[1] + 1, q[2] if len(q) > 2 else 1))
out = opt('--out', '/tmp/hero-frames')
os.makedirs(out, exist_ok=True)
for f in frames:
    fp = os.path.join(out, f'{f:04d}.png')
    if os.path.exists(fp) and '--force' not in ARGV:
        continue
    t = time.time()
    scene.frame_set(f)
    r.filepath = fp
    bpy.ops.render.render(write_still=True)
    print(f'FRAME {f} {time.time() - t:.2f}s', flush=True)
