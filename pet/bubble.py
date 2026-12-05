"""对话气泡：圆角卡通气泡，点一下可以把建议回复复制到剪贴板。"""
from __future__ import annotations

import time

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QLabel, QWidget

MAX_W = 300
PAD_X = 14
PAD_Y = 10
TAIL = 10


class Bubble(QWidget):
    def __init__(self, pet) -> None:
        super().__init__(None)
        self.pet = pet
        self.copy_text: str | None = None
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setCursor(Qt.PointingHandCursor)
        self.label = QLabel(self)
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.PlainText)
        f = QFont("微软雅黑", 10)
        f.setBold(True)
        self.label.setFont(f)
        self.label.setStyleSheet("color:#2b1d12; background: transparent;")
        self.label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.hide_timer = QTimer(self)
        self.hide_timer.setSingleShot(True)
        self.hide_timer.timeout.connect(self.hide)
        self._hint = None

    # ---- 内容与尺寸 ----
    def show_text(self, text: str, seconds: float = 6.0, copy_text: str | None = None,
                  hint: str | None = None) -> None:
        if not text:
            return
        self.copy_text = copy_text
        self._hint = hint
        body = text
        if hint:
            body = f"{text}\n{hint}"
        self.label.setText(body)
        self._relayout(body)
        self.reposition()
        self.show()
        self.raise_()
        self.hide_timer.start(int(seconds * 1000))

    def _relayout(self, body: str) -> None:
        fm = QFontMetrics(self.label.font())
        lines = body.split("\n")
        widest = max(fm.horizontalAdvance(l) for l in lines) if lines else 0
        w = min(MAX_W, max(90, widest + 4))
        self.label.setFixedWidth(w)
        h = self.label.heightForWidth(w)
        self.label.setFixedHeight(max(h, fm.height()))
        total_w = w + PAD_X * 2
        total_h = self.label.height() + PAD_Y * 2 + TAIL
        self.label.move(PAD_X, PAD_Y)
        self.setFixedSize(total_w, total_h)

    def reposition(self) -> None:
        pet = self.pet
        scr = pet.screen()
        geo = scr.availableGeometry() if scr else self.rect()
        x = pet.x() + pet.width() // 2 - self.width() // 2
        x = max(geo.left() + 4, min(x, geo.right() - self.width() - 4))
        y = pet.y() - self.height() + 6
        if y < geo.top() + 4:
            y = pet.y() + pet.height() - 12
        self.move(QPoint(x, y))

    # ---- 绘制 ----
    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w = self.width()
        h = self.height()
        body = QRectF(1.5, 1.5, w - 3, h - 3 - TAIL)

        path = QPainterPath()
        path.addRoundedRect(body, 14, 14)
        cx = w / 2
        tail = QPainterPath()
        tail.moveTo(cx - 9, body.bottom() - 1)
        tail.lineTo(cx + 1, h - 2)
        tail.lineTo(cx + 9, body.bottom() - 1)
        tail.closeSubpath()
        path = path.united(tail)

        p.setPen(QPen(QColor("#2b1d12"), 2))
        p.setBrush(QColor("#FFFDF6"))
        p.drawPath(path.simplified())

    def mousePressEvent(self, _e) -> None:
        if self.copy_text:
            text = self.copy_text
            # 先登记到桌宠，避免复制动作又触发一次剪贴板接梗
            self.pet.last_clip = text
            self.pet.last_clip_at = time.time()
            QApplication.clipboard().setText(text)
            self.label.setText(f"已复制，去粘贴吧 ✔\n{text}")
            self.copy_text = None
            self.hide_timer.start(2200)