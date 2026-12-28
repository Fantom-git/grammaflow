"""Modern dark-slate Grammarly-style UI components for GrammaFlow (Tkinter 9)."""

from __future__ import annotations

import copy
import time
import tkinter as tk
from tkinter import ttk
from typing import Callable, List, Optional, Tuple

from ai_engine import GrammarResult, UsageStats, compute_word_diff, list_ollama_models
from config import APP_NAME, APP_VERSION, PROVIDER_DEFAULTS, AppConfig
from win32_bridge import (
    TypingSnapshot,
    get_caret_screen_pos,
    get_work_area,
    make_window_noactivate,
    set_clipboard_text,
)

# --- Design Tokens ---
BG_DARK = "#0F172A"
BG_CARD = "#1E293B"
BG_INPUT = "#0B1220"
BORDER = "#334155"
ACCENT = "#10B981"
ACCENT_HOVER = "#059669"
ACCENT_SOFT = "#064E3B"
TEXT_PRIMARY = "#F8FAFC"
TEXT_SECONDARY = "#94A3B8"
TEXT_MUTED = "#64748B"
DEL_FG = "#FDA4AF"
DEL_BG = "#4C0519"
INS_FG = "#6EE7B7"
INS_BG = "#064E3B"
WARN = "#F59E0B"
ERR = "#F43F5E"

FONT_UI = ("Segoe UI", 10)
FONT_UI_BOLD = ("Segoe UI", 10, "bold")
FONT_SMALL = ("Segoe UI", 9)
FONT_TITLE = ("Segoe UI", 12, "bold")
FONT_DIFF = ("Segoe UI", 10)
FONT_DIFF_BOLD = ("Segoe UI", 10, "bold")


def _insert_diff_spans(widget: tk.Text, original: str, corrected: str) -> None:
    """Render word-level diff cleanly with visual spacing between deleted & inserted words."""
    spans = compute_word_diff(original, corrected)
    for i, (tag, chunk) in enumerate(spans):
        if tag == "insert" and i > 0 and spans[i - 1][0] == "delete":
            widget.insert("end", " ", "equal")
        widget.insert("end", chunk, tag)


def _clamp_geometry(x: int, y: int, w: int, h: int, hwnd: int = 0, pt: Optional[Tuple[int, int]] = None) -> Tuple[int, int]:
    left, top, right, bottom = get_work_area(hwnd=hwnd, point=pt)
    cx = max(left + 12, min(x, right - w - 12))
    cy = max(top + 12, min(y, bottom - h - 12))
    return cx, cy


def _anchor_position(
    popup_position: str,
    target_hwnd: int,
    width: int,
    height: int,
) -> Tuple[int, int]:
    if popup_position == "caret":
        caret = get_caret_screen_pos(target_hwnd)
        if caret is not None:
            return _clamp_geometry(caret[0] + 12, caret[1] + 14, width, height, hwnd=target_hwnd, pt=caret)
    left, top, right, bottom = get_work_area(hwnd=target_hwnd)
    return _clamp_geometry(right - width - 24, bottom - height - 24, width, height, hwnd=target_hwnd)


class FloatingPill:
    """Subtle non-activating Grammarly-style status pill (supports custom click action)."""

    def __init__(self, root: tk.Tk, on_click: Callable[[], None]) -> None:
        self._root = root
        self._default_on_click = on_click
        self._action_on_click: Optional[Callable[[], None]] = None
        self._hide_job: Optional[str] = None
        self.is_visible: bool = False

        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.configure(bg=BORDER)
        self.win.attributes("-topmost", True)

        inner = tk.Frame(self.win, bg=BG_DARK, padx=10, pady=6, cursor="hand2")
        inner.pack(padx=1, pady=1)

        self._dot = tk.Label(inner, text="●", bg=BG_DARK, fg=ACCENT, font=("Segoe UI", 10))
        self._dot.pack(side="left", padx=(0, 6))

        self._label = tk.Label(
            inner,
            text="GrammaFlow",
            bg=BG_DARK,
            fg=TEXT_PRIMARY,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        )
        self._label.pack(side="left")

        for w in (self.win, inner, self._dot, self._label):
            w.bind("<Button-1>", self._handle_click)

    def _handle_click(self, _event=None) -> None:
        cb = self._action_on_click or self._default_on_click
        cb()

    def show(
        self,
        text: str,
        color: str = ACCENT,
        popup_position: str = "caret",
        target_hwnd: int = 0,
        auto_hide_ms: int = 0,
        on_click_override: Optional[Callable[[], None]] = None,
    ) -> None:
        if self._hide_job:
            try:
                self._root.after_cancel(self._hide_job)
            except Exception:
                pass
            self._hide_job = None

        self._action_on_click = on_click_override
        self._dot.configure(fg=color)
        self._label.configure(text=text)
        self.win.update_idletasks()
        w = max(130, self.win.winfo_reqwidth())
        h = max(32, self.win.winfo_reqheight())
        x, y = _anchor_position(popup_position, target_hwnd, w, h)
        self.win.geometry(f"{w}x{h}+{x}+{y}")
        self.win.deiconify()
        self.win.lift()
        make_window_noactivate(self.win)
        self.is_visible = True

        if auto_hide_ms > 0:
            self._hide_job = self._root.after(auto_hide_ms, self.hide)

    def hide(self) -> None:
        if self._hide_job:
            try:
                self._root.after_cancel(self._hide_job)
            except Exception:
                pass
            self._hide_job = None
        self._action_on_click = None
        self.is_visible = False
        self.win.withdraw()


class FloatingCard:
    """Non-activating floating Grammarly-style suggestion card with inline word diff."""

    CARD_WIDTH = 560

    def __init__(
        self,
        root: tk.Tk,
        on_accept: Callable[[GrammarResult, TypingSnapshot], None],
        on_mode_change: Callable[[str], None],
        on_custom_instruction: Callable[[str], None],
        on_dismiss: Callable[[], None],
        on_mute_app: Callable[[str], None],
        on_snooze_30m: Callable[[], None],
        on_pause_realtime: Callable[[], None],
        on_open_settings: Callable[[], None],
    ) -> None:
        self._root = root
        self._on_accept = on_accept
        self._on_mode_change = on_mode_change
        self._on_custom_instruction = on_custom_instruction
        self._on_dismiss = on_dismiss
        self._on_mute_app = on_mute_app
        self._on_snooze_30m = on_snooze_30m
        self._on_pause_realtime = on_pause_realtime
        self._on_open_settings = on_open_settings

        self._result: Optional[GrammarResult] = None
        self._snapshot: Optional[TypingSnapshot] = None
        self._drag_offset = (0, 0)
        self._view_mode: str = "diff"  # "diff" | "clean"
        self.is_visible: bool = False

        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.configure(bg=BORDER)
        self.win.attributes("-topmost", True)

        container = tk.Frame(self.win, bg=BG_DARK)
        container.pack(fill="both", expand=True, padx=1, pady=1)

        # --- Header (draggable) ---
        header = tk.Frame(container, bg=BG_CARD, padx=12, pady=8)
        header.pack(fill="x")
        header.bind("<Button-1>", self._start_drag)
        header.bind("<B1-Motion>", self._do_drag)

        brand = tk.Label(
            header,
            text="✦ GrammaFlow",
            bg=BG_CARD,
            fg=ACCENT,
            font=("Segoe UI", 10, "bold"),
        )
        brand.pack(side="left")
        brand.bind("<Button-1>", self._start_drag)
        brand.bind("<B1-Motion>", self._do_drag)

        # Close button
        close_btn = tk.Label(
            header,
            text="✕",
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            font=("Segoe UI", 10, "bold"),
            cursor="hand2",
            padx=4,
        )
        close_btn.pack(side="right")
        close_btn.bind("<Button-1>", lambda _e: self._dismiss())

        # Settings gear
        gear_btn = tk.Label(
            header,
            text="⚙",
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            font=("Segoe UI", 10),
            cursor="hand2",
            padx=6,
        )
        gear_btn.pack(side="right")
        gear_btn.bind("<Button-1>", lambda _e: self._on_open_settings())

        # Mode switcher pills (including Academic + Thai→English)
        self._mode_buttons: dict[str, tk.Label] = {}
        mode_bar = tk.Frame(header, bg=BG_CARD)
        mode_bar.pack(side="right", padx=(0, 6))
        for mode_id, mode_label in (
            ("fix", "Fix"),
            ("formal", "Formal"),
            ("concise", "Concise"),
            ("academic", "Academic"),
            ("th_en", "TH→EN"),
        ):
            btn = tk.Label(
                mode_bar,
                text=mode_label,
                bg=BG_DARK,
                fg=TEXT_SECONDARY,
                font=("Segoe UI", 8, "bold"),
                padx=7,
                pady=2,
                cursor="hand2",
            )
            btn.pack(side="left", padx=2)
            btn.bind("<Button-1>", lambda _e, m=mode_id: self._on_mode_change(m))
            self._mode_buttons[mode_id] = btn

        # --- Diff / Clean Toggle + Body ---
        body = tk.Frame(container, bg=BG_DARK, padx=14, pady=8)
        body.pack(fill="both", expand=True)

        view_bar = tk.Frame(body, bg=BG_DARK)
        view_bar.pack(fill="x", pady=(0, 5))
        self._view_buttons: dict[str, tk.Label] = {}
        for vid, vlbl in (("diff", "Changes"), ("clean", "Clean text")):
            vbtn = tk.Label(
                view_bar,
                text=vlbl,
                bg=BG_CARD,
                fg=TEXT_SECONDARY,
                font=("Segoe UI", 8, "bold"),
                padx=8,
                pady=2,
                cursor="hand2",
            )
            vbtn.pack(side="left", padx=(0, 4))
            vbtn.bind("<Button-1>", lambda _e, v=vid: self._set_view_mode(v))
            self._view_buttons[vid] = vbtn

        tk.Label(
            view_bar,
            text="Esc to dismiss",
            bg=BG_DARK,
            fg=TEXT_MUTED,
            font=("Segoe UI", 8),
        ).pack(side="right")

        self._diff_text = tk.Text(
            body,
            wrap="word",
            height=4,
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            font=FONT_DIFF,
            relief="flat",
            borderwidth=0,
            padx=10,
            pady=8,
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=BORDER,
            cursor="arrow",
        )
        self._diff_text.pack(fill="both", expand=True)
        self._diff_text.tag_configure("equal", foreground=TEXT_PRIMARY)
        self._diff_text.tag_configure("delete", foreground=DEL_FG, background=DEL_BG, overstrike=True)
        self._diff_text.tag_configure("insert", foreground=INS_FG, background=INS_BG, font=FONT_DIFF_BOLD)
        self._diff_text.tag_configure("error", foreground=ERR)
        self._diff_text.configure(state="disabled")

        # RewriteBar-style 1-tap follow-up refinement chips (non-focus-stealing!)
        chip_bar = tk.Frame(body, bg=BG_DARK)
        chip_bar.pack(fill="x", pady=(6, 0))
        tk.Label(
            chip_bar,
            text="Refine:",
            bg=BG_DARK,
            fg=TEXT_MUTED,
            font=("Segoe UI", 8),
        ).pack(side="left", padx=(0, 4))
        for chip_lbl, chip_instr in (
            ("Shorter", "Make this noticeably shorter and punchier without losing meaning."),
            ("Warmer", "Make the tone warmer, friendlier, and more polite."),
            ("Plain", "Rewrite into simple, clear, patient-friendly plain English."),
            ("Bullets", "Convert the key points into crisp bullet points."),
        ):
            chip = tk.Label(
                chip_bar,
                text=chip_lbl,
                bg=BG_CARD,
                fg=TEXT_SECONDARY,
                font=("Segoe UI", 8),
                padx=7,
                pady=1,
                cursor="hand2",
            )
            chip.pack(side="left", padx=2)
            chip.bind("<Button-1>", lambda _e, ins=chip_instr: self._on_custom_instruction(ins))

        # Safety warning banner (shown only if a number/dosage changed)
        self._warn_lbl = tk.Label(
            body,
            text="",
            bg="#451A03",
            fg="#FDE68A",
            font=("Segoe UI", 8, "bold"),
            anchor="w",
            justify="left",
            padx=8,
            pady=3,
            wraplength=510,
        )

        # Summary + provider meta
        meta_row = tk.Frame(body, bg=BG_DARK)
        meta_row.pack(fill="x", pady=(6, 0))

        self._summary_lbl = tk.Label(
            meta_row,
            text="",
            bg=BG_DARK,
            fg=TEXT_SECONDARY,
            font=FONT_SMALL,
            anchor="w",
            justify="left",
            wraplength=510,
        )
        self._summary_lbl.pack(fill="x")

        self._meta_lbl = tk.Label(
            meta_row,
            text="",
            bg=BG_DARK,
            fg=TEXT_MUTED,
            font=("Segoe UI", 8),
            anchor="w",
        )
        self._meta_lbl.pack(fill="x", pady=(2, 0))

        # --- Footer Actions ---
        footer = tk.Frame(container, bg=BG_CARD, padx=12, pady=8)
        footer.pack(fill="x")

        self._accept_btn = tk.Button(
            footer,
            text="✓ Accept (Ctrl+Alt+↵)",
            bg=ACCENT,
            fg="#052E16",
            activebackground=ACCENT_HOVER,
            activeforeground=TEXT_PRIMARY,
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            command=self._accept,
        )
        self._accept_btn.pack(side="left")

        self._copy_btn = tk.Button(
            footer,
            text="Copy",
            bg="#334155",
            fg=TEXT_PRIMARY,
            activebackground="#475569",
            activeforeground=TEXT_PRIMARY,
            font=FONT_SMALL,
            relief="flat",
            padx=9,
            pady=4,
            cursor="hand2",
            command=self._copy,
        )
        self._copy_btn.pack(side="left", padx=(6, 0))

        self._ignore_btn = tk.Button(
            footer,
            text="Ignore",
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            activebackground=BG_DARK,
            activeforeground=TEXT_PRIMARY,
            font=FONT_SMALL,
            relief="flat",
            padx=6,
            pady=4,
            cursor="hand2",
            command=self._dismiss,
        )
        self._ignore_btn.pack(side="right")

        self._pause_btn = tk.Button(
            footer,
            text="Off",
            bg=BG_CARD,
            fg=ERR,
            activebackground=BG_DARK,
            activeforeground=DEL_FG,
            font=FONT_SMALL,
            relief="flat",
            padx=6,
            pady=4,
            cursor="hand2",
            command=self._pause,
        )
        self._pause_btn.pack(side="right", padx=(0, 2))

        self._snooze_btn = tk.Button(
            footer,
            text="Snooze 30m",
            bg=BG_CARD,
            fg=WARN,
            activebackground=BG_DARK,
            activeforeground=TEXT_PRIMARY,
            font=FONT_SMALL,
            relief="flat",
            padx=6,
            pady=4,
            cursor="hand2",
            command=self._snooze,
        )
        self._snooze_btn.pack(side="right", padx=(0, 2))

        self._mute_app_btn = tk.Button(
            footer,
            text="Mute App",
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            activebackground=BG_DARK,
            activeforeground=TEXT_PRIMARY,
            font=FONT_SMALL,
            relief="flat",
            padx=6,
            pady=4,
            cursor="hand2",
            command=self._mute_app,
        )
        self._mute_app_btn.pack(side="right", padx=(0, 2))

    def _start_drag(self, event) -> None:
        self._drag_offset = (event.x, event.y)

    def _do_drag(self, event) -> None:
        x = self.win.winfo_x() + event.x - self._drag_offset[0]
        y = self.win.winfo_y() + event.y - self._drag_offset[1]
        self.win.geometry(f"+{x}+{y}")

    def _update_mode_pills(self, active_mode: str) -> None:
        for m, btn in self._mode_buttons.items():
            if m == active_mode:
                btn.configure(bg=ACCENT_SOFT, fg=INS_FG)
            else:
                btn.configure(bg=BG_DARK, fg=TEXT_SECONDARY)

    def _update_view_pills(self) -> None:
        for vid, btn in self._view_buttons.items():
            if vid == self._view_mode:
                btn.configure(bg=ACCENT_SOFT, fg=INS_FG)
            else:
                btn.configure(bg=BG_CARD, fg=TEXT_SECONDARY)

    def _set_view_mode(self, view_mode: str) -> None:
        self._view_mode = view_mode
        self._render_body_text()

    def _render_body_text(self) -> None:
        self._update_view_pills()
        self._diff_text.configure(state="normal")
        self._diff_text.delete("1.0", "end")
        res = self._result
        if res is None:
            self._diff_text.configure(state="disabled")
            return
        if res.error:
            self._diff_text.insert("end", res.error, "error")
        elif not res.has_issues or self._view_mode == "clean":
            self._diff_text.insert("end", res.corrected, "equal")
        else:
            _insert_diff_spans(self._diff_text, res.original, res.corrected)
        self._diff_text.configure(state="disabled")

    def show_result(
        self,
        result: GrammarResult,
        snapshot: TypingSnapshot,
        popup_position: str = "caret",
    ) -> None:
        self._result = result
        self._snapshot = snapshot
        # Default to Clean text for cross-language TH→EN translations; Diff for English edits
        self._view_mode = "clean" if result.mode == "th_en" else "diff"
        self._update_mode_pills("" if result.custom_instruction else result.mode)

        if result.warning:
            self._warn_lbl.configure(text=result.warning)
            self._warn_lbl.pack(fill="x", pady=(6, 0), before=self._summary_lbl.master)
        else:
            self._warn_lbl.pack_forget()

        proc = (snapshot.process_name or "").strip()
        if proc and proc.lower() not in ("demo", "selection"):
            short_app = proc[:-4] if proc.lower().endswith(".exe") else proc
            if len(short_app) > 10:
                short_app = short_app[:9] + "…"
            self._mute_app_btn.configure(text=f"Mute {short_app}", state="normal")
        else:
            self._mute_app_btn.configure(text="Mute App", state="disabled")

        self._render_body_text()

        if result.error:
            self._summary_lbl.configure(text="Check your provider settings or API key.", fg=WARN)
            self._accept_btn.configure(state="disabled")
            self._copy_btn.configure(state="disabled")
        elif not result.has_issues:
            self._summary_lbl.configure(
                text=result.summary or "Looks great — no grammar issues found!",
                fg=INS_FG,
            )
            self._accept_btn.configure(state="disabled")
            self._copy_btn.configure(state="normal")
        else:
            if not snapshot.can_replace:
                self._summary_lbl.configure(
                    text=(result.summary or "Suggestion ready.") + " (Long paragraph — use Copy to avoid truncation)",
                    fg=WARN,
                )
                self._accept_btn.configure(state="disabled")
            else:
                self._summary_lbl.configure(
                    text=result.summary or "Suggested improvement ready.",
                    fg=TEXT_SECONDARY,
                )
                self._accept_btn.configure(state="normal")
            self._copy_btn.configure(state="normal")

        est_lines = max(3, min(8, (len(result.corrected) // 58) + 2))
        self._diff_text.configure(height=est_lines)

        cache_tag = " · cached" if result.cached else f" · {result.latency_ms} ms"
        tok_tag = f" · {result.tokens_used} tok" if result.tokens_used else ""
        provider_label = PROVIDER_DEFAULTS.get(result.provider, {}).get("label", result.provider)
        self._meta_lbl.configure(text=f"{provider_label} ({result.model}){cache_tag}{tok_tag}")

        self.win.update_idletasks()
        w = self.CARD_WIDTH
        h = max(210, self.win.winfo_reqheight())
        x, y = _anchor_position(popup_position, snapshot.hwnd, w, h)
        self.win.geometry(f"{w}x{h}+{x}+{y}")
        self.win.deiconify()
        self.win.lift()
        make_window_noactivate(self.win)
        self.is_visible = True

    def show_loading(self, mode: str) -> None:
        self._update_mode_pills(mode)
        self._accept_btn.configure(state="disabled")
        self._summary_lbl.configure(text="Re-checking with AI...", fg=WARN)

    def accept_current(self) -> bool:
        """Accept the currently visible suggestion if actionable (used by Ctrl+Alt+Enter)."""
        if (
            not self.is_visible
            or self._result is None
            or self._snapshot is None
            or self._result.error
            or not self._result.has_issues
            or not self._snapshot.can_replace
            or str(self._accept_btn.cget("state")) == "disabled"
        ):
            return False
        self._accept()
        return True

    def _accept(self) -> None:
        if self._result and self._snapshot:
            res, snap = self._result, self._snapshot
            self.hide()
            self._on_accept(res, snap)

    def _copy(self) -> None:
        if self._result:
            set_clipboard_text(self._result.corrected)
            self._copy_btn.configure(text="Copied!")
            self._root.after(1200, lambda: self._copy_btn.configure(text="Copy"))

    def _dismiss(self) -> None:
        self.hide()
        self._on_dismiss()

    def _mute_app(self) -> None:
        proc = self._snapshot.process_name if self._snapshot else ""
        self.hide()
        if proc:
            self._on_mute_app(proc)

    def _snooze(self) -> None:
        self.hide()
        self._on_snooze_30m()

    def _pause(self) -> None:
        self.hide()
        self._on_pause_realtime()

    def hide(self) -> None:
        self.is_visible = False
        self.win.withdraw()


class DashboardWindow:
    """Main Settings, AI Provider Setup, Live Playground, and History window."""

    def __init__(
        self,
        root: tk.Tk,
        cfg: AppConfig,
        on_save_config: Callable[[AppConfig], None],
        on_test_check: Callable[[str, str, AppConfig, Callable[[GrammarResult], None]], None],
        on_test_popup: Callable[[], None],
        on_toggle_startup: Callable[[bool], bool],
        is_startup_on: Callable[[], bool],
        get_stats: Callable[[], UsageStats],
    ) -> None:
        self._root = root
        self._cfg = cfg
        self._on_save_config = on_save_config
        self._on_test_check = on_test_check
        self._on_test_popup = on_test_popup
        self._on_toggle_startup = on_toggle_startup
        self._is_startup_on = is_startup_on
        self._get_stats = get_stats
        self._history: List[GrammarResult] = []

        self.win = root
        self.win.title(f"{APP_NAME} v{APP_VERSION} — Realtime AI Grammar Assistant")
        self.win.geometry("780x640")
        self.win.minsize(700, 560)
        self.win.configure(bg=BG_DARK)
        self._last_play_corrected: str = ""
        # Hide to tray on close instead of exiting
        self.win.protocol("WM_DELETE_WINDOW", self.hide)

        self._setup_styles()
        self._build_layout()
        self._load_config_into_ui()

    def _setup_styles(self) -> None:
        style = ttk.Style(self.win)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("TNotebook", background=BG_DARK, borderwidth=0)
        style.configure(
            "TNotebook.Tab",
            background=BG_CARD,
            foreground=TEXT_SECONDARY,
            padding=(14, 8),
            font=FONT_UI_BOLD,
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", BG_DARK)],
            foreground=[("selected", ACCENT)],
        )
        style.configure("Dark.TFrame", background=BG_DARK)
        style.configure("Card.TFrame", background=BG_CARD)

    def _build_layout(self) -> None:
        # Top banner
        top = tk.Frame(self.win, bg=BG_CARD, padx=18, pady=12)
        top.pack(fill="x")

        tk.Label(
            top,
            text="✦ GrammaFlow",
            bg=BG_CARD,
            fg=ACCENT,
            font=("Segoe UI", 14, "bold"),
        ).pack(side="left")

        tk.Label(
            top,
            text="System-Wide Realtime AI Grammar Assistant",
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            font=FONT_SMALL,
        ).pack(side="left", padx=(12, 0), pady=(4, 0))

        self._realtime_var = tk.BooleanVar(value=self._cfg.realtime_enabled)
        self._status_btn = tk.Checkbutton(
            top,
            text="Realtime Active",
            variable=self._realtime_var,
            bg=BG_CARD,
            fg=INS_FG,
            selectcolor=BG_DARK,
            activebackground=BG_CARD,
            activeforeground=INS_FG,
            font=FONT_UI_BOLD,
            command=self._quick_save_toggle,
        )
        self._status_btn.pack(side="right")

        # Notebook tabs
        self._nb = ttk.Notebook(self.win)
        self._nb.pack(fill="both", expand=True, padx=14, pady=12)

        self._tab_play = tk.Frame(self._nb, bg=BG_DARK, padx=12, pady=12)
        self._tab_ai = tk.Frame(self._nb, bg=BG_DARK, padx=12, pady=12)
        self._tab_beh = tk.Frame(self._nb, bg=BG_DARK, padx=12, pady=12)
        self._tab_hist = tk.Frame(self._nb, bg=BG_DARK, padx=12, pady=12)

        self._nb.add(self._tab_play, text="Playground & Status")
        self._nb.add(self._tab_ai, text="AI Provider & Keys")
        self._nb.add(self._tab_beh, text="Behavior & Apps")
        self._nb.add(self._tab_hist, text="History")

        self._build_playground_tab()
        self._build_provider_tab()
        self._build_behavior_tab()
        self._build_history_tab()

    def _build_playground_tab(self) -> None:
        tab = self._tab_play

        # Shortcuts & Stats bar
        info_card = tk.Frame(tab, bg=BG_CARD, padx=12, pady=10)
        info_card.pack(fill="x", pady=(0, 12))

        tk.Label(
            info_card,
            text="Hotkeys:  Ctrl+Shift+G (Check)  •  Ctrl+Alt+Enter (Accept)  •  Ctrl+Alt+Z (Undo)  •  Ctrl+Alt+G (Quick-Fix)  •  Esc (Dismiss)",
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            font=("Segoe UI", 8),
            anchor="w",
        ).pack(fill="x")

        self._stats_lbl = tk.Label(
            info_card,
            text="Session: 0 checks · 0 cache hits · 0 tokens",
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            font=FONT_SMALL,
            anchor="w",
        )
        self._stats_lbl.pack(fill="x", pady=(4, 0))

        act_row = tk.Frame(info_card, bg=BG_CARD)
        act_row.pack(fill="x", pady=(6, 0))
        self._activity_lbl = tk.Label(
            act_row,
            text="Activity: Ready — type in any app or press Ctrl+Shift+G",
            bg=BG_CARD,
            fg=INS_FG,
            font=("Segoe UI", 8),
            anchor="w",
        )
        self._activity_lbl.pack(side="left", fill="x", expand=True)

        tk.Button(
            act_row,
            text="Test Floating Popup",
            bg="#334155",
            fg=TEXT_PRIMARY,
            activebackground="#475569",
            font=("Segoe UI", 8, "bold"),
            relief="flat",
            padx=8,
            pady=2,
            cursor="hand2",
            command=self._on_test_popup,
        ).pack(side="right")

        # Playground input
        tk.Label(
            tab,
            text="Live Playground — Test your active AI provider right here:",
            bg=BG_DARK,
            fg=TEXT_PRIMARY,
            font=FONT_UI_BOLD,
            anchor="w",
        ).pack(fill="x", pady=(0, 4))

        self._play_input = tk.Text(
            tab,
            height=4,
            wrap="word",
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            insertbackground=TEXT_PRIMARY,
            font=FONT_UI,
            relief="flat",
            padx=10,
            pady=8,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        self._play_input.pack(fill="x")
        self._play_input.insert(
            "1.0",
            "She dont know where they was going yesterday, and I thinks we should tells them soon.",
        )

        # Controls row
        ctrl = tk.Frame(tab, bg=BG_DARK)
        ctrl.pack(fill="x", pady=8)

        self._play_mode = tk.StringVar(value=self._cfg.default_mode)
        for m_id, m_lbl in (
            ("fix", "Fix"),
            ("formal", "Formal"),
            ("concise", "Concise"),
            ("academic", "Academic"),
            ("th_en", "TH→EN"),
        ):
            tk.Radiobutton(
                ctrl,
                text=m_lbl,
                value=m_id,
                variable=self._play_mode,
                bg=BG_DARK,
                fg=TEXT_PRIMARY,
                selectcolor=BG_CARD,
                activebackground=BG_DARK,
                activeforeground=ACCENT,
                font=FONT_SMALL,
            ).pack(side="left", padx=(0, 8))

        self._play_btn = tk.Button(
            ctrl,
            text="✦ Check Now",
            bg=ACCENT,
            fg="#052E16",
            activebackground=ACCENT_HOVER,
            font=FONT_UI_BOLD,
            relief="flat",
            padx=14,
            pady=4,
            cursor="hand2",
            command=self._run_playground,
        )
        self._play_btn.pack(side="right")

        # Output diff box
        tk.Label(
            tab,
            text="Changes (Diff Preview — red = removed, green = added):",
            bg=BG_DARK,
            fg=TEXT_SECONDARY,
            font=FONT_SMALL,
            anchor="w",
        ).pack(fill="x", pady=(0, 3))

        self._play_out = tk.Text(
            tab,
            height=3,
            wrap="word",
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            font=FONT_DIFF,
            relief="flat",
            padx=10,
            pady=6,
            highlightthickness=1,
            highlightbackground=BORDER,
            state="disabled",
        )
        self._play_out.pack(fill="x")
        self._play_out.tag_configure("equal", foreground=TEXT_PRIMARY)
        self._play_out.tag_configure("delete", foreground=DEL_FG, background=DEL_BG, overstrike=True)
        self._play_out.tag_configure("insert", foreground=INS_FG, background=INS_BG, font=FONT_DIFF_BOLD)
        self._play_out.tag_configure("error", foreground=ERR)

        # Clean Corrected Text box + 1-click Copy button
        corr_hdr = tk.Frame(tab, bg=BG_DARK)
        corr_hdr.pack(fill="x", pady=(8, 3))
        tk.Label(
            corr_hdr,
            text="Clean Corrected Text (ready to copy):",
            bg=BG_DARK,
            fg=INS_FG,
            font=FONT_UI_BOLD,
            anchor="w",
        ).pack(side="left")

        self._play_copy_btn = tk.Button(
            corr_hdr,
            text="Copy Corrected",
            bg=ACCENT,
            fg="#052E16",
            activebackground=ACCENT_HOVER,
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=12,
            pady=2,
            cursor="hand2",
            state="disabled",
            command=self._copy_play_corrected,
        )
        self._play_copy_btn.pack(side="right")

        self._play_clean = tk.Text(
            tab,
            height=3,
            wrap="word",
            bg=BG_INPUT,
            fg=INS_FG,
            font=FONT_UI,
            relief="flat",
            padx=10,
            pady=6,
            highlightthickness=1,
            highlightbackground=ACCENT_SOFT,
            state="disabled",
        )
        self._play_clean.pack(fill="both", expand=True)

        self._play_meta = tk.Label(
            tab,
            text="Ready — click 'Check Now' or start typing in any Windows app.",
            bg=BG_DARK,
            fg=TEXT_SECONDARY,
            font=FONT_SMALL,
            anchor="w",
        )
        self._play_meta.pack(fill="x", pady=(6, 0))

    def _build_provider_tab(self) -> None:
        tab = self._tab_ai

        # Provider selector
        tk.Label(tab, text="AI Backend Provider", bg=BG_DARK, fg=TEXT_PRIMARY, font=FONT_UI_BOLD).pack(anchor="w")
        self._provider_var = tk.StringVar(value=self._cfg.provider)
        provider_labels = [f"{k} — {v['label']}" for k, v in PROVIDER_DEFAULTS.items()]
        self._provider_combo = ttk.Combobox(tab, values=provider_labels, state="readonly", width=56)
        self._provider_combo.pack(anchor="w", pady=(4, 4))
        self._provider_combo.bind("<<ComboboxSelected>>", self._on_provider_selected)

        self._provider_docs = tk.Label(tab, text="", bg=BG_DARK, fg=ACCENT, font=FONT_SMALL)
        self._provider_docs.pack(anchor="w", pady=(0, 12))

        # API Key
        tk.Label(tab, text="API Key (not needed for LanguageTool Free or Local Ollama)", bg=BG_DARK, fg=TEXT_PRIMARY, font=FONT_UI_BOLD).pack(anchor="w")
        key_row = tk.Frame(tab, bg=BG_DARK)
        key_row.pack(fill="x", pady=(4, 12))

        self._api_key_var = tk.StringVar()
        self._api_key_entry = tk.Entry(
            key_row,
            textvariable=self._api_key_var,
            show="•",
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            insertbackground=TEXT_PRIMARY,
            font=FONT_UI,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        self._api_key_entry.pack(side="left", fill="x", expand=True, ipady=5)

        self._show_key = False
        self._show_key_btn = tk.Button(
            key_row,
            text="Show",
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            relief="flat",
            padx=10,
            command=self._toggle_show_key,
        )
        self._show_key_btn.pack(side="left", padx=(8, 0))

        # Model (with Ollama local auto-detect button!)
        tk.Label(tab, text="Model Name", bg=BG_DARK, fg=TEXT_PRIMARY, font=FONT_UI_BOLD).pack(anchor="w")
        model_row = tk.Frame(tab, bg=BG_DARK)
        model_row.pack(fill="x", pady=(4, 12))

        self._model_var = tk.StringVar()
        self._model_combo = ttk.Combobox(model_row, textvariable=self._model_var, font=FONT_UI)
        self._model_combo.pack(side="left", fill="x", expand=True)

        self._detect_models_btn = tk.Button(
            model_row,
            text="Detect Ollama Models",
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            activebackground="#334155",
            font=FONT_SMALL,
            relief="flat",
            padx=10,
            pady=3,
            cursor="hand2",
            command=self._detect_ollama_models,
        )
        self._detect_models_btn.pack(side="left", padx=(8, 0))

        # Base URL
        tk.Label(tab, text="API Endpoint URL", bg=BG_DARK, fg=TEXT_PRIMARY, font=FONT_UI_BOLD).pack(anchor="w")
        self._url_var = tk.StringVar()
        tk.Entry(
            tab,
            textvariable=self._url_var,
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            insertbackground=TEXT_PRIMARY,
            font=FONT_UI,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER,
        ).pack(fill="x", pady=(4, 14), ipady=5)

        # Action buttons
        btn_row = tk.Frame(tab, bg=BG_DARK)
        btn_row.pack(fill="x", pady=(4, 8))

        tk.Button(
            btn_row,
            text="Save Provider Settings",
            bg=ACCENT,
            fg="#052E16",
            activebackground=ACCENT_HOVER,
            font=FONT_UI_BOLD,
            relief="flat",
            padx=14,
            pady=6,
            cursor="hand2",
            command=self._save_all,
        ).pack(side="left")

        tk.Button(
            btn_row,
            text="Test Connection",
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            activebackground="#334155",
            font=FONT_UI,
            relief="flat",
            padx=14,
            pady=6,
            cursor="hand2",
            command=self._test_connection,
        ).pack(side="left", padx=(10, 0))

        self._conn_status = tk.Label(tab, text="", bg=BG_DARK, fg=TEXT_SECONDARY, font=FONT_SMALL, wraplength=680, justify="left")
        self._conn_status.pack(anchor="w", pady=(6, 0))

    def _build_behavior_tab(self) -> None:
        tab = self._tab_beh

        self._auto_expand_var = tk.BooleanVar(value=self._cfg.auto_expand_card)
        tk.Checkbutton(
            tab,
            text="Auto-open floating suggestion card when grammar issues are detected (otherwise show compact pill)",
            variable=self._auto_expand_var,
            bg=BG_DARK,
            fg=TEXT_PRIMARY,
            selectcolor=BG_CARD,
            activebackground=BG_DARK,
            activeforeground=TEXT_PRIMARY,
            font=FONT_UI,
        ).pack(anchor="w", pady=(0, 8))

        # Quiet Writing Mode
        notif_row = tk.Frame(tab, bg=BG_DARK)
        notif_row.pack(fill="x", pady=(0, 8))
        tk.Label(notif_row, text="Quiet Writing Mode:", bg=BG_DARK, fg=TEXT_PRIMARY, font=FONT_UI_BOLD).pack(side="left")
        self._notif_var = tk.StringVar(value=self._cfg.notification_mode)
        for nid, nlbl in (
            ("silent", "Silent (pill on fixes only)"),
            ("balanced", "Balanced (no 'Looks good' spam)"),
            ("verbose", "Verbose (all status pills)"),
        ):
            tk.Radiobutton(
                notif_row,
                text=nlbl,
                value=nid,
                variable=self._notif_var,
                bg=BG_DARK,
                fg=TEXT_PRIMARY,
                selectcolor=BG_CARD,
                activebackground=BG_DARK,
                font=FONT_SMALL,
            ).pack(side="left", padx=8)

        self._smart_deb_var = tk.BooleanVar(value=self._cfg.smart_debounce)
        tk.Checkbutton(
            tab,
            text="Smart sentence-aware debounce (faster after . ? !, waits longer mid-sentence, skips URLs/emails)",
            variable=self._smart_deb_var,
            bg=BG_DARK,
            fg=TEXT_PRIMARY,
            selectcolor=BG_CARD,
            activebackground=BG_DARK,
            activeforeground=TEXT_PRIMARY,
            font=FONT_SMALL,
        ).pack(anchor="w", pady=(0, 8))

        # Popup position
        pos_row = tk.Frame(tab, bg=BG_DARK)
        pos_row.pack(fill="x", pady=(0, 10))
        tk.Label(pos_row, text="Popup Position:", bg=BG_DARK, fg=TEXT_PRIMARY, font=FONT_UI_BOLD).pack(side="left")
        self._pos_var = tk.StringVar(value=self._cfg.popup_position)
        tk.Radiobutton(
            pos_row, text="Near Caret (fallback bottom-right)", value="caret", variable=self._pos_var,
            bg=BG_DARK, fg=TEXT_PRIMARY, selectcolor=BG_CARD, activebackground=BG_DARK, font=FONT_SMALL
        ).pack(side="left", padx=12)
        tk.Radiobutton(
            pos_row, text="Always Bottom-Right", value="bottom_right", variable=self._pos_var,
            bg=BG_DARK, fg=TEXT_PRIMARY, selectcolor=BG_CARD, activebackground=BG_DARK, font=FONT_SMALL
        ).pack(side="left")

        # Debounce delay
        deb_row = tk.Frame(tab, bg=BG_DARK)
        deb_row.pack(fill="x", pady=(0, 10))
        tk.Label(deb_row, text="Typing Pause Delay (ms):", bg=BG_DARK, fg=TEXT_PRIMARY, font=FONT_UI_BOLD).pack(side="left")
        self._debounce_var = tk.IntVar(value=self._cfg.debounce_ms)
        tk.Scale(
            deb_row,
            from_=500,
            to=3000,
            resolution=100,
            orient="horizontal",
            variable=self._debounce_var,
            bg=BG_DARK,
            fg=TEXT_PRIMARY,
            troughcolor=BG_CARD,
            highlightthickness=0,
            length=260,
        ).pack(side="left", padx=12)

        # Excluded apps
        tk.Label(
            tab,
            text="Excluded Apps (realtime auto-check paused in these processes, comma-separated):",
            bg=BG_DARK,
            fg=TEXT_PRIMARY,
            font=FONT_UI_BOLD,
        ).pack(anchor="w", pady=(6, 4))
        self._excluded_var = tk.StringVar()
        tk.Entry(
            tab,
            textvariable=self._excluded_var,
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            insertbackground=TEXT_PRIMARY,
            font=FONT_SMALL,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER,
        ).pack(fill="x", ipady=5, pady=(0, 8))

        # Personal Protected Terms / Medical & Academic Glossary
        tk.Label(
            tab,
            text="Protected Terms / Personal Glossary (never alter spelling or casing, comma-separated):",
            bg=BG_DARK,
            fg=TEXT_PRIMARY,
            font=FONT_UI_BOLD,
        ).pack(anchor="w", pady=(2, 4))
        self._glossary_var = tk.StringVar()
        tk.Entry(
            tab,
            textvariable=self._glossary_var,
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            insertbackground=TEXT_PRIMARY,
            font=FONT_SMALL,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER,
        ).pack(fill="x", ipady=5, pady=(0, 10))

        # Windows startup toggle
        self._startup_var = tk.BooleanVar(value=self._is_startup_on())
        tk.Checkbutton(
            tab,
            text="Start GrammaFlow automatically when Windows starts",
            variable=self._startup_var,
            bg=BG_DARK,
            fg=TEXT_PRIMARY,
            selectcolor=BG_CARD,
            activebackground=BG_DARK,
            activeforeground=TEXT_PRIMARY,
            font=FONT_UI,
            command=self._handle_startup_toggle,
        ).pack(anchor="w", pady=(0, 14))

        tk.Button(
            tab,
            text="Save Behavior Settings",
            bg=ACCENT,
            fg="#052E16",
            activebackground=ACCENT_HOVER,
            font=FONT_UI_BOLD,
            relief="flat",
            padx=14,
            pady=6,
            cursor="hand2",
            command=self._save_all,
        ).pack(anchor="w")

        self._beh_status = tk.Label(tab, text="", bg=BG_DARK, fg=INS_FG, font=FONT_SMALL)
        self._beh_status.pack(anchor="w", pady=(6, 0))

    def _build_history_tab(self) -> None:
        tab = self._tab_hist
        hdr = tk.Frame(tab, bg=BG_DARK)
        hdr.pack(fill="x", pady=(0, 8))
        tk.Label(
            hdr,
            text="Recent Corrections (this session — click any entry to copy clean text):",
            bg=BG_DARK,
            fg=TEXT_PRIMARY,
            font=FONT_UI_BOLD,
        ).pack(side="left")
        tk.Button(
            hdr,
            text="Copy Selected",
            bg=ACCENT,
            fg="#052E16",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=10,
            pady=2,
            cursor="hand2",
            command=self._copy_selected_history,
        ).pack(side="right")

        self._hist_list = tk.Listbox(
            tab,
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            selectbackground=ACCENT_SOFT,
            selectforeground=INS_FG,
            font=FONT_SMALL,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER,
            activestyle="none",
        )
        self._hist_list.pack(fill="both", expand=True)
        self._hist_list.bind("<Double-Button-1>", lambda _e: self._copy_selected_history())

        self._hist_status = tk.Label(
            tab,
            text="No corrections recorded yet this session.",
            bg=BG_DARK,
            fg=TEXT_SECONDARY,
            font=FONT_SMALL,
            anchor="w",
        )
        self._hist_status.pack(fill="x", pady=(6, 0))

    def add_history_entry(self, result: GrammarResult) -> None:
        if result.error or not result.has_issues:
            return
        self._history.insert(0, result)
        if len(self._history) > 50:
            self._history.pop()
        ts = time.strftime("%H:%M:%S")
        short_orig = result.original.replace("\n", " ")[:48]
        short_corr = result.corrected.replace("\n", " ")[:60]
        self._hist_list.insert(0, f"[{ts}] ({result.mode})  {short_orig}  →  {short_corr}")
        if self._hist_list.size() > 50:
            self._hist_list.delete(50, "end")
        self._hist_status.configure(text=f"{len(self._history)} correction(s) saved this session. Double-click any row to copy.")

    def _copy_selected_history(self) -> None:
        sel = self._hist_list.curselection()
        if not sel:
            return
        idx = sel[0]
        if 0 <= idx < len(self._history):
            set_clipboard_text(self._history[idx].corrected)
            self._hist_status.configure(text="✓ Copied clean corrected text to clipboard!", fg=INS_FG)

    def _detect_ollama_models(self) -> None:
        url = self._url_var.get().strip() or "http://localhost:11434/api/chat"
        self._conn_status.configure(text="Checking local Ollama models...", fg=WARN)

        def _worker() -> None:
            try:
                models = list_ollama_models(url)
            except Exception as exc:
                self.win.after(0, lambda e=str(exc): self._conn_status.configure(text=f"✗ Could not reach Ollama: {e}", fg=ERR))
                return

            def _apply() -> None:
                if not models:
                    self._conn_status.configure(
                        text="Ollama is running, but no models are installed yet. Run: ollama pull qwen2.5:3b",
                        fg=WARN,
                    )
                    return
                self._model_combo["values"] = models
                if self._model_var.get().strip() not in models:
                    self._model_var.set(models[0])
                self._conn_status.configure(
                    text=f"✓ Found {len(models)} Ollama model(s): {', '.join(models[:6])}",
                    fg=INS_FG,
                )

            self.win.after(0, _apply)

        import threading

        threading.Thread(target=_worker, daemon=True).start()

    def _selected_provider_id(self) -> str:
        val = self._provider_combo.get()
        if " — " in val:
            return val.split(" — ", 1)[0].strip()
        return self._cfg.provider

    def _load_config_into_ui(self) -> None:
        keys = list(PROVIDER_DEFAULTS.keys())
        idx = keys.index(self._cfg.provider) if self._cfg.provider in keys else 0
        self._provider_combo.current(idx)
        self._populate_provider_fields(self._cfg.provider)
        self._realtime_var.set(self._cfg.realtime_enabled)
        self._auto_expand_var.set(self._cfg.auto_expand_card)
        self._notif_var.set(self._cfg.notification_mode)
        self._smart_deb_var.set(self._cfg.smart_debounce)
        self._pos_var.set(self._cfg.popup_position)
        self._debounce_var.set(self._cfg.debounce_ms)
        self._excluded_var.set(", ".join(self._cfg.excluded_apps))
        self._glossary_var.set(", ".join(self._cfg.protected_terms))
        self.refresh_stats()

    def _populate_provider_fields(self, provider: str) -> None:
        meta = PROVIDER_DEFAULTS.get(provider, {})
        self._provider_docs.configure(text=meta.get("docs", ""))
        self._api_key_var.set(self._cfg.api_keys.get(provider, ""))
        self._model_var.set(self._cfg.get_model(provider))
        self._url_var.set(self._cfg.get_base_url(provider))
        presets = {
            "gemini": ["gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-2.5-flash"],
            "deepseek": ["deepseek-chat", "deepseek-reasoner"],
            "groq": ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"],
            "openrouter": ["meta-llama/llama-3.3-70b-instruct:free", "google/gemma-3-27b-it:free"],
            "ollama": ["qwen2.5:3b", "llama3.2", "gemma3:4b", "qwen2.5:7b"],
            "languagetool": ["auto"],
            "custom": ["deepseek-chat", "gpt-4o-mini"],
        }
        self._model_combo["values"] = presets.get(provider, [self._cfg.get_model(provider)])

    def _on_provider_selected(self, _event=None) -> None:
        p = self._selected_provider_id()
        self._populate_provider_fields(p)

    def _toggle_show_key(self) -> None:
        self._show_key = not self._show_key
        self._api_key_entry.configure(show="" if self._show_key else "•")
        self._show_key_btn.configure(text="Hide" if self._show_key else "Show")

    def _build_draft_config(self, mutate_live: bool = False) -> AppConfig:
        target = self._cfg if mutate_live else copy.deepcopy(self._cfg)
        p = self._selected_provider_id()
        target.provider = p
        if p in target.api_keys:
            target.api_keys[p] = self._api_key_var.get().strip()
        target.models[p] = self._model_var.get().strip() or PROVIDER_DEFAULTS[p]["model"]
        target.base_urls[p] = self._url_var.get().strip() or PROVIDER_DEFAULTS[p]["base_url"]
        target.realtime_enabled = bool(self._realtime_var.get())
        target.auto_expand_card = bool(self._auto_expand_var.get())
        target.notification_mode = self._notif_var.get() or "balanced"
        target.smart_debounce = bool(self._smart_deb_var.get())
        target.popup_position = self._pos_var.get()
        target.debounce_ms = int(self._debounce_var.get())
        target.excluded_apps = [
            x.strip() for x in self._excluded_var.get().split(",") if x.strip()
        ]
        target.protected_terms = [
            x.strip() for x in self._glossary_var.get().split(",") if x.strip()
        ]
        return target

    def _quick_save_toggle(self) -> None:
        self._cfg.realtime_enabled = bool(self._realtime_var.get())
        self._status_btn.configure(
            text="Realtime Active" if self._cfg.realtime_enabled else "Realtime Paused",
            fg=INS_FG if self._cfg.realtime_enabled else TEXT_SECONDARY,
        )
        self._on_save_config(self._cfg)

    def _save_all(self) -> None:
        cfg = self._build_draft_config(mutate_live=True)
        self._on_save_config(cfg)
        self._conn_status.configure(text="✓ Settings saved.", fg=INS_FG)
        self._beh_status.configure(text="✓ Behavior settings saved.", fg=INS_FG)

    def _handle_startup_toggle(self) -> None:
        ok = self._on_toggle_startup(bool(self._startup_var.get()))
        if ok:
            state = "enabled" if self._startup_var.get() else "disabled"
            self._beh_status.configure(text=f"✓ Windows Startup {state}.", fg=INS_FG)
        else:
            self._beh_status.configure(text="Could not update Windows Startup registry.", fg=ERR)

    def _test_connection(self) -> None:
        cfg = self._build_draft_config()
        self._conn_status.configure(text="Testing connection...", fg=WARN)

        def _done(res: GrammarResult) -> None:
            if res.error:
                self._conn_status.configure(text=f"✗ Failed: {res.error}", fg=ERR)
            else:
                self._conn_status.configure(
                    text=f"✓ Connected ({res.latency_ms} ms) — Output: {res.corrected}",
                    fg=INS_FG,
                )
            self.refresh_stats()

        self._on_test_check("He go to school yesterday.", "fix", cfg, _done)

    def _run_playground(self) -> None:
        text = self._play_input.get("1.0", "end").strip()
        if not text:
            return
        cfg = self._build_draft_config()
        mode = self._play_mode.get()
        self._play_btn.configure(state="disabled", text="Checking...")
        self._play_meta.configure(text="Checking with AI...", fg=WARN)

        def _done(res: GrammarResult) -> None:
            self._play_btn.configure(state="normal", text="✦ Check Now")
            self._play_out.configure(state="normal")
            self._play_out.delete("1.0", "end")
            self._play_clean.configure(state="normal")
            self._play_clean.delete("1.0", "end")
            if res.error:
                self._play_out.insert("end", res.error, "error")
                self._last_play_corrected = ""
                self._play_copy_btn.configure(state="disabled")
                self._play_meta.configure(text="Error during check.", fg=ERR)
            else:
                if res.has_issues:
                    _insert_diff_spans(self._play_out, res.original, res.corrected)
                else:
                    self._play_out.insert("end", res.corrected, "equal")
                self._last_play_corrected = res.corrected
                self._play_clean.insert("end", res.corrected)
                self._play_copy_btn.configure(state="normal")
                cache_str = "cached" if res.cached else f"{res.latency_ms} ms"
                self._play_meta.configure(
                    text=f"{res.summary}  ({res.provider} · {cache_str})",
                    fg=INS_FG if not res.error else ERR,
                )
            self._play_out.configure(state="disabled")
            self._play_clean.configure(state="disabled")
            self.refresh_stats()

        self._on_test_check(text, mode, cfg, _done)

    def _copy_play_corrected(self) -> None:
        if not self._last_play_corrected:
            return
        set_clipboard_text(self._last_play_corrected)
        self._play_copy_btn.configure(text="✓ Copied!")
        self.win.after(1400, lambda: self._play_copy_btn.configure(text="Copy Corrected"))

    def set_activity(self, text: str) -> None:
        self._activity_lbl.configure(text=f"Activity: {text}")

    def refresh_stats(self, snooze_mins_left: int = 0) -> None:
        st = self._get_stats()
        self._stats_lbl.configure(
            text=(
                f"Active Provider: {PROVIDER_DEFAULTS.get(self._cfg.provider, {}).get('label', self._cfg.provider)}"
                f"   |   Session: {st.total_requests} checks · {st.cache_hits} cache hits · {st.total_tokens} tokens"
            )
        )
        if snooze_mins_left > 0:
            self._realtime_var.set(False)
            self._status_btn.configure(
                text=f"Snoozed ({snooze_mins_left}m left)",
                fg=WARN,
            )
        else:
            self._realtime_var.set(self._cfg.realtime_enabled)
            self._status_btn.configure(
                text="Realtime Active" if self._cfg.realtime_enabled else "Realtime Paused",
                fg=INS_FG if self._cfg.realtime_enabled else TEXT_SECONDARY,
            )

    def show(self, snooze_mins_left: Optional[int] = None) -> None:
        if snooze_mins_left is not None:
            self.refresh_stats(snooze_mins_left)
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()

    def hide(self) -> None:
        self.is_visible = False
        self.win.withdraw()
