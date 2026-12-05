"""把原始立绘处理成桌宠用的透明 PNG：绿幕抠像 -> 裁边 -> 统一尺寸。

用法：python tools/prep_assets.py
原始图放在 assets/raw/，输出到 assets/。
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image

RAW = Path(__file__).resolve().parent.parent / "assets" / "raw"
OUT = Path(__file__).resolve().parent.parent / "assets"
TARGET = 512


def has_alpha(im: Image.Image) -> bool:
    if im.mode != "RGBA":
        return False
    return im.getchannel("A").getextrema()[0] < 200


def chroma_green(im: Image.Image) -> Image.Image:
    """去掉 #00FF00 绿幕，并对边缘做去溢色处理。"""
    arr = np.array(im.convert("RGBA")).astype(np.int16)
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]

    key = (g > 110) & (g > r + 40) & (g > b + 40)
    arr[..., 3] = np.where(key, 0, arr[..., 3])

    # 半透明过渡带：绿明显但仍算角色，把绿色压到与红蓝同级，去掉绿边
    spill = (~key) & (g > np.maximum(r, b))
    arr[..., 1] = np.where(spill, np.maximum(r, b), arr[..., 1])

    arr = np.clip(arr, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def trim(im: Image.Image, pad: int = 8) -> Image.Image:
    bbox = im.getbbox()
    if not bbox:
        return im
    l, t, r, b = bbox
    l, t = max(0, l - pad), max(0, t - pad)
    r, b = min(im.width, r + pad), min(im.height, b + pad)
    return im.crop((l, t, r, b))


def normalize(im: Image.Image, target: int = TARGET) -> Image.Image:
    scale = min(target / im.width, target / im.height)
    size = (max(1, round(im.width * scale)), max(1, round(im.height * scale)))
    return im.resize(size, Image.LANCZOS)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for src in sorted(RAW.glob("*.png")):
        im = Image.open(src).convert("RGBA")
        if not has_alpha(im):
            im = chroma_green(im)
        im = normalize(trim(im))
        dst = OUT / f"{src.stem}.png"
        im.save(dst, optimize=True)
        print(f"{src.name} -> {dst.name} {im.size} {dst.stat().st_size // 1024}KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())