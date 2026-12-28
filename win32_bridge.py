"""Pure-ctypes Win32 integration for GrammaFlow (64-bit safe).

Provides:
- Non-blocking (<0.05ms) WH_KEYBOARD_LL + WH_MOUSE_LL hooks backed by SimpleQueue
- Global hotkeys (Ctrl+Shift+G check, Ctrl+Alt+G quick-fix)
- Foreground window & process detection (for app exclusion)
- Caret & work-area geometry helpers with DPI awareness
- Clipboard-safe selection copy & in-place text replacement (SendInput)
- True topmost non-activating window helper (WS_EX_NOACTIVATE + HWND_TOPMOST)
- Native Windows System Tray icon with context menu
- Windows Startup registry toggle
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import os
import queue
import tempfile
import threading
import time
import winreg
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Tuple

from PIL import Image, ImageDraw

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
shell32 = ctypes.windll.shell32

# --- 64-bit safe type aliases ---
ULONG_PTR = ctypes.c_size_t
LRESULT = ctypes.c_ssize_t
HHOOK = wintypes.HANDLE
HWND_TYPE = wintypes.HWND

# --- Constants ---
WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14
WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104
WM_LBUTTONDOWN = 0x0201
WM_RBUTTONDOWN = 0x0204
WM_HOTKEY = 0x0312
WM_USER = 0x0400
WM_TRAYICON = WM_USER + 20
WM_COMMAND = 0x0111
WM_DESTROY = 0x0002
WM_QUIT = 0x0012
WM_APP_QUIT = WM_USER + 99

LLKHF_INJECTED = 0x00000010

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000

HOTKEY_ID_CHECK = 1001
HOTKEY_ID_QUICKFIX = 1002
HOTKEY_ID_ACCEPT = 1003
HOTKEY_ID_UNDO = 1004
MONITOR_DEFAULTTONEAREST = 2

GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
HWND_TOPMOST = ctypes.c_void_p(-1)
GA_ROOT = 2

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002

VK_BACK = 0x08
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_CAPITAL = 0x14
VK_ESCAPE = 0x1B
VK_SPACE = 0x20
VK_PRIOR = 0x21
VK_NEXT = 0x22
VK_END = 0x23
VK_HOME = 0x24
VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_DELETE = 0x2E
VK_LWIN = 0x5B
VK_RWIN = 0x5C

SPI_GETWORKAREA = 0x0030
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

# Tray constants
NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
LR_DEFAULTSIZE = 0x0040
TPM_LEFTALIGN = 0x0000
TPM_BOTTOMALIGN = 0x0020
TPM_RIGHTBUTTON = 0x0002
MF_STRING = 0x0000
MF_SEPARATOR = 0x0800
MF_CHECKED = 0x0008

WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
WM_LBUTTONDBLCLK = 0x0203

RESET_VKS = {
    VK_RETURN,
    VK_TAB,
    VK_ESCAPE,
    VK_PRIOR,
    VK_NEXT,
    VK_END,
    VK_HOME,
    VK_LEFT,
    VK_UP,
    VK_RIGHT,
    VK_DOWN,
    VK_DELETE,
}

MODIFIER_VKS = {
    VK_SHIFT,
    0xA0,  # VK_LSHIFT
    0xA1,  # VK_RSHIFT
    VK_CONTROL,
    0xA2,  # VK_LCONTROL
    0xA3,  # VK_RCONTROL
    VK_MENU,
    0xA4,  # VK_LMENU
    0xA5,  # VK_RMENU
    VK_LWIN,
    VK_RWIN,
    VK_CAPITAL,
}

# Fallback OEM punctuation map for standard US layout if ToUnicodeEx fails
_OEM_UNSHIFTED = {
    0xBA: ";",
    0xBB: "=",
    0xBC: ",",
    0xBD: "-",
    0xBE: ".",
    0xBF: "/",
    0xC0: "`",
    0xDB: "[",
    0xDC: "\\",
    0xDD: "]",
    0xDE: "'",
}
_OEM_SHIFTED = {
    0xBA: ":",
    0xBB: "+",
    0xBC: "<",
    0xBD: "_",
    0xBE: ">",
    0xBF: "?",
    0xC0: "~",
    0xDB: "{",
    0xDC: "|",
    0xDD: "}",
    0xDE: '"',
}


# --- Win32 Structures ---
class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", wintypes.POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hwndActive", wintypes.HWND),
        ("hwndFocus", wintypes.HWND),
        ("hwndCapture", wintypes.HWND),
        ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND),
        ("hwndCaret", wintypes.HWND),
        ("rcCaret", wintypes.RECT),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT),
        ("lpfnWndProc", ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
    ]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
    ]


# --- Explicit 64-bit-safe Function Prototypes ---
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = HHOOK
user32.CallNextHookEx.argtypes = [HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [HHOOK]
user32.UnhookWindowsHookEx.restype = wintypes.BOOL

user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT

user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.GetParent.argtypes = [wintypes.HWND]
user32.GetParent.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.SetWindowPos.argtypes = [
    wintypes.HWND,
    wintypes.HWND,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.UINT,
]
user32.SetWindowPos.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL

user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUITHREADINFO)]
user32.GetGUIThreadInfo.restype = wintypes.BOOL
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.ClientToScreen.restype = wintypes.BOOL
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetKeyboardLayout.argtypes = [wintypes.DWORD]
user32.GetKeyboardLayout.restype = wintypes.HKL
user32.ToUnicodeEx.argtypes = [
    wintypes.UINT,
    wintypes.UINT,
    ctypes.POINTER(ctypes.c_ubyte),
    wintypes.LPWSTR,
    ctypes.c_int,
    wintypes.UINT,
    wintypes.HKL,
]
user32.ToUnicodeEx.restype = ctypes.c_int
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.GetKeyState.argtypes = [ctypes.c_int]
user32.GetKeyState.restype = ctypes.c_short

user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wintypes.BOOL
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostThreadMessageW.restype = wintypes.BOOL
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.MonitorFromWindow.restype = wintypes.HMONITOR
user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
user32.MonitorFromPoint.restype = wintypes.HMONITOR
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO)]
user32.GetMonitorInfoW.restype = wintypes.BOOL

kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE

kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalUnlock.restype = wintypes.BOOL
user32.GetClipboardData.argtypes = [wintypes.UINT]
user32.GetClipboardData.restype = wintypes.HANDLE
user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
user32.SetClipboardData.restype = wintypes.HANDLE

if ctypes.sizeof(ctypes.c_void_p) == 8:
    user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    _get_window_long = user32.GetWindowLongPtrW
    _set_window_long = user32.SetWindowLongPtrW
else:
    _get_window_long = user32.GetWindowLongW
    _set_window_long = user32.SetWindowLongW


def enable_dpi_awareness() -> None:
    """Make Windows coordinates match Tk coordinates cleanly on scaled displays."""
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


# --- Helper Functions ---
def make_window_noactivate(tk_window) -> None:
    """Apply WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | HWND_TOPMOST to a Tk Toplevel."""
    try:
        tk_window.update_idletasks()
        hwnd = tk_window.winfo_id()
        target = user32.GetAncestor(hwnd, GA_ROOT) or user32.GetParent(hwnd) or hwnd
        ex_style = _get_window_long(target, GWL_EXSTYLE)
        new_style = ex_style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST
        _set_window_long(target, GWL_EXSTYLE, new_style)
        user32.SetWindowPos(
            target,
            HWND_TOPMOST,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_FRAMECHANGED,
        )
    except Exception:
        pass


def get_foreground_info() -> Tuple[int, str, str]:
    """Return (hwnd, process_exe_name, window_title) for the active foreground window."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return 0, "", ""

    title_buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, title_buf, 512)
    title = title_buf.value

    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    proc_name = ""
    if pid.value:
        hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
        if hproc:
            try:
                size = wintypes.DWORD(1024)
                path_buf = ctypes.create_unicode_buffer(1024)
                if kernel32.QueryFullProcessImageNameW(hproc, 0, path_buf, ctypes.byref(size)):
                    proc_name = os.path.basename(path_buf.value)
            finally:
                kernel32.CloseHandle(hproc)
    return int(hwnd), proc_name, title


def parse_hotkey_string(hotkey: str, fallback_mod: int, fallback_vk: int) -> Tuple[int, int]:
    """Parse strings like 'Ctrl+Shift+G' or 'Ctrl+Alt+Enter' into (Win32 modifiers, vk)."""
    if not hotkey or not hotkey.strip():
        return fallback_mod | MOD_NOREPEAT, fallback_vk
    parts = [p.strip().lower() for p in hotkey.split("+") if p.strip()]
    mods = MOD_NOREPEAT
    vk = 0
    special = {
        "enter": VK_RETURN,
        "return": VK_RETURN,
        "space": VK_SPACE,
        "tab": VK_TAB,
        "esc": VK_ESCAPE,
        "escape": VK_ESCAPE,
    }
    for p in parts:
        if p in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif p == "shift":
            mods |= MOD_SHIFT
        elif p == "alt":
            mods |= MOD_ALT
        elif p in special:
            vk = special[p]
        elif len(p) == 1 and p.isalnum():
            vk = ord(p.upper())
        elif p.startswith("f") and p[1:].isdigit():
            fnum = int(p[1:])
            if 1 <= fnum <= 12:
                vk = 0x70 + (fnum - 1)
    if not vk or mods == MOD_NOREPEAT:
        return fallback_mod | MOD_NOREPEAT, fallback_vk
    return mods, vk


def get_work_area(hwnd: int = 0, point: Optional[Tuple[int, int]] = None) -> Tuple[int, int, int, int]:
    """Return (left, top, right, bottom) of the active monitor's work area."""
    hmon = None
    try:
        if point is not None:
            hmon = user32.MonitorFromPoint(wintypes.POINT(point[0], point[1]), MONITOR_DEFAULTTONEAREST)
        elif hwnd:
            hmon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        else:
            fg = user32.GetForegroundWindow()
            if fg:
                hmon = user32.MonitorFromWindow(fg, MONITOR_DEFAULTTONEAREST)
        if hmon:
            mi = MONITORINFO()
            mi.cbSize = ctypes.sizeof(MONITORINFO)
            if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                r = mi.rcWork
                return r.left, r.top, r.right, r.bottom
    except Exception:
        pass

    rect = wintypes.RECT()
    if user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
        return rect.left, rect.top, rect.right, rect.bottom
    return 0, 0, 1920, 1040


def get_caret_screen_pos(hwnd: int = 0) -> Optional[Tuple[int, int]]:
    """Return approximate (x, y) screen coordinates of the text caret, if exposed."""
    target = hwnd or user32.GetForegroundWindow()
    if not target:
        return None
    tid = user32.GetWindowThreadProcessId(target, None)
    info = GUITHREADINFO()
    info.cbSize = ctypes.sizeof(GUITHREADINFO)
    if not user32.GetGUIThreadInfo(tid, ctypes.byref(info)):
        return None
    if not info.hwndCaret:
        return None
    pt = wintypes.POINT(info.rcCaret.right, info.rcCaret.bottom)
    if user32.ClientToScreen(info.hwndCaret, ctypes.byref(pt)):
        if pt.x > 5 or pt.y > 5:
            return pt.x, pt.y
    return None


def get_cursor_pos() -> Tuple[int, int]:
    pt = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


# --- Clipboard Helpers ---
def get_clipboard_text() -> Optional[str]:
    """Read CF_UNICODETEXT from the Windows clipboard safely."""
    for _ in range(5):
        if user32.OpenClipboard(None):
            try:
                handle = user32.GetClipboardData(CF_UNICODETEXT)
                if not handle:
                    return None
                ptr = kernel32.GlobalLock(handle)
                if not ptr:
                    return None
                try:
                    return ctypes.wstring_at(ptr)
                finally:
                    kernel32.GlobalUnlock(handle)
            finally:
                user32.CloseClipboard()
        time.sleep(0.015)
    return None


def set_clipboard_text(text: str) -> bool:
    """Write Unicode text to the Windows clipboard safely."""
    data = (text + "\0").encode("utf-16-le")
    for _ in range(5):
        if user32.OpenClipboard(None):
            try:
                user32.EmptyClipboard()
                hmem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
                if not hmem:
                    return False
                ptr = kernel32.GlobalLock(hmem)
                if not ptr:
                    return False
                ctypes.memmove(ptr, data, len(data))
                kernel32.GlobalUnlock(hmem)
                user32.SetClipboardData(CF_UNICODETEXT, hmem)
                return True
            finally:
                user32.CloseClipboard()
        time.sleep(0.015)
    return False


# --- Keyboard Input Simulation ---
def _make_key_input(vk: int, key_up: bool = False) -> INPUT:
    flags = KEYEVENTF_KEYUP if key_up else 0
    return INPUT(
        type=INPUT_KEYBOARD,
        union=_INPUT_UNION(
            ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0)
        ),
    )


def _send_inputs(inputs: list[INPUT]) -> None:
    if not inputs:
        return
    arr = (INPUT * len(inputs))(*inputs)
    user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))


def release_modifiers() -> None:
    """Ensure Shift/Ctrl/Alt keys are released before injecting shortcuts."""
    ups = [
        _make_key_input(vk, key_up=True)
        for vk in (VK_SHIFT, 0xA0, 0xA1, VK_CONTROL, 0xA2, 0xA3, VK_MENU, 0xA4, 0xA5)
        if user32.GetAsyncKeyState(vk) & 0x8000
    ]
    if ups:
        _send_inputs(ups)
        time.sleep(0.02)


def send_hotkey_combo(modifier_vk: int, key_vk: int) -> None:
    _send_inputs(
        [
            _make_key_input(modifier_vk, False),
            _make_key_input(key_vk, False),
            _make_key_input(key_vk, True),
            _make_key_input(modifier_vk, True),
        ]
    )


def copy_selection_from_active_app() -> Tuple[str, int]:
    """Copy currently selected text via Ctrl+C without destroying user's clipboard."""
    hwnd = int(user32.GetForegroundWindow() or 0)
    old_clip = get_clipboard_text()
    sentinel = f"__GRAMMAFLOW_SENTINEL_{time.time_ns()}__"
    set_clipboard_text(sentinel)

    release_modifiers()
    send_hotkey_combo(VK_CONTROL, ord("C"))

    selected = ""
    for _ in range(12):
        time.sleep(0.025)
        val = get_clipboard_text()
        if val is not None and val != sentinel:
            selected = val
            break

    if old_clip is not None:
        set_clipboard_text(old_clip)
    return selected, hwnd


def replace_text_in_app(
    target_hwnd: int,
    new_text: str,
    backspace_count: int = 0,
) -> bool:
    """Focus target_hwnd, optionally erase `backspace_count` chars, and paste `new_text`."""
    if not target_hwnd:
        return False

    old_clip = get_clipboard_text()
    try:
        user32.SetForegroundWindow(target_hwnd)
    except Exception:
        pass
    time.sleep(0.06)

    release_modifiers()

    if backspace_count > 0:
        remaining = backspace_count
        while remaining > 0:
            chunk = min(remaining, 64)
            events = []
            for _ in range(chunk):
                events.append(_make_key_input(VK_BACK, False))
                events.append(_make_key_input(VK_BACK, True))
            _send_inputs(events)
            remaining -= chunk
            if remaining > 0:
                time.sleep(0.01)
        time.sleep(0.03)

    if not set_clipboard_text(new_text):
        return False
    time.sleep(0.02)
    send_hotkey_combo(VK_CONTROL, ord("V"))

    if old_clip is not None:
        def _restore():
            time.sleep(0.25)
            set_clipboard_text(old_clip)

        threading.Thread(target=_restore, daemon=True).start()

    return True


# --- Live Typing Buffer & Non-Blocking Global Hook Manager ---
@dataclass
class TypingSnapshot:
    text: str
    hwnd: int
    process_name: str
    source: str  # "live" | "selection" | "uia_text" | "uia_value"
    backspace_count: int
    can_replace: bool = True


class GlobalInputWatcher:
    """Runs non-blocking WH_KEYBOARD_LL + WH_MOUSE_LL + RegisterHotKey on a Win32 thread,
    processing events asynchronously on a worker thread so Windows never times out the hook.
    """

    def __init__(
        self,
        on_typing_pause: Callable[[TypingSnapshot], None],
        on_typing_activity: Callable[[], None],
        on_hotkey_check: Callable[[], None],
        on_hotkey_quickfix: Callable[[], None],
        on_hotkey_accept: Callable[[], None],
        on_hotkey_undo: Callable[[], None],
        on_escape_key: Callable[[], None],
        is_enabled: Callable[[], bool],
        get_debounce_ms: Callable[[], int],
        get_min_words: Callable[[], int],
        is_app_excluded: Callable[[str], bool],
        hotkey_check: str = "Ctrl+Shift+G",
        hotkey_quickfix: str = "Ctrl+Alt+G",
        hotkey_accept: str = "Ctrl+Alt+Enter",
        hotkey_undo: str = "Ctrl+Alt+Z",
        on_log: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._on_typing_pause = on_typing_pause
        self._on_typing_activity = on_typing_activity
        self._on_hotkey_check = on_hotkey_check
        self._on_hotkey_quickfix = on_hotkey_quickfix
        self._on_hotkey_accept = on_hotkey_accept
        self._on_hotkey_undo = on_hotkey_undo
        self._on_escape_key = on_escape_key
        self._is_enabled = is_enabled
        self._get_debounce_ms = get_debounce_ms
        self._get_min_words = get_min_words
        self._is_app_excluded = is_app_excluded
        self._hotkey_check = hotkey_check
        self._hotkey_quickfix = hotkey_quickfix
        self._hotkey_accept = hotkey_accept
        self._hotkey_undo = hotkey_undo
        self._on_log = on_log or (lambda _msg: None)

        self._lock = threading.Lock()
        self._buffer: list[str] = []
        self._buffer_hwnd: int = 0
        self._buffer_proc: str = ""
        self._timer: Optional[threading.Timer] = None
        self._events: queue.SimpleQueue = queue.SimpleQueue()

        self._hook_thread: Optional[threading.Thread] = None
        self._worker_thread: Optional[threading.Thread] = None
        self._thread_id: int = 0
        self._running = False
        self._kb_hook = None
        self._mouse_hook = None
        self._kb_proc_ref = None
        self._mouse_proc_ref = None
        self._own_pid = os.getpid()

        self.kb_hook_ok = False
        self.hotkeys_ok = False

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._worker_thread = threading.Thread(
            target=self._process_events_loop, name="InputProcessor", daemon=True
        )
        self._worker_thread.start()
        self._hook_thread = threading.Thread(
            target=self._run_loop, name="Win32HookLoop", daemon=True
        )
        self._hook_thread.start()

    def stop(self) -> None:
        self._running = False
        self.clear_buffer()
        self._events.put(("stop",))
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)

    def clear_buffer(self) -> None:
        with self._lock:
            self._buffer.clear()
            self._buffer_hwnd = 0
            self._buffer_proc = ""
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None

    def get_current_buffer(self) -> Optional[TypingSnapshot]:
        with self._lock:
            text = "".join(self._buffer).strip()
            if not text:
                return None
            return TypingSnapshot(
                text=text,
                hwnd=self._buffer_hwnd,
                process_name=self._buffer_proc,
                source="live",
                backspace_count=len(self._buffer),
            )

    def _schedule_check(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
        delay_s = max(0.3, self._get_debounce_ms() / 1000.0)
        self._timer = threading.Timer(delay_s, self._fire_pause_check)
        self._timer.daemon = True
        self._timer.start()

    def _fire_pause_check(self) -> None:
        if not self._is_enabled():
            return
        with self._lock:
            raw = "".join(self._buffer)
            hwnd = self._buffer_hwnd
            proc = self._buffer_proc
        text = raw.strip()
        if not text:
            return
        words = text.split()
        if len(words) < max(2, self._get_min_words()):
            return
        cur_hwnd = int(user32.GetForegroundWindow() or 0)
        if cur_hwnd != hwnd:
            return
        snap = TypingSnapshot(
            text=text,
            hwnd=hwnd,
            process_name=proc,
            source="live",
            backspace_count=len(raw),
        )
        self._on_log(f"Paused in {proc or 'app'} ({len(words)} words) — checking...")
        self._on_typing_pause(snap)

    def _decode_vk(self, vk: int, scan: int, hwnd: int, shift: bool, caps: bool) -> str:
        """Convert virtual key + Shift/CapsLock into a Unicode character with safe fallback."""
        state = (ctypes.c_ubyte * 256)()
        if shift:
            state[VK_SHIFT] = 0x80
        if caps:
            state[VK_CAPITAL] = 0x01

        tid = user32.GetWindowThreadProcessId(hwnd, None) if hwnd else 0
        hkl = user32.GetKeyboardLayout(tid) or user32.GetKeyboardLayout(0)
        buf = ctypes.create_unicode_buffer(8)
        rc = user32.ToUnicodeEx(vk, scan, state, buf, 8, 0, hkl)
        if rc >= 1 and buf.value:
            ch = buf.value[0]
            if ord(ch) >= 32:
                return ch

        # Safe ASCII fallback when ToUnicodeEx returns 0 (e.g. layout quirks)
        if vk == VK_SPACE:
            return " "
        if 0x41 <= vk <= 0x5A:  # A-Z
            upper = shift ^ caps
            return chr(vk) if upper else chr(vk + 32)
        if 0x30 <= vk <= 0x39 and not shift:  # 0-9
            return chr(vk)
        if vk in _OEM_UNSHIFTED:
            return _OEM_SHIFTED[vk] if shift else _OEM_UNSHIFTED[vk]
        return ""

    def _process_events_loop(self) -> None:
        while self._running:
            ev = self._events.get()
            kind = ev[0]
            if kind == "stop":
                break
            try:
                if kind == "key":
                    _, vk, scan, flags, shift, caps, ctrl, alt, win = ev
                    self._handle_key_event(vk, scan, flags, shift, caps, ctrl, alt, win)
                elif kind == "click":
                    _, px, py = ev
                    pt = wintypes.POINT(px, py)
                    clicked_hwnd = user32.WindowFromPoint(pt)
                    pid = wintypes.DWORD(0)
                    if clicked_hwnd:
                        user32.GetWindowThreadProcessId(clicked_hwnd, ctypes.byref(pid))
                    if pid.value != self._own_pid:
                        self.clear_buffer()
            except Exception as exc:
                self._on_log(f"Input handler error: {exc}")

    def _handle_key_event(
        self,
        vk: int,
        scan: int,
        flags: int,
        shift: bool,
        caps: bool,
        ctrl: bool,
        alt: bool,
        win: bool,
    ) -> None:
        if vk == VK_ESCAPE and not (ctrl or alt or win):
            self.clear_buffer()
            try:
                self._on_escape_key()
            except Exception:
                pass
            return

        if flags & LLKHF_INJECTED:
            return
        if not self._is_enabled():
            return
        if vk in MODIFIER_VKS:
            return

        if ctrl or alt or win:
            self.clear_buffer()
            return

        if vk in RESET_VKS:
            self.clear_buffer()
            return

        hwnd, proc_name, _ = get_foreground_info()
        if not hwnd:
            return

        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == self._own_pid:
            return

        if self._is_app_excluded(proc_name):
            self.clear_buffer()
            return

        with self._lock:
            if hwnd != self._buffer_hwnd:
                self._buffer.clear()
                self._buffer_hwnd = hwnd
                self._buffer_proc = proc_name

            if vk == VK_BACK:
                if self._buffer:
                    self._buffer.pop()
                self._schedule_check()
                return

            ch = self._decode_vk(vk, scan, hwnd, shift, caps)
            if not ch or ord(ch) < 32:
                return

            self._buffer.append(ch)
            if len(self._buffer) > 600:
                self._buffer = self._buffer[-500:]
            self._schedule_check()

        try:
            self._on_typing_activity()
        except Exception:
            pass

    def _run_loop(self) -> None:
        self._thread_id = kernel32.GetCurrentThreadId()

        def kb_proc(nCode, wParam, lParam):
            if nCode >= 0 and wParam in (WM_KEYDOWN, WM_SYSKEYDOWN):
                kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if not (kb.flags & LLKHF_INJECTED):
                    shift = bool(user32.GetAsyncKeyState(VK_SHIFT) & 0x8000)
                    caps = bool(user32.GetKeyState(VK_CAPITAL) & 0x0001)
                    ctrl = bool(user32.GetAsyncKeyState(VK_CONTROL) & 0x8000)
                    alt = bool(user32.GetAsyncKeyState(VK_MENU) & 0x8000)
                    win = bool(
                        (user32.GetAsyncKeyState(VK_LWIN) & 0x8000)
                        or (user32.GetAsyncKeyState(VK_RWIN) & 0x8000)
                    )
                    self._events.put(("key", kb.vkCode, kb.scanCode, kb.flags, shift, caps, ctrl, alt, win))
            return user32.CallNextHookEx(self._kb_hook, nCode, wParam, lParam)

        def mouse_proc(nCode, wParam, lParam):
            if nCode >= 0 and wParam in (WM_LBUTTONDOWN, WM_RBUTTONDOWN):
                ms = ctypes.cast(lParam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                self._events.put(("click", ms.pt.x, ms.pt.y))
            return user32.CallNextHookEx(self._mouse_hook, nCode, wParam, lParam)

        self._kb_proc_ref = HOOKPROC(kb_proc)
        self._mouse_proc_ref = HOOKPROC(mouse_proc)

        hmod = kernel32.GetModuleHandleW(None)
        self._kb_hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kb_proc_ref, hmod, 0)
        if not self._kb_hook:
            self._kb_hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kb_proc_ref, None, 0)
        self._mouse_hook = user32.SetWindowsHookExW(WH_MOUSE_LL, self._mouse_proc_ref, hmod, 0)
        if not self._mouse_hook:
            self._mouse_hook = user32.SetWindowsHookExW(WH_MOUSE_LL, self._mouse_proc_ref, None, 0)
        self.kb_hook_ok = bool(self._kb_hook)

        m1, k1 = parse_hotkey_string(self._hotkey_check, MOD_CONTROL | MOD_SHIFT, ord("G"))
        m2, k2 = parse_hotkey_string(self._hotkey_quickfix, MOD_CONTROL | MOD_ALT, ord("G"))
        m3, k3 = parse_hotkey_string(self._hotkey_accept, MOD_CONTROL | MOD_ALT, VK_RETURN)
        m4, k4 = parse_hotkey_string(self._hotkey_undo, MOD_CONTROL | MOD_ALT, ord("Z"))

        hk1 = bool(user32.RegisterHotKey(None, HOTKEY_ID_CHECK, m1, k1))
        hk2 = bool(user32.RegisterHotKey(None, HOTKEY_ID_QUICKFIX, m2, k2))
        hk3 = bool(user32.RegisterHotKey(None, HOTKEY_ID_ACCEPT, m3, k3))
        hk4 = bool(user32.RegisterHotKey(None, HOTKEY_ID_UNDO, m4, k4))
        self.hotkeys_ok = hk1 and hk2
        self._on_log(
            f"Hooks ready (keyboard={'OK' if self.kb_hook_ok else 'FAILED'}, "
            f"hotkeys={'OK' if (hk1 and hk2 and hk3 and hk4) else 'PARTIAL/IN USE'})"
        )

        msg = wintypes.MSG()
        while self._running and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                if msg.wParam == HOTKEY_ID_CHECK:
                    self._on_log(f"Hotkey {self._hotkey_check} pressed")
                    threading.Thread(target=self._on_hotkey_check, daemon=True).start()
                elif msg.wParam == HOTKEY_ID_QUICKFIX:
                    self._on_log(f"Hotkey {self._hotkey_quickfix} pressed")
                    threading.Thread(target=self._on_hotkey_quickfix, daemon=True).start()
                elif msg.wParam == HOTKEY_ID_ACCEPT:
                    threading.Thread(target=self._on_hotkey_accept, daemon=True).start()
                elif msg.wParam == HOTKEY_ID_UNDO:
                    threading.Thread(target=self._on_hotkey_undo, daemon=True).start()
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        user32.UnregisterHotKey(None, HOTKEY_ID_CHECK)
        user32.UnregisterHotKey(None, HOTKEY_ID_QUICKFIX)
        user32.UnregisterHotKey(None, HOTKEY_ID_ACCEPT)
        user32.UnregisterHotKey(None, HOTKEY_ID_UNDO)
        if self._kb_hook:
            user32.UnhookWindowsHookEx(self._kb_hook)
            self._kb_hook = None
        if self._mouse_hook:
            user32.UnhookWindowsHookEx(self._mouse_hook)
            self._mouse_hook = None


# --- Native Windows System Tray Icon ---
def _generate_tray_ico(active: bool = True) -> Path:
    """Create a crisp circular emerald/gray 'G' .ico file using Pillow."""
    tag = "active" if active else "paused"
    ico_path = Path(tempfile.gettempdir()) / f"grammaflow_tray_{tag}.ico"
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    bg = (16, 185, 129, 255) if active else (100, 116, 139, 255)
    ring = (52, 211, 153, 255) if active else (148, 163, 184, 255)
    draw.ellipse((4, 4, size - 4, size - 4), fill=bg, outline=ring, width=3)
    draw.arc((16, 16, 48, 48), start=40, end=330, fill=(255, 255, 255, 255), width=6)
    draw.line((33, 32, 47, 32), fill=(255, 255, 255, 255), width=6)
    draw.line((45, 32, 45, 44), fill=(255, 255, 255, 255), width=5)
    img.save(ico_path, format="ICO", sizes=[(32, 32), (16, 16)])
    return ico_path


class SystemTrayIcon:
    """Native Win32 system tray icon with right-click menu."""

    ID_OPEN = 101
    ID_CHECK = 102
    ID_CLIPBOARD = 107
    ID_TOGGLE = 103
    ID_SNOOZE = 105
    ID_UNDO = 106
    ID_EXIT = 104

    def __init__(
        self,
        on_open_dashboard: Callable[[], None],
        on_check_selection: Callable[[], None],
        on_check_clipboard: Callable[[], None],
        on_toggle_realtime: Callable[[], None],
        on_snooze_30m: Callable[[], None],
        on_undo_last: Callable[[], None],
        on_exit: Callable[[], None],
        is_realtime_enabled: Callable[[], bool],
    ) -> None:
        self._on_open_dashboard = on_open_dashboard
        self._on_check_selection = on_check_selection
        self._on_check_clipboard = on_check_clipboard
        self._on_toggle_realtime = on_toggle_realtime
        self._on_snooze_30m = on_snooze_30m
        self._on_undo_last = on_undo_last
        self._on_exit = on_exit
        self._is_realtime_enabled = is_realtime_enabled

        self._hwnd: int = 0
        self._thread: Optional[threading.Thread] = None
        self._wndproc_ref = None
        self._hicon_active = None
        self._hicon_paused = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="Win32TrayLoop", daemon=True)
        self._thread.start()

    def update_state(self, active: bool) -> None:
        if not self._hwnd:
            return
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self._hwnd
        nid.uID = 1
        nid.uFlags = NIF_ICON | NIF_TIP
        nid.hIcon = self._hicon_active if active else self._hicon_paused
        nid.szTip = f"GrammaFlow — {'Active' if active else 'Paused'} (Ctrl+Shift+G)"
        shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

    def stop(self) -> None:
        if self._hwnd:
            user32.PostMessageW(self._hwnd, WM_APP_QUIT, 0, 0)

    def _show_menu(self, hwnd: int) -> None:
        menu = user32.CreatePopupMenu()
        enabled = self._is_realtime_enabled()
        user32.AppendMenuW(menu, MF_STRING, self.ID_OPEN, "Open GrammaFlow Dashboard")
        user32.AppendMenuW(menu, MF_STRING, self.ID_CHECK, "Check Text Now (Ctrl+Shift+G)")
        user32.AppendMenuW(menu, MF_STRING, self.ID_CLIPBOARD, "Check Clipboard Text")
        user32.AppendMenuW(menu, MF_STRING, self.ID_UNDO, "Undo Last Fix (Ctrl+Alt+Z)")
        flags = MF_STRING | (MF_CHECKED if enabled else 0)
        user32.AppendMenuW(menu, flags, self.ID_TOGGLE, "Realtime Auto-Check")
        user32.AppendMenuW(menu, MF_STRING, self.ID_SNOOZE, "Snooze for 30 Minutes")
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(menu, MF_STRING, self.ID_EXIT, "Quit GrammaFlow")

        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(hwnd)
        user32.TrackPopupMenu(
            menu,
            TPM_LEFTALIGN | TPM_BOTTOMALIGN | TPM_RIGHTBUTTON,
            pt.x,
            pt.y,
            0,
            hwnd,
            None,
        )
        user32.DestroyMenu(menu)

    def _run(self) -> None:
        hinstance = kernel32.GetModuleHandleW(None)
        class_name = f"GrammaFlowTrayClass_{os.getpid()}"

        ico_active = _generate_tray_ico(True)
        ico_paused = _generate_tray_ico(False)
        self._hicon_active = user32.LoadImageW(
            None, str(ico_active), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE
        )
        self._hicon_paused = user32.LoadImageW(
            None, str(ico_paused), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE
        )

        WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

        def wnd_proc(hwnd, msg, wparam, lparam):
            if msg == WM_TRAYICON:
                if lparam == WM_RBUTTONUP:
                    self._show_menu(hwnd)
                elif lparam in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                    self._on_open_dashboard()
                return 0
            if msg == WM_COMMAND:
                cmd = wparam & 0xFFFF
                if cmd == self.ID_OPEN:
                    self._on_open_dashboard()
                elif cmd == self.ID_CHECK:
                    threading.Thread(target=self._on_check_selection, daemon=True).start()
                elif cmd == self.ID_CLIPBOARD:
                    threading.Thread(target=self._on_check_clipboard, daemon=True).start()
                elif cmd == self.ID_UNDO:
                    threading.Thread(target=self._on_undo_last, daemon=True).start()
                elif cmd == self.ID_TOGGLE:
                    self._on_toggle_realtime()
                elif cmd == self.ID_SNOOZE:
                    self._on_snooze_30m()
                elif cmd == self.ID_EXIT:
                    self._on_exit()
                return 0
            if msg == WM_APP_QUIT:
                nid = NOTIFYICONDATAW()
                nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
                nid.hWnd = hwnd
                nid.uID = 1
                shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
                user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._wndproc_ref = WNDPROC(wnd_proc)
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinstance
        wc.lpszClassName = class_name
        user32.RegisterClassW(ctypes.byref(wc))

        self._hwnd = user32.CreateWindowExW(
            0, class_name, "GrammaFlowTray", 0, 0, 0, 0, 0, None, None, hinstance, None
        )

        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self._hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAYICON
        active = self._is_realtime_enabled()
        nid.hIcon = self._hicon_active if active else self._hicon_paused
        nid.szTip = f"GrammaFlow — {'Active' if active else 'Paused'} (Ctrl+Shift+G)"
        shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))

        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))


# --- Windows Startup Registry Helper ---
STARTUP_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_VALUE_NAME = "GrammaFlow"


def is_startup_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_REG_PATH, 0, winreg.KEY_READ) as key:
            winreg.QueryValueEx(key, STARTUP_VALUE_NAME)
            return True
    except OSError:
        return False


def set_startup_enabled(enable: bool, launch_cmd: str) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enable:
                winreg.SetValueEx(key, STARTUP_VALUE_NAME, 0, winreg.REG_SZ, launch_cmd)
            else:
                try:
                    winreg.DeleteValue(key, STARTUP_VALUE_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False
