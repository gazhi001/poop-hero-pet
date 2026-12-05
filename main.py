"""大便超人桌宠 · 启动入口

用法：
    python main.py                 正常启动
    python main.py --selftest      自检 3 秒后输出环境诊断并退出
    pythonw main.py                静默启动（无控制台）
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import QApplication, QSystemTrayIcon  # noqa: E402

from pet import winapi  # noqa: E402
from pet.brain import Brain  # noqa: E402
from pet.arsenal import MOVES  # noqa: E402
from pet.hotkey import (  # noqa: E402
    MOD_ALT,
    MOD_CONTROL,
    MOD_NOREPEAT,
    HotkeyFilter,
    register,
)
from pet.window import ASSETS, PetWindow  # noqa: E402

CONFIG_PATH = ROOT / "config.json"
DEFAULTS = {
    "scale": 240,
    "follow_mouse": False,
    "click_through": False,
    "clipboard_watch": True,
    "dirt_life": 60,
    "volume": 0.7,
    "voice": True,
}


def load_config() -> dict:
    cfg = dict(DEFAULTS)
    try:
        if CONFIG_PATH.exists():
            cfg.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
    except Exception:
        pass
    return cfg


def save_config(cfg: dict) -> None:
    try:
        CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def single_instance() -> bool:
    """同名互斥量，避免启动两份桌宠。"""
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel32.CreateMutexW(None, False, "Global\\PoopHeroPetMutex")
    if not handle:
        return True
    already = ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS
    return not already


def build_tray(app: QApplication, pet: PetWindow) -> QSystemTrayIcon:
    icon_path = ASSETS / "idle.png"
    tray = QSystemTrayIcon(QIcon(str(icon_path)), app)
    tray.setToolTip("大便超人桌宠 · 右键看我")
    tray.setContextMenu(pet.build_menu())
    tray.activated.connect(lambda reason: pet.say_line() if reason == QSystemTrayIcon.Trigger else None)
    tray.show()
    return tray


def run_selftest(app: QApplication, pet: PetWindow) -> None:
    def report() -> None:
        icons = winapi.desktop_icons()
        win = winapi.find_chat_window()
        sprite_ok = all(not pm.isNull() for pm in pet.sprites.values())
        info = {
            "python": sys.version.split()[0],
            "qt": QApplication.instance().applicationName() or "PySide6",
            "sprites_loaded": sprite_ok,
            "sprite_size": [pet.sprites["idle"].width(), pet.sprites["idle"].height()],
            "desktop_icons": len(icons),
            "icon_sample": [i.name for i in icons[:3]],
            "chat_window": win.title if win else None,
            "pet_geometry": [pet.x(), pet.y(), pet.width(), pet.height()],
            "click_through": pet.click_through,
            "moves": len(MOVES),
            "hotkeys": getattr(pet, "_hotkeys", []),
        }
        print("SELFTEST " + json.dumps(info, ensure_ascii=False))
        tray_icon = getattr(pet, "_tray", None)
        if tray_icon:
            tray_icon.hide()
        app.quit()

    QTimer.singleShot(2200, report)


def main() -> int:
    argv = sys.argv[1:]
    selftest = "--selftest" in argv

    if not selftest and not single_instance():
        return 0

    app = QApplication(sys.argv)
    app.setApplicationName("PoopHeroPet")
    app.setQuitOnLastWindowClosed(False)

    cfg = load_config()
    brain = Brain()
    pet = PetWindow(cfg, brain, on_save=lambda: save_config(cfg))
    pet.show()

    tray = None
    if QSystemTrayIcon.isSystemTrayAvailable():
        tray = build_tray(app, pet)
        pet._tray = tray

    # 全局热键：Ctrl+Alt+Q 进入瞄准，Ctrl+Alt+S 打扫桌面
    hk_filter = HotkeyFilter({1: pet.start_aim, 2: pet.clean_desktop})
    app.installNativeEventFilter(hk_filter)
    hotkeys = []
    for hid, mods, vk in ((1, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, 0x51),
                          (2, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, 0x53)):
        if register(hid, mods, vk):
            hotkeys.append(hid)

    if selftest:
        pet._hotkeys = hotkeys
        run_selftest(app, pet)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())