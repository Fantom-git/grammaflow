"""macOS System Settings-style sidebar Dashboard window for GrammaFlow."""

from __future__ import annotations

import copy
import json
import threading
import time
import tkinter as tk
from tkinter import ttk
from typing import Any, Callable, Dict, List, Optional

from ai_engine import GrammarResult, UsageStats, discover_provider_models
from config import (
    APP_NAME,
    APP_VERSION,
    DEFAULT_CUSTOM_PRESETS,
    PROVIDER_DEFAULTS,
    VALID_MODES,
    AppConfig,
)
from history_store import HistoryEntry, HistoryStore
from ui.history_page import build_history_page, refresh_history_list
from ui.settings_pages import build_behavior_page, build_provider_page, build_rules_page
from ui.theme import (
    FONT_DIFF,
    FONT_DIFF_BOLD,
    FONT_SECTION,
    FONT_SMALL,
    FONT_SMALL_BOLD,
    FONT_TITLE,
    FONT_TITLE_LG,
    FONT_UI,
    FONT_UI_BOLD,
    FONT_UI_LG,
    UI_FAMILY,
    get_brand_photo,
    get_theme,
)
from ui.widgets import (
    AppleButton,
    AppleSegmentedControl,
    AppleSwitch,
    KeycapBadge,
    RoundedCard,
    SidebarNavItem,
    divider,
    insert_diff_spans,
)
from win32_bridge import set_clipboard_text


class DashboardWindow:
    """macOS System Settings-style sidebar dashboard with Writing Tools studio."""

    _PAGE_META = (
        ("play", "Playground", "play", "Draft, rewrite, and preview diffs live"),
        ("provider", "AI Provider", "key", "Backends, keys, DPAPI security, and fallback"),
        ("rules", "Rules & Presets", "sparkles", "Per-app auto modes and custom refine chips"),
        ("behavior", "Behavior", "sliders", "Appearance, automation, glossary, and startup"),
        ("history", "History", "clock", "Persistent searchable corrections"),
    )

    def __init__(
        self,
        root: tk.Tk,
        cfg: AppConfig,
        on_save_config: Callable[[AppConfig], None],
        on_test_check: Callable[..., None],
        on_test_popup: Callable[[], None],
        on_toggle_startup: Callable[[bool], bool],
        is_startup_on: Callable[[], bool],
        get_stats: Callable[[], UsageStats],
        history_store: Optional[HistoryStore] = None,
        on_appearance_changed: Optional[Callable[[str], None]] = None,
        on_presets_changed: Optional[Callable[[List[Dict[str, Any]]], None]] = None,
    ) -> None:
        self._root = root
        self._cfg = cfg
        self._on_save_config = on_save_config
        self._on_test_check = on_test_check
        self._on_test_popup = on_test_popup
        self._on_toggle_startup = on_toggle_startup
        self._is_startup_on = is_startup_on
        self._get_stats = get_stats
        self._history_store = history_store
        self._on_appearance_changed = on_appearance_changed
        self._on_presets_changed = on_presets_changed

        self._session_history: List[HistoryEntry] = []
        self._pages: Dict[str, tk.Frame] = {}
        self._nav_items: Dict[str, SidebarNavItem] = {}
        self._active_page = "provider" if cfg.provider == "custom" else "play"
        self._last_play_result: Optional[GrammarResult] = None
        self._last_play_corrected = ""
        self._play_view_mode = "diff"
        self._play_draft_text = (
            "She dont know where they was going yesterday, and I thinks we should tells them soon."
        )
        self._show_key = False
        self._draft_app_modes: Dict[str, str] = dict(cfg.app_modes or {})
        self._draft_presets: List[Dict[str, Any]] = [dict(p) for p in (cfg.custom_presets or DEFAULT_CUSTOM_PRESETS)]
        self.is_visible = False

        self.win = root
        self.win.title(f"{APP_NAME} v{APP_VERSION}")
        self.win.geometry("1020x720")
        self.win.minsize(860, 620)
        self.win.protocol("WM_DELETE_WINDOW", self.hide)
        try:
            self._win_icon_lg = get_brand_photo(32, active=True)
            self._win_icon_sm = get_brand_photo(16, active=True)
            self.win.iconphoto(True, self._win_icon_lg, self._win_icon_sm)
        except Exception:
            pass

        self._shell: Optional[tk.Frame] = None
        self._mount()

    def _mount(self) -> None:
        t = get_theme()
        self.win.configure(bg=t.bg_grouped)
        self._setup_styles()
        self._pages.clear()
        self._nav_items.clear()
        self._build_layout()
        self._load_config_into_ui()
        self._render_app_rules()
        self._render_presets()
        self._select_page(self._active_page)

    def rebuild_theme(self, snooze_mins_left: int = 0) -> None:
        """Rebuild Dashboard widgets cleanly under the active ThemePalette, preserving state."""
        if hasattr(self, "_play_input"):
            try:
                self._play_draft_text = self._play_input.get("1.0", "end").rstrip("\n")
            except Exception:
                pass
        if self._shell is not None:
            try:
                self._shell.destroy()
            except Exception:
                pass
            self._shell = None
        self._mount()
        self.refresh_stats(snooze_mins_left)

    def _setup_styles(self) -> None:
        t = get_theme()
        style = ttk.Style(self.win)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure(
            "Apple.TCombobox",
            fieldbackground=t.bg_input,
            background=t.bg_input,
            foreground=t.text_primary,
            bordercolor=t.border_strong,
            lightcolor=t.border_strong,
            darkcolor=t.border_strong,
            arrowcolor=t.text_secondary,
            padding=6,
        )
        style.map(
            "Apple.TCombobox",
            fieldbackground=[("readonly", t.bg_input)],
            foreground=[("readonly", t.text_primary)],
            selectbackground=[("readonly", t.bg_input)],
            selectforeground=[("readonly", t.text_primary)],
        )
        self.win.option_add("*TCombobox*Listbox.background", t.bg_cell)
        self.win.option_add("*TCombobox*Listbox.foreground", t.text_primary)
        self.win.option_add("*TCombobox*Listbox.selectBackground", t.accent_fill)
        self.win.option_add("*TCombobox*Listbox.selectForeground", t.text_on_accent)

    def _build_layout(self) -> None:
        t = get_theme()
        shell = tk.Frame(self.win, bg=t.bg_grouped)
        shell.pack(fill="both", expand=True)
        self._shell = shell

        # Left macOS-style sidebar
        sidebar = tk.Frame(shell, bg=t.bg_sidebar, width=220)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        tk.Frame(shell, bg=t.border, width=1).pack(side="left", fill="y")

        brand_box = tk.Frame(sidebar, bg=t.bg_sidebar, padx=16, pady=20)
        brand_box.pack(fill="x")
        self._sidebar_logo = get_brand_photo(34, active=True)
        tk.Label(brand_box, image=self._sidebar_logo, bg=t.bg_sidebar).pack(side="left", padx=(0, 10))
        brand_txt = tk.Frame(brand_box, bg=t.bg_sidebar)
        brand_txt.pack(side="left")
        tk.Label(brand_txt, text=APP_NAME, bg=t.bg_sidebar, fg=t.text_primary, font=FONT_TITLE, anchor="w").pack(anchor="w")
        tk.Label(brand_txt, text=f"Version {APP_VERSION}", bg=t.bg_sidebar, fg=t.text_muted, font=(UI_FAMILY, 8), anchor="w").pack(anchor="w")

        nav_wrap = tk.Frame(sidebar, bg=t.bg_sidebar, padx=12, pady=2)
        nav_wrap.pack(fill="x")
        for pid, plabel, icon_name, _desc in self._PAGE_META:
            item = SidebarNavItem(nav_wrap, plabel, icon_name, on_click=lambda p=pid: self._select_page(p), width=196, height=36)
            item.pack(fill="x", pady=2)
            self._nav_items[pid] = item

        sb_foot = tk.Frame(sidebar, bg=t.bg_sidebar, padx=16, pady=16)
        sb_foot.pack(side="bottom", fill="x")
        tk.Frame(sb_foot, bg=t.border, height=1).pack(fill="x", pady=(0, 12))
        tk.Label(sb_foot, text="ACTIVE BACKEND", bg=t.bg_sidebar, fg=t.text_muted, font=FONT_SECTION, anchor="w").pack(fill="x")
        self._sb_provider_lbl = tk.Label(
            sb_foot, text="", bg=t.bg_sidebar, fg=t.text_primary, font=FONT_SMALL_BOLD, anchor="w", wraplength=188, justify="left"
        )
        self._sb_provider_lbl.pack(fill="x", pady=(3, 4))
        self._sb_stats_lbl = tk.Label(sb_foot, text="0 checks · 0 tok", bg=t.bg_sidebar, fg=t.text_secondary, font=(UI_FAMILY, 8), anchor="w")
        self._sb_stats_lbl.pack(fill="x")

        # Right content area
        right = tk.Frame(shell, bg=t.bg_grouped)
        right.pack(side="left", fill="both", expand=True)

        header = tk.Frame(right, bg=t.bg_grouped, padx=28, pady=18)
        header.pack(fill="x")

        hdr_left = tk.Frame(header, bg=t.bg_grouped)
        hdr_left.pack(side="left", fill="x", expand=True)
        self._page_title_lbl = tk.Label(hdr_left, text="Playground", bg=t.bg_grouped, fg=t.text_primary, font=FONT_TITLE_LG, anchor="w")
        self._page_title_lbl.pack(anchor="w")
        self._activity_lbl = tk.Label(hdr_left, text="Ready — type in any app or press Ctrl+Shift+G", bg=t.bg_grouped, fg=t.text_secondary, font=FONT_SMALL, anchor="w")
        self._activity_lbl.pack(anchor="w", pady=(2, 0))

        hdr_right = tk.Frame(header, bg=t.bg_grouped)
        hdr_right.pack(side="right", pady=(4, 0))
        AppleButton(
            hdr_right,
            text="Test Popup",
            command=self._on_test_popup,
            variant="secondary",
            font=(UI_FAMILY, 8, "bold"),
            padx=12,
            height=26,
            radius=7,
            bg_surface=t.bg_grouped,
        ).pack(side="left", padx=(0, 14))

        self._realtime_var = tk.BooleanVar(value=self._cfg.realtime_enabled)
        self._status_lbl = tk.Label(hdr_right, text="Realtime", bg=t.bg_grouped, fg=t.ins_fg, font=FONT_SMALL_BOLD)
        self._status_lbl.pack(side="left", padx=(0, 8))
        self._status_switch = AppleSwitch(hdr_right, variable=self._realtime_var, command=self._quick_save_toggle, bg_surface=t.bg_grouped)
        self._status_switch.pack(side="left")

        tk.Frame(right, bg=t.separator, height=1).pack(fill="x", padx=28)

        self._content = tk.Frame(right, bg=t.bg_grouped, padx=28, pady=18)
        self._content.pack(fill="both", expand=True)

        for pid, *_ in self._PAGE_META:
            frame = tk.Frame(self._content, bg=t.bg_grouped)
            self._pages[pid] = frame

        self._build_playground_page(self._pages["play"])
        build_provider_page(self, self._pages["provider"])
        build_rules_page(self, self._pages["rules"])
        build_behavior_page(self, self._pages["behavior"])
        build_history_page(self, self._pages["history"])

    def _select_page(self, page_id: str) -> None:
        if page_id not in self._pages:
            page_id = "play"
        self._active_page = page_id
        for pid, frame in self._pages.items():
            if pid == page_id:
                frame.pack(fill="both", expand=True)
            else:
                frame.pack_forget()
        for pid, title, _ico, desc in self._PAGE_META:
            if pid == page_id:
                self._page_title_lbl.configure(text=title)
                if pid != "play":
                    self._activity_lbl.configure(text=desc)
        for pid, nav_item in self._nav_items.items():
            nav_item.set_active(pid == page_id)
        if page_id == "history":
            refresh_history_list(self)

    # --- Page 1: Unified Apple Writing Tools Playground ---
    def _build_playground_page(self, tab: tk.Frame) -> None:
        t = get_theme()
        input_card = RoundedCard(tab, bg_surface=t.bg_grouped, fill=t.bg_cell, outline=t.border, radius=14, pad_x=18, pad_y=14)
        input_card.pack(fill="x")

        in_top = tk.Frame(input_card.body, bg=t.bg_cell)
        in_top.pack(fill="x", pady=(0, 8))
        tk.Label(in_top, text="YOUR TEXT", bg=t.bg_cell, fg=t.text_muted, font=FONT_SECTION).pack(side="left")
        self._play_count_lbl = tk.Label(in_top, text="0 words", bg=t.bg_cell, fg=t.text_muted, font=(UI_FAMILY, 8))
        self._play_count_lbl.pack(side="right")

        self._play_input = tk.Text(
            input_card.body,
            height=4,
            wrap="word",
            bg=t.bg_cell,
            fg=t.text_primary,
            insertbackground=t.accent,
            font=FONT_UI_LG,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            spacing1=2,
            spacing2=5,
            spacing3=2,
        )
        self._play_input.pack(fill="x")
        self._play_input.insert("1.0", self._play_draft_text)
        self._play_input.bind("<KeyRelease>", self._update_word_count)
        self._update_word_count()

        divider(input_card.body, bg=t.bg_cell, padx=0)

        in_bar = tk.Frame(input_card.body, bg=t.bg_cell, pady=10)
        in_bar.pack(fill="x")
        self._play_mode = tk.StringVar(value=self._cfg.default_mode)
        AppleSegmentedControl(
            in_bar,
            options=[("fix", "Fix"), ("formal", "Formal"), ("concise", "Concise"), ("academic", "Academic"), ("th_en", "TH→EN")],
            variable=self._play_mode,
            bg_surface=t.bg_cell,
            font=FONT_SMALL_BOLD,
            padx=11,
            height=30,
        ).pack(side="left")

        self._play_btn = AppleButton(
            in_bar,
            text="Check Now",
            command=self._run_playground,
            variant="primary",
            font=FONT_SMALL_BOLD,
            padx=18,
            height=32,
            radius=8,
            bg_surface=t.bg_cell,
        )
        self._play_btn.pack(side="right")

        # Bottom Keycap strip
        hk_bar = tk.Frame(tab, bg=t.bg_grouped, pady=10)
        hk_bar.pack(side="bottom", fill="x")
        for keys, desc in (
            ("Ctrl+Shift+G", "Check"),
            ("Ctrl+Alt+Enter", "Accept"),
            ("Ctrl+Alt+Z", "Undo"),
            ("Ctrl+Alt+G", "Quick-Fix"),
            ("Esc", "Dismiss"),
        ):
            KeycapBadge(hk_bar, keys, bg_surface=t.bg_grouped).pack(side="left", padx=(0, 5))
            tk.Label(hk_bar, text=desc, bg=t.bg_grouped, fg=t.text_muted, font=(UI_FAMILY, 8)).pack(side="left", padx=(0, 14))

        tk.Frame(tab, bg=t.bg_grouped, height=12).pack()

        res_card = RoundedCard(tab, bg_surface=t.bg_grouped, fill=t.bg_cell, outline=t.border, radius=14, pad_x=18, pad_y=12)
        res_card.pack(fill="both", expand=True)

        res_top = tk.Frame(res_card.body, bg=t.bg_cell)
        res_top.pack(fill="x", pady=(0, 8))
        self._play_view_seg = AppleSegmentedControl(
            res_top,
            options=[("diff", "Changes"), ("clean", "Clean Text")],
            on_change=self._set_play_view_mode,
            bg_surface=t.bg_cell,
            font=(UI_FAMILY, 8, "bold"),
            padx=12,
            height=28,
        )
        self._play_view_seg.pack(side="left")

        self._play_copy_btn = AppleButton(
            res_top,
            text="Copy Text",
            command=self._copy_play_corrected,
            variant="secondary",
            font=(UI_FAMILY, 8, "bold"),
            padx=12,
            height=28,
            radius=7,
            bg_surface=t.bg_cell,
            state="disabled",
        )
        self._play_copy_btn.pack(side="right")

        self._play_out = tk.Text(
            res_card.body,
            height=3,
            wrap="word",
            bg=t.bg_cell,
            fg=t.text_primary,
            font=FONT_DIFF,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            spacing1=3,
            spacing2=5,
            spacing3=3,
            state="disabled",
        )
        self._play_out.pack(fill="both", expand=True)
        self._play_out.tag_configure("equal", foreground=t.text_primary)
        self._play_out.tag_configure("clean", foreground=t.text_primary)
        self._play_out.tag_configure("placeholder", foreground=t.text_muted)
        self._play_out.tag_configure("delete", foreground=t.del_fg, background=t.del_bg, overstrike=True)
        self._play_out.tag_configure("insert", foreground=t.ins_fg, background=t.ins_bg, font=FONT_DIFF_BOLD)
        self._play_out.tag_configure("error", foreground=t.err)

        self._play_clean = tk.Text(res_card.body, height=1)

        self._play_refine_row = tk.Frame(res_card.body, bg=t.bg_cell)
        self._play_refine_row.pack(fill="x", pady=(8, 8))
        self._render_play_refine_chips()

        divider(res_card.body, bg=t.bg_cell, padx=0)

        res_foot = tk.Frame(res_card.body, bg=t.bg_cell, pady=8)
        res_foot.pack(fill="x")
        self._play_meta = tk.Label(
            res_foot,
            text="Click Check Now to review your text.",
            bg=t.bg_cell,
            fg=t.text_secondary,
            font=FONT_SMALL,
            anchor="w",
        )
        self._play_meta.pack(side="left", fill="x", expand=True)
        self._play_stats_badge = tk.Label(res_foot, text="", bg=t.bg_cell, fg=t.text_muted, font=(UI_FAMILY, 8), anchor="e")
        self._play_stats_badge.pack(side="right")

        self._render_play_result()

    def _render_play_refine_chips(self) -> None:
        t = get_theme()
        for child in self._play_refine_row.winfo_children():
            child.destroy()
        active = [
            p for p in self._draft_presets
            if str(p.get("label", "")).strip() and str(p.get("instruction", "")).strip()
        ]
        if not active:
            return
        tk.Label(self._play_refine_row, text="Refine", bg=t.bg_cell, fg=t.text_muted, font=(UI_FAMILY, 8, "bold")).pack(
            side="left", padx=(0, 8)
        )
        for preset in active[:6]:
            lbl = str(preset["label"]).strip()
            instr = str(preset["instruction"]).strip()
            AppleButton(
                self._play_refine_row,
                text=lbl,
                command=lambda ins=instr: self._run_playground(custom_instruction=ins),
                variant="chip",
                font=(UI_FAMILY, 8, "bold"),
                padx=11,
                height=24,
                radius=12,
                bg_surface=t.bg_cell,
            ).pack(side="left", padx=(0, 6))

    # --- Rules & Presets Actions ---
    def _render_app_rules(self) -> None:
        t = get_theme()
        if not hasattr(self, "_app_rules_container"):
            return
        for child in self._app_rules_container.winfo_children():
            child.destroy()
        if not self._draft_app_modes:
            tk.Label(
                self._app_rules_container,
                text="No per-app rules yet. Click a Quick Add chip or enter a process name below.",
                bg=t.bg_cell,
                fg=t.text_muted,
                font=FONT_SMALL,
                anchor="w",
            ).pack(fill="x", pady=6)
            return
        for exe, mode_id in list(self._draft_app_modes.items()):
            row = tk.Frame(self._app_rules_container, bg=t.bg_cell, pady=4)
            row.pack(fill="x")
            tk.Label(row, text=exe, bg=t.bg_cell, fg=t.text_primary, font=FONT_SMALL_BOLD, width=22, anchor="w").pack(side="left")
            tk.Label(row, text=mode_id.upper(), bg=t.accent_soft, fg=t.accent_text, font=(UI_FAMILY, 8, "bold"), padx=8, pady=2).pack(side="left")
            AppleButton(
                row,
                text="Remove",
                command=lambda e=exe: self._remove_app_rule(e),
                variant="ghost",
                font=(UI_FAMILY, 8),
                padx=8,
                height=24,
                radius=6,
                bg_surface=t.bg_cell,
            ).pack(side="right")

    def _add_app_rule(self, process_name: str, mode_id: str) -> None:
        t = get_theme()
        exe = (process_name or "").strip()
        mode = (mode_id or "fix").strip().lower()
        if not exe or mode not in VALID_MODES:
            self._rules_status.configure(text="Enter a valid process name (e.g. OUTLOOK.EXE).", fg=t.err)
            return
        # Deduplicate case-insensitively
        for existing in list(self._draft_app_modes.keys()):
            if existing.lower() == exe.lower():
                del self._draft_app_modes[existing]
        self._draft_app_modes[exe] = mode
        if hasattr(self, "_new_rule_app_var"):
            self._new_rule_app_var.set("")
        self._render_app_rules()
        self._rules_status.configure(text=f"Rule staged: {exe} → {mode}. Click Save Rules & Presets.", fg=t.text_secondary)

    def _remove_app_rule(self, exe: str) -> None:
        self._draft_app_modes.pop(exe, None)
        self._render_app_rules()

    def _render_presets(self) -> None:
        t = get_theme()
        if not hasattr(self, "_presets_container"):
            return
        for child in self._presets_container.winfo_children():
            child.destroy()
        if not self._draft_presets:
            tk.Label(
                self._presets_container,
                text="No custom presets. Add one below or click Reset Defaults.",
                bg=t.bg_cell,
                fg=t.text_muted,
                font=FONT_SMALL,
                anchor="w",
            ).pack(fill="x", pady=6)
            return
        for idx, preset in enumerate(self._draft_presets):
            row = tk.Frame(self._presets_container, bg=t.bg_cell, pady=5)
            row.pack(fill="x")
            lbl = str(preset.get("label", ""))
            instr = str(preset.get("instruction", ""))
            show_var = tk.BooleanVar(value=bool(preset.get("show_in_card", True)))
            tk.Label(row, text=lbl, bg=t.bg_cell, fg=t.text_primary, font=FONT_SMALL_BOLD, width=13, anchor="w").pack(side="left")
            short_ins = instr if len(instr) <= 58 else instr[:55] + "..."
            tk.Label(row, text=short_ins, bg=t.bg_cell, fg=t.text_secondary, font=(UI_FAMILY, 8), anchor="w").pack(side="left", fill="x", expand=True)
            AppleButton(
                row,
                text="Delete",
                command=lambda i=idx: self._remove_preset(i),
                variant="ghost",
                font=(UI_FAMILY, 8),
                padx=8,
                height=24,
                radius=6,
                bg_surface=t.bg_cell,
            ).pack(side="right")
            tk.Label(row, text="Card", bg=t.bg_cell, fg=t.text_muted, font=(UI_FAMILY, 8)).pack(side="right", padx=(8, 4))
            AppleSwitch(
                row,
                variable=show_var,
                command=lambda i=idx, v=show_var: self._toggle_preset_card(i, bool(v.get())),
                bg_surface=t.bg_cell,
                width=34,
                height=19,
            ).pack(side="right")

    def _toggle_preset_card(self, idx: int, value: bool) -> None:
        if 0 <= idx < len(self._draft_presets):
            self._draft_presets[idx]["show_in_card"] = value
            self._render_play_refine_chips()

    def _add_preset(self, label: str, instruction: str, show_in_card: bool = True) -> None:
        t = get_theme()
        lbl = (label or "").strip()[:24]
        ins = (instruction or "").strip()
        if not lbl or not ins:
            self._rules_status.configure(text="Provide both a preset label and instruction.", fg=t.err)
            return
        pid = lbl.lower().replace(" ", "_").replace("→", "_")
        self._draft_presets.append({"id": pid, "label": lbl, "instruction": ins, "show_in_card": bool(show_in_card)})
        if hasattr(self, "_new_preset_lbl_var"):
            self._new_preset_lbl_var.set("")
            self._new_preset_instr_var.set("")
        self._render_presets()
        self._render_play_refine_chips()
        self._rules_status.configure(text=f"Preset '{lbl}' added. Click Save Rules & Presets.", fg=t.text_secondary)

    def _remove_preset(self, idx: int) -> None:
        if 0 <= idx < len(self._draft_presets):
            self._draft_presets.pop(idx)
            self._render_presets()
            self._render_play_refine_chips()

    def _reset_default_presets(self) -> None:
        t = get_theme()
        self._draft_presets = [dict(p) for p in DEFAULT_CUSTOM_PRESETS]
        self._render_presets()
        self._render_play_refine_chips()
        self._rules_status.configure(text="Restored default presets. Click Save Rules & Presets.", fg=t.text_secondary)

    # --- Playground Helpers ---
    def _update_word_count(self, _event=None) -> None:
        raw = self._play_input.get("1.0", "end").strip()
        words = len(raw.split()) if raw else 0
        self._play_count_lbl.configure(text="1 word" if words == 1 else f"{words} words")

    def _set_play_view_mode(self, mode: str) -> None:
        self._play_view_mode = mode
        self._render_play_result()

    def _render_play_result(self) -> None:
        self._play_view_seg.set(self._play_view_mode, notify=False)
        self._play_out.configure(state="normal")
        self._play_out.delete("1.0", "end")
        self._play_clean.configure(state="normal")
        self._play_clean.delete("1.0", "end")
        res = self._last_play_result
        if res is None:
            self._play_out.insert("end", "Suggestions and inline edits will appear here.", "placeholder")
            self._play_copy_btn.configure(state="disabled")
        elif res.error:
            self._play_out.insert("end", res.error, "error")
            self._play_copy_btn.configure(state="disabled")
        else:
            if not res.has_issues or self._play_view_mode == "clean":
                self._play_out.insert("end", res.corrected, "clean")
            else:
                insert_diff_spans(self._play_out, res.original, res.corrected)
            self._play_clean.insert("end", res.corrected)
            self._play_copy_btn.configure(state="normal")
        self._play_out.configure(state="disabled")
        self._play_clean.configure(state="disabled")

    # --- History Public API ---
    def add_history_entry(self, result: GrammarResult, process_name: str = "") -> None:
        if result.error or not result.has_issues:
            return
        if self._history_store is None:
            ts = time.strftime("%Y-%m-%d %H:%M:%S")
            self._session_history.insert(
                0,
                HistoryEntry(
                    id=len(self._session_history) + 1,
                    created_at=ts,
                    original=result.original,
                    corrected=result.corrected,
                    summary=result.summary,
                    provider=result.provider,
                    model=result.model,
                    mode=result.mode,
                    process_name=process_name,
                    latency_ms=result.latency_ms,
                    tokens_used=result.tokens_used,
                    custom_instruction=result.custom_instruction,
                    fallback_from=result.fallback_from,
                ),
            )
            del self._session_history[200:]
        if hasattr(self, "_hist_list"):
            refresh_history_list(self)

    def refresh_history(self) -> None:
        if hasattr(self, "_hist_list"):
            refresh_history_list(self)

    # --- Provider / Config Actions ---
    def _on_appearance_selected(self, mode: str) -> None:
        self._cfg.appearance = mode
        self._on_save_config(self._cfg)
        if self._on_appearance_changed is not None:
            self._on_appearance_changed(mode)

    def _quick_save_history_toggle(self) -> None:
        self._cfg.save_history = bool(self._save_hist_var.get())
        self._on_save_config(self._cfg)

    def _detect_models(self) -> None:
        t = get_theme()
        try:
            cfg = self._build_draft_config()
        except ValueError as exc:
            self._conn_status.configure(text=str(exc), fg=t.err)
            return
        provider = cfg.provider
        self._conn_status.configure(text=f"Discovering models for {provider}...", fg=t.warn)

        def _worker() -> None:
            try:
                models = discover_provider_models(cfg, provider)
            except Exception as exc:
                self.win.after(0, lambda e=str(exc): self._conn_status.configure(text=f"Could not fetch models: {e}", fg=get_theme().err))
                return

            def _apply() -> None:
                th = get_theme()
                if not models:
                    hint = " Run: ollama pull qwen2.5:3b" if provider == "ollama" else ""
                    self._conn_status.configure(text=f"Connected, but no chat models were returned.{hint}", fg=th.warn)
                    return
                self._model_combo["values"] = models
                if self._model_var.get().strip() not in models:
                    self._model_var.set(models[0])
                preview = ", ".join(models[:6]) + ("..." if len(models) > 6 else "")
                self._conn_status.configure(text=f"Found {len(models)} model(s): {preview}", fg=th.ins_fg)

            self.win.after(0, _apply)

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
        if hasattr(self, "_appearance_var"):
            self._appearance_var.set(self._cfg.appearance or "system")
        if hasattr(self, "_retry_count_var"):
            self._retry_count_var.set(str(self._cfg.retry_count))
        if hasattr(self, "_backoff_var"):
            self._backoff_var.set(self._cfg.retry_backoff_ms)
        if hasattr(self, "_save_hist_var"):
            self._save_hist_var.set(bool(self._cfg.save_history))
        self.refresh_stats()

    def _populate_provider_fields(self, provider: str) -> None:
        meta = PROVIDER_DEFAULTS.get(provider, {})
        self._provider_docs.configure(text=meta.get("docs", ""))
        self._api_key_var.set(self._cfg.api_keys.get(provider, ""))
        self._model_var.set(self._cfg.get_model(provider))
        self._url_var.set(self._cfg.get_base_url(provider))
        hdrs = self._cfg.get_custom_headers(provider)
        self._headers_var.set(json.dumps(hdrs) if hdrs else "")
        self._detect_models_btn.configure(
            state="disabled" if provider == "languagetool" else "normal",
            text="Detect Ollama" if provider == "ollama" else "Detect Models",
        )
        presets = {
            "gemini": ["gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-2.5-flash"],
            "deepseek": ["deepseek-chat", "deepseek-reasoner"],
            "groq": ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"],
            "openrouter": ["meta-llama/llama-3.3-70b-instruct:free", "google/gemma-3-27b-it:free"],
            "ollama": ["qwen2.5:3b", "llama3.2", "gemma3:4b", "qwen2.5:7b"],
            "languagetool": ["auto"],
            "opencode_go": ["deepseek-v4.1-flash", "hy4-flash"],
            "custom": ["deepseek-chat", "gpt-4o-mini", "deepseek-v4.1-flash", "hy4-flash"],
        }
        self._model_combo["values"] = presets.get(provider, [self._cfg.get_model(provider)])

    def _on_provider_selected(self, _event=None) -> None:
        self._populate_provider_fields(self._selected_provider_id())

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
        raw_hdrs = self._headers_var.get().strip()
        if raw_hdrs:
            try:
                parsed_hdrs = json.loads(raw_hdrs)
            except Exception as exc:
                raise ValueError(f"Custom Headers must be valid JSON: {exc}") from exc
            if not isinstance(parsed_hdrs, dict):
                raise ValueError('Custom Headers must be a JSON object, e.g. {"X-Workspace": "id"}.')
            target.custom_headers[p] = {str(k).strip(): str(v).strip() for k, v in parsed_hdrs.items() if str(k).strip()}
        else:
            target.custom_headers.pop(p, None)

        target.realtime_enabled = bool(self._realtime_var.get())
        target.auto_expand_card = bool(self._auto_expand_var.get())
        target.notification_mode = self._notif_var.get() or "balanced"
        target.smart_debounce = bool(self._smart_deb_var.get())
        target.popup_position = self._pos_var.get()
        target.debounce_ms = int(self._debounce_var.get())
        target.excluded_apps = [x.strip() for x in self._excluded_var.get().split(",") if x.strip()]
        target.protected_terms = [x.strip() for x in self._glossary_var.get().split(",") if x.strip()]
        target.appearance = self._appearance_var.get() or "system"
        target.retry_count = int(self._retry_count_var.get() or 1)
        target.retry_backoff_ms = int(self._backoff_var.get() or 600)
        target.fallback_providers = [pid for pid, var in self._fallback_vars.items() if var.get() and pid != p]
        target.app_modes = dict(self._draft_app_modes)
        target.custom_presets = [dict(pr) for pr in self._draft_presets]
        if hasattr(self, "_save_hist_var"):
            target.save_history = bool(self._save_hist_var.get())
        return target

    def _quick_save_toggle(self) -> None:
        t = get_theme()
        self._cfg.realtime_enabled = bool(self._realtime_var.get())
        self._status_lbl.configure(
            text="Realtime" if self._cfg.realtime_enabled else "Paused",
            fg=t.ins_fg if self._cfg.realtime_enabled else t.text_secondary,
        )
        self._on_save_config(self._cfg)

    def _save_all(self) -> None:
        t = get_theme()
        try:
            cfg = self._build_draft_config(mutate_live=True)
        except ValueError as exc:
            self._conn_status.configure(text=str(exc), fg=t.err)
            return
        self._on_save_config(cfg)
        if self._on_presets_changed is not None:
            self._on_presets_changed(cfg.get_card_presets())
        self._conn_status.configure(text="Settings saved (API keys encrypted with DPAPI).", fg=t.ins_fg)
        self._rules_status.configure(text="Rules & presets saved.", fg=t.ins_fg)
        self._beh_status.configure(text="Behavior settings saved.", fg=t.ins_fg)

    def _handle_startup_toggle(self) -> None:
        t = get_theme()
        ok = self._on_toggle_startup(bool(self._startup_var.get()))
        if ok:
            state = "enabled" if self._startup_var.get() else "disabled"
            self._beh_status.configure(text=f"Windows Startup {state}.", fg=t.ins_fg)
        else:
            self._beh_status.configure(text="Could not update Windows Startup registry.", fg=t.err)

    def _test_connection(self) -> None:
        t = get_theme()
        try:
            cfg = self._build_draft_config()
        except ValueError as exc:
            self._conn_status.configure(text=str(exc), fg=t.err)
            return
        self._conn_status.configure(text="Testing connection...", fg=t.warn)

        def _done(res: GrammarResult) -> None:
            th = get_theme()
            if res.error:
                self._conn_status.configure(text=f"Failed: {res.error}", fg=th.err)
            else:
                fb = f" (fallback from {res.fallback_from})" if res.fallback_from else ""
                self._conn_status.configure(
                    text=f"Connected via {res.provider}{fb} ({res.latency_ms} ms) — Output: {res.corrected}",
                    fg=th.ins_fg,
                )
            self.refresh_stats()

        self._on_test_check("He go to school yesterday.", "fix", cfg, _done)

    def _run_playground(self, custom_instruction: str = "") -> None:
        t = get_theme()
        text = self._play_input.get("1.0", "end").strip()
        if not text:
            return
        try:
            cfg = self._build_draft_config()
        except ValueError as exc:
            self._play_meta.configure(text=f"Invalid settings: {exc}", fg=t.err)
            return
        mode = self._play_mode.get()
        self._play_btn.configure(state="disabled", text="Checking...")
        self._play_meta.configure(text="Applying refinement..." if custom_instruction else "Checking with AI...", fg=t.warn)
        self._play_stats_badge.configure(text="")

        def _done(res: GrammarResult) -> None:
            th = get_theme()
            self._play_btn.configure(state="normal", text="Check Now")
            self._last_play_result = res
            if res.error:
                self._last_play_corrected = ""
                self._play_meta.configure(text="Error during check.", fg=th.err)
                self._play_stats_badge.configure(text=res.provider)
            else:
                self._last_play_corrected = res.corrected
                self._play_view_mode = "clean" if res.mode == "th_en" else "diff"
                self._play_meta.configure(text=res.summary or "Ready.", fg=th.text_secondary)
                cache_str = "cached" if res.cached else f"{res.latency_ms} ms"
                tok_str = f" · {res.tokens_used} tok" if res.tokens_used else ""
                fb_str = f" · fallback from {res.fallback_from}" if res.fallback_from else ""
                self._play_stats_badge.configure(text=f"{res.provider} · {cache_str}{tok_str}{fb_str}")
            self._render_play_result()
            self.refresh_stats()

        if custom_instruction:
            try:
                self._on_test_check(text, mode, cfg, _done, custom_instruction)
            except TypeError:
                self._on_test_check(text, mode, cfg, _done)
        else:
            self._on_test_check(text, mode, cfg, _done)

    def _copy_play_corrected(self) -> None:
        if not self._last_play_corrected:
            return
        set_clipboard_text(self._last_play_corrected)
        self._play_copy_btn.configure(text="Copied")
        self.win.after(1400, lambda: self._play_copy_btn.configure(text="Copy Text"))

    def set_activity(self, text: str) -> None:
        if self._active_page == "play" and hasattr(self, "_activity_lbl"):
            self._activity_lbl.configure(text=text)

    def refresh_stats(self, snooze_mins_left: int = 0) -> None:
        t = get_theme()
        st = self._get_stats()
        self._sb_provider_lbl.configure(text=PROVIDER_DEFAULTS.get(self._cfg.provider, {}).get("label", self._cfg.provider))
        self._sb_stats_lbl.configure(text=f"{st.total_requests} checks · {st.cache_hits} cached · {st.total_tokens} tok")
        if snooze_mins_left > 0:
            self._realtime_var.set(False)
            self._status_lbl.configure(text=f"Snoozed ({snooze_mins_left}m)", fg=t.warn)
        else:
            self._realtime_var.set(self._cfg.realtime_enabled)
            self._status_lbl.configure(
                text="Realtime" if self._cfg.realtime_enabled else "Paused",
                fg=t.ins_fg if self._cfg.realtime_enabled else t.text_secondary,
            )

    def show(self, snooze_mins_left: Optional[int] = None) -> None:
        if snooze_mins_left is not None:
            self.refresh_stats(snooze_mins_left)
        self.is_visible = True
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()

    def hide(self) -> None:
        self.is_visible = False
        self.win.withdraw()
