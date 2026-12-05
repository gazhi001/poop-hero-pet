"""桌宠主窗口：透明置顶、动画状态机、拖拽、右键菜单、与桌面图标/聊天窗口互动。"""
from __future__ import annotations

import math
import random
import time
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QCursor,
    QGuiApplication,
    QIcon,
    QPainter,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from . import winapi
from .arsenal import ICON_H, ICON_W, MOVE_ORDER, MOVES, Arsenal
from .bubble import Bubble
from .sabotage import Sabotage
from .audio import SoundBoard, Voice

ASSETS = Path(__file__).resolve().parent.parent / "assets"
SPRITE_KEYS = ("idle", "run", "throw", "sleep")


class PetWindow(QWidget):
    def __init__(self, cfg: dict, brain, on_save=None) -> None:
        super().__init__(None)
        self.cfg = cfg
        self.brain = brain
        self.on_save = on_save

        self.size_px = int(cfg.get("scale", 240))
        self.follow = bool(cfg.get("follow_mouse", False))
        self.click_through = bool(cfg.get("click_through", False))
        self.clip_watch = bool(cfg.get("clipboard_watch", True))

        self.sprites = {}
        for key in SPRITE_KEYS:
            pm = QPixmap(str(ASSETS / f"{key}.png"))
            self.sprites[key] = pm
        self.bomb_pix = QPixmap(str(ASSETS / "bomb.png"))

        # 状态
        self.phase = 0.0
        self.state = "idle"
        self.facing = 1
        self.vy = 0.0
        self.dragging = False
        self.drag_offset = QPoint()
        self.path_target: QPoint | None = None
        self.path_speed = 480.0
        self.arrive_cb = None
        self.perch: QPoint | None = None
        self.asleep = False
        self.squash = 1.0
        self.action_until = 0.0
        self.last_interact = time.time()
        self.last_user = self.last_interact
        self.gravity_on = False          # 拖到哪就待在哪，不再自动掉回桌面底部
        self.auto_next = time.time() + 3.0
        self.auto_on = bool(cfg.get("auto_action", True))              # 三秒没人理就自己搞事
        self.flying = False
        self.next_chatter = time.time() + random.uniform(20, 45)
        self.chat_win: winapi.WindowInfo | None = None
        self.last_clip = ""
        self.last_clip_at = 0.0
        self.patrol_busy = False

        self.bubble = Bubble(self)
        self.arsenal = Arsenal(self)
        self.sab = Sabotage(self)
        self.volume = float(cfg.get("volume", 0.7))
        self.audio = SoundBoard(self.volume)
        self.voice_on = bool(cfg.get("voice", True))
        self.voice = Voice(self.voice_on, self.volume)
        self.aim = None
        self._apply_flags()
        self.setFixedSize(self._win_width(), self.size_px)
        self._place_initial()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(33)

        QApplication.clipboard().dataChanged.connect(self._on_clipboard)
        # Windows 上 dataChanged 在失焦时不一定触发，再补一个轮询兜底
        self.clip_timer = QTimer(self)
        self.clip_timer.timeout.connect(self._on_clipboard)
        self.clip_timer.start(700)
        QTimer.singleShot(800, lambda: self.say(self.brain.welcome()))

    # ---------------- 窗口基础 ----------------
    def _apply_flags(self) -> None:
        flags = Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.NoDropShadowWindowHint
        if self.click_through:
            flags |= Qt.WindowTransparentForInput
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setCursor(Qt.OpenHandCursor)

    def _win_width(self) -> int:
        """角色是瘦高型，窗口宽度收窄一点，减少周围的空白感应区。"""
        return max(80, int(self.size_px * 0.8))

    def _ground_y(self) -> int:
        scr = self.screen()
        geo = scr.availableGeometry() if scr else QGuiApplication.primaryScreen().availableGeometry()
        return geo.bottom() - self.height() + 10

    def _place_initial(self) -> None:
        geo = QGuiApplication.primaryScreen().availableGeometry()
        px, py = self.cfg.get("pos_x"), self.cfg.get("pos_y")
        if isinstance(px, (int, float)) and isinstance(py, (int, float)):
            # 记住你上次把它放在哪，下次还站那儿
            x = max(geo.left(), min(int(px), geo.right() - self.width()))
            y = max(geo.top(), min(int(py), geo.bottom() - self.height() + 10))
        else:
            # 首次启动：浮在右下角、离底边留出距离，不贴任务栏
            x = geo.right() - self.width() - 140
            y = geo.bottom() - self.height() - 120
        self.move(int(x), int(y))

    def dpr(self) -> float:
        scr = self.screen()
        return scr.devicePixelRatio() if scr else 1.0

    def _to_logical(self, x: float, y: float) -> QPoint:
        d = self.dpr() or 1.0
        return QPoint(int(x / d), int(y / d))

    # ---------------- 主循环 ----------------
    def _tick(self) -> None:
        dt = 0.033
        now = time.time()
        self.phase += dt

        if self.action_until and now > self.action_until:
            self.action_until = 0.0
            if self.state in ("throw", "happy"):
                self.state = "sleep" if self.asleep else "idle"

        if self.follow and not self.dragging and not self.asleep:
            target = QCursor.pos() - QPoint(self.width() // 2, self.height() - 26)
            self._goto(target, 560.0)

        if self.path_target is not None:
            tx, ty = self.path_target.x(), self.path_target.y()
            dx, dy = tx - self.x(), ty - self.y()
            dist = math.hypot(dx, dy)
            step = self.path_speed * dt
            if dist <= max(step, 1.5):
                self.move(tx, ty)
                self.path_target = None
                cb, self.arrive_cb = self.arrive_cb, None
                if self.state == "walk":
                    self.state = "idle"
                if cb:
                    cb()
            else:
                self.move(int(self.x() + dx / dist * step), int(self.y() + dy / dist * step))
                if abs(dx) > 3:
                    self.facing = 1 if dx > 0 else -1
                if self.state not in ("throw", "happy") and not self.asleep:
                    self.state = "walk"

        if self.gravity_on and self.path_target is None and not self.dragging and self.perch is None and not self.follow:
            ground = self._ground_y()
            if self.y() < ground - 1:
                self.vy += 2400 * dt
                ny = self.y() + self.vy * dt
                if ny >= ground:
                    ny = ground
                    self.vy = 0.0
                    self.squash = 1.28
                    self.gravity_on = False
                self.move(self.x(), int(ny))
            elif self.y() > ground:
                self.move(self.x(), ground)
            self.vy = max(-1200.0, self.vy)

        if self.squash > 1.0:
            self.squash = max(1.0, self.squash - dt * 1.6)

        # 空闲 3 秒就自己找事做：翻图标、凑聊天窗口、扔一坨、乱逛
        if self._can_act_alone() and now >= self.auto_next:
            self._auto_behavior()

        # 睡眠
        if not self.asleep and now - self.last_user > 150 and not self.dragging and not self.path_target:
            self._sleep(announce=True)

        # 随机碎碎念
        if now > self.next_chatter:
            self.next_chatter = now + random.uniform(30, 70)
            if self.state in ("idle", "walk") and not self.asleep and not self.bubble.isVisible():
                self.say(self.brain.idle_line(), seconds=5)

        self.update()
        if self.bubble.isVisible():
            self.bubble.reposition()

    def _goto(self, target: QPoint, speed: float = 480.0, cb=None) -> None:
        geo = (self.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        x = max(geo.left() - 10, min(target.x(), geo.right() - self.width() + 10))
        y = max(geo.top() - 10, min(target.y(), geo.bottom() - 10))
        self.path_target = QPoint(int(x), int(y))
        self.path_speed = speed
        self.arrive_cb = cb

    # ---------------- 绘制 ----------------
    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)

        key = {"walk": "run", "happy": "idle"}.get(self.state, self.state)
        pm = self.sprites.get(key)
        if pm is None or pm.isNull():
            pm = self.sprites.get("idle")
        if pm is None or pm.isNull():
            p.setBrush(QColor(120, 72, 34))
            p.drawEllipse(self.rect().adjusted(20, 20, -20, -20))
            return

        w, h = self.width(), self.height()
        scale = min(w / pm.width(), h / pm.height()) * 0.95
        dw, dh = pm.width() * scale, pm.height() * scale

        # 地面阴影
        shadow = QRadialGradient(w / 2, h - dh * 0.06, dw * 0.42)
        shadow.setColorAt(0.0, QColor(0, 0, 0, 70))
        shadow.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(shadow)
        p.drawEllipse(QRectF(w / 2 - dw * 0.42, h - dh * 0.12, dw * 0.84, dh * 0.16))

        moving = self.state == "walk"
        bob = math.sin(self.phase * 9.0) * (3.5 if moving else 1.4)
        tilt = math.sin(self.phase * 9.0) * (4.0 if moving else 0.9)
        if self.state == "throw":
            tilt = -7.0
        if self.asleep:
            bob = math.sin(self.phase * 1.6) * 2.0

        p.save()
        p.translate(w / 2, h / 2 + bob)
        p.rotate(tilt * self.facing)
        sy = 1.0 / self.squash
        sx = self.squash
        if self.facing < 0:
            p.scale(-sx, sy)
        else:
            p.scale(sx, sy)
        p.drawPixmap(QRectF(-dw / 2, -dh / 2, dw, dh), pm, QRectF(pm.rect()))
        p.restore()

        if self.asleep:
            p.setPen(QColor(255, 255, 255, 210))
            f = p.font()
            f.setPointSize(max(9, self.size_px // 18))
            f.setBold(True)
            p.setFont(f)
            zx = w / 2 + dw * 0.32
            zy = h / 2 - dh * 0.36 + math.sin(self.phase * 2) * 4
            p.drawText(QRectF(zx, zy, 40, 24), Qt.AlignLeft | Qt.AlignVCenter, "z z Z")

    # ---------------- 交互 ----------------
    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.LeftButton:
            return
        self.last_interact = time.time()
        self.last_user = self.last_interact
        self.auto_next = self.last_interact + 3.0
        self.gravity_on = False
        if self.asleep:
            self._wake()
        self.dragging = True
        self.perch = None
        self.path_target = None
        self.arrive_cb = None
        self.drag_offset = e.globalPosition().toPoint() - self.pos()
        self.setCursor(Qt.ClosedHandCursor)
        self.state = "idle"
        e.accept()

    def mouseMoveEvent(self, e) -> None:
        if not self.dragging:
            return
        target = e.globalPosition().toPoint() - self.drag_offset
        geo = (self.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        # 允许拖到桌面任意位置（含贴边），只保证别拖出屏幕找不回来
        x = max(geo.left(), min(target.x(), geo.right() - self.width()))
        y = max(geo.top(), min(target.y(), geo.bottom() - self.height()))
        self.move(x, y)
        if self.bubble.isVisible():
            self.bubble.reposition()
        e.accept()

    def mouseReleaseEvent(self, e) -> None:
        if not self.dragging:
            return
        self.dragging = False
        self.setCursor(Qt.OpenHandCursor)
        self.vy = 0.0
        self.gravity_on = True        # 松开手就落回桌面底部站着
        self.last_user = time.time()
        self.auto_next = self.last_user + 3.0
        self._save_pos()
        e.accept()

    def _save_pos(self) -> None:
        self.cfg["pos_x"] = int(self.x())
        self.cfg["pos_y"] = int(self.y())
        if self.on_save:
            try:
                self.on_save()
            except Exception:
                pass

    def mouseDoubleClickEvent(self, e) -> None:
        self.last_interact = time.time()
        if self.asleep:
            self._wake()
        self.cheer()

    def contextMenuEvent(self, e) -> None:
        self.last_interact = time.time()
        menu = self.build_menu()
        menu.exec(e.globalPos())

    # ---------------- 菜单 ----------------
    def build_menu(self) -> QMenu:
        m = QMenu()
        m.setStyleSheet(
            "QMenu{background:#FFFDF6;border:2px solid #2b1d12;border-radius:10px;padding:6px;}"
            "QMenu::item{padding:6px 22px;border-radius:6px;}"
            "QMenu::item:selected{background:#F4D9B0;}"
            "QMenu::separator{height:1px;background:#e0d3bf;margin:5px 8px;}"
        )
        m.addAction("说句话", self.say_line)
        m.addAction("瞄准扔（想扔哪扔哪）", self.start_aim)
        m.addAction("快速扔一坨", self.throw_at_icon)

        move_menu = m.addMenu("挑一招扔向鼠标")
        for name in MOVE_ORDER:
            move = MOVES[name]
            act = move_menu.addAction(f"{name} · {move.desc}")
            act.triggered.connect(lambda _=False, n=name: self.arsenal.fire(n, QCursor.pos()))

        m.addAction("打扫桌面（清所有污渍）", self.clean_desktop)
        m.addAction("拉屎飞行（横穿桌面一路拉）", self.poop_fly)
        m.addSeparator()
        m.addAction("啃一个图标", self.chew_random)
        m.addAction("把图标扔飞", self.fling_random)
        m.addAction("把图标塞进回收站", self.bin_random)
        m.addAction("把回收站搬过来", self.move_bin_near)
        m.addAction("复原桌面（图标归位）", self.restore_desktop)
        m.addSeparator()
        m.addAction("60 秒挑战", lambda: self.arsenal.start_challenge(60))
        m.addSeparator()
        m.addAction("去巡逻桌面图标", self.patrol)
        m.addAction("去陪聊天窗口", self.go_chat)
        m.addAction("读一下剪贴板", self.read_clipboard)
        m.addSeparator()

        a = m.addAction("跟随鼠标")
        a.setCheckable(True)
        a.setChecked(self.follow)
        a.triggered.connect(self.set_follow)

        a = m.addAction("鼠标穿透（点不到我）")
        a.setCheckable(True)
        a.setChecked(self.click_through)
        a.triggered.connect(self.set_click_through)

        a = m.addAction("睡一会儿")
        a.setCheckable(True)
        a.setChecked(self.asleep)
        a.triggered.connect(lambda on: self._sleep(True) if on else self._wake())

        a = m.addAction("自动接梗剪贴板")
        a.setCheckable(True)
        a.setChecked(self.clip_watch)
        a.triggered.connect(self.set_clip_watch)

        a = m.addAction("三秒没理我就自己搞事")
        a.setCheckable(True)
        a.setChecked(self.auto_on)
        a.triggered.connect(self.set_auto)

        a = m.addAction("污渍永久保留")
        a.setCheckable(True)
        a.setChecked(self.arsenal.dirt_life <= 0)
        a.triggered.connect(self.set_dirt_forever)

        m.addAction("重置得分", self.reset_score)

        size_menu = m.addMenu("体型")
        for label, px in (("小", 160), ("中", 240), ("大", 320)):
            act = size_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(self.size_px == px)
            act.triggered.connect(lambda _=False, p=px: self.set_scale(p))

        vol_menu = m.addMenu("音量")
        for label, v in (("静音", 0.0), ("小", 0.3), ("中", 0.65), ("大", 1.0)):
            act = vol_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(abs(self.volume - v) < 0.02)
            act.triggered.connect(lambda _=False, val=v: self.set_volume(val))

        a = m.addAction("语音播报（会说话）")
        a.setCheckable(True)
        a.setChecked(self.voice_on)
        a.triggered.connect(self.set_voice)

        m.addSeparator()
        a = m.addAction("开机自启")
        a.setCheckable(True)
        a.setChecked(winapi.autostart_enabled())
        a.triggered.connect(self.set_autostart)
        m.addAction("关于", self.about)
        m.addAction("退出", self.quit)
        return m

    # ---------------- 说话 ----------------
    def say(self, text: str, seconds: float = 6.0, copy_text: str | None = None, speak: bool = True) -> None:
        hint = f"（点气泡复制：{copy_text}）" if copy_text else None
        self.bubble.show_text(text, seconds=seconds, copy_text=copy_text, hint=hint)
        if speak and self.voice_on:
            self.voice.say(text)

    def sfx(self, name: str, gain: float = 1.0) -> None:
        self.audio.play(name, gain=gain)

    def say_line(self) -> None:
        self.last_interact = time.time()
        if self.asleep:
            self._wake()
        self.state = "happy"
        self.action_until = time.time() + 1.4
        self.say(self.brain.idle_line(), seconds=5)

    def cheer(self) -> None:
        self.squash = 1.35
        self.vy = -680.0
        self.gravity_on = True        # 蹦起来之后落回当前这一层
        self.state = "happy"
        self.action_until = time.time() + 1.2
        self.sfx("pop")
        self.say(self.brain.click_line(), seconds=4)

    # ---------------- 空闲自动行动 ----------------
    def _can_act_alone(self) -> bool:
        if not self.auto_on:
            return False
        if self.dragging or self.asleep or self.follow or self.flying:
            return False
        if self.path_target is not None or self.patrol_busy:
            return False
        if getattr(self, "aim", None) is not None:
            return False
        if getattr(self.arsenal, "challenge_end", 0) > time.time():
            return False
        return True

    def _auto_behavior(self) -> None:
        """三秒没被搭理，就自己找点事做——扔屎只是其中一项。"""
        self.auto_next = time.time() + random.uniform(2.8, 3.6)
        items = self._icons_logical()
        chat = winapi.find_chat_window()
        roll = random.random()

        if items and roll < 0.20:
            self._walk_to_icon(random.choice(items))
        elif chat is not None and roll < 0.32:
            self.go_chat_silent()
            if random.random() < 0.45:
                self.say(self.brain.chat_line(), seconds=4, speak=False)
        elif items and roll < 0.46:
            self.chew_random(silent=True)
        elif items and roll < 0.58:
            self.fling_random(silent=True)
        elif items and roll < 0.70:
            self.bin_random(silent=True)
        elif items and roll < 0.82:
            ic, pt = random.choice(items)
            target = QPoint(pt.x() + ICON_W // 2, pt.y() + ICON_H // 2)
            move = random.choice(MOVE_ORDER[:-1])
            if random.random() < 0.5:
                self.state = "throw"
                self.action_until = time.time() + 0.6
            self.arsenal.fire(move, target)
        elif roll < 0.90:
            self.poop_fly(silent=True)
        elif roll < 0.96:
            self.wander()
        else:
            self.cheer()

    def _walk_to_icon(self, pair) -> None:
        ic, pt = pair
        self.patrol_busy = True
        target = QPoint(pt.x() + 34, self._ground_y())
        if random.random() < 0.4:
            self.say(self.brain.patrol_line(), seconds=4, speak=False)

        def arrive() -> None:
            self.say(self.brain.icon_comment(ic.name), seconds=5, speak=False)
            self._bump_icon(ic)
            QTimer.singleShot(1600, self._end_patrol)

        self._goto(target, 560.0, arrive)

    def wander(self) -> None:
        geo = (self.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        x = random.randint(geo.left(), max(geo.left(), geo.right() - self.width()))
        self._goto(QPoint(x, self._ground_y()), 400.0)

    # ---------------- 手动破坏 ----------------
    def chew_random(self, silent: bool = False) -> None:
        self.last_user = time.time()
        if self.asleep:
            self._wake()
        pair = self.sab.target_icon()
        if not pair:
            if not silent:
                self.say("桌面上没我能下嘴的图标。", seconds=3)
            return
        ic, pt = pair
        self.sab.chew(ic, pt)
        self.sfx("crunch")
        if not silent:
            self.say(f"啃了「{ic.name}」一口，嘎嘣脆。", seconds=5)
        else:
            self.say(self.brain.icon_dirty(ic.name), seconds=4, speak=False)

    def fling_random(self, silent: bool = False) -> None:
        self.last_user = time.time()
        if self.asleep:
            self._wake()
        pair = self.sab.target_icon()
        if not pair:
            return
        ic, pt = pair
        self.sab.fling(ic, pt)
        self.sfx("whoosh", 0.9)
        self.say(f"「{ic.name}」我扔了，找不到就去右下角翻。", seconds=5, speak=not silent)

    def bin_random(self, silent: bool = False) -> None:
        self.last_user = time.time()
        if self.asleep:
            self._wake()
        if not self.sab.bin_icon():
            if not silent:
                self.say("桌面上没回收站，塞不了。", seconds=3)
            return
        pair = self.sab.target_icon()
        if not pair:
            return
        ic, pt = pair
        if self.sab.into_bin(ic, pt):
            self.sfx("plop")
            self.say(f"「{ic.name}」进回收站了，姿势很标准。", seconds=5, speak=not silent)

    def move_bin_near(self) -> None:
        self.last_user = time.time()
        if self.asleep:
            self._wake()
        geo = (self.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        to = QPoint(self.x() - 120, geo.bottom() - ICON_H - 10)
        if self.sab.move_bin(to):
            self.sfx("plop")
            self.say("回收站搬到我旁边了，往里扔东西方便。", seconds=5)
        else:
            self.say("没找到回收站。", seconds=3)

    def restore_desktop(self) -> None:
        self.last_user = time.time()
        n = self.sab.restore()
        if n:
            self.say(f"桌面复原了，{n} 个图标归位。", seconds=4)
        else:
            self.say("我没动过你的图标，干净得很。", seconds=3)

    # ---------------- 拉屎飞行 ----------------
    def poop_fly(self, silent: bool = False) -> None:
        """横穿桌面，飞一路拉一路。"""
        if self.flying:
            return
        self.last_user = time.time()
        if self.asleep:
            self._wake()
        geo = (self.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        y0 = geo.top() + random.randint(120, 300)
        left_to_right = random.random() < 0.5
        sx = geo.left() - 80 if left_to_right else geo.right() + 80
        ex = geo.right() + 80 if left_to_right else geo.left() - 80
        start = QPoint(sx, y0)
        end = QPoint(ex, y0 + random.randint(-60, 80))
        self.flying = True
        self.gravity_on = False
        self.path_target = None
        self.state = "throw"
        self.facing = 1 if left_to_right else -1
        self.move(start)
        self.sfx("fly", 0.9)
        if not silent:
            self.say("起飞！今天是一场空投节目。", seconds=3)

        t0 = time.perf_counter()
        dur = 2.4
        drop_left = {"n": random.randint(5, 8)}

        def step() -> None:
            k = min(1.0, (time.perf_counter() - t0) / dur)
            x = start.x() + (end.x() - start.x()) * k
            y = start.y() + (end.y() - start.y()) * k - math.sin(k * math.pi) * 90
            self.move(int(x), int(y))
            if self.bubble.isVisible():
                self.bubble.reposition()
            if k >= 1.0:
                self.fly_timer.stop()
                self.flying = False
                self.gravity_on = True
                self.state = "idle"
                # 飞出屏幕外收尾时拉回可见区域，免得落在屏幕外面
                nx = max(geo.left(), min(self.x(), geo.right() - self.width()))
                self.move(int(nx), self.y())

        def drop() -> None:
            if not self.flying:
                return
            tx = self.x() + random.randint(-140, 140)
            ty = random.randint(geo.top() + 240, geo.bottom() - 140)
            self.arsenal.fire(
                random.choice(["空翻屎", "躺屎", "大便枪", "屎雷"]),
                QPoint(tx, ty),
                origin=self.mouth_point(),
            )
            drop_left["n"] -= 1
            if drop_left["n"] > 0:
                QTimer.singleShot(random.randint(180, 300), drop)

        self.fly_timer = QTimer(self)
        self.fly_timer.timeout.connect(step)
        self.fly_timer.start(16)
        QTimer.singleShot(150, drop)

    # ---------------- 桌面图标 ----------------
    def _icons_logical(self) -> list[tuple[winapi.Icon, QPoint]]:
        out = []
        for ic in winapi.desktop_icons():
            out.append((ic, self._to_logical(ic.x, ic.y)))
        return out

    def patrol(self) -> None:
        self.last_interact = time.time()
        if self.asleep:
            self._wake()
        if self.patrol_busy:
            return
        items = self._icons_logical()
        if not items:
            self.say("读不到你的桌面图标，可能被系统挡住了。我先原地巡逻。", seconds=5)
            return
        self.patrol_busy = True
        self.perch = None
        ic, pt = random.choice(items)
        target = QPoint(pt.x() + 34, self._ground_y())   # 走到图标正下方的地面上
        self.say(self.brain.patrol_line(), seconds=4)

        def arrive() -> None:
            self.say(self.brain.icon_comment(ic.name), seconds=6)
            self._bump_icon(ic)
            QTimer.singleShot(1800, self._end_patrol)

        self._goto(target, 600.0, arrive)

    def _end_patrol(self) -> None:
        self.patrol_busy = False

    def _bump_icon(self, ic: winapi.Icon) -> None:
        """把图标轻轻顶歪一点，两秒半后弹回去。"""
        dx = random.choice((-26, 26))
        dy = random.choice((-18, 18))
        if winapi.move_icon(ic.index, ic.x + dx, ic.y + dy):
            self.state = "throw"
            self.action_until = time.time() + 0.5
            QTimer.singleShot(2600, lambda: winapi.move_icon(ic.index, ic.x, ic.y))

    def throw_at_icon(self) -> None:
        self.last_interact = time.time()
        if self.asleep:
            self._wake()
        items = self._icons_logical()
        self.say(self.brain.throw_line(), seconds=3)
        if items:
            ic, pt = random.choice(items)
            target = QPoint(pt.x() + ICON_W // 2, pt.y() + ICON_H // 2)
        else:
            geo = (self.screen() or QGuiApplication.primaryScreen()).availableGeometry()
            target = QPoint(random.randint(geo.left() + 100, geo.right() - 100),
                            random.randint(geo.top() + 100, geo.bottom() - 100))
        move = random.choice(["空翻屎", "躺屎", "巨屎", "屎雷", "弹力屎"])
        self.arsenal.fire(move, target)

    # ---------------- 瞄准与打扫 ----------------
    def mouth_point(self) -> QPoint:
        """投掷出手点：角色胸口偏上。"""
        return self.mapToGlobal(QPoint(self.width() // 2, int(self.height() * 0.42)))

    def start_aim(self) -> None:
        from .aim import AimOverlay

        self.last_interact = time.time()
        if self.asleep:
            self._wake()
        if self.aim is not None:
            try:
                self.aim.close()
            except RuntimeError:
                pass
        self.aim = AimOverlay(self)
        self.aim.show()
        self.aim.raise_()
        self.aim.activateWindow()
        self.aim.setFocus()
        self.say("瞄准模式：左键扔，滚轮换招，ESC 退出。", seconds=3)

    def clean_desktop(self) -> None:
        self.last_interact = time.time()
        n = self.arsenal.clean_all()
        if n:
            self.sfx("wipe")
            self.say(f"擦干净了，一共清掉 {n} 摊。", seconds=4)
        else:
            self.say("桌面上挺干净的，我先记着。", seconds=3)

    def set_dirt_forever(self, on: bool) -> None:
        self.arsenal.dirt_life = 0.0 if on else 60.0
        self.cfg["dirt_life"] = self.arsenal.dirt_life
        self._save()

    def reset_score(self) -> None:
        self.arsenal.reset_score()
        self.say("分数清零，重新开始表演。", seconds=3)

    # ---------------- 聊天窗口 ----------------
    def go_chat(self) -> None:
        self.last_interact = time.time()
        if self.asleep:
            self._wake()
        win = winapi.find_chat_window()
        if not win:
            self.say("没找到聊天窗口。先打开微信 / QQ / 豆包，我就能过去陪你。", seconds=6)
            return
        self.chat_win = win
        pt = self._to_logical(win.left, win.bottom)
        target = QPoint(pt.x() - int(self.width() * 0.55), pt.y() - int(self.height() * 0.82))
        self.perch = target

        def arrive() -> None:
            self.say(f"我蹲在「{win.title[:14]}」旁边了，你复制文字我就接梗。", seconds=6)

        self._goto(target, 700.0, arrive)

    def _on_clipboard(self) -> None:
        if not self.clip_watch or self.click_through:
            return
        text = QApplication.clipboard().text() or ""
        text = text.strip()
        now = time.time()
        if len(text) < 2 or len(text) > 300:
            return
        if text == self.last_clip or now - self.last_clip_at < 6:
            return
        self.last_clip = text
        self.last_clip_at = now
        self.last_interact = now
        comment, suggestion = self.brain.reply(text)
        if self.asleep:
            self._wake()
        if self.chat_win:
            self.go_chat_silent()
        self.say(comment, seconds=7, copy_text=suggestion)

    def go_chat_silent(self) -> None:
        win = winapi.find_chat_window()
        if not win:
            return
        self.chat_win = win
        pt = self._to_logical(win.left, win.bottom)
        target = QPoint(pt.x() - int(self.width() * 0.55), pt.y() - int(self.height() * 0.82))
        self.perch = target
        self._goto(target, 900.0)

    def read_clipboard(self) -> None:
        self.last_interact = time.time()
        text = (QApplication.clipboard().text() or "").strip()
        if not text:
            self.say("剪贴板是空的，先复制点什么。", seconds=4)
            return
        comment, suggestion = self.brain.reply(text)
        self.say(comment, seconds=8, copy_text=suggestion)

    # ---------------- 开关 ----------------
    def set_follow(self, on: bool) -> None:
        self.follow = bool(on)
        self.perch = None
        if not on:
            self.path_target = None
        self._save()

    def set_click_through(self, on: bool) -> None:
        self.click_through = bool(on)
        self.bubble.hide()
        self._apply_flags()
        self.show()
        self._save()

    def set_clip_watch(self, on: bool) -> None:
        self.clip_watch = bool(on)
        self._save()

    def set_auto(self, on: bool) -> None:
        self.auto_on = bool(on)
        self.auto_next = time.time() + 3.0
        self.cfg["auto_action"] = self.auto_on
        self._save()

    def set_scale(self, px: int) -> None:
        center = self.geometry().center()
        center_x = center.x()
        center_y = center.y()
        self.size_px = px
        self.setFixedSize(self._win_width(), px)
        self.move(center_x - self.width() // 2, center_y - px // 2)
        self._save()

    def set_volume(self, v: float) -> None:
        self.volume = float(v)
        self.audio.set_volume(self.volume)
        self.voice.set_volume(self.volume)
        self.sfx("pop")
        self.cfg["volume"] = self.volume
        self._save()

    def set_voice(self, on: bool) -> None:
        self.voice_on = bool(on)
        self.voice.set_enabled(self.voice_on)
        self.cfg["voice"] = self.voice_on
        self._save()
        if self.voice_on:
            self.say("我上线了，现在会说话。", seconds=4)

    def set_autostart(self, on: bool) -> None:
        ok = winapi.set_autostart(bool(on))
        if not ok:
            self.say("写入开机自启失败，可能要权限。", seconds=4)

    def _sleep(self, announce: bool = False) -> None:
        if self.asleep:
            return
        self.asleep = True
        self.state = "sleep"
        self.perch = None
        self.path_target = None
        if announce:
            self.say(self.brain.sleep_line(), seconds=4)

    def _wake(self) -> None:
        if not self.asleep:
            return
        self.asleep = False
        self.state = "idle"
        self.last_interact = time.time()
        self.say(self.brain.wake_line(), seconds=4)

    def about(self) -> None:
        self.say("大便超人桌宠 v2.2：11 种招式、瞄准投掷、拉屎飞行、啃图标 / 扔图标 / 塞回收站、"
                 "三秒没人理就自己搞事。Ctrl+Alt+Q 瞄准，Ctrl+Alt+S 打扫。", seconds=9)

    def quit(self) -> None:
        try:
            self.sab.restore()      # 退出前把图标放回去，别给你留烂摊子
        except Exception:
            pass
        self._save()
        try:
            self.audio.close()
            self.voice.close()
        except Exception:
            pass
        self.bubble.close()
        QApplication.quit()

    def _save(self) -> None:
        self.cfg.update(
            scale=self.size_px,
            follow_mouse=self.follow,
            click_through=self.click_through,
            clipboard_watch=self.clip_watch,
            auto_action=self.auto_on,
            volume=self.volume,
            voice=self.voice_on,
        )
        if self.on_save:
            self.on_save()