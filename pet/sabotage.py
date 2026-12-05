"""桌面破坏：啃图标、把图标扔飞、塞进回收站、搬回收站、一键复原。

全部走 Win32 的 LVM_SETITEMPOSITION，只动位置，不删用户的文件。
"""
from __future__ import annotations

import random
import time

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from . import winapi
from .arsenal import ICON_H, ICON_W

_BITE_ALIVE: list["BiteOverlay"] = []


class BiteOverlay(QWidget):
    """贴在图标上的咬痕贴纸，几十秒后自己消失。"""

    def __init__(self, x: int, y: int, seed: int = 0) -> None:
        flags = (
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowTransparentForInput
            | Qt.NoDropShadowWindowHint
        )
        super().__init__(None, flags)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setGeometry(x, y, ICON_W + 26, ICON_H + 20)
        self.rng = random.Random(seed or int(time.time() * 1000) % 99991)
        QTimer.singleShot(45000, self.close)
        _BITE_ALIVE.append(self)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        cx, cy = w * 0.5, h * 0.55

        # 牙印：沿右下一圈的锥形牙
        teeth = self.rng.randint(4, 6)
        base = self.rng.uniform(0.1, 0.6)
        for i in range(teeth):
            a = base + i * (1.5 / teeth)
            rx, ry = 24 + i * 2.5, 20 + i * 2.5
            tx, ty = cx + rx * 0.95, cy + ry * 0.75
            p.save()
            p.translate(tx, ty)
            p.rotate(self.rng.uniform(-40, 40))
            tri = QPolygonF([
                QPoint(-7, -9), QPoint(7, -9), QPoint(0, 7),
            ])
            p.setPen(QPen(QColor(60, 42, 28, 235), 2.2))
            p.setBrush(QColor(252, 248, 236, 240))
            p.drawPolygon(tri)
            p.restore()

        # 裂纹
        p.setPen(QPen(QColor(70, 45, 30, 220), 2.0))
        for _ in range(3):
            x0 = cx + self.rng.uniform(-10, 18)
            y0 = cy + self.rng.uniform(-12, 12)
            p.drawLine(
                int(x0), int(y0),
                int(x0 + self.rng.uniform(-18, 18)), int(y0 + self.rng.uniform(8, 26)),
            )

        # 碎渣
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(120, 84, 52, 210))
        for _ in range(5):
            r = self.rng.uniform(1.5, 3.0)
            p.drawEllipse(
                QRectF(cx + self.rng.uniform(-26, 26), cy + self.rng.uniform(6, 30), r, r)
            )


class Sabotage:
    """对桌面图标动手脚，并负责全部复原。"""

    def __init__(self, pet) -> None:
        self.pet = pet
        self.orig: dict[int, tuple[int, int, str]] = {}
        self.chewed: set[int] = set()
        self.flung: set[int] = set()
        self.binned: set[int] = set()
        self.bin_moved = False

    # ---------- 基础 ----------
    def icons(self) -> list[tuple[winapi.Icon, QPoint]]:
        return self.pet._icons_logical()

    def _remember(self, ic: winapi.Icon) -> None:
        if not self.orig:
            # 第一次动手前先记住全桌面的位置：动一个图标时系统会把邻居挤开，
            # 复原必须按整桌快照来，不然只能还原一半。
            self._snapshot()
        self.orig.setdefault(ic.index, (ic.x, ic.y, ic.name))

    def _snapshot(self) -> None:
        for it in winapi.desktop_icons():
            self.orig.setdefault(it.index, (it.x, it.y, it.name))

    def _phys(self, pt: QPoint) -> tuple[int, int]:
        d = self.pet.dpr() or 1.0
        return int(pt.x() * d), int(pt.y() * d)

    def bin_icon(self):
        for ic, pt in self.icons():
            if "回收站" in ic.name or "recycle" in ic.name.lower():
                return ic, pt
        return None

    def target_icon(self, skip_bin: bool = True):
        items = self.icons()
        if skip_bin:
            items = [(ic, pt) for ic, pt in items if "回收站" not in ic.name]
        return random.choice(items) if items else None

    # ---------- 动作 ----------
    def chew(self, ic: winapi.Icon, pt: QPoint) -> None:
        """咬几口：图标抖一抖，留下咬痕。"""
        self._remember(ic)
        self.chewed.add(ic.index)
        offsets = [(8, -6), (-7, 5), (6, 7), (-5, -8), (0, 0)]
        for i, (dx, dy) in enumerate(offsets):
            QTimer.singleShot(i * 70, lambda dx=dx, dy=dy: winapi.move_icon(ic.index, ic.x + dx, ic.y + dy))
        QTimer.singleShot(len(offsets) * 70, lambda: winapi.move_icon(ic.index, ic.x, ic.y))
        ov = BiteOverlay(pt.x() - 13, pt.y() - 10, seed=ic.index * 977 + int(time.time()) % 97)
        ov.show()
        self.pet.state = "throw"
        self.pet.action_until = time.time() + 0.7

    def fling(self, ic: winapi.Icon, pt: QPoint) -> None:
        """把图标甩出屏幕：连续几次甩动后飞出去。"""
        self._remember(ic)
        self.flung.add(ic.index)
        steps = 7
        d = self.pet.dpr() or 1.0
        for i in range(1, steps + 1):
            nx = ic.x - int(i * 70 / d)
            ny = ic.y - int(i * 22 / d)
            QTimer.singleShot(i * 55, lambda nx=nx, ny=ny: winapi.move_icon(ic.index, nx, ny))
        # 最终丢到屏幕外（负坐标），事后可复原
        QTimer.singleShot(steps * 55 + 80, lambda: winapi.move_icon(ic.index, -320, ic.y - 60))
        self.pet.state = "throw"
        self.pet.action_until = time.time() + 0.8

    def into_bin(self, ic: winapi.Icon, pt: QPoint) -> bool:
        """把图标塞进回收站（位置叠上去）。"""
        b = self.bin_icon()
        if not b:
            return False
        b_ic, b_pt = b
        self._remember(ic)
        self.binned.add(ic.index)
        n = len(self.binned)
        dx = b_pt.x() + random.randint(-8, 8)
        dy = b_pt.y() + random.randint(-6, 10) - (n % 3) * 4
        for i in range(1, 5):
            k = i / 4
            nx = int(ic.x + (dx * (self.pet.dpr() or 1.0) - ic.x) * k)
            ny = int(ic.y + (dy * (self.pet.dpr() or 1.0) - ic.y) * k)
            QTimer.singleShot(i * 60, lambda nx=nx, ny=ny: winapi.move_icon(ic.index, nx, ny))
        self.pet.state = "throw"
        self.pet.action_until = time.time() + 0.7
        return True

    def move_bin(self, to: QPoint) -> bool:
        b = self.bin_icon()
        if not b:
            return False
        b_ic, b_pt = b
        self._remember(b_ic)
        self.bin_moved = True
        tx, ty = self._phys(QPoint(to.x(), to.y()))
        for i in range(1, 6):
            k = i / 5
            nx = int(b_ic.x + (tx - b_ic.x) * k)
            ny = int(b_ic.y + (ty - b_ic.y) * k)
            QTimer.singleShot(i * 55, lambda nx=nx, ny=ny: winapi.move_icon(b_ic.index, nx, ny))
        self.pet.state = "throw"
        self.pet.action_until = time.time() + 0.7
        return True

    # ---------- 复原 ----------
    def restore(self, passes: int = 4) -> int:
        """把所有图标摆回原位。系统会自动挤开邻居，所以多刷几轮直到稳定。"""
        if not self.orig:
            return 0
        order = sorted(self.orig.items(), key=lambda kv: (kv[1][1], kv[1][0]))
        for _ in range(passes):
            for idx, (x, y, _name) in order:
                winapi.move_icon(idx, x, y)
                time.sleep(0.035)
            time.sleep(0.15)
            cur = {i.index: (i.x, i.y) for i in winapi.desktop_icons()}
            if all(cur.get(k) == (v[0], v[1]) for k, v in self.orig.items()):
                break
        for ov in list(_BITE_ALIVE):
            try:
                ov.close()
            except RuntimeError:
                pass
        _BITE_ALIVE.clear()
        done = len(self.orig)
        self.orig.clear()
        self.chewed.clear()
        self.flung.clear()
        self.binned.clear()
        self.bin_moved = False
        return done

    def dirty_count(self) -> int:
        return len(self.chewed) + len(self.flung) + len(self.binned) + (1 if self.bin_moved else 0)