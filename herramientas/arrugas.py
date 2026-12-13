"""Genera el relieve de papel arrugado (site/arrugas-N.png), en gris medio para
fundirlo sobre el periódico con mix-blend-mode. Uso: python herramientas/arrugas.py"""
from pathlib import Path
import numpy as np
from PIL import Image

SALIDA = Path(__file__).resolve().parent.parent / "site"
W, H = 400, 574


def relieve(semilla):
    rng = np.random.default_rng(semilla)
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    h = np.zeros((H, W), np.float32)
    # Ondulación suave de la hoja
    base = rng.random((4, 3)).astype(np.float32)
    h += np.asarray(Image.fromarray(base, 'F').resize((W, H), Image.BICUBIC), np.float32) * 6
    # Pliegue central vertical (el periódico doblado) y uno horizontal suave
    h += -np.abs(x - W / 2) / W * 4
    h += -np.abs(y - H * 0.5) / H * 1.5
    # Arrugas: pliegues que cruzan la hoja (dan facetas, como el papel estrujado y alisado)
    for j in range(rng.integers(22, 30)):
        cx, cy = rng.random() * W, rng.random() * H
        ang = rng.random() * np.pi
        d = -(x - cx) * np.sin(ang) + (y - cy) * np.cos(ang)
        fuerza = rng.uniform(0.004, 0.02) * (0.85 ** (j / 3))
        # pliegue local: se desvanece lejos de su centro
        a = (x - cx) * np.cos(ang) + (y - cy) * np.sin(ang)
        alcance = rng.uniform(120, 420)
        h += rng.choice([-1, 1]) * fuerza * np.abs(d) * np.exp(-(a / alcance) ** 2)
    k = np.exp(-np.arange(-4, 5) ** 2 / (2 * 1.3 ** 2)); k /= k.sum()
    h = np.pad(h, 4, mode="edge")
    h = np.apply_along_axis(lambda f: np.convolve(f, k, "same"), 1, h)
    h = np.apply_along_axis(lambda f: np.convolve(f, k, "same"), 0, h)[4:-4, 4:-4]
    gy, gx = np.gradient(h)
    luz = np.array([-0.6, -0.8])  # luz desde arriba a la izquierda
    sombra = (gx * luz[0] + gy * luz[1]) * 1500
    # RGBA sin fusión: blanco translúcido en las luces, negro translúcido en las sombras
    # (mix-blend-mode es muy lento al desplazar en el móvil)
    luz_ = np.clip(sombra, 0, None)
    som_ = np.clip(-sombra, 0, None)
    color = np.where(sombra >= 0, 255, 0).astype(np.uint8)
    alfa = np.clip(np.where(sombra >= 0, luz_ * 0.55, som_ * 0.7), 0, 200).astype(np.uint8)
    return Image.fromarray(np.dstack([color, color, color, alfa]), "RGBA")


for i in range(3):
    relieve(40 + i).save(SALIDA / f"arrugas-{i}.png", optimize=True)
print("ok")
