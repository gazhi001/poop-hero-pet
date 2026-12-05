"""招式系统：把《大便超人》的 11 招搬到桌面上。

每招都能扔到任意坐标；命中后在桌面留下可点击擦除的污渍，
打中桌面图标会给图标"糊上"，并累计观众评分与连击。
"""
from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass, field

from PySide6.QtCore import QPoint, QPointF, QTimer
from PySide6.QtGui import QGuiApplication

from . import winapi
from .fx import Dirt, Scoreboard, Shot, keep

ICON_W = 78
ICON_H = 88

RANKS = ((678, "超级大便超人"), (600, "高级大便超人"), (300, "中级大便超人"), (120, "初级大便超人"))


def rank_of(score: int) -> str:
    for need, name in RANKS:
        if score >= need:
            return name
    return "路人"


@dataclass
class Move:
    name: str
    desc: str
    score: int = 25
    size: int = 46
    spin: float = 360.0
    arc: float = 90.0
    dirt: float = 1.0          # 污渍半径倍率
    bounce: int = 0            # 反弹段数
    split: int = 0             # 落地分裂数
    burst: int = 0             # 连发数
    interval: int = 90         # 连发间隔 ms
    drop: bool = False         # 从天而降
    homing: bool = False       # 追最近的图标
    combo: tuple[str, ...] = field(default_factory=tuple)
    shake: bool = False


MOVES: dict[str, Move] = {
    "空翻屎": Move("空翻屎", "空中翻两圈，砸得最正", score=30, arc=140, spin=900),
    "躺屎": Move("躺屎", "贴着桌面平飞过去", score=20, arc=12, spin=0, size=42),
    "命中屎": Move("命中屎", "自动追最近的桌面图标", score=40, arc=110, homing=True),
    "巨屎": Move("巨屎", "一大坨，糊一大片", score=80, size=104, arc=70, spin=180, dirt=1.9),
    "屁冲天撞": Move("屁冲天撞", "先冲天再砸下来", score=50, arc=320, spin=720),
    "上头干屎": Move("上头干屎", "从天而降垂直砸脸", score=45, arc=0, spin=0, drop=True),
    "屎雷": Move("屎雷", "落地炸开六小坨", score=70, size=52, split=6, arc=150),
    "大便枪": Move("大便枪", "三连直射，快准狠", score=15, size=30, burst=3, interval=110, arc=20, spin=0),
    "弹力屎": Move("弹力屎", "撞边反弹，专治手滑", score=35, bounce=2, arc=120),
    "连环屎": Move("连环屎", "五连追踪，躲不掉", score=25, size=34, burst=5, interval=140, arc=90),
    "综合连击": Move("综合连击", "自动连招一套带走", score=0,
                 combo=("空翻屎", "大便枪", "屎雷", "巨屎")),
}
MOVE_ORDER = list(MOVES.keys())


def _alive(w) -> bool:
    try:
        return w.isVisible()
    except RuntimeError:
        return False


class Arsenal:
    def __init__(self, pet) -> None:
        self.pet = pet
        self.score = 0
        self.combo = 0
        self.last_hit = 0.0
        self.hits = 0
        self.dirts: list[Dirt] = []
        self.shots: list[Shot] = []
        self.dirt_life = float(pet.cfg.get("dirt_life", 60))
        self.icon_cache: tuple[float, list] = (0.0, [])
        self.board = Scoreboard(QGuiApplication.primaryScreen().availableGeometry())
        self.challenge_end = 0.0
        self.challenge_timer = QTimer(self.pet)
        self.challenge_timer.timeout.connect(self._challenge_tick)

    # ---------- 工具 ----------
    def _icons(self):
        now = time.time()
        if now - self.icon_cache[0] > 1.5:
            self.icon_cache = (now, winapi.desktop_icons())
        return self.icon_cache[1]

    def _icon_at(self, point: QPoint):
        for ic in self._icons():
            p = self.pet._to_logical(ic.x, ic.y)
            if p.x() - 6 <= point.x() <= p.x() + ICON_W and p.y() - 6 <= point.y() <= p.y() + ICON_H:
                return ic
        return None

    def _nearest_icon_point(self, from_point: QPoint) -> QPoint | None:
        best, best_d = None, 1e18
        for ic in self._icons():
            p = self.pet._to_logical(ic.x, ic.y) + QPoint(ICON_W // 2, ICON_H // 2)
            d = (p.x() - from_point.x()) ** 2 + (p.y() - from_point.y()) ** 2
            if d < best_d:
                best, best_d = p, d
        return best

    def _screen(self):
        return self.pet.screen() or QGuiApplication.primaryScreen()

    # ---------- 发射 ----------
    def fire(self, move_name: str, target: QPoint, origin: QPoint | None = None) -> None:
        move = MOVES.get(move_name)
        if not move:
            return
        if move.combo:
            delay = 0
            for name in move.combo:
                QTimer.singleShot(delay, lambda n=name: self.fire(n, target))
                delay += 460
            return

        start = origin or self.pet.mouth_point()
        pet = self.pet
        pet.state = "throw"
        pet.action_until = time.time() + 0.6
        pet.facing = 1 if target.x() >= start.x() else -1

        aim = target
        if move.homing:
            hit = self._nearest_icon_point(start)
            if hit:
                aim = hit

        count = move.burst or 1
        for i in range(count):
            delay = i * move.interval
            aim_i = QPoint(aim.x() + random.randint(-18, 18), aim.y() + random.randint(-14, 14)) if count > 1 else aim
            QTimer.singleShot(delay, lambda a=aim_i: self._launch(move, start, a))

    def _launch(self, move: Move, start: QPoint, target: QPoint) -> None:
        geo = self._screen().availableGeometry()
        size = move.size
        pix = self.pet.bomb_pix
        if move.drop:
            path = [QPoint(target.x(), geo.top() - size), target]
            arc = 0.0
        elif move.bounce:
            path = [start]
            cur = start
            for _ in range(move.bounce):
                mid = QPoint(int((cur.x() + target.x()) / 2 + random.randint(-260, 260)),
                             int(min(geo.bottom() - 40, max(geo.top() + 60, cur.y() + random.randint(-200, 200)))))
                path.append(mid)
                cur = mid
            path.append(target)
            arc = move.arc
        else:
            path = [start, target]
            arc = move.arc

        def on_arrive(pt: QPointF) -> None:
            self._impact(move, QPoint(int(pt.x()), int(pt.y())))

        shot = keep(Shot(pix, [QPointF(p) for p in path], size, move.spin, arc, on_arrive))
        shot.show()
        try:
            self.pet.sfx("boom" if move.split else "whoosh", 0.55)
        except Exception:
            pass
        self.shots = [s for s in self.shots if _alive(s)]
        self.shots.append(shot)
        if len(self.shots) > 24:
            self.shots.pop(0)

    # ---------- 命中 ----------
    def _impact(self, move: Move, point: QPoint) -> None:
        radius = int(64 * move.dirt)
        self._drop_dirt(point, radius)

        icon = self._icon_at(point)
        self.hits += 1
        now = time.time()
        self.combo = self.combo + 1 if now - self.last_hit < 4.0 else 1
        self.last_hit = now
        gain = int(move.score * min(self.combo, 5))
        self.score += gain
        self.board.update_score(self.score, self.combo, rank_of(self.score))
        try:
            self.pet.sfx("boom" if move.split else "splat", 0.9)
            if self.combo >= 2:
                self.pet.sfx("ding", 0.6)
        except Exception:
            pass

        if self.combo >= 3:
            self.pet.say(f"{move.name}！+{gain} 分 · 连击 x{self.combo}，观众都笑了", seconds=2.6)
        elif icon is not None:
            self.pet.say(f"{self.pet.brain.icon_dirty(icon.name)}  +{gain} 分", seconds=3.2)
        else:
            self.pet.say(f"{move.name} 命中！+{gain} 分", seconds=2.4)

        if move.split:
            for _ in range(move.split):
                ang = random.uniform(0, math.tau)
                dist = random.uniform(70, 190)
                sub = QPoint(int(point.x() + math.cos(ang) * dist),
                             int(point.y() + math.sin(ang) * dist))
                geo = self._screen().availableGeometry()
                sub.setX(max(geo.left() + 30, min(sub.x(), geo.right() - 30)))
                sub.setY(max(geo.top() + 30, min(sub.y(), geo.bottom() - 30)))
                self._drop_dirt(sub, random.randint(24, 40))

    def _drop_dirt(self, point: QPoint, radius: int) -> None:
        dirt = keep(Dirt(point, radius, self.dirt_life, on_clean=self._on_cleaned))
        dirt.show()
        self.dirts = [d for d in self.dirts if _alive(d)]
        self.dirts.append(dirt)
        if len(self.dirts) > 45:
            old = self.dirts.pop(0)
            try:
                old.close()
            except RuntimeError:
                pass

    def _on_cleaned(self) -> None:
        self.score = max(0, self.score - 0)
        try:
            self.pet.sfx("wipe", 0.5)
        except Exception:
            pass
        if random.random() < 0.4:
            self.pet.say(self.pet.brain.clean_line(), seconds=2.6, speak=False)

    # ---------- 清理 ----------
    def clean_all(self) -> int:
        n = 0
        for d in list(self.dirts):
            try:
                d.close()
                n += 1
            except RuntimeError:
                pass
        self.dirts.clear()
        return n

    def reset_score(self) -> None:
        self.score = 0
        self.combo = 0
        self.hits = 0
        self.board.update_score(0, 0, rank_of(0))

    # ---------- 挑战模式 ----------
    def start_challenge(self, seconds: int = 60) -> None:
        self.reset_score()
        self.challenge_end = time.time() + seconds
        self.challenge_timer.start(1000)
        self.pet.say(f"挑战开始：{seconds} 秒内冲 {300} 分，扔就完了。", seconds=3.5)

    def _challenge_tick(self) -> None:
        left = int(self.challenge_end - time.time())
        if left <= 0:
            self.challenge_timer.stop()
            self.challenge_end = 0.0
            self.board.update_score(self.score, self.combo, rank_of(self.score))
            self.pet.say(f"时间到！{self.score} 分 · {rank_of(self.score)}。再点一次重来。", seconds=7)
            return
        self.board.update_score(self.score, self.combo, f"挑战 剩余{left}s")