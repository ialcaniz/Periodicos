"""Genera las texturas de madera de la estantería (site/madera-*.jpg).
Uso: python herramientas/madera.py"""
from pathlib import Path
import numpy as np
from PIL import Image, ImageFilter

SALIDA = Path(__file__).resolve().parent.parent / "site"


def ruido(w, h, cx, cy, rng):
    """Ruido suave: rejilla aleatoria de cx*cy ampliada con interpolación bicúbica."""
    base = rng.random((cy, cx)).astype(np.float32)
    im = Image.fromarray((base * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)
    return np.asarray(im, np.float32) / 255.0


def fractal(w, h, cx, cy, rng, octavas=4):
    total, amp, norm = np.zeros((h, w), np.float32), 1.0, 0.0
    for o in range(octavas):
        total += amp * ruido(w, h, cx * 2 ** o, cy * 2 ** o, rng)
        norm += amp
        amp *= 0.5
    return total / norm


def tabla(w, h, claro, oscuro, semilla, nudos=2, anillos=9.0):
    """Tabla con la veta a lo largo (eje x)."""
    rng = np.random.default_rng(semilla)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    # Deformación lenta de la veta + catedrales (arcos) del corte
    deform = (fractal(w, h, 5, 2, rng, 3) - 0.5) * h * 0.45
    centro = h * (0.3 + 0.4 * rng.random())
    arco = ((x - w * rng.random()) / (w * 0.45)) ** 2 * h * 0.9
    yy = np.abs(y - centro + deform) + arco
    # Nudos: desvían la veta a su alrededor
    oscuridad_nudo = np.zeros_like(x)
    for _ in range(nudos):
        kx, ky = rng.random() * w, h * (0.2 + 0.6 * rng.random())
        r = h * (0.08 + 0.08 * rng.random())
        d2 = ((x - kx) / (r * 2.2)) ** 2 + ((y - ky) / r) ** 2
        yy += np.exp(-d2 * 0.6) * r * 3
        oscuridad_nudo += np.exp(-d2 * 3.0)
    anillo = (yy / h * anillos) % 1.0
    # Madera temprana (clara) y tardía (oscura, línea fina)
    veta = np.clip((anillo - 0.6) / 0.4, 0, 1) ** 2.2
    # Fibra fina, muy estirada en x
    fibra = fractal(w, h, max(w // 90, 4), max(h // 3, 4), rng, 2)
    poros = (rng.random((h, w)) < 0.012) * 0.25
    t = 0.2 + 0.5 * veta + 0.3 * (fibra - 0.5) + poros + 0.7 * oscuridad_nudo
    t += (fractal(w, h, 3, 2, rng, 1) - 0.5) * 0.25  # manchas de tono
    t = np.clip(t, 0, 1)[..., None]
    c = np.array(claro, np.float32) * (1 - t) + np.array(oscuro, np.float32) * t
    img = Image.fromarray(np.clip(c, 0, 255).astype(np.uint8))
    return img.filter(ImageFilter.GaussianBlur(0.4))


def fondo(w, h):
    """Panel trasero de tablas verticales, más oscuro."""
    lienzo = Image.new("RGB", (w, h))
    x, i = 0, 0
    tonos = [((150, 104, 64), (92, 58, 30)), ((140, 96, 58), (86, 54, 28)), ((158, 110, 68), (98, 62, 33))]
    while x < w:
        ancho = int(150 + (i * 37) % 60)
        claro, oscuro = tonos[i % len(tonos)]
        t = tabla(h, ancho, claro, oscuro, 100 + i, nudos=1 if i % 3 == 1 else 0, anillos=6).rotate(90, expand=True)
        lienzo.paste(t, (x, 0))
        # Junta entre tablas
        arr = np.asarray(lienzo).copy()
        x2 = min(x + ancho, w)
        arr[:, max(x2 - 2, 0):x2] = (arr[:, max(x2 - 2, 0):x2] * 0.45).astype(np.uint8)
        arr[:, x:x + 1] = np.clip(arr[:, x:x + 1] * 1.15, 0, 255).astype(np.uint8)
        lienzo = Image.fromarray(arr)
        x += ancho
        i += 1
    return lienzo


if __name__ == "__main__":
    ROBLE = ((196, 142, 88), (112, 66, 30))
    tabla(1600, 140, *ROBLE, semilla=7).save(SALIDA / "madera-balda.jpg", quality=84, optimize=True, progressive=True)
    tabla(1400, 110, (176, 120, 70), (92, 52, 22), semilla=21, nudos=1).rotate(90, expand=True) \
        .save(SALIDA / "madera-lateral.jpg", quality=84, optimize=True, progressive=True)
    tabla(1600, 110, (176, 120, 70), (92, 52, 22), semilla=33, nudos=1) \
        .save(SALIDA / "madera-techo.jpg", quality=84, optimize=True, progressive=True)
    fondo(1600, 900).save(SALIDA / "madera-fondo.jpg", quality=80, optimize=True, progressive=True)
    print("Texturas creadas en", SALIDA)
