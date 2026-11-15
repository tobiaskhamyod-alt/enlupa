#!/usr/bin/env python3
"""Baut das 3D-Modell der Enlupa-Powerbank (assets/models/enlupa-powerbank.glb).

Grundlage sind die Produktbilder aus der Hersteller-PDF: front.jpg (Vorderseite
mit Logo) und back.jpg (Rückseite mit den drei Kabeln). Das Gehäuse wird aus
den gemessenen Umrissen erzeugt (flacher Riegel mit rund gezogenen Längsseiten,
unten stark, oben schwach abgerundete Ecken); die Bilder liegen als Texturen
auf Vorder- und Rückseite. Die Stirnseite bekommt die leuchtende Ladeanzeige.

Aufruf (aus dem Repo-Wurzelverzeichnis):  python3 tools/powerbank-model/build.py
Benötigt: numpy, Pillow.
"""
import io
import json
import math
import os
import struct

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "..", "assets", "models", "enlupa-powerbank.glb")

# ---- Maße (Meter). Breite angenommen, Rest aus den Bildern abgeleitet ----
BODY_BOX = (257, 100, 543, 700)        # Gehäuse im 800er-Bild: links, oben, rechts, unten
W = 0.068                              # Breite
L = W * 600 / 286                      # Länge: Seitenverhältnis des Gehäuses im Bild
T = W * 0.23                           # Dicke: aus der Schrägansicht
R_TOP = W * 0.02                       # Eckenradius am Ende mit der Lasche ("power bank")
R_BOTTOM = W * 0.115                   # Eckenradius am Rückgabe-Ende ("RETURN")
FILLET = 0.0011                        # kleine Fase zu den Stirnflächen
N_ARC, N_FLAT = 14, 4                  # Unterteilung des Querschnitts
LIGHT = (70, 255, 110)                 # Farbe der Ladeanzeige (wie im Produktbild: grün)
SIDE_COLOR = (34, 34, 36)              # Gehäusefarbe der Seiten und Kanten
EDGE_SIDE = (9, 18)                    # Pixel ab Umriss: bis hier Seitenfarbe, ab hier Bild
EDGE_TOP = (2, 5)
EDGE_BOTTOM = (5, 10)
TEXTURE_GAMMA = 1.22                   # gleicht die Aufhellung durch das Viewer-Licht aus

K = 2 * N_ARC + N_FLAT                 # Segmente je Gehäusehälfte (Vorder- bzw. Rückseite)


# ------------------------------------------------------------------ Texturen
def body_texture(name, scale=3):
    """Schneidet das Gehäuse aus dem Produktbild. Die im Bild eingerechnete
    Kantenbeleuchtung (heller Rand, dunkle Fuge) wird durch die einheitliche
    Seitenfarbe ersetzt: Die Rundung der Längsseiten zieht diese wenigen Pixel
    sonst zu einem breiten hellen Streifen auseinander. Glanz auf den Kanten
    liefert stattdessen die Beleuchtung im 3D-Viewer."""
    im = Image.open(os.path.join(HERE, name)).convert("RGB")
    probe = im.copy()
    for seed in ((0, 0), (im.width - 1, 0), (0, im.height - 1), (im.width - 1, im.height - 1)):
        ImageDraw.floodfill(probe, seed, (255, 0, 255), thresh=40)
    body = ~(np.asarray(probe) == np.array([255, 0, 255])).all(axis=2)
    x0, y0, x1, y1 = BODY_BOX
    rgb = np.asarray(im)[y0:y1, x0:x1].astype(float)
    inside = body[y0:y1, x0:x1]
    h, w = inside.shape

    # Abstand jedes Pixels zum Gehäuseumriss, getrennt nach Richtung
    cols, rows = np.arange(w)[None, :], np.arange(h)[:, None]
    left = np.where(inside.any(axis=1), inside.argmax(axis=1), 0)[:, None]
    right = np.where(inside.any(axis=1), w - 1 - inside[:, ::-1].argmax(axis=1), w - 1)[:, None]
    top = np.where(inside.any(axis=0), inside.argmax(axis=0), 0)[None, :]
    bottom = np.where(inside.any(axis=0), h - 1 - inside[::-1].argmax(axis=0), h - 1)[None, :]

    def ramp(dist, lo, hi):                             # 0 am Rand, 1 auf der Fläche
        t = np.clip((dist - lo) / (hi - lo), 0, 1)
        return t * t * (3 - 2 * t)

    face = (ramp(np.minimum(cols - left, right - cols), *EDGE_SIDE)
            * ramp(rows - top, *EDGE_TOP) * ramp(bottom - rows, *EDGE_BOTTOM))
    face = np.where(inside, face, 0.0)[:, :, None]
    rgb = np.array(SIDE_COLOR, dtype=float) + (rgb - SIDE_COLOR) * face
    rgb = 255 * (rgb / 255) ** TEXTURE_GAMMA            # Gehäuse dunkler, Weiß bleibt weiß

    tex = Image.fromarray(rgb.round().astype(np.uint8)).resize((w * scale, h * scale), Image.LANCZOS)
    tex = tex.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=2))
    buf = io.BytesIO()
    tex.save(buf, "JPEG", quality=90, optimize=True)
    return buf.getvalue()


def cap_textures(aspect):
    """Stirnfläche mit Ladeanzeige: (Farbe, Leuchten) als PNG."""
    h = 256
    w = int(round(h * aspect / 4) * 4)
    ss = 3                                              # Supersampling für glatte Kanten
    base = Image.new("RGB", (w * ss, h * ss), (16, 16, 17))
    glow = Image.new("RGB", (w * ss, h * ss), (0, 0, 0))
    cx, cy, r = w * ss / 2, h * ss / 2, h * ss * 0.27
    halo = Image.new("L", (w * ss, h * ss), 0)
    ImageDraw.Draw(halo).ellipse((cx - r * 1.7, cy - r * 1.7, cx + r * 1.7, cy + r * 1.7), fill=150)
    halo = halo.filter(ImageFilter.GaussianBlur(r * 0.55))
    for img in (base, glow):
        img.paste(Image.new("RGB", img.size, LIGHT), (0, 0), halo)
        d = ImageDraw.Draw(img)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=LIGHT)
        # Blitz (gleiche Form wie im Enlupa-Logo), dunkel in der leuchtenden Fläche
        bolt = [(13, 4), (5, 13.5), (10.2, 13.5), (9, 20), (17, 10.5), (11.8, 10.5)]
        s = r * 1.25 / 12
        d.polygon([(cx + (px - 11) * s, cy + (py - 12) * s) for px, py in bolt], fill=(12, 70, 26))
    out = []
    for img in (base, glow):
        buf = io.BytesIO()
        img.resize((w, h), Image.LANCZOS).save(buf, "PNG", optimize=True)
        out.append(buf.getvalue())
    return out


# ------------------------------------------------------------------ Geometrie
def end_profile(radius, n_corner=12, n_fillet=5):
    """Abstände vom Gehäuseende mit Halbbreite/Halbdicke: Ecke (Draufsicht) + Fase."""
    ds = {round(radius * (1 - math.cos(i * math.pi / 2 / n_corner)), 9) for i in range(n_corner + 1)}
    ds |= {round(FILLET * (1 - math.cos(i * math.pi / 2 / n_fillet)), 9) for i in range(n_fillet + 1)}
    rows = []
    for d in sorted(ds):
        corner = radius - math.sqrt(max(radius ** 2 - (radius - d) ** 2, 0)) if d < radius else 0.0
        fillet = FILLET - math.sqrt(max(FILLET ** 2 - (FILLET - d) ** 2, 0)) if d < FILLET else 0.0
        rows.append((d, W / 2 - corner - fillet, T / 2 - fillet))
    return rows


def ring(a, b):
    """Querschnitt (z, y): flach oben/unten, Längsseiten als Halbkreise. Punkt 0 und K
    liegen auf der Seitenmitte — dort stoßen Vorder- und Rückseitentextur aneinander."""
    upper = []
    for i in range(N_ARC + 1):
        phi = i * math.pi / 2 / N_ARC
        upper.append((-(a - b) - b * math.cos(phi), b * math.sin(phi)))
    for i in range(1, N_FLAT + 1):
        upper.append((-(a - b) + 2 * (a - b) * i / N_FLAT, b))
    for i in range(1, N_ARC + 1):
        phi = math.pi / 2 - i * math.pi / 2 / N_ARC
        upper.append(((a - b) + b * math.cos(phi), b * math.sin(phi)))
    lower = [(z, -y) for z, y in reversed(upper)]
    return upper[:-1] + lower[:-1]                      # 2K Punkte, einmal rundherum


def build_mesh():
    bottom = end_profile(R_BOTTOM)                      # −X: Rückgabe-Ende
    top = end_profile(R_TOP)                            # +X: Ende mit Lasche und Ladeanzeige
    stations = [(-L / 2 + d, a, b) for d, a, b in bottom]
    x_from, x_to = stations[-1][0], L / 2 - top[-1][0]
    stations += [(x_from + (x_to - x_from) * i / 5, W / 2, T / 2) for i in range(1, 5)]
    stations += [(L / 2 - d, a, b) for d, a, b in reversed(top)]

    P = np.array([[(x, y, z) for z, y in ring(a, b)] for x, a, b in stations])   # [Ring, Punkt, xyz]
    n_r = len(stations)
    d_ring = np.roll(P, -1, axis=1) - np.roll(P, 1, axis=1)
    d_len = np.empty_like(P)
    d_len[1:-1] = P[2:] - P[:-2]
    d_len[0], d_len[-1] = P[1] - P[0], P[-1] - P[-2]
    N = np.cross(d_len, d_ring)
    N /= np.linalg.norm(N, axis=2, keepdims=True)
    outward = P.copy()
    outward[:, :, 0] = 0
    N[(N * outward).sum(axis=2) < 0] *= -1

    def shell(i0, back):
        idx = [(i0 + i) % (2 * K) for i in range(K + 1)]
        pos = P[:, idx].reshape(-1, 3)
        nor = N[:, idx].reshape(-1, 3)
        u = (W / 2 - pos[:, 2]) / W if back else (pos[:, 2] + W / 2) / W
        uv = np.stack([u, (L / 2 - pos[:, 0]) / L], axis=1)
        tris = []
        for r in range(n_r - 1):
            for i in range(K):
                p00, p01 = r * (K + 1) + i, r * (K + 1) + i + 1
                p10, p11 = p00 + K + 1, p01 + K + 1
                tris += [(p00, p10, p11), (p00, p11, p01)]
        return pos, nor, uv, orient(pos, nor, tris)

    def cap(r, sign):
        pts = P[r]
        a, b = stations[r][1], stations[r][2]
        pos = np.vstack([pts, [[stations[r][0], 0, 0]]])
        nor = np.tile([sign, 0, 0], (len(pos), 1)).astype(float)
        uv = np.stack([(a - sign * pos[:, 2]) / (2 * a), (b - pos[:, 1]) / (2 * b)], axis=1)
        c = len(pts)
        tris = [(c, i, (i + 1) % c) for i in range(c)]
        return pos, nor, uv, orient(pos, nor, tris)

    return {
        "front": shell(0, False),
        "back": shell(K, True),
        "cap_top": cap(n_r - 1, 1.0),
        "cap_bottom": cap(0, -1.0),
        "cap_aspect": stations[-1][1] / stations[-1][2],
    }


def orient(pos, nor, tris):
    """Dreiecke so drehen, dass sie von außen gesehen gegen den Uhrzeigersinn laufen."""
    out = []
    for a, b, c in tris:
        face = np.cross(pos[b] - pos[a], pos[c] - pos[a])
        out.append((a, b, c) if np.dot(face, nor[a] + nor[b] + nor[c]) >= 0 else (a, c, b))
    return np.array(out, dtype=np.uint16)


# ------------------------------------------------------------------ GLB schreiben
def write_glb(mesh, images):
    blob = bytearray()
    views, accessors = [], []

    def add_view(data, target=None):
        while len(blob) % 4:
            blob.append(0)
        view = {"buffer": 0, "byteOffset": len(blob), "byteLength": len(data)}
        if target:
            view["target"] = target
        blob.extend(data)
        views.append(view)
        return len(views) - 1

    def add_accessor(arr, ctype, atype, target, minmax=False):
        acc = {"bufferView": add_view(arr.tobytes(), target), "componentType": ctype,
               "count": int(arr.size if atype == "SCALAR" else len(arr)), "type": atype}
        if minmax:
            acc["min"], acc["max"] = arr.min(axis=0).tolist(), arr.max(axis=0).tolist()
        accessors.append(acc)
        return len(accessors) - 1

    primitives = []
    for material, key in enumerate(("front", "back", "cap_top", "cap_bottom")):
        pos, nor, uv, tris = mesh[key]
        primitives.append({
            "attributes": {
                "POSITION": add_accessor(pos.astype(np.float32), 5126, "VEC3", 34962, True),
                "NORMAL": add_accessor(nor.astype(np.float32), 5126, "VEC3", 34962),
                "TEXCOORD_0": add_accessor(uv.astype(np.float32), 5126, "VEC2", 34962),
            },
            "indices": add_accessor(tris.reshape(-1), 5123, "SCALAR", 34963),
            "material": material,
        })

    gltf_images = [{"bufferView": add_view(data), "mimeType": mime} for data, mime in images]
    plastic = {"metallicFactor": 0.0, "roughnessFactor": 0.55}
    gltf = {
        "asset": {"version": "2.0", "generator": "enlupa tools/powerbank-model/build.py"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "Enlupa Powerbank"}],
        "meshes": [{"name": "Powerbank", "primitives": primitives}],
        "materials": [
            {"name": "Vorderseite", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, **plastic}},
            {"name": "Rueckseite", "pbrMetallicRoughness": {"baseColorTexture": {"index": 1}, **plastic}},
            {"name": "Stirnseite mit Ladeanzeige",
             "pbrMetallicRoughness": {"baseColorTexture": {"index": 2}, "metallicFactor": 0.0, "roughnessFactor": 0.35},
             "emissiveTexture": {"index": 3}, "emissiveFactor": [1.0, 1.0, 1.0]},
            {"name": "Stirnseite Rueckgabe",
             "pbrMetallicRoughness": {"baseColorFactor": [0.05, 0.05, 0.055, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.45}},
        ],
        "textures": [{"source": i, "sampler": 0} for i in range(len(gltf_images))],
        "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071}],
        "images": gltf_images,
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{"byteLength": 0}],
    }
    while len(blob) % 4:
        blob.append(0)
    gltf["buffers"][0]["byteLength"] = len(blob)
    js = json.dumps(gltf, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    total = 12 + 8 + len(js) + 8 + len(blob)
    with open(OUT, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, total))
        f.write(struct.pack("<I4s", len(js), b"JSON") + js)
        f.write(struct.pack("<I4s", len(blob), b"BIN\x00") + bytes(blob))
    return total


if __name__ == "__main__":
    mesh = build_mesh()
    cap_color, cap_glow = cap_textures(mesh["cap_aspect"])
    size = write_glb(mesh, [
        (body_texture("front.jpg"), "image/jpeg"),
        (body_texture("back.jpg"), "image/jpeg"),
        (cap_color, "image/png"),
        (cap_glow, "image/png"),
    ])
    tris = sum(len(mesh[k][3]) for k in ("front", "back", "cap_top", "cap_bottom"))
    print(f"{os.path.relpath(OUT)}: {size / 1024:.0f} KB, {tris} Dreiecke, "
          f"{L * 1000:.0f} x {W * 1000:.0f} x {T * 1000:.1f} mm")
