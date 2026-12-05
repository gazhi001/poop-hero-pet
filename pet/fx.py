"""特效层：飞行物、污渍、计分板。

- Shot：沿折线飞行，支持弧线、自旋、反弹、分裂
- Dirt：糊在桌面上的污渍，点一下可以擦掉
- Scoreboard：右上角小计分板，显示得分、连击、称号
"""
from __future__ import annotations

import math
import random

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

_ALIVE: dict[int, QWidget] = {}


def keep(w: QWidget) -> QWidget:
    """顶层窗口无父对象，必须自己持有引用，否则会被 Python 回收。"""
    _ALIVE[id(w)] = w
    w.setAttribute(Qt.WA_DeleteOnClose, True)
    w.destroyed.connect(lambda *_, i=id(w): _ALIVE.pop(i, None))
    return w


class _Overlay(QWidget):
    def __init__(self, size: int, input_passthrough: bool = True) -> None:
        super().__init__(None)
        flags = (
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.NoDropShadowWindowHint
        )
        if input_passthrough:
            flags |= Qt.WindowTransparentForInput
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        if input_passthrough:
            self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setFixedSize(size, size)


class Shot(_Overlay):
    """沿折线飞行的投掷物。"""

    def __init__(self, pix: QPixmap, path: list[QPointF], size: int, spin: float,
                 arc: float, on_arrive) -> None:
        super().__init__(size)
        self.pix = pix
        self.path = [QPointF(p) for p in path]
        self.seg = 0
        self.t = 0.0
        self.spin = spin
        self.angle = 0.0
        self.arc = arc
        self.on_arrive = on_arrive
        self.setWindowOpacity(1.0)
        self.seg_time = max(0.14, self._seg_len(0) / 2400.0 + 0.16)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._step)
        self.timer.start(16)
        self.move(self._pos_at(0, 0.0).toPoint() - QPoint(size // 2, size // 2))
        self.show()

    def _seg_len(self, i: int) -> float:
        if i + 1 >= len(self.path):
            return 0.0
        a, b = self.path[i], self.path[i + 1]
        return math.hypot(b.x() - a.x(), b.y() - a.y())

    def _pos_at(self, seg: int, t: float) -> QPointF:
        a, b = self.path[seg], self.path[seg + 1]
        x = a.x() + (b.x() - a.x()) * t
        y = a.y() + (b.y() - a.y()) * t
        if self.arc:
            y -= self.arc * math.sin(math.pi * t)
        return QPointF(x, y)

    def _step(self) -> None:
        self.t += 0.016 / self.seg_time
        self.angle += self.spin * 0.016
        if self.t >= 1.0:
            self.seg += 1
            self.t = 0.0
            if self.seg >= len(self.path) - 1:
                self.timer.stop()
                end = self.path[-1]
                cb = self.on_arrive
                self.close()
                if cb:
                    cb(end)
                return
            self.seg_time = max(0.14, self._seg_len(self.seg) / 2400.0 + 0.16)
        pos = self._pos_at(self.seg, min(self.t, 1.0))
        self.move(pos.toPoint() - QPoint(self.width() // 2, self.height() // 2))
        self.update()

    def paintEvent(self, _e) -> None:
        if self.pix.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.translate(self.width() / 2, self.height() / 2)
        p.rotate(self.angle)
        s = min(self.width() / self.pix.width(), self.height() / self.pix.height())
        w = self.pix.width() * s
        h = self.pix.height() * s
        p.drawPixmap(QRectF(-w / 2, -h / 2, w, h), self.pix, QRectF(self.pix.rect()))


class Dirt(_Overlay):
    """糊在桌面上的一摊，点一下擦掉。"""

    def __init__(self, center: QPoint, radius: int, life: float = 0.0,
                 on_clean=None) -> None:
        super().__init__(radius * 2, input_passthrough=False)
        self.radius = radius
        self.seed = random.randint(0, 9999)
        self.on_clean = on_clean
        self.life = life
        self.max_life = life
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self.setMouseTracking(False)
        self.setCursor(Qt.PointingHandCursor)
        self.move(center - QPoint(radius, radius))
        self.setWindowOpacity(0.95)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._step)
        if life > 0:
            self.timer.start(200)
        self.show()

    def _step(self) -> None:
        self.life -= 0.2
        if self.life <= 0:
            self.timer.stop()
            self.close()
            return
        if self.life < 2.0:
            self.setWindowOpacity(max(0.0, self.life / 2.0) * 0.95)

    def clean(self) -> None:
        cb = self.on_clean
        self.timer.stop()
        self.close()
        if cb:
            cb()

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.LeftButton:
            self.clean()

    def paintEvent(self, _e) -> None:
        rng = random.Random(self.seed)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        c = self.width() / 2
        main = QRadialGradient(c, c, self.radius)
        main.setColorAt(0.0, QColor(108, 66, 32, 242))
        main.setColorAt(0.85, QColor(78, 47, 21, 232))
        main.setColorAt(1.0, QColor(60, 35, 15, 0))
        p.setBrush(main)
        p.drawEllipse(QRectF(c * 0.28, c * 0.42, c * 1.44, self.radius * 1.05))
        for _ in range(10):
            r = rng.uniform(self.radius * 0.1, self.radius * 0.3)
            ang = rng.uniform(0, math.tau)
            dist = rng.uniform(self.radius * 0.5, self.radius * 0.95)
            x = c + math.cos(ang) * dist
            y = c + math.sin(ang) * dist * 0.6
            p.setBrush(QColor(96, 58, 28, rng.randint(190, 240)))
            p.drawEllipse(QRectF(x - r, y - r * 0.72, r * 2, r * 1.44))
        for _ in range(6):
            ang = rng.uniform(0, math.tau)
            dist = rng.uniform(self.radius * 1.0, self.radius * 1.25)
            r = rng.uniform(2.0, 5.0)
            p.setBrush(QColor(92, 56, 26, 200))
            p.drawEllipse(QRectF(c + math.cos(ang) * dist - r,
                                 c + math.sin(ang) * dist - r, r * 2, r * 2))


class Scoreboard(QWidget):
    """右上角小计分板，命中时自动出现，闲置一会儿自己淡出。"""

    W, H = 196, 92
    WIDTH = 196
    HEIGHT = 92

    def __init__(self, screen_geo) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
            | Qt.WindowTransparentForInput | Qt.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setFixedSize(self.W, self.H)
        self.score = 0
        self.combo = 0
        self.title = "路人"
        self.combo_flash = 0.0
        self.x = screen_geo.right() - self.W - 24
        self.y = screen_geo.top() + 24
        self.move(int(self.x), int(self.y))
        self.hide_timer = QTimer(self)
        self.hide_timer.setSingleShot(True)
        self.hide_timer.timeout.connect(self.hide)

    def update_score(self, score: int, combo: int, title: str) -> None:
        self.score = score
        self.combo = combo
        self.title = title
        self.combo_flash = 1.0
        self.show()
        self.raise_()
        self.hide_timer.start(4200)
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(QRectF(1.5, 1.5, self.W - 3, self.H - 3), 14, 14)
        p.setPen(QPen(QColor("#2b1d12"), 2))
        p.setBrush(QColor(255, 253, 246, 235))
        p.drawPath(path)

        p.setPen(QColor("#2b1d12"))
        f = QFont("微软雅黑", 8)
        p.setFont(f)
        p.drawText(QRectF(14, 8, 120, 18), Qt.AlignLeft | Qt.AlignVCenter, "观众评分")

        f2 = QFont("微软雅黑", 22)
        f2.setBold(True)
        p.setFont(f2)
        p.setPen(QColor("#B3261E"))
        p.drawText(QRectF(12, 24, 110, 34), Qt.AlignLeft | Qt.AlignVCenter, str(self.score))

        if self.combo >= 2:
            f3 = QFont("微软雅黑", 11)
            f3.setBold(True)
            p.setFont(f3)
            p.setPen(QColor("#C2410C"))
            p.drawText(QRectF(112, 26, 74, 30), Qt.AlignRight | Qt.AlignVCenter,
                       f"连击 x{self.combo}")

        f4 = QFont("微软雅黑", 9)
        p.setFont(f4)
        p.setPen(QColor("#6B5B49"))
        p.drawText(QRectF(14, 62, self.W - 28, 20), Qt.AlignLeft | Qt.AlignVCenter,
                   f"当前称号：{self.title}")