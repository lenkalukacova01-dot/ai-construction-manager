"""Zo snímok (blender/scene.py anim <priečinok> 960 960 20) zloží slučku na prihlásenie.

Snímky sú polovica kyvadlového pohybu, druhá polovica je tá istá odzadu, preto slučka nadväzuje presne.
Video nemá priehľadnosť, takže sa pečie na farbu pozadia pre svetlý a tmavý režim a okraj scény odreže maska.
Použitie: python make_video.py <priečinok so snímkami> <apps/web/public/media>
"""
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

BACKGROUND = {"svetla": (251, 242, 230), "tmava": (32, 38, 47)}   # horná polovica .auth-scene v globals.css
FPS = 20

src, out = Path(sys.argv[1]), Path(sys.argv[2])
half = sorted(src.glob("[0-9][0-9][0-9].png"))
frames = half + half[-2:0:-1]
assert len(half) == 71 and len(frames) == 140, len(half)

union = None
images = {}
for f in half:
    im = Image.open(f).convert("RGBA")
    images[f] = im
    a = np.asarray(im)[..., 3]
    union = a if union is None else np.maximum(union, a)
mask = Image.fromarray(np.where(union > 40, 255, 0).astype("uint8")).filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(1.2))
white = Image.new("RGBA", mask.size, (255, 255, 255, 0))
white.putalpha(mask)
white.save(out / "slucka-maska.webp", quality=60, method=6)

for name, bg in BACKGROUND.items():
    flat = {f: Image.alpha_composite(Image.new("RGBA", im.size, (*bg, 255)), im).convert("RGB").tobytes() for f, im in images.items()}
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "960x960", "-r", str(FPS), "-i", "-",
                          "-an", "-c:v", "libx264", "-preset", "slow", "-crf", "23", "-vf", "scale=out_color_matrix=bt709:out_range=tv", "-pix_fmt", "yuv420p",
                          "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                          "-movflags", "+faststart", str(out / f"slucka-{name}.mp4")], stdin=subprocess.PIPE)
    for f in frames:
        p.stdin.write(flat[f])
    p.stdin.close()
    assert p.wait() == 0
