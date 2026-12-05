"""音效播放（Win32 MCI）+ 语音播报（Windows 本地 TTS）。

全部本地，不联网。MCI 可以同时叠多条轨道，所以连发时不会互相掐断。
"""
from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SFX_DIR = Path(__file__).resolve().parent.parent / "assets" / "sfx"

_winmm = ctypes.WinDLL("winmm", use_last_error=True)
_winmm.mciSendStringW.restype = ctypes.c_uint
_winmm.mciSendStringW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p]

_MCI_OK = 0


def _mci(cmd: str) -> int:
    try:
        return int(_winmm.mciSendStringW(cmd, None, 0, None))
    except Exception:
        return -1


class SoundBoard:
    """9 个音效 + 10 条混音轨道。"""

    NAMES = ("splat", "plop", "whoosh", "fly", "boom", "crunch", "ding", "pop", "wipe")

    def __init__(self, volume: float = 0.7, tracks: int = 10) -> None:
        self.enabled = True
        self.volume = max(0.0, min(1.0, float(volume)))
        self.tracks = [f"phpet{i}" for i in range(tracks)]
        self.opened: dict[str, str] = {}
        self.i = 0
        self.last_played: dict[str, float] = {}

    # ---------- 内部 ----------
    def _open(self, alias: str, name: str) -> bool:
        path = SFX_DIR / f"{name}.wav"
        if not path.exists():
            return False
        _mci(f"close {alias}")
        if _mci(f'open "{path}" type waveaudio alias {alias}') != _MCI_OK:
            return False
        self.opened[alias] = name
        return True

    # ---------- 对外 ----------
    def play(self, name: str, gain: float = 1.0, min_gap: float = 0.035) -> None:
        if not self.enabled or self.volume <= 0.001:
            return
        now = time.time()
        if now - self.last_played.get(name, 0.0) < min_gap:
            return
        self.last_played[name] = now
        alias = self.tracks[self.i]
        self.i = (self.i + 1) % len(self.tracks)
        if self.opened.get(alias) != name and not self._open(alias, name):
            return
        vol = int(max(0.0, min(1.0, self.volume * gain)) * 1000)
        _mci(f"setaudio {alias} volume to {vol}")
        _mci(f"seek {alias} to start")
        _mci(f"play {alias}")

    def set_volume(self, v: float) -> None:
        self.volume = max(0.0, min(1.0, float(v)))

    def close(self) -> None:
        for alias in self.tracks:
            _mci(f"close {alias}")
        self.opened.clear()


_TTS_SCRIPT = r"""
$ErrorActionPreference = 'SilentlyContinue'
try { [Console]::InputEncoding = [System.Text.Encoding]::UTF8 } catch {}
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.Rate = 4
$s.Volume = 92
try { $s.SelectVoice('Microsoft Huihui') } catch {}
while ($true) {
    $line = [Console]::In.ReadLine()
    if ($null -eq $line) { break }
    $line = $line.Trim()
    if ($line.Length -eq 0) { continue }
    if ($line.StartsWith('@@vol:')) { $s.Volume = [int]$line.Substring(6); continue }
    if ($line.StartsWith('@@shut')) { $s.SpeakAsyncCancelAll(); continue }
    $s.SpeakAsyncCancelAll()
    $s.SpeakAsync($line) | Out-Null
}
"""


class Voice:
    """Windows 自带语音合成（Microsoft Huihui 中文女声），走一个常驻进程。"""

    def __init__(self, enabled: bool = True, volume: float = 0.85) -> None:
        self.enabled = bool(enabled)
        self.volume = max(0.0, min(1.0, float(volume)))
        self.proc: subprocess.Popen | None = None
        self._script_path: str | None = None
        self._last = 0.0
        self._last_text = ""

    # ---------- 内部 ----------
    def _ps(self) -> str | None:
        for exe in ("pwsh", "powershell"):
            path = shutil.which(exe)
            if path:
                return path
        return None

    def _ensure(self) -> bool:
        if self.proc is not None and self.proc.poll() is None:
            return True
        exe = self._ps()
        if not exe:
            return False
        if not self._script_path:
            fd, path = tempfile.mkstemp(suffix=".ps1", prefix="poop_tts_")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(_TTS_SCRIPT)
            self._script_path = path
        flags = 0
        if sys.platform == "win32":
            flags = 0x08000000  # CREATE_NO_WINDOW
        try:
            self.proc = subprocess.Popen(
                [exe, "-NoProfile", "-NoLogo", "-ExecutionPolicy", "Bypass", "-File", self._script_path],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="ignore",
                creationflags=flags,
            )
        except Exception:
            self.proc = None
            return False
        return True

    # ---------- 对外 ----------
    def say(self, text: str, min_gap: float = 0.8) -> None:
        if not self.enabled or self.volume <= 0.02:
            return
        text = (text or "").strip()
        if not text:
            return
        # 气泡里会有括号提示，念出来很怪，掐掉
        for cut in ("（点气泡复制", "（"):
            idx = text.find(cut)
            if idx > 0:
                text = text[:idx]
        text = text.replace("，", "，").strip(" 　")
        if len(text) < 2:
            return
        now = time.time()
        if now - self._last < min_gap or text == self._last_text:
            return
        self._last = now
        self._last_text = text
        if not self._ensure() or self.proc is None or self.proc.stdin is None:
            return
        try:
            self.proc.stdin.write(f"@@vol:{int(self.volume * 100)}\n")
            self.proc.stdin.write(text + "\n")
            self.proc.stdin.flush()
        except Exception:
            self.proc = None

    def set_volume(self, v: float) -> None:
        self.volume = max(0.0, min(1.0, float(v)))
        if self.proc and self.proc.stdin:
            try:
                self.proc.stdin.write(f"@@vol:{int(self.volume * 100)}\n")
                self.proc.stdin.flush()
            except Exception:
                pass

    def set_enabled(self, on: bool) -> None:
        self.enabled = bool(on)
        if not on and self.proc and self.proc.stdin:
            try:
                self.proc.stdin.write("@@shut\n")
                self.proc.stdin.flush()
            except Exception:
                pass

    def close(self) -> None:
        if self.proc is not None:
            try:
                self.proc.stdin.close()
            except Exception:
                pass
            try:
                self.proc.terminate()
            except Exception:
                pass
            self.proc = None
        if self._script_path:
            try:
                os.remove(self._script_path)
            except Exception:
                pass
            self._script_path = None