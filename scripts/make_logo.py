from PIL import Image, ImageOps
import sys
import os

ROOT = os.path.dirname(os.path.dirname(__file__))
INPUT = os.path.join(ROOT, 'assets', 'img', 'photography-logo.png')
OUT_DIR = os.path.join(ROOT, 'assets', 'img')

if not os.path.exists(INPUT):
    print(f"Input not found: {INPUT}")
    sys.exit(2)

os.makedirs(OUT_DIR, exist_ok=True)

with Image.open(INPUT) as im:
    # convert to RGBA to preserve alpha
    im = im.convert('RGBA')
    # make square by center-cropping
    size = min(im.width, im.height)
    im = ImageOps.fit(im, (size, size), centering=(0.5, 0.5))
    # save base logo 512x512
    logo512 = im.resize((512, 512), Image.LANCZOS)
    logo_path = os.path.join(OUT_DIR, 'logo.png')
    logo512.save(logo_path, optimize=True)

    # save small 64x64
    logo64 = im.resize((64, 64), Image.LANCZOS)
    logo64.save(os.path.join(OUT_DIR, 'logo_64.png'), optimize=True)

    # save favicon.ico (multiple sizes)
    favicon_sizes = [(16,16),(32,32),(48,48)]
    icons = [im.resize(s, Image.LANCZOS) for s in favicon_sizes]
    favicon_path = os.path.join(OUT_DIR, 'favicon.ico')
    icons[0].save(favicon_path, format='ICO', sizes=favicon_sizes)

print('Created:', logo_path, 'logo_64.png', 'favicon.ico')
