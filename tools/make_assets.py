"""Generate the sample images used by the examples and the offline demo site.

Run:  python tools/make_assets.py
"""
import math
import os

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def sunset(w=640, h=420):
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h
        d.line([(0, y), (w, y)], fill=(int(255 - 90 * t), int(120 + 60 * t), int(80 + 150 * t)))
    d.ellipse([w * 0.58, h * 0.18, w * 0.82, h * 0.18 + w * 0.24], fill=(255, 222, 120))
    for i, c in enumerate([(70, 60, 110), (50, 45, 90), (30, 30, 60)]):
        pts = [(0, h)]
        for x in range(0, w + 1, 20):
            pts.append((x, h * (0.62 + 0.1 * i) - 40 * math.sin(x / (90 + 30 * i) + i)))
        pts.append((w, h))
        d.polygon(pts, fill=c)
    return img


def rings(w=400, h=300, hue=0):
    img = Image.new("RGB", (w, h), (245, 240, 230))
    d = ImageDraw.Draw(img)
    for r in range(150, 0, -15):
        k = r / 150
        col = [(int(230 * k), 90, int(200 * (1 - k))), (60, int(200 * k), 160),
               (int(250 * k), int(180 * k), 40), (90, 110, int(240 * k))][hue % 4]
        d.ellipse([w / 2 - r, h / 2 - r, w / 2 + r, h / 2 + r], fill=col)
    return img


def stripes(w=400, h=300, seed=1):
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    for x in range(0, w, 25):
        d.rectangle([x, 0, x + 24, h], fill=((x * 3 + 50 * seed) % 256, (x * 7) % 256, (200 - x) % 256))
    d.ellipse([120, 70, 280, 230], fill=(250, 250, 250))
    return img


def main():
    assets = os.path.join(ROOT, "examples", "assets")
    site_img = os.path.join(ROOT, "examples", "site", "img")
    os.makedirs(assets, exist_ok=True)
    os.makedirs(site_img, exist_ok=True)
    sunset().save(os.path.join(assets, "sunset.png"))
    for i in range(4):
        (rings(hue=i) if i % 2 == 0 else stripes(seed=i)).save(
            os.path.join(site_img, f"art{i + 1}.png"))
    print("assets written")


if __name__ == "__main__":
    main()
