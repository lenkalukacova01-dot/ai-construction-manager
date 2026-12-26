"""Ikony aplikácie z public/brand/app-icon-source.jpg. Znak sa neprekresľuje: iba výrez okolo stredu a prevzorkovanie Lanczos.
Spustenie z koreňa repozitára: python design/make_icons.py"""
from pathlib import Path

from PIL import Image, ImageFilter

WEB = Path(__file__).resolve().parents[1] / "apps/web"
OUT = WEB / "public/icons"
src = Image.open(WEB / "public/brand/app-icon-source.jpg").convert("RGB")
CX, CY = 254, 254          # stred znaku v predlohe
BG = (17, 21, 25)          # farba okraja predlohy


def crop(side, size):
    im = src.crop((CX - side // 2, CY - side // 2, CX + side // 2, CY + side // 2)) if side < 512 else src
    im = im.resize((size, size), Image.LANCZOS)
    return im.filter(ImageFilter.UnsharpMask(1.2, 45, 2)) if size > side else im


for size in (192, 512):
    crop(420, size).save(OUT / f"icon-{size}.png")
    crop(512, size).save(OUT / f"icon-maskable-{size}.png")   # celý znak leží v bezpečnom kruhu 80 %
crop(420, 180).save(OUT / "apple-touch-icon.png")
crop(420, 96).save(OUT / "icon-96.png")
crop(340, 48).convert("RGBA").save(WEB / "src/app/favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])
crop(340, 32).save(OUT / "icon-32.png")

# Úvodná obrazovka na iPhone: znak v strede tmavej plochy s mäkkým prechodom okraja
SPLASH = [(1320, 2868), (1290, 2796), (1206, 2622), (1179, 2556), (1284, 2778), (1170, 2532), (1242, 2688), (1125, 2436), (828, 1792), (750, 1334)]
for w, h in SPLASH:
    n = round(w * 0.62)
    mask = Image.new("L", (n, n), 0)
    mask.paste(255, (n // 9, n // 9, n - n // 9, n - n // 9))
    mask = mask.filter(ImageFilter.GaussianBlur(n / 26))
    page = Image.new("RGB", (w, h), BG)
    page.paste(crop(512, n), ((w - n) // 2, (h - n) // 2 - h // 40), mask)
    page.save(OUT / f"splash-{w}x{h}.jpg", quality=84, optimize=True)
