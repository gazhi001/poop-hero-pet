"""本地合成音效（纯 numpy，不联网），输出到 assets/sfx/*.wav。

音效清单：
    splat   命中/糊上污渍
    plop    放下/挪图标
    whoosh  投掷出手
    fly     拉屎飞行时的持续风声
    boom    屎雷炸开
    crunch  啃图标
    ding    得分 / 连击
    pop     蹦一下 / 气泡
    wipe    擦污渍
"""
from __future__ import annotations

from pathlib import Path

import numpy as np


SR = 44100
OUT = Path(__file__).resolve().parent.parent / "assets" / "sfx"


def write(path: Path, data: np.ndarray, peak: float = 0.82) -> None:
    import wave

    data = np.asarray(data, dtype=np.float64)
    m = np.max(np.abs(data)) or 1.0
    data = data / m * peak
    pcm = (data * 32767).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes(pcm.tobytes())


def t(dur: float) -> np.ndarray:
    return np.arange(int(SR * dur)) / SR


def noise(n: int, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.standard_normal(n)


def lowpass(x: np.ndarray, k: int) -> np.ndarray:
    if k <= 1:
        return x
    kernel = np.ones(k) / k
    return np.convolve(x, kernel, mode="same")


def highpass(x: np.ndarray, k: int) -> np.ndarray:
    return x - lowpass(x, k)


def sweep_sine(f0: float, f1: float, dur: float, decay: float = 3.0) -> np.ndarray:
    tt = t(dur)
    f = np.linspace(f0, f1, tt.size)
    phase = 2 * np.pi * np.cumsum(f) / SR
    return np.sin(phase) * np.exp(-decay * tt)


def splat() -> np.ndarray:
    tt = t(0.42)
    body = lowpass(noise(tt.size, 11), 24) * np.exp(-14 * tt)
    thump = sweep_sine(190, 55, 0.42, 9.0) * 0.9
    wet = highpass(noise(tt.size, 12), 6) * np.exp(-30 * tt) * 0.35
    return body + thump + wet


def plop() -> np.ndarray:
    tt = t(0.18)
    s = sweep_sine(760, 260, 0.18, 22.0)
    return s + 0.25 * lowpass(noise(tt.size, 3), 40) * np.exp(-40 * tt)


def whoosh() -> np.ndarray:
    tt = t(0.34)
    n = noise(tt.size, 21)
    band = highpass(lowpass(n, 14), 4)
    env = np.exp(-6.5 * tt) * (1 - np.exp(-60 * tt))
    return band * env


def fly() -> np.ndarray:
    tt = t(0.9)
    n = noise(tt.size, 33)
    band = highpass(lowpass(n, 10), 3)
    wob = 0.65 + 0.35 * np.sin(2 * np.pi * 7.5 * tt)
    env = np.sin(np.pi * np.clip(tt / 0.9, 0, 1)) ** 0.6
    return band * env * wob


def boom() -> np.ndarray:
    tt = t(0.75)
    thump = sweep_sine(120, 32, 0.75, 5.5)
    burst = lowpass(noise(tt.size, 44), 30) * np.exp(-9 * tt)
    crack = highpass(noise(tt.size, 45), 5) * np.exp(-34 * tt) * 0.5
    return thump * 1.1 + burst + crack


def crunch() -> np.ndarray:
    tt = t(0.36)
    out = np.zeros(tt.size)
    for i, off in enumerate((0.0, 0.09, 0.19)):
        start = int(off * SR)
        seg = highpass(noise(tt.size - start, 50 + i), 3) * np.exp(-55 * tt[: tt.size - start])
        out[start:] += seg * (0.9 - 0.2 * i)
    return out


def ding() -> np.ndarray:
    tt = t(0.5)
    a = np.sin(2 * np.pi * 880 * tt) * np.exp(-6 * tt)
    b = np.sin(2 * np.pi * 1320 * tt) * np.exp(-9 * tt) * 0.6
    c = np.sin(2 * np.pi * 1760 * tt) * np.exp(-14 * tt) * 0.3
    return a + b + c


def pop() -> np.ndarray:
    tt = t(0.13)
    return sweep_sine(430, 980, 0.13, 30.0)


def wipe() -> np.ndarray:
    tt = t(0.28)
    n = noise(tt.size, 77)
    band = lowpass(n, 18)
    env = np.exp(-9 * tt)
    return band * env


def main() -> None:
    items = {
        "splat": splat,
        "plop": plop,
        "whoosh": whoosh,
        "fly": fly,
        "boom": boom,
        "crunch": crunch,
        "ding": ding,
        "pop": pop,
        "wipe": wipe,
    }
    for name, fn in items.items():
        write(OUT / f"{name}.wav", fn())
        print("wrote", name)


if __name__ == "__main__":
    main()