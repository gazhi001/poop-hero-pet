"""Win32 底层能力：读/动桌面图标、枚举窗口、开机自启。

只依赖 ctypes，不需要 pywin32，纯本地运行。
"""
from __future__ import annotations

import ctypes
import os
import sys
import winreg
from ctypes import wintypes as wt
from dataclasses import dataclass

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

LVM_FIRST = 0x1000
LVM_GETITEMCOUNT = LVM_FIRST + 4
LVM_SETITEMPOSITION = LVM_FIRST + 15
LVM_GETITEMPOSITION = LVM_FIRST + 16
LVM_GETITEMTEXTW = LVM_FIRST + 115
LVIF_TEXT = 0x0001

MEM_COMMIT = 0x1000
MEM_RELEASE = 0x8000
PAGE_READWRITE = 0x04
PROCESS_VM_OPERATION = 0x0008
PROCESS_VM_READ = 0x0010
PROCESS_VM_WRITE = 0x0020

GW_OWNER = 4

# ---- 函数签名（64 位下必须显式声明，否则句柄/返回值会被截断） ----
user32.SendMessageW.restype = ctypes.c_ssize_t
user32.SendMessageW.argtypes = [wt.HWND, wt.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
user32.FindWindowW.restype = wt.HWND
user32.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
user32.FindWindowExW.restype = wt.HWND
user32.FindWindowExW.argtypes = [wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR]
user32.GetWindowThreadProcessId.restype = wt.DWORD
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
user32.ScreenToClient.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.GetWindow.argtypes = [wt.HWND, wt.UINT]
user32.GetWindow.restype = wt.HWND
user32.GetWindowTextLengthW.argtypes = [wt.HWND]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetForegroundWindow.restype = wt.HWND
user32.GetForegroundWindow.argtypes = []
user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]

kernel32.OpenProcess.restype = wt.HANDLE
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.VirtualAllocEx.restype = ctypes.c_void_p
kernel32.VirtualAllocEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD, wt.DWORD]
kernel32.VirtualFreeEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD]
kernel32.WriteProcessMemory.argtypes = [
    wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)
]
kernel32.ReadProcessMemory.argtypes = [
    wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)
]

WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


class LVITEMW(ctypes.Structure):
    _fields_ = [
        ("mask", wt.UINT),
        ("iItem", ctypes.c_int),
        ("iSubItem", ctypes.c_int),
        ("state", wt.UINT),
        ("stateMask", wt.UINT),
        ("pszText", ctypes.c_void_p),
        ("cchTextMax", ctypes.c_int),
        ("iImage", ctypes.c_int),
        ("lParam", ctypes.c_ssize_t),
        ("iIndent", ctypes.c_int),
        ("iGroupId", ctypes.c_int),
        ("cColumns", wt.UINT),
        ("puColumns", ctypes.c_void_p),
        ("piColFmt", ctypes.c_void_p),
        ("iGroup", ctypes.c_int),
    ]


@dataclass
class Icon:
    index: int
    name: str
    x: int  # 物理像素，屏幕坐标
    y: int


@dataclass
class WindowInfo:
    hwnd: int
    title: str
    cls: str
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    @property
    def area(self) -> int:
        return max(0, self.width) * max(0, self.height)


def _desktop_listview() -> int:
    """桌面图标的 SysListView32 句柄。壁纸切换/多屏下它可能在 WorkerW 里。"""
    progman = user32.FindWindowW("Progman", None)
    defview = user32.FindWindowExW(progman, None, "SHELLDLL_DefView", None)
    if not defview:
        found: list[int] = []

        @WNDENUMPROC
        def _cb(hwnd, _lp):
            d = user32.FindWindowExW(hwnd, None, "SHELLDLL_DefView", None)
            if d:
                found.append(d)
                return False
            return True

        user32.EnumWindows(_cb, 0)
        defview = found[0] if found else 0
    if not defview:
        return 0
    return user32.FindWindowExW(defview, None, "SysListView32", None)


def desktop_icons() -> list[Icon]:
    """读取桌面所有图标的名称与屏幕坐标（物理像素）。失败返回空列表。"""
    lv = _desktop_listview()
    if not lv:
        return []
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(lv, ctypes.byref(pid))
    if not pid.value:
        return []
    proc = kernel32.OpenProcess(PROCESS_VM_OPERATION | PROCESS_VM_READ | PROCESS_VM_WRITE, False, pid.value)
    if not proc:
        return []

    pt_remote = txt_remote = item_remote = None
    icons: list[Icon] = []
    try:
        count = user32.SendMessageW(lv, LVM_GETITEMCOUNT, 0, 0)
        if count <= 0:
            return []
        pt_remote = kernel32.VirtualAllocEx(proc, None, ctypes.sizeof(wt.POINT), MEM_COMMIT, PAGE_READWRITE)
        txt_remote = kernel32.VirtualAllocEx(proc, None, 520 * 2, MEM_COMMIT, PAGE_READWRITE)
        item_remote = kernel32.VirtualAllocEx(proc, None, ctypes.sizeof(LVITEMW), MEM_COMMIT, PAGE_READWRITE)
        if not (pt_remote and txt_remote and item_remote):
            return []

        pt = wt.POINT()
        written = ctypes.c_size_t()
        for i in range(count):
            user32.SendMessageW(lv, LVM_GETITEMPOSITION, i, ctypes.c_ssize_t(pt_remote))
            if not kernel32.ReadProcessMemory(proc, pt_remote, ctypes.byref(pt), ctypes.sizeof(pt), None):
                continue
            pos = wt.POINT(pt.x, pt.y)
            if not user32.ClientToScreen(lv, ctypes.byref(pos)):
                continue

            item = LVITEMW()
            item.mask = LVIF_TEXT
            item.iItem = i
            item.iSubItem = 0
            item.pszText = txt_remote
            item.cchTextMax = 260
            kernel32.WriteProcessMemory(proc, item_remote, ctypes.byref(item), ctypes.sizeof(item), ctypes.byref(written))
            user32.SendMessageW(lv, LVM_GETITEMTEXTW, i, ctypes.c_ssize_t(item_remote))
            buf = ctypes.create_unicode_buffer(260)
            kernel32.ReadProcessMemory(proc, txt_remote, buf, 520, None)
            name = buf.value.strip()
            icons.append(Icon(i, name, pos.x, pos.y))
    except Exception:
        pass
    finally:
        if pt_remote:
            kernel32.VirtualFreeEx(proc, pt_remote, 0, MEM_RELEASE)
        if txt_remote:
            kernel32.VirtualFreeEx(proc, txt_remote, 0, MEM_RELEASE)
        if item_remote:
            kernel32.VirtualFreeEx(proc, item_remote, 0, MEM_RELEASE)
        kernel32.CloseHandle(proc)
    return icons


def move_icon(index: int, screen_x: int, screen_y: int) -> bool:
    """把第 index 个桌面图标挪到屏幕坐标（物理像素）。"""
    lv = _desktop_listview()
    if not lv:
        return False
    pos = wt.POINT(int(screen_x), int(screen_y))
    if not user32.ScreenToClient(lv, ctypes.byref(pos)):
        return False
    lparam = ((pos.y & 0xFFFF) << 16) | (pos.x & 0xFFFF)
    user32.SendMessageW(lv, LVM_SETITEMPOSITION, index, ctypes.c_ssize_t(lparam))
    return True


def _window_text(hwnd: int) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _window_class(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def list_windows() -> list[WindowInfo]:
    """所有可见、有标题、非弹窗附属的顶层窗口。"""
    out: list[WindowInfo] = []

    @WNDENUMPROC
    def _cb(hwnd, _lp):
        try:
            if not user32.IsWindowVisible(hwnd):
                return True
            if user32.GetWindow(hwnd, GW_OWNER):
                return True
            title = _window_text(hwnd)
            if not title:
                return True
            r = wt.RECT()
            if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
                return True
            if r.right - r.left < 160 or r.bottom - r.top < 120:
                return True
            out.append(WindowInfo(hwnd, title, _window_class(hwnd), r.left, r.top, r.right, r.bottom))
        except Exception:
            pass
        return True

    user32.EnumWindows(_cb, 0)
    return out


CHAT_KEYWORDS = (
    "微信", "WeChat", "QQ", "TIM", "企业微信", "WXWork", "钉钉", "飞书", "Lark",
    "豆包", "Doubao", "Telegram", "Discord", "Slack", "WhatsApp", "Skype", "千牛",
)


def find_chat_window(exclude_hwnds: tuple[int, ...] = ()) -> WindowInfo | None:
    """找最像聊天窗口的窗口：标题命中关键词，按面积优先、前台优先。"""
    fg = user32.GetForegroundWindow()
    best = None
    best_score = -1.0
    for w in list_windows():
        if w.hwnd in exclude_hwnds:
            continue
        hit = any(k.lower() in w.title.lower() for k in CHAT_KEYWORDS)
        if not hit:
            continue
        if w.area > 4_000_000:
            continue
        score = float(w.area) * (2.0 if w.hwnd == fg else 1.0)
        if score > best_score:
            best, best_score = w, score
    return best


def foreground_title() -> str:
    hwnd = user32.GetForegroundWindow()
    return _window_text(hwnd) if hwnd else ""


# ---------- 开机自启 ----------
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_NAME = "PoopHeroPet"


def _launch_command() -> str:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    script = os.path.join(root, "main.py")
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(exe):
        exe = sys.executable
    return f'"{exe}" "{script}"'


def autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, APP_NAME)
            return True
    except OSError:
        return False


def set_autostart(on: bool) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if on:
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, _launch_command())
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False