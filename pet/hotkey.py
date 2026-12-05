"""全局热键：不依赖第三方库，纯 ctypes 注册。

RegisterHotKey 传 hWnd=NULL 时，WM_HOTKEY 会投递到本线程消息队列，
Qt 的消息泵能收到，再由 nativeEventFilter 分发。
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes as wt

from PySide6.QtCore import QAbstractNativeEventFilter

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.RegisterHotKey.argtypes = [wt.HWND, ctypes.c_int, wt.UINT, wt.UINT]
user32.RegisterHotKey.restype = wt.BOOL
user32.UnregisterHotKey.argtypes = [wt.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wt.BOOL

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

WM_HOTKEY = 0x0312


class HotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, handlers: dict[int, object]) -> None:
        super().__init__()
        self.handlers = handlers

    def nativeEventFilter(self, evt_type, message):  # noqa: N802
        if evt_type in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                msg = wt.MSG.from_address(int(message))
            except Exception:
                return False, 0
            if msg.message == WM_HOTKEY:
                fn = self.handlers.get(int(msg.wParam))
                if fn is not None:
                    fn()
                    return True, 0
        return False, 0


def register(hotkey_id: int, mods: int, vk: int) -> bool:
    ok = bool(user32.RegisterHotKey(None, hotkey_id, mods, vk))
    return ok


def unregister(hotkey_id: int) -> None:
    user32.UnregisterHotKey(None, hotkey_id)