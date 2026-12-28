"""Native Windows UI Automation (COM) watcher & safe transactional replacer for GrammaFlow.

Works like Grammarly Desktop — reads the focused editable control via Microsoft's
IUIAutomation COM API, applies sentence-aware debounce, and verifies exact target
content before performing any in-place replacement or Undo.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import os
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional, Tuple

from text_utils import compute_adaptive_debounce_ms, has_thai_script, meets_min_length
from win32_bridge import (
    VK_CONTROL,
    get_clipboard_text,
    get_foreground_info,
    release_modifiers,
    send_hotkey_combo,
    set_clipboard_text,
    user32,
)

ole32 = ctypes.windll.ole32
oleaut32 = ctypes.windll.oleaut32

oleaut32.SysFreeString.argtypes = [ctypes.c_void_p]
oleaut32.SysFreeString.restype = None
oleaut32.SysAllocString.argtypes = [wintypes.LPCWSTR]
oleaut32.SysAllocString.restype = ctypes.c_void_p
ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
ole32.CoInitializeEx.restype = ctypes.c_long
ole32.CoUninitialize.argtypes = []
ole32.CoUninitialize.restype = None

COINIT_MULTITHREADED = 0x0

# UIA Pattern & ControlType IDs
UIA_ValuePatternId = 10002
UIA_TextPatternId = 10014
UIA_EditControlTypeId = 50004
UIA_DocumentControlTypeId = 50030
UIA_ComboBoxControlTypeId = 50003

# TextUnit & Endpoint constants
TextUnit_Character = 0
TextUnit_Paragraph = 4
TextPatternRangeEndpoint_End = 1

MAX_SAFE_REPLACE_LEN = 1200
UIA_READ_LIMIT = 1400


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.ULONG),
        ("Data2", wintypes.USHORT),
        ("Data3", wintypes.USHORT),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def _make_guid(guid_str: str) -> GUID:
    g = GUID()
    ole32.CLSIDFromString(ctypes.c_wchar_p(guid_str), ctypes.byref(g))
    return g


CLSID_CUIAutomation = _make_guid("{ff48dba4-60ef-4201-aa87-54103eef594e}")
IID_IUIAutomation = _make_guid("{30cbe57d-d9d0-452a-ab13-7ac5ac4825ee}")
IID_IUIAutomationValuePattern = _make_guid("{a94cd8b1-0844-4cd6-9d2d-640537ab39e9}")
IID_IUIAutomationTextPattern = _make_guid("{32eba289-3583-42c9-9c59-3b6d9a1e9b6a}")


def _vcall(ptr: ctypes.c_void_p, idx: int, restype, *args):
    vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    fn = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *[t for t, _ in args])(vtbl[idx])
    return fn(ptr, *[v for _, v in args])


def _release(ptr: ctypes.c_void_p) -> None:
    if ptr and ptr.value:
        try:
            _vcall(ptr, 2, ctypes.c_ulong)
        except Exception:
            pass


def _bstr_to_str(ptr_val: Optional[int]) -> str:
    if not ptr_val:
        return ""
    try:
        return ctypes.wstring_at(ptr_val)
    finally:
        oleaut32.SysFreeString(ctypes.c_void_p(ptr_val))


def _norm_compare(s: str) -> str:
    return s.replace("\r\n", "\n").replace("\r", "\n").strip()


@dataclass
class UIAFocusedText:
    text: str
    raw_text: str
    hwnd: int
    process_name: str
    mode: str  # "uia_text" | "uia_value"
    rect: Tuple[int, int, int, int]
    element_key: Tuple[int, int, int, int, int]
    can_replace: bool = True
    is_truncated: bool = False


@dataclass
class ReplaceOutcome:
    ok: bool
    reason: str = "ok"  # ok | text_changed | window_changed | truncated | unsupported


class _UIAClient:
    """Thin COM wrapper around IUIAutomation (must be used on one COM thread)."""

    def __init__(self) -> None:
        self._uia = ctypes.c_void_p()
        self._com_inited = False

    def initialize(self) -> bool:
        hr = ole32.CoInitializeEx(None, COINIT_MULTITHREADED)
        if hr in (0, 1):
            self._com_inited = True
        hr2 = ole32.CoCreateInstance(
            ctypes.byref(CLSID_CUIAutomation),
            None,
            1,
            ctypes.byref(IID_IUIAutomation),
            ctypes.byref(self._uia),
        )
        return hr2 == 0 and bool(self._uia.value)

    def close(self) -> None:
        _release(self._uia)
        self._uia = ctypes.c_void_p()
        if self._com_inited:
            try:
                ole32.CoUninitialize()
            except Exception:
                pass
            self._com_inited = False

    def _get_focused_element(self) -> ctypes.c_void_p:
        elem = ctypes.c_void_p()
        if not self._uia.value:
            return elem
        hr = _vcall(self._uia, 8, ctypes.c_long, (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(elem)))
        if hr != 0:
            return ctypes.c_void_p()
        return elem

    def read_focused_editable(
        self,
        own_pid: int,
        is_app_excluded: Callable[[str], bool],
    ) -> Optional[UIAFocusedText]:
        """Inspect currently focused UIA element and read editable text if applicable."""
        elem = self._get_focused_element()
        if not elem.value:
            return None
        try:
            pid = ctypes.c_int(0)
            _vcall(elem, 20, ctypes.c_long, (ctypes.POINTER(ctypes.c_int), ctypes.byref(pid)))
            if pid.value == own_pid:
                return None

            is_pw = wintypes.BOOL(0)
            _vcall(elem, 35, ctypes.c_long, (ctypes.POINTER(wintypes.BOOL), ctypes.byref(is_pw)))
            if is_pw.value:
                return None

            ctype = ctypes.c_int(0)
            _vcall(elem, 21, ctypes.c_long, (ctypes.POINTER(ctypes.c_int), ctypes.byref(ctype)))

            hwnd, proc_name, _ = get_foreground_info()
            if not hwnd or is_app_excluded(proc_name):
                return None

            rect = wintypes.RECT()
            _vcall(elem, 43, ctypes.c_long, (ctypes.POINTER(wintypes.RECT), ctypes.byref(rect)))
            elem_rect = (rect.left, rect.top, rect.right, rect.bottom)

            text_mode = ""
            raw_text = ""

            # 1) Try TextPattern (Microsoft Word, Chrome contenteditable, Notepad, Docs)
            tp = ctypes.c_void_p()
            hr_tp = _vcall(
                elem,
                14,
                ctypes.c_long,
                (ctypes.c_int, UIA_TextPatternId),
                (ctypes.POINTER(GUID), ctypes.byref(IID_IUIAutomationTextPattern)),
                (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(tp)),
            )
            if hr_tp == 0 and tp.value:
                try:
                    is_editable = ctype.value in (
                        UIA_EditControlTypeId,
                        UIA_DocumentControlTypeId,
                        UIA_ComboBoxControlTypeId,
                    )
                    if is_editable:
                        raw_text = self._read_text_pattern_paragraph(tp)
                        if raw_text:
                            text_mode = "uia_text"
                finally:
                    _release(tp)

            # 2) ValuePattern (inputs, textareas) — must be writable
            if not raw_text:
                vp = ctypes.c_void_p()
                hr_vp = _vcall(
                    elem,
                    14,
                    ctypes.c_long,
                    (ctypes.c_int, UIA_ValuePatternId),
                    (ctypes.POINTER(GUID), ctypes.byref(IID_IUIAutomationValuePattern)),
                    (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(vp)),
                )
                if hr_vp == 0 and vp.value:
                    try:
                        read_only = wintypes.BOOL(1)
                        _vcall(vp, 5, ctypes.c_long, (ctypes.POINTER(wintypes.BOOL), ctypes.byref(read_only)))
                        if not read_only.value:
                            b = ctypes.c_void_p()
                            if _vcall(vp, 4, ctypes.c_long, (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(b))) == 0:
                                raw_text = _bstr_to_str(b.value)
                                if raw_text:
                                    text_mode = "uia_value"
                    finally:
                        _release(vp)

            cleaned = _norm_compare(raw_text)
            if not cleaned:
                return None

            # Safety guard: NEVER allow blind full-field replacement if text was truncated
            is_truncated = len(cleaned) > MAX_SAFE_REPLACE_LEN
            can_replace = not is_truncated
            check_text = cleaned[-900:].strip() if is_truncated else cleaned

            return UIAFocusedText(
                text=check_text,
                raw_text=raw_text,
                hwnd=hwnd,
                process_name=proc_name,
                mode=text_mode,
                rect=elem_rect,
                element_key=(hwnd, pid.value, ctype.value, rect.left, rect.top),
                can_replace=can_replace,
                is_truncated=is_truncated,
            )
        finally:
            _release(elem)

    def _read_text_pattern_paragraph(self, tp: ctypes.c_void_p) -> str:
        """Read the active paragraph around the caret via TextPattern.GetSelection()."""
        sel_arr = ctypes.c_void_p()
        hr = _vcall(tp, 5, ctypes.c_long, (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(sel_arr)))
        if hr == 0 and sel_arr.value:
            try:
                length = ctypes.c_int(0)
                _vcall(sel_arr, 3, ctypes.c_long, (ctypes.POINTER(ctypes.c_int), ctypes.byref(length)))
                if length.value > 0:
                    rng = ctypes.c_void_p()
                    if _vcall(
                        sel_arr,
                        4,
                        ctypes.c_long,
                        (ctypes.c_int, 0),
                        (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(rng)),
                    ) == 0 and rng.value:
                        try:
                            _vcall(rng, 6, ctypes.c_long, (ctypes.c_int, TextUnit_Paragraph))
                            b = ctypes.c_void_p()
                            if _vcall(
                                rng,
                                12,
                                ctypes.c_long,
                                (ctypes.c_int, UIA_READ_LIMIT),
                                (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(b)),
                            ) == 0:
                                txt = _bstr_to_str(b.value)
                                if txt and txt.strip():
                                    return txt
                        finally:
                            _release(rng)
            finally:
                _release(sel_arr)

        doc_rng = ctypes.c_void_p()
        if _vcall(tp, 7, ctypes.c_long, (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(doc_rng))) == 0 and doc_rng.value:
            try:
                b = ctypes.c_void_p()
                if _vcall(
                    doc_rng,
                    12,
                    ctypes.c_long,
                    (ctypes.c_int, UIA_READ_LIMIT),
                    (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(b)),
                ) == 0:
                    txt = _bstr_to_str(b.value)
                    lines = [ln for ln in txt.replace("\r\n", "\n").replace("\r", "\n").split("\n") if ln.strip()]
                    return lines[-1] if lines else ""
            finally:
                _release(doc_rng)
        return ""

    def replace_focused_text(
        self,
        target_hwnd: int,
        mode: str,
        expected_text: str,
        new_text: str,
        can_replace: bool = True,
    ) -> ReplaceOutcome:
        """Transactional replace: verifies foreground window and exact text before writing."""
        if not can_replace:
            return ReplaceOutcome(False, "truncated")
        if not target_hwnd:
            return ReplaceOutcome(False, "window_changed")

        try:
            user32.SetForegroundWindow(target_hwnd)
        except Exception:
            pass
        time.sleep(0.08)

        cur_hwnd = int(user32.GetForegroundWindow() or 0)
        if cur_hwnd != target_hwnd:
            return ReplaceOutcome(False, "window_changed")

        elem = self._get_focused_element()
        if not elem.value:
            return ReplaceOutcome(False, "unsupported")

        expected_norm = _norm_compare(expected_text)
        old_clip = get_clipboard_text()
        outcome = ReplaceOutcome(False, "unsupported")

        try:
            # 1) Rich TextPattern (Word, Chrome contenteditable, Notepad)
            if mode == "uia_text":
                tp = ctypes.c_void_p()
                if _vcall(
                    elem,
                    14,
                    ctypes.c_long,
                    (ctypes.c_int, UIA_TextPatternId),
                    (ctypes.POINTER(GUID), ctypes.byref(IID_IUIAutomationTextPattern)),
                    (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(tp)),
                ) == 0 and tp.value:
                    try:
                        sel_arr = ctypes.c_void_p()
                        if _vcall(tp, 5, ctypes.c_long, (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(sel_arr))) == 0 and sel_arr.value:
                            try:
                                length = ctypes.c_int(0)
                                _vcall(sel_arr, 3, ctypes.c_long, (ctypes.POINTER(ctypes.c_int), ctypes.byref(length)))
                                if length.value > 0:
                                    rng = ctypes.c_void_p()
                                    if _vcall(
                                        sel_arr,
                                        4,
                                        ctypes.c_long,
                                        (ctypes.c_int, 0),
                                        (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(rng)),
                                    ) == 0 and rng.value:
                                        try:
                                            _vcall(rng, 6, ctypes.c_long, (ctypes.c_int, TextUnit_Paragraph))
                                            b = ctypes.c_void_p()
                                            para_txt = ""
                                            if _vcall(
                                                rng,
                                                12,
                                                ctypes.c_long,
                                                (ctypes.c_int, UIA_READ_LIMIT),
                                                (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(b)),
                                            ) == 0:
                                                para_txt = _bstr_to_str(b.value)

                                            # Transactional safety check: verify target text hasn't changed!
                                            if expected_norm and _norm_compare(para_txt) != expected_norm:
                                                return ReplaceOutcome(False, "text_changed")

                                            if para_txt.endswith("\r") or para_txt.endswith("\n"):
                                                moved = ctypes.c_int(0)
                                                _vcall(
                                                    rng,
                                                    14,
                                                    ctypes.c_long,
                                                    (ctypes.c_int, TextPatternRangeEndpoint_End),
                                                    (ctypes.c_int, TextUnit_Character),
                                                    (ctypes.c_int, -1),
                                                    (ctypes.POINTER(ctypes.c_int), ctypes.byref(moved)),
                                                )
                                            if _vcall(rng, 16, ctypes.c_long) == 0:
                                                time.sleep(0.03)
                                                release_modifiers()
                                                if set_clipboard_text(new_text):
                                                    time.sleep(0.02)
                                                    send_hotkey_combo(VK_CONTROL, ord("V"))
                                                    outcome = ReplaceOutcome(True, "ok")
                                        finally:
                                            _release(rng)
                            finally:
                                _release(sel_arr)
                    finally:
                        _release(tp)

            # 2) ValuePattern (inputs, textareas)
            if not outcome.ok and mode == "uia_value":
                vp = ctypes.c_void_p()
                if _vcall(
                    elem,
                    14,
                    ctypes.c_long,
                    (ctypes.c_int, UIA_ValuePatternId),
                    (ctypes.POINTER(GUID), ctypes.byref(IID_IUIAutomationValuePattern)),
                    (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(vp)),
                ) == 0 and vp.value:
                    try:
                        b_cur = ctypes.c_void_p()
                        cur_val = ""
                        if _vcall(vp, 4, ctypes.c_long, (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(b_cur))) == 0:
                            cur_val = _bstr_to_str(b_cur.value)
                        if expected_norm and _norm_compare(cur_val) != expected_norm:
                            return ReplaceOutcome(False, "text_changed")

                        b_new = oleaut32.SysAllocString(new_text)
                        if b_new:
                            try:
                                if _vcall(vp, 3, ctypes.c_long, (ctypes.c_void_p, b_new)) == 0:
                                    # Verify read-back in case a controlled React input ignored SetValue
                                    b_chk = ctypes.c_void_p()
                                    chk_val = ""
                                    if _vcall(vp, 4, ctypes.c_long, (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(b_chk))) == 0:
                                        chk_val = _bstr_to_str(b_chk.value)
                                    if _norm_compare(chk_val) == _norm_compare(new_text):
                                        outcome = ReplaceOutcome(True, "ok")
                            finally:
                                oleaut32.SysFreeString(ctypes.c_void_p(b_new))
                    finally:
                        _release(vp)

                if not outcome.ok:
                    release_modifiers()
                    send_hotkey_combo(VK_CONTROL, ord("A"))
                    time.sleep(0.03)
                    if set_clipboard_text(new_text):
                        time.sleep(0.02)
                        send_hotkey_combo(VK_CONTROL, ord("V"))
                        outcome = ReplaceOutcome(True, "ok")
        finally:
            _release(elem)

        if outcome.ok and old_clip is not None:
            def _restore():
                time.sleep(0.3)
                set_clipboard_text(old_clip)

            threading.Thread(target=_restore, daemon=True).start()

        return outcome


class UIATextWatcher:
    """Background poller monitoring focused editable controls with smart sentence-aware debounce."""

    def __init__(
        self,
        on_text_ready: Callable[[UIAFocusedText], None],
        on_typing_activity: Callable[[], None],
        on_focus_changed: Callable[[int], None],
        is_enabled: Callable[[], bool],
        get_debounce_ms: Callable[[], int],
        is_smart_debounce: Callable[[], bool],
        get_min_words: Callable[[], int],
        is_app_excluded: Callable[[str], bool],
        on_log: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._on_text_ready = on_text_ready
        self._on_typing_activity = on_typing_activity
        self._on_focus_changed = on_focus_changed
        self._is_enabled = is_enabled
        self._get_debounce_ms = get_debounce_ms
        self._is_smart_debounce = is_smart_debounce
        self._get_min_words = get_min_words
        self._is_app_excluded = is_app_excluded
        self._on_log = on_log or (lambda _m: None)

        self._own_pid = os.getpid()
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._suppress_until: float = 0.0
        self._last_checked_text: str = ""
        self._last_checked_key: Optional[Tuple[int, int, int, int, int]] = None
        self.last_uia_seen_ts: float = 0.0

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, name="UIATextWatcher", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False

    def suppress_briefly(self, seconds: float = 2.0, accepted_text: str = "") -> None:
        """Avoid immediately re-checking right after we just accepted or undid a replacement."""
        self._suppress_until = time.monotonic() + seconds
        if accepted_text:
            self._last_checked_text = _norm_compare(accepted_text)

    def _run(self) -> None:
        client = _UIAClient()
        if not client.initialize():
            self._on_log("UI Automation failed to initialize.")
            return
        self._on_log("UI Automation watcher active (Word, Chrome, Edge & Windows apps)")

        prev_key: Optional[Tuple[int, int, int, int, int]] = None
        prev_hwnd: int = 0
        prev_text: str = ""
        last_change_ts: float = 0.0
        pending: Optional[UIAFocusedText] = None

        try:
            while self._running:
                time.sleep(0.25)
                if not self._is_enabled():
                    pending = None
                    continue
                if time.monotonic() < self._suppress_until:
                    continue

                cur_fg_hwnd = int(user32.GetForegroundWindow() or 0)
                if cur_fg_hwnd and prev_hwnd and cur_fg_hwnd != prev_hwnd:
                    prev_hwnd = cur_fg_hwnd
                    try:
                        self._on_focus_changed(cur_fg_hwnd)
                    except Exception:
                        pass

                focused = client.read_focused_editable(self._own_pid, self._is_app_excluded)
                if focused is None:
                    prev_key = None
                    prev_text = ""
                    pending = None
                    continue

                self.last_uia_seen_ts = time.monotonic()
                prev_hwnd = focused.hwnd

                if focused.element_key != prev_key:
                    prev_key = focused.element_key
                    prev_text = focused.text
                    pending = None
                    last_change_ts = 0.0
                    continue

                if focused.text != prev_text:
                    prev_text = focused.text
                    pending = focused
                    last_change_ts = time.monotonic()
                    try:
                        self._on_typing_activity()
                    except Exception:
                        pass
                    continue

                if pending is not None and last_change_ts > 0:
                    delay_ms = compute_adaptive_debounce_ms(
                        pending.text,
                        self._get_debounce_ms(),
                        smart_enabled=self._is_smart_debounce(),
                    )
                    if delay_ms is None:
                        pending = None
                        last_change_ts = 0.0
                        continue

                    if time.monotonic() - last_change_ts >= (delay_ms / 1000.0):
                        snap = pending
                        pending = None
                        last_change_ts = 0.0

                        if not meets_min_length(snap.text, self._get_min_words()):
                            continue
                        # Avoid nagging pure-Thai chat during automatic English checks;
                        # users can trigger TH→EN explicitly with Ctrl+Shift+G anytime!
                        if has_thai_script(snap.text) and not any("a" <= c.lower() <= "z" for c in snap.text):
                            continue
                        if (
                            snap.text == self._last_checked_text
                            and snap.element_key == self._last_checked_key
                        ):
                            continue

                        self._last_checked_text = snap.text
                        self._last_checked_key = snap.element_key
                        self._on_log(
                            f"UIA edit in {snap.process_name or 'app'} ({len(snap.text.split())}w, {delay_ms}ms) — checking..."
                        )
                        self._on_text_ready(snap)
        finally:
            client.close()


def read_focused_text_once(
    own_pid: int,
    is_app_excluded: Callable[[str], bool],
) -> Optional[UIAFocusedText]:
    """One-shot UIA read (used when Ctrl+Shift+G is pressed with no highlighted selection)."""
    client = _UIAClient()
    if not client.initialize():
        return None
    try:
        return client.read_focused_editable(own_pid, is_app_excluded)
    finally:
        client.close()


def replace_uia_text(
    target_hwnd: int,
    mode: str,
    expected_text: str,
    new_text: str,
    can_replace: bool = True,
) -> ReplaceOutcome:
    """One-shot COM thread-safe transactional replacement for UIA snapshots."""
    client = _UIAClient()
    if not client.initialize():
        return ReplaceOutcome(False, "unsupported")
    try:
        return client.replace_focused_text(
            target_hwnd, mode, expected_text, new_text, can_replace=can_replace
        )
    finally:
        client.close()
