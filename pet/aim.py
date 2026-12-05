"""瞄准模式：全屏准星，想扔哪扔哪。

进入后：移动鼠标瞄准，左键投掷（可连续），滚轮或数字键换招式，右键 / ESC 退出。
悬停到桌面图标上会高亮图标名，命中即"糊上"。
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QCursor,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QWidget

from .arsenal import ICON_H, ICON_W, MOVE_ORDER, MOVES


class AimOverlay(QWidget):
    def __init__(self, pet) -> None:
        super().__init__(None)
        self.pet = pet
        self.index = 0
        self.cursor = QCursor.pos()
        self.cooldown = 0.0
        self.hover_icon = None
        screen = QGuiApplication.screenAt(self.cursor) or QGuiApplication.primaryScreen()
        self._geo = screen.geometry()
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self.setCursor(Qt.BlankCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setGeometry(self._geo)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(33)

    # ---------- 状态 ----------
    @property
    def move(self):
        return MOVES[MOVE_ORDER[self.index % len(MOVE_ORDER)]]

    def _tick(self) -> None:
        self.cursor = QCursor.pos()
        if self.cooldown > 0:
            self.cooldown -= 0.033
        self.hover_icon = self.pet.arsenal._icon_at(self.cursor)
        self.update()

    def _cycle(self, step: int) -> None:
        self.index = (self.index + step) % len(MOVE_ORDER)
        self.pet.say(f"换成「{self.move.name}」：{self.move.desc}", seconds=1.8)
        self.update()

    # ---------- 事件 ----------
    def mouseMoveEvent(self, e) -> None:
        self.cursor = e.globalPosition().toPoint()
        self.update()

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.RightButton:
            self.close()
            return
        if e.button() == Qt.LeftButton and self.cooldown <= 0:
            self.cooldown = 0.22
            self.pet.arsenal.fire(self.move.name, e.globalPosition().toPoint())

    def wheelEvent(self, e) -> None:
        self._cycle(1 if e.angleDelta().y() < 0 else -1)

    def keyPressEvent(self, e) -> None:
        key = e.key()
        if key in (Qt.Key_Escape, Qt.Key_Return, Qt.Key_Enter):
            self.close()
            return
        if key == Qt.Key_Tab:
            self._cycle(1)
            return
        if Qt.Key_1 <= key <= Qt.Key_9:
            idx = key - Qt.Key_1
            if idx < len(MOVE_ORDER):
                self.index = idx
                self.pet.say(f"「{self.move.name}」：{self.move.desc}", seconds=1.8)
                self.update()

    def closeEvent(self, e) -> None:
        self.timer.stop()
        super().closeEvent(e)

    # ---------- 绘制 ----------
    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.fillRect(self.rect(), QColor(0, 0, 0, 26))

        pos = self.mapFromGlobal(self.cursor)
        origin = self.pet.mouth_point() - self._geo.topLeft()

        # 抛物线预览
        path = QPainterPath()
        path.moveTo(origin)
        mid = QPointF((origin.x() + pos.x()) / 2, min(origin.y(), pos.y()) - self.move.arc)
        path.quadTo(mid, QPointF(pos))
        pen = QPen(QColor(255, 235, 200, 170), 2, Qt.DashLine)
        pen.setDashPattern([5, 6])
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)

        # 悬停图标高亮
        if self.hover_icon is not None:
            ic = self.hover_icon
            lf = self.pet._to_logical(ic.x, ic.y)
            rect = QRect(lf - self._geo.topLeft(), QPoint(ICON_W, ICON_H))
            p.setPen(QPen(QColor(255, 90, 60, 220), 2))
            p.setBrush(QColor(255, 90, 60, 40))
            p.drawRoundedRect(rect, 8, 8)
            self._label(p, QPoint(rect.center().x(), rect.top() - 16),
                        f"目标：{ic.name}", QColor(255, 90, 60, 235))

        # 准星
        p.setPen(QPen(QColor(255, 255, 255, 235), 2))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(pos, 16, 16)
        p.setPen(QPen(QColor(230, 60, 40, 235), 2))
        p.drawLine(pos + QPoint(-26, 0), pos + QPoint(-8, 0))
        p.drawLine(pos + QPoint(8, 0), pos + QPoint(26, 0))
        p.drawLine(pos + QPoint(0, -26), pos + QPoint(0, -8))
        p.drawLine(pos + QPoint(0, 8), pos + QPoint(0, 26))
        p.setBrush(QColor(230, 60, 40, 235))
        p.setPen(Qt.NoPen)
        p.drawEllipse(pos, 3, 3)

        # 顶部 HUD
        self._hud(p)

    def _label(self, p: QPainter, center: QPoint, text: str, color: QColor) -> None:
        f = QFont("微软雅黑", 9)
        f.setBold(True)
        p.setFont(f)
        w = p.fontMetrics().horizontalAdvance(text) + 18
        rect = QRectF(center.x() - w / 2, center.y() - 13, w, 26)
        p.setPen(QPen(QColor(43, 29, 18, 220), 1.6))
        p.setBrush(QColor(255, 253, 246, 238))
        p.drawRoundedRect(rect, 9, 9)
        p.setPen(color)
        p.drawText(rect, Qt.AlignCenter, text)

    def _hud(self, p: QPainter) -> None:
        move = self.move
        line1 = f"招式：{move.name}    ·    {move.desc}"
        line2 = "左键投掷 · 滚轮/1-9 换招 · 右键或 ESC 退出"
        f = QFont("微软雅黑", 10)
        f.setBold(True)
        p.setFont(f)
        w = max(p.fontMetrics().horizontalAdvance(line1),
                p.fontMetrics().horizontalAdvance(line2)) + 40
        h = 66
        x = (self.width() - w) / 2
        rect = QRectF(x, 26, w, h)
        p.setPen(QPen(QColor(43, 29, 18, 230), 2))
        p.setBrush(QColor(255, 253, 246, 240))
        p.drawRoundedRect(rect, 14, 14)

        p.setPen(QColor("#B3261E"))
        p.drawText(QRectF(x + 20, 34, w - 40, 24), Qt.AlignLeft | Qt.AlignVCenter, line1)

        f2 = QFont("微软雅黑", 8)
        p.setFont(f2)
        p.setPen(QColor("#6B5B49"))
        p.drawText(QRectF(x + 20, 58, w - 40, 22), Qt.AlignLeft | Qt.AlignVCenter, line2)