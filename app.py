"""GrammaFlow — Constant Realtime System-Wide AI Grammar Assistant for Windows."""

from __future__ import annotations

import argparse
import os
import queue
import signal
import sys
import tempfile
import threading
import time
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Optional

from ai_engine import GrammarEngine, GrammarResult
from config import CONFIG_DIR, AppConfig, load_config, save_config
from history_store import HistoryStore
from text_utils import has_thai_script
from ui import DashboardWindow, FloatingCard, FloatingPill, get_theme, set_appearance
from uia_watcher import (
    ReplaceOutcome,
    UIAFocusedText,
    UIATextWatcher,
    read_focused_text_once,
    replace_uia_text,
)
from win32_bridge import (
    GlobalInputWatcher,
    SystemTrayIcon,
    TypingSnapshot,
    copy_selection_from_active_app,
    enable_dpi_awareness,
    get_clipboard_text,
    get_foreground_info,
    is_startup_enabled,
    replace_text_in_app,
    set_clipboard_text,
    set_startup_enabled,
)

PID_FILE = Path(tempfile.gettempdir()) / "grammaflow.pid"
LOG_FILE = CONFIG_DIR / "grammaflow.log"


@dataclass
class UndoEntry:
    hwnd: int
    source: str
    original: str
    corrected: str
    process_name: str
    timestamp: float


def _stop_previous_instance() -> None:
    """Terminate an older GrammaFlow process if one is still running."""
    if not PID_FILE.exists():
        return
    try:
        old_pid = int(PID_FILE.read_text(encoding="utf-8").strip())
        if old_pid and old_pid != os.getpid():
            os.kill(old_pid, signal.SIGTERM)
            time.sleep(0.25)
    except Exception:
        pass


def _write_pid_file() -> None:
    try:
        PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    except Exception:
        pass


class GrammaFlowApp:
    """Main controller connecting UIA watcher, Win32 hooks, AI engine, Tray, and Floating UI."""

    def __init__(self, start_minimized: bool = False) -> None:
        enable_dpi_awareness()
        self.cfg: AppConfig = load_config()
        set_appearance(self.cfg.appearance)
        self.engine = GrammarEngine()
        self.history_store = HistoryStore()

        self._root = tk.Tk()
        if start_minimized:
            self._root.withdraw()

        self._ui_queue: queue.SimpleQueue = queue.SimpleQueue()
        self._check_seq = 0
        self._seq_lock = threading.Lock()
        self._latest_result: Optional[GrammarResult] = None
        self._latest_snapshot: Optional[TypingSnapshot] = None
        self._latest_rule_note: str = ""
        self._last_dispatched: tuple[int, str, float] = (0, "", 0.0)
        self._last_undo: Optional[UndoEntry] = None
        self._spinner_job: Optional[str] = None
        self._theme_poll_job: Optional[str] = None

        self._snooze_until: float = 0.0
        self._snooze_timer: Optional[threading.Timer] = None
        self._muted_apps_until: Dict[str, float] = {}
        self._dismissed_texts: set[str] = set()

        self._create_floating_ui()
        self.dashboard = DashboardWindow(
            self._root,
            cfg=self.cfg,
            on_save_config=self._on_save_config,
            on_test_check=self._run_async_test_check,
            on_test_popup=self._show_demo_popup,
            on_toggle_startup=self._toggle_startup,
            is_startup_on=is_startup_enabled,
            get_stats=lambda: self.engine.stats,
            history_store=self.history_store,
            on_appearance_changed=self._on_appearance_changed,
            on_presets_changed=self._on_presets_changed,
        )

        # Primary realtime watcher: Native Windows UI Automation (authoritative)
        self.uia_watcher = UIATextWatcher(
            on_text_ready=self._on_uia_text_ready,
            on_typing_activity=self._on_typing_activity,
            on_focus_changed=self._on_focus_changed,
            is_enabled=self._is_realtime_active_now,
            get_debounce_ms=lambda: self.cfg.debounce_ms,
            is_smart_debounce=lambda: self.cfg.smart_debounce,
            get_min_words=lambda: self.cfg.min_words,
            is_app_excluded=self._is_app_excluded,
            on_log=self._log,
        )

        # Secondary fallback watcher + Global Hotkeys + Esc dismiss
        self.watcher = GlobalInputWatcher(
            on_typing_pause=self._on_typing_pause,
            on_typing_activity=self._on_typing_activity,
            on_hotkey_check=self._on_hotkey_check,
            on_hotkey_quickfix=self._on_hotkey_quickfix,
            on_hotkey_accept=self._on_hotkey_accept,
            on_hotkey_undo=self._on_undo_last_fix,
            on_escape_key=self._on_escape_key,
            is_enabled=self._is_realtime_active_now,
            get_debounce_ms=lambda: self.cfg.debounce_ms,
            get_min_words=lambda: self.cfg.min_words,
            is_app_excluded=self._is_app_excluded,
            hotkey_check=self.cfg.hotkey_check,
            hotkey_quickfix=self.cfg.hotkey_quickfix,
            hotkey_accept=self.cfg.hotkey_accept,
            hotkey_undo=self.cfg.hotkey_undo,
            on_log=self._log,
        )

        self.tray = SystemTrayIcon(
            on_open_dashboard=self.open_dashboard,
            on_check_selection=self._on_hotkey_check,
            on_check_clipboard=self._on_check_clipboard,
            on_toggle_realtime=self._toggle_realtime_from_tray,
            on_snooze_30m=self._snooze_30m,
            on_undo_last=self._on_undo_last_fix,
            on_exit=self.quit,
            is_realtime_enabled=self._is_realtime_active_now,
        )

        # Main-thread UI queue poller (100% thread-safe in Tk 9)
        self._root.after(30, self._drain_ui_queue)
        self._theme_poll_job = self._root.after(5000, self._poll_system_theme)

    def _create_floating_ui(self) -> None:
        self.pill = FloatingPill(self._root, on_click=self._on_pill_click)
        self.card = FloatingCard(
            self._root,
            on_accept=self._on_accept_suggestion,
            on_mode_change=self._on_card_mode_change,
            on_custom_instruction=self._on_card_custom_instruction,
            on_dismiss=self._on_dismiss_card,
            on_mute_app=self._mute_app_1h,
            on_snooze_30m=self._snooze_30m,
            on_pause_realtime=self._pause_realtime_from_card,
            on_open_settings=self.open_dashboard,
            presets=self.cfg.get_card_presets(),
        )

    def _apply_theme_rebuild(self) -> None:
        was_visible = self.dashboard.is_visible
        self.pill.destroy()
        self.card.destroy()
        self._create_floating_ui()
        self.dashboard.rebuild_theme(self._snooze_minutes_left())
        if was_visible:
            self.dashboard.show(self._snooze_minutes_left())

    def _on_appearance_changed(self, appearance: str) -> None:
        if set_appearance(appearance):
            self._apply_theme_rebuild()
            self._log(f"Appearance switched to {appearance}")

    def _poll_system_theme(self) -> None:
        if self.cfg.appearance == "system" and set_appearance("system"):
            self._apply_theme_rebuild()
        try:
            self._theme_poll_job = self._root.after(5000, self._poll_system_theme)
        except Exception:
            self._theme_poll_job = None

    def _on_presets_changed(self, presets: list) -> None:
        self.card.set_presets(presets)

    def _resolve_mode_for_snapshot(self, snap: TypingSnapshot, is_manual: bool = False) -> tuple[str, str]:
        mode, matched = self.cfg.get_mode_for_app(snap.process_name)
        if matched:
            app_label = snap.process_name[:-4] if snap.process_name.lower().endswith(".exe") else snap.process_name
            return mode, f"{app_label} rule"
        if is_manual and has_thai_script(snap.text):
            return "th_en", "TH→EN auto"
        return mode, ""

    def _post_ui(self, fn: Callable[[], None]) -> None:
        self._ui_queue.put(fn)

    def _drain_ui_queue(self) -> None:
        try:
            for _ in range(32):
                fn = self._ui_queue.get_nowait()
                try:
                    fn()
                except Exception as exc:
                    self._write_log_line(f"UI error: {exc}")
        except queue.Empty:
            pass
        try:
            self._root.after(30, self._drain_ui_queue)
        except Exception:
            pass

    def _write_log_line(self, message: str) -> None:
        ts = time.strftime("%H:%M:%S")
        line = f"[{ts}] {message}"
        try:
            LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
            with LOG_FILE.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except Exception:
            pass

    def _log(self, message: str) -> None:
        self._write_log_line(message)
        ts = time.strftime("%H:%M:%S")
        self._post_ui(lambda m=f"[{ts}] {message}": self.dashboard.set_activity(m))

    def _is_app_excluded(self, proc_name: str) -> bool:
        if not proc_name:
            return False
        low = proc_name.lower()
        # Check temporary 1-hour app mute first
        exp = self._muted_apps_until.get(low)
        if exp is not None:
            if time.monotonic() < exp:
                return True
            self._muted_apps_until.pop(low, None)
        return any(low == ex.lower() for ex in self.cfg.excluded_apps)

    def _next_seq(self) -> int:
        with self._seq_lock:
            self._check_seq += 1
            return self._check_seq

    def _invalidate_pending(self) -> int:
        """Cancel any in-flight automatic check or delayed loading spinner."""
        seq = self._next_seq()
        self._post_ui(self._cancel_spinner_job)
        return seq

    def _cancel_spinner_job(self) -> None:
        if self._spinner_job is not None:
            try:
                self._root.after_cancel(self._spinner_job)
            except Exception:
                pass
            self._spinner_job = None

    def _is_current_seq(self, seq: int) -> bool:
        with self._seq_lock:
            return seq == self._check_seq

    def _is_realtime_active_now(self) -> bool:
        return bool(self.cfg.realtime_enabled and time.monotonic() >= self._snooze_until)

    def _snooze_minutes_left(self) -> int:
        rem = self._snooze_until - time.monotonic()
        if rem <= 0:
            return 0
        return max(1, int((rem + 59) // 60))

    def _cancel_snooze(self) -> None:
        self._snooze_until = 0.0
        if self._snooze_timer is not None:
            self._snooze_timer.cancel()
            self._snooze_timer = None

    def _mute_app_1h(self, proc_name: str, minutes: int = 60) -> None:
        low = proc_name.strip().lower()
        if not low:
            return
        self._invalidate_pending()
        self._muted_apps_until[low] = time.monotonic() + (minutes * 60)
        self.watcher.clear_buffer()
        short_name = proc_name[:-4] if low.endswith(".exe") else proc_name

        def _do():
            self.card.hide()
            self.pill.show(
                f"⏸ Muted {short_name} (1h)",
                color=get_theme().warn,
                popup_position=self.cfg.popup_position,
                auto_hide_ms=2200,
            )

        self._post_ui(_do)
        self._log(f"Muted {proc_name} for {minutes} minutes")

    def _snooze_30m(self, minutes: int = 30) -> None:
        self._invalidate_pending()

        def _do():
            self._cancel_snooze()
            self._snooze_until = time.monotonic() + (minutes * 60)
            self.watcher.clear_buffer()
            self.card.hide()
            self.tray.update_state(False)
            self.dashboard.refresh_stats(self._snooze_minutes_left())
            self.pill.show(
                f"⏸ Snoozed {minutes}m",
                color=get_theme().warn,
                popup_position=self.cfg.popup_position,
                auto_hide_ms=2000,
            )
            self._log(f"Snoozed realtime checks for {minutes} minutes")

            def _resume():
                self._post_ui(self._on_snooze_expired)

            self._snooze_timer = threading.Timer(minutes * 60, _resume)
            self._snooze_timer.daemon = True
            self._snooze_timer.start()

        self._post_ui(_do)

    def _on_snooze_expired(self) -> None:
        self._cancel_snooze()
        if self.cfg.realtime_enabled:
            self.tray.update_state(True)
            self.dashboard.refresh_stats(0)
            self.pill.show(
                "● GrammaFlow resumed",
                color=get_theme().ins_fg,
                popup_position=self.cfg.popup_position,
                auto_hide_ms=2200,
            )
            self._log("30m snooze ended — realtime auto-check resumed")

    def _pause_realtime_from_card(self) -> None:
        self._invalidate_pending()
        self._cancel_snooze()
        self.cfg.realtime_enabled = False
        save_config(self.cfg)
        self.watcher.clear_buffer()
        self.card.hide()
        self.tray.update_state(False)
        self.dashboard.refresh_stats(0)
        self.pill.show(
            "⏸ Realtime Off (tray to resume)",
            color=get_theme().warn,
            popup_position=self.cfg.popup_position,
            auto_hide_ms=2400,
        )
        self._log("Realtime auto-check turned OFF from popup")

    def _on_save_config(self, cfg: AppConfig) -> None:
        self._invalidate_pending()
        self.cfg = cfg
        if cfg.realtime_enabled:
            self._cancel_snooze()
        save_config(cfg)
        self.card.set_presets(cfg.get_card_presets())
        self.tray.update_state(self._is_realtime_active_now())
        self.dashboard.refresh_stats(self._snooze_minutes_left())
        self._log(
            f"Saved config (provider={cfg.provider}, model={cfg.get_model()}, "
            f"quiet={cfg.notification_mode}, smart_debounce={cfg.smart_debounce})"
        )

    def _toggle_realtime_from_tray(self) -> None:
        self._invalidate_pending()

        def _do():
            if self._snooze_minutes_left() > 0:
                self._cancel_snooze()
                self.cfg.realtime_enabled = True
            else:
                self.cfg.realtime_enabled = not self.cfg.realtime_enabled
            save_config(self.cfg)
            self.tray.update_state(self._is_realtime_active_now())
            self.dashboard.refresh_stats(self._snooze_minutes_left())
            if not self.cfg.realtime_enabled:
                self.watcher.clear_buffer()
                self.pill.hide()
                self.card.hide()
            self._log(f"Realtime {'resumed' if self.cfg.realtime_enabled else 'paused'} from tray")

        self._post_ui(_do)

    def _toggle_startup(self, enable: bool) -> bool:
        if getattr(sys, "frozen", False):
            # Running as a packaged standalone .exe (e.g., PyInstaller)
            cmd = f'"{Path(sys.executable).resolve()}" --minimized'
        else:
            app_path = Path(__file__).resolve()
            pythonw = Path(sys.executable).with_name("pythonw.exe")
            exe = str(pythonw if pythonw.exists() else sys.executable)
            cmd = f'"{exe}" "{app_path}" --minimized'
        return set_startup_enabled(enable, cmd)

    def open_dashboard(self) -> None:
        self._post_ui(lambda: self.dashboard.show(self._snooze_minutes_left()))

    def _show_demo_popup(self) -> None:
        demo_res = GrammarResult(
            original="He are bad and it were not worked.",
            corrected="He is bad, and it did not work.",
            has_issues=True,
            summary="Fixed subject-verb agreement and past tense (demo popup).",
            provider=self.cfg.provider,
            model=self.cfg.get_model(),
            mode="fix",
            latency_ms=120,
        )
        demo_snap = TypingSnapshot(
            text=demo_res.original,
            hwnd=0,
            process_name="demo",
            source="selection",
            backspace_count=0,
        )
        self.card.show_result(demo_res, demo_snap, "bottom_right")

    def _on_typing_activity(self) -> None:
        # Invalidate any in-flight automatic check so stale suggestions never resurrect!
        self._invalidate_pending()
        if self.card.is_visible:
            self._post_ui(self.card.hide)

    def _on_focus_changed(self, new_hwnd: int) -> None:
        # If user switched to a different app while a card is open, dismiss stale card cleanly
        if self.card.is_visible and self._latest_snapshot and self._latest_snapshot.hwnd:
            if new_hwnd != self._latest_snapshot.hwnd:
                self._invalidate_pending()
                self._post_ui(self.card.hide)

    def _on_escape_key(self) -> None:
        if self.card.is_visible or self.pill.is_visible:
            self._invalidate_pending()

            def _hide():
                self.card.hide()
                self.pill.hide()

            self._post_ui(_hide)

    def _on_hotkey_accept(self) -> None:
        def _try():
            if self.card.accept_current():
                self._log("Accepted suggestion via Ctrl+Alt+Enter")

        self._post_ui(_try)

    def _is_duplicate_dispatch(self, hwnd: int, text: str) -> bool:
        last_hwnd, last_text, last_ts = self._last_dispatched
        now = time.monotonic()
        if hwnd == last_hwnd and text.strip() == last_text and (now - last_ts) < 3.0:
            return True
        self._last_dispatched = (hwnd, text.strip(), now)
        return False

    def _on_uia_text_ready(self, focused: UIAFocusedText) -> None:
        if focused.text.strip() in self._dismissed_texts:
            return
        if self._is_duplicate_dispatch(focused.hwnd, focused.text):
            return
        snap = TypingSnapshot(
            text=focused.text,
            hwnd=focused.hwnd,
            process_name=focused.process_name,
            source=focused.mode,
            backspace_count=0,
            can_replace=focused.can_replace,
        )
        mode, rule_note = self._resolve_mode_for_snapshot(snap, is_manual=False)
        self._dispatch_check(
            snap, mode=mode, auto_replace=False, force_card=False, is_manual=False, rule_note=rule_note
        )

    def _on_typing_pause(self, snap: TypingSnapshot) -> None:
        if snap.text.strip() in self._dismissed_texts:
            return
        # Let UI Automation stay authoritative whenever UIA recently tracked the focused control
        if (time.monotonic() - self.uia_watcher.last_uia_seen_ts) < 5.0:
            return
        if self._is_duplicate_dispatch(snap.hwnd, snap.text):
            return
        mode, rule_note = self._resolve_mode_for_snapshot(snap, is_manual=False)
        self._dispatch_check(
            snap, mode=mode, auto_replace=False, force_card=False, is_manual=False, rule_note=rule_note
        )

    def _capture_hotkey_snapshot(self) -> Optional[TypingSnapshot]:
        fg_hwnd, fg_proc, _ = get_foreground_info()

        # 1) Highlighted selection first
        selected, hwnd = copy_selection_from_active_app()
        if selected.strip():
            return TypingSnapshot(
                text=selected.strip(),
                hwnd=hwnd or fg_hwnd,
                process_name=fg_proc,
                source="selection",
                backspace_count=0,
                can_replace=True,
            )

        # 2) Active paragraph / textbox via UI Automation (no highlighting needed!)
        focused = read_focused_text_once(os.getpid(), self._is_app_excluded)
        if focused is not None and focused.text.strip():
            return TypingSnapshot(
                text=focused.text.strip(),
                hwnd=focused.hwnd,
                process_name=focused.process_name or fg_proc,
                source=focused.mode,
                backspace_count=0,
                can_replace=focused.can_replace,
            )

        # 3) Keyboard hook buffer fallback
        return self.watcher.get_current_buffer()

    def _on_hotkey_check(self) -> None:
        snap = self._capture_hotkey_snapshot()
        if snap is not None:
            mode, rule_note = self._resolve_mode_for_snapshot(snap, is_manual=True)
            self._log(f"Hotkey check ({snap.source}, mode={mode}, {len(snap.text.split())} words)...")
            self._dispatch_check(
                snap, mode=mode, auto_replace=False, force_card=True, is_manual=True, rule_note=rule_note
            )
            return

        self._post_ui(
            lambda: self.pill.show(
                "Click a text box or highlight text first",
                color=get_theme().warn,
                popup_position=self.cfg.popup_position,
                auto_hide_ms=2200,
            )
        )

    def _on_check_clipboard(self) -> None:
        clip = (get_clipboard_text() or "").strip()
        if not clip:
            self._post_ui(
                lambda: self.pill.show(
                    "Clipboard is empty",
                    color=get_theme().warn,
                    popup_position=self.cfg.popup_position,
                    auto_hide_ms=1800,
                )
            )
            return
        mode = "th_en" if has_thai_script(clip) else self.cfg.default_mode
        snap = TypingSnapshot(
            text=clip,
            hwnd=0,
            process_name="clipboard",
            source="clipboard",
            backspace_count=0,
            can_replace=True,
        )
        self._log(f"Checking clipboard text (mode={mode})...")
        self._dispatch_check(snap, mode=mode, auto_replace=False, force_card=True, is_manual=True)

    def _on_hotkey_quickfix(self) -> None:
        snap = self._capture_hotkey_snapshot()
        if snap is not None:
            mode = "th_en" if has_thai_script(snap.text) else "fix"
            self._log(f"Quick-fix ({snap.source}, mode={mode}, {len(snap.text.split())} words)...")
            self._dispatch_check(snap, mode=mode, auto_replace=True, force_card=False, is_manual=True)

    def _dispatch_check(
        self,
        snap: TypingSnapshot,
        mode: str,
        auto_replace: bool,
        force_card: bool,
        is_manual: bool = False,
        custom_instruction: str = "",
        input_override: Optional[str] = None,
        rule_note: str = "",
    ) -> None:
        seq = self._next_seq()
        notif_mode = (self.cfg.notification_mode or "balanced").lower()

        # Quiet Writing Mode loading indicator policy
        def _maybe_schedule_spinner() -> None:
            self._cancel_spinner_job()
            if not is_manual and notif_mode == "silent":
                return
            if is_manual or notif_mode == "verbose":
                self.pill.show(
                    "Checking...",
                    color=get_theme().warn,
                    popup_position=self.cfg.popup_position,
                    target_hwnd=snap.hwnd,
                )
            else:
                # Balanced mode: delay 450ms so fast/cached checks never flash a loading pill
                def _show_if_still_waiting():
                    self._spinner_job = None
                    if self._is_current_seq(seq) and self._is_realtime_active_now():
                        self.pill.show(
                            "Checking...",
                            color=get_theme().warn,
                            popup_position=self.cfg.popup_position,
                            target_hwnd=snap.hwnd,
                        )

                self._spinner_job = self._root.after(450, _show_if_still_waiting)

        self._post_ui(_maybe_schedule_spinner)

        def _worker() -> None:
            text_to_check = input_override if input_override is not None else snap.text
            res = self.engine.check(
                text_to_check,
                self.cfg,
                mode=mode,
                custom_instruction=custom_instruction,
            )
            if input_override is not None:
                # Preserve the original document text for diffing & Undo!
                res.original = snap.text
                res.has_issues = res.corrected.strip() != snap.text.strip()
            if not self._is_current_seq(seq):
                return
            if not is_manual and not self._is_realtime_active_now():
                return

            if res.error:
                self._log(f"Check error ({res.provider}): {res.error[:120]}")
            elif res.has_issues:
                fb_note = f", fallback from {res.fallback_from}" if res.fallback_from else ""
                self._log(f"Fix ready ({res.provider}{fb_note}, {res.latency_ms}ms)")
            else:
                self._log(f"No grammar issues ({res.provider}, {res.latency_ms}ms)")

            if self.cfg.save_history and res.has_issues and not res.error:
                self.history_store.add(
                    res,
                    process_name=snap.process_name,
                    max_entries=self.cfg.history_max_entries,
                )

            def _apply() -> None:
                self._cancel_spinner_job()
                # Final main-thread guard against stale / snoozed responses
                if not self._is_current_seq(seq):
                    return
                if not is_manual and not self._is_realtime_active_now():
                    return

                th = get_theme()
                self._latest_result = res
                self._latest_snapshot = snap
                self._latest_rule_note = rule_note
                self.dashboard.refresh_stats(self._snooze_minutes_left())
                self.dashboard.add_history_entry(res, process_name=snap.process_name)

                if res.error:
                    if force_card or is_manual:
                        self.pill.hide()
                        self.card.show_result(res, snap, self.cfg.popup_position, rule_note=rule_note)
                    else:
                        self.pill.show(
                            "Check error — click",
                            color=th.err,
                            popup_position=self.cfg.popup_position,
                            target_hwnd=snap.hwnd,
                            auto_hide_ms=5000,
                        )
                    return

                if auto_replace and res.has_issues:
                    self._on_accept_suggestion(res, snap)
                    return

                if not res.has_issues:
                    if force_card:
                        self.pill.hide()
                        self.card.show_result(res, snap, self.cfg.popup_position, rule_note=rule_note)
                    elif is_manual or notif_mode == "verbose":
                        self.pill.show(
                            "Looks good",
                            color=th.ins_fg,
                            popup_position=self.cfg.popup_position,
                            target_hwnd=snap.hwnd,
                            auto_hide_ms=1600,
                        )
                    else:
                        # Silent & Balanced modes: stay completely quiet when text is already good
                        self.pill.hide()
                    return

                # Issues found!
                if not is_manual and notif_mode == "silent":
                    self.pill.show(
                        "Fix available",
                        color=th.accent,
                        popup_position=self.cfg.popup_position,
                        target_hwnd=snap.hwnd,
                    )
                elif force_card or self.cfg.auto_expand_card:
                    self.pill.hide()
                    self.card.show_result(res, snap, self.cfg.popup_position, rule_note=rule_note)
                else:
                    self.pill.show(
                        "Fix available",
                        color=th.accent,
                        popup_position=self.cfg.popup_position,
                        target_hwnd=snap.hwnd,
                    )

            self._post_ui(_apply)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_pill_click(self) -> None:
        if self._latest_result and self._latest_snapshot:
            self.pill.hide()
            self.card.show_result(
                self._latest_result,
                self._latest_snapshot,
                self.cfg.popup_position,
                rule_note=self._latest_rule_note,
            )
        else:
            self.open_dashboard()

    def _on_card_mode_change(self, new_mode: str) -> None:
        if not self._latest_snapshot:
            return
        self.card.show_loading(new_mode)
        self._dispatch_check(
            self._latest_snapshot,
            mode=new_mode,
            auto_replace=False,
            force_card=True,
            is_manual=True,
        )

    def _on_card_custom_instruction(self, instruction: str) -> None:
        if not self._latest_snapshot:
            return
        base_text = (
            self._latest_result.corrected
            if (self._latest_result and not self._latest_result.error and self._latest_result.corrected)
            else self._latest_snapshot.text
        )
        self.card.show_loading("")
        self._dispatch_check(
            self._latest_snapshot,
            mode="fix",
            auto_replace=False,
            force_card=True,
            is_manual=True,
            custom_instruction=instruction,
            input_override=base_text,
        )

    def _on_accept_suggestion(self, result: GrammarResult, snap: TypingSnapshot) -> None:
        self._invalidate_pending()
        self.watcher.clear_buffer()
        self.uia_watcher.suppress_briefly(2.5, result.corrected)
        self.pill.hide()
        if snap.source == "clipboard" or not snap.hwnd:
            set_clipboard_text(result.corrected)
            self.pill.show(
                "Copied clean text to clipboard",
                color=get_theme().ins_fg,
                popup_position=self.cfg.popup_position,
                auto_hide_ms=2200,
            )
            return

        def _replace() -> None:
            if snap.source in ("uia_text", "uia_value"):
                outcome = replace_uia_text(
                    snap.hwnd,
                    snap.source,
                    snap.text,
                    result.corrected,
                    can_replace=snap.can_replace,
                )
            else:
                ok = replace_text_in_app(
                    target_hwnd=snap.hwnd,
                    new_text=result.corrected,
                    backspace_count=snap.backspace_count if snap.source == "live" else 0,
                )
                outcome = ReplaceOutcome(ok, "ok" if ok else "unsupported")

            def _notify():
                if outcome.ok:
                    self._last_undo = UndoEntry(
                        hwnd=snap.hwnd,
                        source=snap.source,
                        original=result.original,
                        corrected=result.corrected,
                        process_name=snap.process_name,
                        timestamp=time.monotonic(),
                    )
                    self._log(f"Replaced text in {snap.process_name or 'app'} (Ctrl+Alt+Z to Undo)")
                    self.pill.show(
                        "Replaced · Click or Ctrl+Alt+Z to Undo",
                        color=get_theme().ins_fg,
                        popup_position=self.cfg.popup_position,
                        target_hwnd=snap.hwnd,
                        auto_hide_ms=4500,
                        on_click_override=self._on_undo_last_fix,
                    )
                elif outcome.reason == "text_changed":
                    self._log("Skipped replace: text changed while waiting")
                    self.pill.show(
                        "Text changed — recheck or Copy",
                        color=get_theme().warn,
                        popup_position=self.cfg.popup_position,
                        target_hwnd=snap.hwnd,
                        auto_hide_ms=3200,
                    )
                elif outcome.reason == "truncated":
                    self._log("Skipped replace: paragraph too long — use Copy")
                    self.pill.show(
                        "Long paragraph — click Copy instead",
                        color=get_theme().warn,
                        popup_position=self.cfg.popup_position,
                        target_hwnd=snap.hwnd,
                        auto_hide_ms=3200,
                    )
                else:
                    self._log(f"Replace could not complete ({outcome.reason})")
                    self.pill.show(
                        "Could not replace — click Copy",
                        color=get_theme().warn,
                        popup_position=self.cfg.popup_position,
                        target_hwnd=snap.hwnd,
                        auto_hide_ms=3000,
                    )

            self._post_ui(_notify)

        threading.Thread(target=_replace, daemon=True).start()

    def _on_undo_last_fix(self) -> None:
        entry = self._last_undo
        if entry is None:
            self._post_ui(
                lambda: self.pill.show(
                    "Nothing to undo",
                    color=get_theme().warn,
                    popup_position=self.cfg.popup_position,
                    auto_hide_ms=1600,
                )
            )
            return

        self._invalidate_pending()
        self.uia_watcher.suppress_briefly(2.5, entry.original)

        def _do_undo() -> None:
            if entry.source in ("uia_text", "uia_value"):
                outcome = replace_uia_text(
                    entry.hwnd,
                    entry.source,
                    entry.corrected,
                    entry.original,
                    can_replace=True,
                )
            else:
                ok = replace_text_in_app(
                    target_hwnd=entry.hwnd,
                    new_text=entry.original,
                    backspace_count=len(entry.corrected) if entry.source == "live" else 0,
                )
                outcome = ReplaceOutcome(ok, "ok" if ok else "unsupported")

            def _notify():
                if outcome.ok:
                    self._last_undo = None
                    self._log(f"Undid last replacement in {entry.process_name or 'app'}")
                    self.pill.show(
                        "Undone — original restored",
                        color=get_theme().accent,
                        popup_position=self.cfg.popup_position,
                        target_hwnd=entry.hwnd,
                        auto_hide_ms=2200,
                    )
                else:
                    self._log(f"Undo skipped ({outcome.reason}): target text already changed")
                    self.pill.show(
                        "Cannot undo — text was edited",
                        color=get_theme().warn,
                        popup_position=self.cfg.popup_position,
                        target_hwnd=entry.hwnd,
                        auto_hide_ms=2600,
                    )

            self._post_ui(_notify)

        threading.Thread(target=_do_undo, daemon=True).start()

    def _on_dismiss_card(self) -> None:
        self._invalidate_pending()
        if self._latest_snapshot and self._latest_snapshot.text.strip():
            # Remember dismissed text so realtime checking won't re-nag about it this session
            self._dismissed_texts.add(self._latest_snapshot.text.strip())
            if len(self._dismissed_texts) > 200:
                self._dismissed_texts.clear()
        self.pill.hide()

    def _run_async_test_check(
        self,
        text: str,
        mode: str,
        cfg: AppConfig,
        callback: Callable[[GrammarResult], None],
        custom_instruction: str = "",
    ) -> None:
        def _worker() -> None:
            res = self.engine.check(
                text,
                cfg,
                mode=mode,
                bypass_cache=True,
                custom_instruction=custom_instruction,
            )
            self._post_ui(lambda: callback(res))

        threading.Thread(target=_worker, daemon=True).start()

    def run(self) -> None:
        _stop_previous_instance()
        _write_pid_file()
        self._log(
            f"GrammaFlow started (provider={self.cfg.provider}, model={self.cfg.get_model()}, "
            f"quiet={self.cfg.notification_mode})"
        )
        self.uia_watcher.start()
        self.watcher.start()
        self.tray.start()
        try:
            self._root.mainloop()
        finally:
            self._cancel_snooze()
            if self._theme_poll_job is not None:
                try:
                    self._root.after_cancel(self._theme_poll_job)
                except Exception:
                    pass
            self.uia_watcher.stop()
            self.watcher.stop()
            self.tray.stop()
            self.history_store.close()
            try:
                if PID_FILE.exists() and PID_FILE.read_text(encoding="utf-8").strip() == str(os.getpid()):
                    PID_FILE.unlink()
            except Exception:
                pass

    def quit(self) -> None:
        def _shutdown() -> None:
            self._cancel_snooze()
            self._cancel_spinner_job()
            if self._theme_poll_job is not None:
                try:
                    self._root.after_cancel(self._theme_poll_job)
                except Exception:
                    pass
            self.uia_watcher.stop()
            self.watcher.stop()
            self.tray.stop()
            self.history_store.close()
            self._root.quit()
            self._root.destroy()

        self._post_ui(_shutdown)


def main() -> None:
    parser = argparse.ArgumentParser(description="GrammaFlow realtime AI grammar assistant")
    parser.add_argument("--minimized", action="store_true", help="Start hidden in the system tray")
    parser.add_argument("--self-test", action="store_true", help="Instantiate UI & exit cleanly for smoke testing")
    args = parser.parse_args()

    app = GrammaFlowApp(start_minimized=args.minimized or args.self_test)
    if args.self_test:
        app._root.update_idletasks()
        app._root.destroy()
        print("SELF_TEST_OK")
        return
    app.run()


if __name__ == "__main__":
    main()
