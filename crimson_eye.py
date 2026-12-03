"""
Crimson Eye :: realistic 3D ASCII eye that follows your cursor.
pip install pygame numpy      (Windows: py -m pip install pygame numpy)
Controls: mouse (global cursor) | hold LMB = OVERDRIVE | SPACE = blink | ESC = quit
"""
import math
import random
import sys
import time

import numpy as np
import pygame

# ----------------------------- config ---------------------------------
W, H = 100, 46            # grid size in glyphs (smaller = smaller window, faster)
FONT_SIZE = 11
LEVELS = 40               # brightness levels
RAMP = " .,:;-~=+*oxO#%&W@"
FOLLOW_SPEED = 9.0
PUPIL_SPEED = 6.0
MAX_YAW, MAX_PITCH = 0.60, 0.40
FPS = 60

BLACK = np.array([8, 0, 3], float)
CRIMSON = np.array([200, 12, 40], float)
WHITE = np.array([255, 238, 232], float)


# ----------------------- global cursor helpers ------------------------
try:
    import ctypes
    from ctypes import wintypes
    _user32 = ctypes.windll.user32

    def global_cursor():
        pt = wintypes.POINT()
        _user32.GetCursorPos(ctypes.byref(pt))
        return pt.x, pt.y

    def lmb_down():
        return bool(_user32.GetAsyncKeyState(0x01) & 0x8000)

    HAS_GLOBAL = True
except Exception:
    HAS_GLOBAL = False

_hwnd = None


def window_pos():
    if HAS_GLOBAL and _hwnd:
        r = wintypes.RECT()
        _user32.GetWindowRect(_hwnd, ctypes.byref(r))
        return r.left, r.top
    return (0, 0)


def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def normalize(v):
    v = np.array(v, float)
    return v / np.linalg.norm(v)


# ------------------------------ setup ---------------------------------
pygame.init()
font = pygame.font.SysFont("consolas,couriernew,dejavusansmono,monospace", FONT_SIZE, bold=True)
CW, CH = font.size("W")
CH = font.get_linesize() - 1
screen = pygame.display.set_mode((W * CW, H * CH))
pygame.display.set_caption("Eye - Crimson")
_hwnd = pygame.display.get_wm_info().get("window")
hud_font = pygame.font.SysFont("consolas,couriernew,monospace", 12, bold=True)
clock = pygame.time.Clock()

# glyph atlas: one pre-rendered glyph per brightness level
atlas = []
for k in range(LEVELS):
    L = k / (LEVELS - 1)
    if L < 0.5:
        col = BLACK + (CRIMSON - BLACK) * (L / 0.5)
    else:
        col = CRIMSON + (WHITE - CRIMSON) * ((L - 0.5) / 0.5)
    chr_ = RAMP[int(L * (len(RAMP) - 1))]
    atlas.append(font.render(chr_, True, tuple(int(c) for c in col)).convert_alpha()
                 if chr_ != " " else None)

# static geometry
ii, jj = np.meshgrid(np.arange(W), np.arange(H))
S = H * CH / 2.0
u = ((ii + 0.5) * CW - W * CW / 2.0) / S
v = ((jj + 0.5) * CH - H * CH / 2.0) / S
R = 1.0
z = np.sqrt(np.clip(R * R - u * u - v * v, 0, None))
N = np.stack([u, v, z], axis=-1) / R
NX, NY = N[..., 0], N[..., 1]

LIGHT = normalize([-0.45, -0.55, 0.7])
SPEC1 = normalize([-0.38, -0.46, 0.80])
SPEC2 = normalize([0.42, 0.38, 0.82])

rng = np.random.default_rng(7)


def periodic_noise(n, smooth):
    a = rng.random(n)
    k = np.ones(smooth) / smooth
    a = np.convolve(np.concatenate([a[-smooth:], a, a[:smooth]]), k, mode="same")[smooth:-smooth]
    a = (a - a.min()) / (a.max() - a.min())
    return np.concatenate([a, a[:1]])


FINE = periodic_noise(360, 3)
COARSE = periodic_noise(48, 3)
ANG = np.linspace(0, 2 * math.pi, 361)
ANG_C = np.linspace(0, 2 * math.pi, 49)

noise = rng.random((H, W))
for _ in range(2):
    noise = (noise + np.roll(noise, 1, 0) + np.roll(noise, -1, 0)
             + np.roll(noise, 1, 1) + np.roll(noise, -1, 1)) / 5.0
noise = (noise - noise.min()) / (noise.max() - noise.min())
blotch = (noise > 0.62).astype(float)

POS = [(x * CW, y * CH) for y in range(H) for x in range(W)]
vignette = 1.0 - 0.45 * smoothstep(0.9, 2.0, np.hypot(u * 0.8, v))
corner = smoothstep(0.5, 0.95, np.abs(u))                      # red eye corners
caruncle = np.exp(-(((u + 0.80) / 0.12) ** 2 + ((v - 0.05) / 0.09) ** 2))   # tear duct


# ------------------------------ render --------------------------------
def render(t, yaw, pitch, pupil_scale, lid, od):
    cy, sy, cp, sp = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch)
    g = np.array([sy * cp, -sp, cy * cp])
    e1 = np.array([cy, 0.0, -sy])
    e2 = np.cross(g, e1)

    theta = np.arccos(np.clip(N @ g, -1, 1))
    phi = np.mod(np.arctan2(N @ e2, N @ e1), 2 * math.pi)

    # limb-darkened shading (sphere look)
    lam = np.clip(N @ LIGHT, 0, 1)
    shade = 0.30 + 0.70 * lam
    rimdark = 0.55 + 0.45 * np.clip(N[..., 2], 0, 1) ** 0.6
    shade = shade * rimdark

    # --- sclera: white, reddish toward corners, veins
    vein = np.clip(1 - np.abs(np.sin(NX * 11 + np.sin(NY * 7 + 1.3) * 1.8)) * 7, 0, 1)
    vein2 = np.clip(1 - np.abs(np.sin(NY * 13 + np.sin(NX * 5 + 0.4) * 2.2)) * 8, 0, 1)
    vein3 = np.clip(1 - np.abs(np.sin((NX + NY) * 17 + np.sin(NX * 9) * 2.5)) * 9, 0, 1)
    veins = np.maximum(np.maximum(vein, vein2), vein3) * smoothstep(0.7, 1.2, theta)
    veins = np.clip(veins * (0.35 + 0.9 * corner + 0.7 * od), 0, 1)
    sclera = 0.95 * shade * (1 - 0.45 * corner)
    sclera = sclera * (1 - veins) + (0.34 * shade) * veins

    # --- iris: fibres, collarette, crypts, limbal ring
    iris_r = 0.60
    pr = iris_r * float(np.clip(0.18 + 0.27 * pupil_scale, 0.15, 0.88))
    tt = theta / iris_r
    fibre = 0.6 * np.interp(phi, ANG, FINE) + 0.4 * np.interp(phi, ANG_C, COARSE)
    fibre2 = 0.5 + 0.5 * np.sin(phi * 38 + 3 * np.sin(phi * 7 + tt * 5))
    pt = pr / iris_r
    collar = np.exp(-(((tt - (pt + 0.18)) / 0.05) ** 2))
    iris = 0.28 + 0.42 * fibre * (0.4 + 0.8 * tt) + 0.18 * fibre2 * tt + 0.30 * collar
    iris *= 0.60 + 0.40 * smoothstep(-0.7, 0.5, NY)               # darker under upper lid
    iris *= 0.65 + 0.5 * shade
    iris *= 1 - 0.92 * smoothstep(0.76, 1.0, tt)                  # limbal ring

    eye = np.where(theta < iris_r, iris, sclera)
    pmask = 1 - smoothstep(pr * 0.90, pr * 1.04, theta)
    eye = eye * (1 - pmask) + 0.012 * pmask

    # --- wet cornea highlights (soft window + small secondary)
    spec = (np.clip(N @ SPEC1, 0, 1) ** 160) * 1.5 + (np.clip(N @ SPEC2, 0, 1) ** 260) * 0.55
    eye = eye + spec * (1 - 0.6 * pmask * 0)

    # --- tear duct (caruncle) in inner corner
    eye = eye * (1 - caruncle) + (0.52 + 0.12 * noise) * caruncle

    # --- eyelids: asymmetric almond with pointed corners
    up = np.clip(1 - ((u + 0.10) / 1.02) ** 2, 0, 1) ** 0.85
    lo = np.clip(1 - (u / 1.00) ** 2, 0, 1) ** 0.95
    hh = np.where(v < 0, lid * 0.62 * up, lid * 0.38 * lo)
    edge = np.abs(v) - hh
    inside = (edge < 0) & (np.abs(u) < 0.97)

    # shadow cast by upper lid, smaller occlusion at lower lid
    ao = np.where(v < 0, smoothstep(0.0, -0.26, edge), smoothstep(0.0, -0.10, edge))
    eye = eye * (0.18 + 0.82 * ao)

    # wet tear-line glint along lower lid
    glint = np.exp(-(((edge + 0.025) / 0.018) ** 2)) * (v > 0) * 0.55
    eye = eye + glint * inside

    # --- skin / lid surround
    skin = 0.07 + 0.10 * noise
    skin = skin + 0.14 * smoothstep(0.38, 0.0, edge)                      # lid fold light
    crease_at = 0.10 + 0.12 * lid
    crease = np.exp(-(((edge - crease_at) / 0.016) ** 2)) * (v < 0) * 0.50
    rim = np.exp(-((np.clip(edge, 0, None) / 0.030) ** 2)) * 0.55          # lid margin
    lash_phase = (u - np.sign(u) * 0.9 * np.clip(edge, 0, None)) * 62 + np.sin(u * 9) * 2
    lash = (np.sin(lash_phase) > 0.55) * smoothstep(0.11, 0.0, edge) * (v < 0) * (edge > -0.005) * 0.85
    far = smoothstep(0.25, 0.7, edge)
    skin = skin + crease + rim + lash + 0.30 * blotch * far
    skin = skin + np.where(rng.random((H, W)) > 0.988, 0.35, 0.0)
    if od > 0.05:
        skin = skin + (rng.random((H, W)) > 1 - 0.05 * od) * 0.6

    lum = np.where(inside, eye, skin) * vignette
    if od > 0.05:  # horizontal glitch bands
        for _ in range(int(1 + 4 * od)):
            r0 = random.randrange(H)
            lum[r0:r0 + 1] = np.roll(lum[r0:r0 + 1], random.randint(-6, 6), axis=1)

    lum = np.clip(lum, 0, 1) ** 0.88
    return (lum * (LEVELS - 1)).astype(np.int32)


# ------------------------------ main loop -----------------------------
yaw = pitch = 0.0
pupil = 1.0
blink_t = None
next_blink = time.time() + random.uniform(2, 5)
overdrive_f = 0.0
t0 = time.time()
running = True

while running:
    dt = clock.tick(FPS) / 1000.0
    now = time.time()
    t = now - t0

    for e in pygame.event.get():
        if e.type == pygame.QUIT:
            running = False
        elif e.type == pygame.KEYDOWN:
            if e.key == pygame.K_ESCAPE:
                running = False
            elif e.key == pygame.K_SPACE and blink_t is None:
                blink_t = now

    wx, wy = window_pos()
    ecx, ecy = wx + W * CW / 2, wy + H * CH / 2
    if HAS_GLOBAL:
        mx, my = global_cursor()
        pressed = lmb_down()
    else:
        lx, ly = pygame.mouse.get_pos()
        mx, my = wx + lx, wy + ly
        pressed = pygame.mouse.get_pressed()[0]

    dx, dy = mx - ecx, my - ecy
    dist = math.hypot(dx, dy)

    ty = float(np.clip(dx / 700.0, -1, 1)) * MAX_YAW
    tp = float(np.clip(-dy / 500.0, -1, 1)) * MAX_PITCH
    k = 1 - math.exp(-FOLLOW_SPEED * dt)
    yaw += (ty - yaw) * k
    pitch += (tp - pitch) * k

    proximity = 1 - min(dist / 900.0, 1.0)
    target_pupil = 0.75 + 0.85 * proximity + 0.06 * math.sin(t * 2.2)
    overdrive_f += ((1.0 if pressed else 0.0) - overdrive_f) * (1 - math.exp(-8 * dt))
    target_pupil += 0.9 * overdrive_f
    pupil += (target_pupil - pupil) * (1 - math.exp(-PUPIL_SPEED * dt))

    if blink_t is None and now >= next_blink:
        blink_t = now
    lid_base = 0.95 - 0.10 * abs(pitch) / MAX_PITCH
    blink = 0.0
    if blink_t is not None:
        p = (now - blink_t) / 0.24
        if p >= 1:
            blink_t = None
            next_blink = now + random.uniform(2.5, 6)
        else:
            blink = math.sin(p * math.pi)
    lid = max(0.03, lid_base * (1 - blink))

    idx = render(t, yaw, pitch, pupil, lid, overdrive_f).ravel().tolist()

    screen.fill((6, 0, 2))
    screen.blits(
        [(atlas[k_], POS[n]) for n, k_ in enumerate(idx) if atlas[k_] is not None],
        doreturn=False,
    )

    status = (f"{clock.get_fps():4.1f} FPS | yaw={yaw:+.2f} pitch={pitch:+.2f} | pupil={pupil:.2f}"
              + (" [OVERDRIVE]" if overdrive_f > 0.5 else ""))
    screen.blit(hud_font.render(status, True, (220, 20, 50)), (6, H * CH - 18))
    pygame.display.flip()

pygame.quit()
sys.exit()
