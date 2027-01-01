"""Non-activating floating pill and suggestion card popover."""

from __future__ import annotations

import tkinter as tk
from typing import Any, Callable, Dict, List, Optional

from ai_engine import GrammarResult
from config import APP_NAME, DEFAULT_CUSTOM_PRESETS, PROVIDER_DEFAULTS
from ui.theme import (
    FONT_DIFF,
    FONT_DIFF_BOLD,
    FONT_HEADLINE,
    FONT_SMALL,
    FONT_SMALL_BOLD,
    UI_FAMILY,
    get_brand_photo,
    get_theme,
    render_icon,
)
from ui.widgets import (
    AppleButton,
    AppleSegmentedControl,
    RoundedCard,
    anchor_position,
    divider,
    insert_diff_spans,
)
from win32_bridge import TypingSnapshot, make_window_noactivate, set_clipboard_text


class FloatingPill:
    """Sleek non-activating macOS capsule status pill."""

    def __init__(self, root: tk.Tk, on_click: Callable[[], None]) -> None:
        t = get_theme()
        self._root = root
        self._default_on_click = on_click
        self._action_on_click: Optional[Callable[[], None]] = None
        self._hide_job: Optional[str] = None
        self.is_visible = False

        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.configure(bg=t.border_strong)
        self.win.attributes("-topmost", True)

        inner = tk.Frame(self.win, bg=t.bg_cell, padx=12, pady=7, cursor="hand2")
        inner.pack(padx=1, pady=1)

        self._dot_icon = render_icon("dot", t.accent, 10)
        self._dot = tk.Label(inner, image=self._dot_icon, bg=t.bg_cell, cursor="hand2")
        self._dot.pack(side="left", padx=(0, 7))

        self._label = tk.Label(inner, text=APP_NAME, bg=t.bg_cell, fg=t.text_primary, font=FONT_SMALL_BOLD, cursor="hand2")
        self._label.pack(side="left")

        for w in (self.win, inner, self._dot, self._label):
            w.bind("<Button-1>", self._handle_click)

    def _handle_click(self, _event=None) -> None:
        cb = self._action_on_click or self._default_on_click
        cb()

    def show(
        self,
        text: str,
        color: Optional[str] = None,
        popup_position: str = "caret",
        target_hwnd: int = 0,
        auto_hide_ms: int = 0,
        on_click_override: Optional[Callable[[], None]] = None,
    ) -> None:
        t = get_theme()
        if self._hide_job:
            try:
                self._root.after_cancel(self._hide_job)
            except Exception:
                pass
            self._hide_job = None

        self._action_on_click = on_click_override
        self._dot_icon = render_icon("dot", color or t.accent, 10)
        self._dot.configure(image=self._dot_icon)
        self._label.configure(text=text)
        self.win.update_idletasks()
        w = max(136, self.win.winfo_reqwidth())
        h = max(32, self.win.winfo_reqheight())
        x, y = anchor_position(popup_position, target_hwnd, w, h)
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

    def destroy(self) -> None:
        self.hide()
        try:
            self.win.destroy()
        except Exception:
            pass


class FloatingCard:
    """Elevated macOS-style non-activating suggestion popover."""

    CARD_WIDTH = 640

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
        presets: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        t = get_theme()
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
        self._view_mode = "diff"
        self.is_visible = False

        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.configure(bg=t.border_strong)
        self.win.attributes("-topmost", True)

        container = tk.Frame(self.win, bg=t.bg_cell)
        container.pack(fill="both", expand=True, padx=1, pady=1)

        header = tk.Frame(container, bg=t.bg_cell, padx=16, pady=11)
        header.pack(fill="x")
        header.bind("<Button-1>", self._start_drag)
        header.bind("<B1-Motion>", self._do_drag)

        self._brand_icon = get_brand_photo(22, active=True)
        brand_ico = tk.Label(header, image=self._brand_icon, bg=t.bg_cell)
        brand_ico.pack(side="left", padx=(0, 8))
        brand_ico.bind("<Button-1>", self._start_drag)
        brand_ico.bind("<B1-Motion>", self._do_drag)

        brand = tk.Label(header, text=APP_NAME, bg=t.bg_cell, fg=t.text_primary, font=FONT_HEADLINE)
        brand.pack(side="left")
        brand.bind("<Button-1>", self._start_drag)
        brand.bind("<B1-Motion>", self._do_drag)

        self._close_icon = render_icon("close", t.text_secondary, 13)
        close_btn = tk.Label(header, image=self._close_icon, bg=t.bg_cell, cursor="hand2", padx=4)
        close_btn.pack(side="right")
        close_btn.bind("<Button-1>", lambda _e: self._dismiss())

        self._gear_icon = render_icon("gear", t.text_secondary, 14)
        gear_btn = tk.Label(header, image=self._gear_icon, bg=t.bg_cell, cursor="hand2", padx=6)
        gear_btn.pack(side="right")
        gear_btn.bind("<Button-1>", lambda _e: self._on_open_settings())

        self._mode_seg = AppleSegmentedControl(
            header,
            options=[("fix", "Fix"), ("formal", "Formal"), ("concise", "Concise"), ("academic", "Academic"), ("th_en", "TH→EN")],
            on_change=self._on_mode_change,
            bg_surface=t.bg_cell,
            font=(UI_FAMILY, 8, "bold"),
            padx=9,
            height=26,
        )
        self._mode_seg.pack(side="right", padx=(0, 10))

        divider(container, bg=t.bg_cell, padx=0)

        body = tk.Frame(container, bg=t.bg_cell, padx=16, pady=12)
        body.pack(fill="both", expand=True)

        view_bar = tk.Frame(body, bg=t.bg_cell)
        view_bar.pack(fill="x", pady=(0, 8))

        self._view_seg = AppleSegmentedControl(
            view_bar,
            options=[("diff", "Changes"), ("clean", "Clean")],
            on_change=self._set_view_mode,
            bg_surface=t.bg_cell,
            font=(UI_FAMILY, 8, "bold"),
            padx=10,
            height=24,
        )
        self._view_seg.pack(side="left")

        tk.Label(view_bar, text="Esc to dismiss", bg=t.bg_cell, fg=t.text_muted, font=(UI_FAMILY, 8)).pack(side="right")

        self._text_well = RoundedCard(
            body, bg_surface=t.bg_cell, fill=t.bg_input, outline=t.border, radius=10, pad_x=12, pad_y=8
        )
        self._text_well.pack(fill="both", expand=True)
        self._diff_text = tk.Text(
            self._text_well.body,
            wrap="word",
            height=3,
            bg=t.bg_input,
            fg=t.text_primary,
            font=FONT_DIFF,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            spacing1=2,
            spacing2=4,
            spacing3=2,
            cursor="arrow",
        )
        self._diff_text.pack(fill="both", expand=True)
        self._diff_text.tag_configure("equal", foreground=t.text_primary)
        self._diff_text.tag_configure("delete", foreground=t.del_fg, background=t.del_bg, overstrike=True)
        self._diff_text.tag_configure("insert", foreground=t.ins_fg, background=t.ins_bg, font=FONT_DIFF_BOLD)
        self._diff_text.tag_configure("error", foreground=t.err)
        self._diff_text.configure(state="disabled")

        self._chip_bar = tk.Frame(body, bg=t.bg_cell)
        self._chip_bar.pack(fill="x", pady=(10, 0))
        self.set_presets(presets if presets is not None else list(DEFAULT_CUSTOM_PRESETS))

        self._warn_frame = tk.Frame(body, bg=t.warn_bg, padx=10, pady=6)
        self._alert_icon = render_icon("alert", t.warn, 13)
        tk.Label(self._warn_frame, image=self._alert_icon, bg=t.warn_bg).pack(side="left", padx=(0, 6))
        self._warn_lbl = tk.Label(
            self._warn_frame, text="", bg=t.warn_bg, fg=t.warn, font=(UI_FAMILY, 8, "bold"), anchor="w", justify="left", wraplength=540
        )
        self._warn_lbl.pack(side="left", fill="x", expand=True)

        self._meta_row = tk.Frame(body, bg=t.bg_cell)
        self._meta_row.pack(fill="x", pady=(10, 0))
        self._summary_lbl = tk.Label(
            self._meta_row, text="", bg=t.bg_cell, fg=t.text_secondary, font=FONT_SMALL, anchor="w", justify="left", wraplength=580
        )
        self._summary_lbl.pack(fill="x")
        self._meta_lbl = tk.Label(self._meta_row, text="", bg=t.bg_cell, fg=t.text_muted, font=(UI_FAMILY, 8), anchor="w")
        self._meta_lbl.pack(fill="x", pady=(2, 0))

        divider(container, bg=t.bg_cell, padx=0)

        footer = tk.Frame(container, bg=t.bg_sidebar, padx=16, pady=10)
        footer.pack(fill="x")

        self._accept_btn = AppleButton(
            footer,
            text="Accept  (Ctrl+Alt+Enter)",
            command=self._accept,
            variant="primary",
            font=FONT_SMALL_BOLD,
            padx=14,
            height=30,
            radius=8,
            bg_surface=t.bg_sidebar,
        )
        self._accept_btn.pack(side="left")

        self._copy_btn = AppleButton(
            footer,
            text="Copy",
            command=self._copy,
            variant="secondary",
            font=FONT_SMALL_BOLD,
            padx=12,
            height=30,
            radius=8,
            bg_surface=t.bg_sidebar,
        )
        self._copy_btn.pack(side="left", padx=(8, 0))

        self._ignore_btn = AppleButton(
            footer, text="Ignore", command=self._dismiss, variant="ghost", font=FONT_SMALL, padx=8, height=28, radius=7, bg_surface=t.bg_sidebar
        )
        self._ignore_btn.pack(side="right")

        self._pause_btn = AppleButton(
            footer, text="Off", command=self._pause, variant="ghost", font=FONT_SMALL_BOLD, padx=8, height=28, radius=7, bg_surface=t.bg_sidebar
        )
        self._pause_btn.pack(side="right", padx=(0, 2))

        self._snooze_btn = AppleButton(
            footer, text="Snooze 30m", command=self._snooze, variant="ghost", font=FONT_SMALL, padx=8, height=28, radius=7, bg_surface=t.bg_sidebar
        )
        self._snooze_btn.pack(side="right", padx=(0, 2))

        self._mute_app_btn = AppleButton(
            footer, text="Mute App", command=self._mute_app, variant="ghost", font=FONT_SMALL, padx=8, height=28, radius=7, bg_surface=t.bg_sidebar
        )
        self._mute_app_btn.pack(side="right", padx=(0, 2))

    def set_presets(self, presets: List[Dict[str, Any]]) -> None:
        t = get_theme()
        for child in self._chip_bar.winfo_children():
            child.destroy()
        active = [
            p for p in (presets or [])
            if str(p.get("label", "")).strip() and str(p.get("instruction", "")).strip()
        ]
        if not active:
            self._chip_bar.pack_forget()
            return
        if not self._chip_bar.winfo_ismapped():
            self._chip_bar.pack(fill="x", pady=(10, 0))
        tk.Label(self._chip_bar, text="Refine", bg=t.bg_cell, fg=t.text_muted, font=(UI_FAMILY, 8, "bold")).pack(
            side="left", padx=(0, 8)
        )
        for preset in active[:6]:
            lbl = str(preset["label"]).strip()
            instr = str(preset["instruction"]).strip()
            AppleButton(
                self._chip_bar,
                text=lbl,
                command=lambda ins=instr: self._on_custom_instruction(ins),
                variant="chip",
                font=(UI_FAMILY, 8, "bold"),
                padx=10,
                height=24,
                radius=12,
                bg_surface=t.bg_cell,
            ).pack(side="left", padx=(0, 6))

    def _start_drag(self, event) -> None:
        self._drag_offset = (event.x, event.y)

    def _do_drag(self, event) -> None:
        x = self.win.winfo_x() + event.x - self._drag_offset[0]
        y = self.win.winfo_y() + event.y - self._drag_offset[1]
        self.win.geometry(f"+{x}+{y}")

    def _set_view_mode(self, view_mode: str) -> None:
        self._view_mode = view_mode
        self._render_body_text()

    def _render_body_text(self) -> None:
        self._view_seg.set(self._view_mode, notify=False)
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
            insert_diff_spans(self._diff_text, res.original, res.corrected)
        self._diff_text.configure(state="disabled")

    def show_result(
        self,
        result: GrammarResult,
        snapshot: TypingSnapshot,
        popup_position: str = "caret",
        rule_note: str = "",
    ) -> None:
        t = get_theme()
        self._result = result
        self._snapshot = snapshot
        self._view_mode = "clean" if result.mode == "th_en" else "diff"
        self._mode_seg.set("" if result.custom_instruction else result.mode, notify=False)

        if result.warning:
            clean_warn = result.warning.lstrip("⚠ ").strip()
            self._warn_lbl.configure(text=clean_warn)
            self._warn_frame.pack(fill="x", pady=(8, 0), before=self._meta_row)
        else:
            self._warn_frame.pack_forget()

        proc = (snapshot.process_name or "").strip()
        if proc and proc.lower() not in ("demo", "selection", "clipboard"):
            short_app = proc[:-4] if proc.lower().endswith(".exe") else proc
            if len(short_app) > 10:
                short_app = short_app[:9] + "…"
            self._mute_app_btn.configure(text=f"Mute {short_app}", state="normal")
        else:
            self._mute_app_btn.configure(text="Mute App", state="disabled")

        self._render_body_text()

        if result.error:
            self._summary_lbl.configure(text="Check your provider settings or API key.", fg=t.warn)
            self._accept_btn.configure(state="disabled")
            self._copy_btn.configure(state="disabled")
        elif not result.has_issues:
            self._summary_lbl.configure(text=result.summary or "Looks great — no grammar issues found.", fg=t.ins_fg)
            self._accept_btn.configure(state="disabled")
            self._copy_btn.configure(state="normal")
        else:
            if not snapshot.can_replace:
                self._summary_lbl.configure(
                    text=(result.summary or "Suggestion ready.") + " (Long paragraph — use Copy to avoid truncation)",
                    fg=t.warn,
                )
                self._accept_btn.configure(state="disabled")
            else:
                self._summary_lbl.configure(text=result.summary or "Suggested improvement ready.", fg=t.text_secondary)
                self._accept_btn.configure(state="normal")
            self._copy_btn.configure(state="normal")

        est_lines = max(3, min(8, (len(result.corrected) // 60) + 2))
        self._diff_text.configure(height=est_lines)

        cache_tag = " · cached" if result.cached else f" · {result.latency_ms} ms"
        tok_tag = f" · {result.tokens_used} tok" if result.tokens_used else ""
        fb_tag = f" · fallback from {result.fallback_from}" if result.fallback_from else ""
        rule_tag = f" · {rule_note}" if rule_note else ""
        provider_label = PROVIDER_DEFAULTS.get(result.provider, {}).get("label", result.provider)
        self._meta_lbl.configure(text=f"{provider_label} ({result.model}){cache_tag}{tok_tag}{fb_tag}{rule_tag}")

        self.win.update_idletasks()
        self._text_well.body.update_idletasks()
        self._text_well._sync_req_height()
        self.win.update_idletasks()
        w = max(self.CARD_WIDTH, self.win.winfo_reqwidth())
        h = max(250, self.win.winfo_reqheight())
        x, y = anchor_position(popup_position, snapshot.hwnd, w, h)
        self.win.geometry(f"{w}x{h}+{x}+{y}")
        self.win.deiconify()
        self.win.lift()
        make_window_noactivate(self.win)
        self.is_visible = True

    def show_loading(self, mode: str) -> None:
        t = get_theme()
        self._mode_seg.set(mode, notify=False)
        self._accept_btn.configure(state="disabled")
        self._summary_lbl.configure(text="Re-checking with AI...", fg=t.warn)

    def accept_current(self) -> bool:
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
            self._copy_btn.configure(text="Copied")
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

    def destroy(self) -> None:
        self.hide()
        try:
            self.win.destroy()
        except Exception:
            pass
