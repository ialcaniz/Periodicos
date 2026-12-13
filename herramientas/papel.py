"""Genera la textura de papel de periódico (site/papel.jpg). Uso: python herramientas/papel.py"""
from pathlib import Path
import numpy as np
from PIL import Image, ImageFilter

rng = np.random.default_rng(5)
W = H = 512
base = np.array([241, 236, 222], np.float32)
grano = rng.normal(0, 7, (H, W)).astype(np.float32)
manchas = np.asarray(Image.fromarray((rng.random((8, 8)) * 255).astype(np.uint8)).resize((W, H), Image.BICUBIC), np.float32) / 255
fibras = np.zeros((H, W), np.float32)
for _ in range(260):  # fibras cortas y claras/oscuras
    x, y = rng.integers(0, W), rng.integers(0, H)
    ang, largo = rng.random() * np.pi, rng.integers(4, 14)
    for t in range(largo):
        xi, yi = int(x + np.cos(ang) * t) % W, int(y + np.sin(ang) * t) % H
        fibras[yi, xi] += rng.choice([-10, 8])
c = base[None, None, :] + (grano + fibras + (manchas - 0.5) * 14)[..., None] * np.array([1, 1, 1.2])
img = Image.fromarray(np.clip(c, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.5))
img.save(Path(__file__).resolve().parent.parent / "site" / "papel.jpg", quality=80, optimize=True)
