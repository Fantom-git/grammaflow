"""Settings page builders for AI Provider, Rules & Presets, and Behavior."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Dict, List

from config import (
    PROVIDER_DEFAULTS,
    STARTER_APP_MODES,
    STARTER_PRESET_TEMPLATES,
    VALID_MODES,
)
from security import is_dpapi_available
from ui.theme import (
    FONT_SMALL,
    FONT_SMALL_BOLD,
    FONT_UI,
    FONT_UI_BOLD,
    UI_FAMILY,
    get_theme,
    render_icon,
)
from ui.widgets import (
    AppleButton,
    AppleSegmentedControl,
    AppleSwitch,
    RoundedCard,
    ScrollableFrame,
    divider,
    section_label,
    styled_entry,
)


def build_provider_page(dash, tab: tk.Frame) -> None:
    """AI Provider backend config + DPAPI shield status + Reliability & Fallback chain."""
    t = get_theme()
    scroll = ScrollableFrame(tab, bg=t.bg_grouped)
    scroll.pack(fill="both", expand=True)
    body = scroll.body

    section_label(body, "Backend Configuration", pady=(0, 6))
    card = RoundedCard(body, bg_surface=t.bg_grouped, fill=t.bg_cell, outline=t.border, radius=14, pad_x=18, pad_y=8)
    card.pack(fill="x")

    def _row(label: str) -> tk.Frame:
        f = tk.Frame(card.body, bg=t.bg_cell, pady=10)
        f.pack(fill="x")
        tk.Label(f, text=label, bg=t.bg_cell, fg=t.text_primary, font=FONT_UI_BOLD, width=16, anchor="w").pack(side="left")
        right = tk.Frame(f, bg=t.bg_cell)
        right.pack(side="left", fill="x", expand=True)
        return right

    p_body = _row("Provider")
    dash._provider_var = tk.StringVar(value=dash._cfg.provider)
    provider_labels = [f"{k} — {v['label']}" for k, v in PROVIDER_DEFAULTS.items()]
    dash._provider_combo = ttk.Combobox(p_body, values=provider_labels, state="readonly", style="Apple.TCombobox", font=FONT_UI)
    dash._provider_combo.pack(fill="x")
    dash._provider_combo.bind("<<ComboboxSelected>>", dash._on_provider_selected)

    dash._provider_docs = tk.Label(
        card.body, text="", bg=t.bg_cell, fg=t.accent_text, font=(UI_FAMILY, 8), anchor="w", wraplength=640, justify="left"
    )
    dash._provider_docs.pack(fill="x", pady=(0, 8))

    divider(card.body, bg=t.bg_cell, padx=0)

    k_body = _row("API Key")
    dash._api_key_var = tk.StringVar()
    dash._api_key_entry = styled_entry(k_body, dash._api_key_var, show="•")
    dash._api_key_entry.pack(side="left", fill="x", expand=True, ipady=6)
    dash._show_key_btn = AppleButton(
        k_body, text="Show", command=dash._toggle_show_key, variant="secondary", font=(UI_FAMILY, 8, "bold"), padx=12, height=28, radius=7, bg_surface=t.bg_cell
    )
    dash._show_key_btn.pack(side="left", padx=(10, 0))

    # DPAPI Encryption status row
    sec_row = tk.Frame(card.body, bg=t.bg_cell, pady=4)
    sec_row.pack(fill="x")
    dash._shield_icon = render_icon("shield", t.ins_fg if is_dpapi_available() else t.text_muted, 13)
    tk.Label(sec_row, image=dash._shield_icon, bg=t.bg_cell).pack(side="left", padx=(0, 6))
    sec_txt = (
        "API keys encrypted on disk with Windows DPAPI (current user only)."
        if is_dpapi_available()
        else "DPAPI unavailable on this platform — keys stored in local config."
    )
    tk.Label(sec_row, text=sec_txt, bg=t.bg_cell, fg=t.text_muted, font=(UI_FAMILY, 8), anchor="w").pack(side="left")

    divider(card.body, bg=t.bg_cell, padx=0)

    m_body = _row("Model Name")
    dash._model_var = tk.StringVar()
    dash._model_combo = ttk.Combobox(m_body, textvariable=dash._model_var, style="Apple.TCombobox", font=FONT_UI)
    dash._model_combo.pack(side="left", fill="x", expand=True)
    dash._detect_models_btn = AppleButton(
        m_body, text="Detect Models", command=dash._detect_models, variant="secondary", font=(UI_FAMILY, 8, "bold"), padx=12, height=28, radius=7, bg_surface=t.bg_cell
    )
    dash._detect_models_btn.pack(side="left", padx=(10, 0))

    divider(card.body, bg=t.bg_cell, padx=0)

    u_body = _row("Endpoint URL")
    dash._url_var = tk.StringVar()
    styled_entry(u_body, dash._url_var).pack(fill="x", ipady=6)

    divider(card.body, bg=t.bg_cell, padx=0)

    h_body = _row("Custom Headers")
    dash._headers_var = tk.StringVar()
    styled_entry(h_body, dash._headers_var, font=FONT_SMALL).pack(fill="x", ipady=6)

    section_label(body, "Reliability & Fallback Chain", pady=(14, 6))
    fb_card = RoundedCard(body, bg_surface=t.bg_grouped, fill=t.bg_cell, outline=t.border, radius=14, pad_x=18, pad_y=8)
    fb_card.pack(fill="x")

    r_retry = tk.Frame(fb_card.body, bg=t.bg_cell, pady=8)
    r_retry.pack(fill="x")
    tk.Label(r_retry, text="Retries on 429 / Timeout", bg=t.bg_cell, fg=t.text_primary, font=FONT_UI_BOLD).pack(side="left")
    dash._retry_count_var = tk.StringVar(value=str(dash._cfg.retry_count))
    AppleSegmentedControl(
        r_retry,
        options=[("0", "0"), ("1", "1"), ("2", "2"), ("3", "3")],
        variable=dash._retry_count_var,
        bg_surface=t.bg_cell,
        font=(UI_FAMILY, 8, "bold"),
        padx=10,
        height=26,
    ).pack(side="right")

    divider(fb_card.body, bg=t.bg_cell, padx=0)

    r_back = tk.Frame(fb_card.body, bg=t.bg_cell, pady=8)
    r_back.pack(fill="x")
    tk.Label(r_back, text="Retry Backoff Base (ms)", bg=t.bg_cell, fg=t.text_primary, font=FONT_UI_BOLD).pack(side="left")
    dash._backoff_var = tk.IntVar(value=dash._cfg.retry_backoff_ms)
    tk.Scale(
        r_back,
        from_=200,
        to=2000,
        resolution=100,
        orient="horizontal",
        variable=dash._backoff_var,
        bg=t.bg_cell,
        fg=t.text_secondary,
        troughcolor=t.bg_input,
        activebackground=t.accent,
        highlightthickness=0,
        bd=0,
        length=200,
    ).pack(side="right")

    divider(fb_card.body, bg=t.bg_cell, padx=0)

    tk.Label(
        fb_card.body,
        text="Fallback Providers (tried automatically if primary fails):",
        bg=t.bg_cell,
        fg=t.text_secondary,
        font=FONT_SMALL_BOLD,
        anchor="w",
    ).pack(fill="x", pady=(10, 6))

    dash._fallback_vars: Dict[str, tk.BooleanVar] = {}
    fb_grid = tk.Frame(fb_card.body, bg=t.bg_cell)
    fb_grid.pack(fill="x", pady=(0, 6))
    fb_keys = list(PROVIDER_DEFAULTS.keys())
    for i, pid in enumerate(fb_keys):
        var = tk.BooleanVar(value=pid in (dash._cfg.fallback_providers or []))
        dash._fallback_vars[pid] = var
        cell = tk.Frame(fb_grid, bg=t.bg_cell)
        cell.grid(row=i // 2, column=i % 2, sticky="ew", padx=(0, 14), pady=4)
        fb_grid.columnconfigure(i % 2, weight=1)
        short_lbl = PROVIDER_DEFAULTS[pid]["label"].split(" (", 1)[0]
        AppleSwitch(cell, variable=var, bg_surface=t.bg_cell, width=36, height=20).pack(side="left", padx=(0, 8))
        tk.Label(cell, text=short_lbl, bg=t.bg_cell, fg=t.text_primary, font=FONT_SMALL, anchor="w").pack(side="left")

    tk.Label(
        body,
        text="Base URLs resolve to /v1/chat/completions. Unconfigured API-key fallbacks are skipped automatically.",
        bg=t.bg_grouped,
        fg=t.text_muted,
        font=(UI_FAMILY, 8),
        anchor="w",
        wraplength=680,
        justify="left",
    ).pack(fill="x", pady=(10, 14), padx=(4, 0))

    btn_row = tk.Frame(body, bg=t.bg_grouped)
    btn_row.pack(fill="x", pady=(0, 6))
    AppleButton(
        btn_row, text="Save Changes", command=dash._save_all, variant="primary", font=FONT_UI_BOLD, padx=20, height=34, radius=9, bg_surface=t.bg_grouped
    ).pack(side="left")
    AppleButton(
        btn_row, text="Test Connection", command=dash._test_connection, variant="secondary", font=FONT_UI, padx=18, height=34, radius=9, bg_surface=t.bg_grouped
    ).pack(side="left", padx=(10, 0))

    dash._conn_status = tk.Label(body, text="", bg=t.bg_grouped, fg=t.text_secondary, font=FONT_SMALL, wraplength=680, justify="left", anchor="w")
    dash._conn_status.pack(fill="x", pady=(10, 12), padx=(4, 0))


def build_rules_page(dash, tab: tk.Frame) -> None:
    """Per-App Auto Mode rules and Custom Rewrite Presets studio."""
    t = get_theme()
    scroll = ScrollableFrame(tab, bg=t.bg_grouped)
    scroll.pack(fill="both", expand=True)
    body = scroll.body

    # --- Per-App Auto Mode ---
    section_label(body, "Per-App Auto Mode", pady=(0, 6))
    app_card = RoundedCard(body, bg_surface=t.bg_grouped, fill=t.bg_cell, outline=t.border, radius=14, pad_x=18, pad_y=10)
    app_card.pack(fill="x")

    tk.Label(
        app_card.body,
        text="Automatically choose a writing mode based on the active Windows app process.",
        bg=t.bg_cell,
        fg=t.text_secondary,
        font=(UI_FAMILY, 8),
        anchor="w",
    ).pack(fill="x", pady=(0, 8))

    # Starter chips
    starter_row = tk.Frame(app_card.body, bg=t.bg_cell)
    starter_row.pack(fill="x", pady=(0, 10))
    tk.Label(starter_row, text="Quick Add", bg=t.bg_cell, fg=t.text_muted, font=(UI_FAMILY, 8, "bold")).pack(side="left", padx=(0, 8))
    for exe, mode_id in STARTER_APP_MODES:
        short = exe[:-4] if exe.lower().endswith(".exe") else exe
        AppleButton(
            starter_row,
            text=f"{short} → {mode_id.title()}",
            command=lambda e=exe, m=mode_id: dash._add_app_rule(e, m),
            variant="chip",
            font=(UI_FAMILY, 8, "bold"),
            padx=9,
            height=24,
            radius=12,
            bg_surface=t.bg_cell,
        ).pack(side="left", padx=(0, 6))

    divider(app_card.body, bg=t.bg_cell, padx=0)

    dash._app_rules_container = tk.Frame(app_card.body, bg=t.bg_cell)
    dash._app_rules_container.pack(fill="x", pady=(6, 6))

    divider(app_card.body, bg=t.bg_cell, padx=0)

    add_row = tk.Frame(app_card.body, bg=t.bg_cell, pady=8)
    add_row.pack(fill="x")
    dash._new_rule_app_var = tk.StringVar()
    styled_entry(add_row, dash._new_rule_app_var, font=FONT_SMALL).pack(side="left", fill="x", expand=True, ipady=5)
    dash._new_rule_mode_var = tk.StringVar(value="formal")
    ttk.Combobox(
        add_row,
        textvariable=dash._new_rule_mode_var,
        values=list(VALID_MODES),
        state="readonly",
        style="Apple.TCombobox",
        font=FONT_SMALL,
        width=11,
    ).pack(side="left", padx=(8, 8))
    AppleButton(
        add_row,
        text="Add Rule",
        command=lambda: dash._add_app_rule(dash._new_rule_app_var.get(), dash._new_rule_mode_var.get()),
        variant="secondary",
        font=(UI_FAMILY, 8, "bold"),
        padx=12,
        height=28,
        radius=7,
        bg_surface=t.bg_cell,
    ).pack(side="left")

    # --- Custom Rewrite Presets ---
    section_label(body, "Custom Rewrite Presets", pady=(14, 6))
    preset_card = RoundedCard(body, bg_surface=t.bg_grouped, fill=t.bg_cell, outline=t.border, radius=14, pad_x=18, pad_y=10)
    preset_card.pack(fill="x")

    tk.Label(
        preset_card.body,
        text="Customize Refine chips shown on both the Floating Card and Playground (up to 6 visible on card).",
        bg=t.bg_cell,
        fg=t.text_secondary,
        font=(UI_FAMILY, 8),
        anchor="w",
    ).pack(fill="x", pady=(0, 8))

    tpl_row = tk.Frame(preset_card.body, bg=t.bg_cell)
    tpl_row.pack(fill="x", pady=(0, 10))
    tk.Label(tpl_row, text="Templates", bg=t.bg_cell, fg=t.text_muted, font=(UI_FAMILY, 8, "bold")).pack(side="left", padx=(0, 8))
    for tpl in STARTER_PRESET_TEMPLATES:
        AppleButton(
            tpl_row,
            text=f"+ {tpl['label']}",
            command=lambda p=tpl: dash._add_preset(p["label"], p["instruction"], p.get("show_in_card", True)),
            variant="chip",
            font=(UI_FAMILY, 8, "bold"),
            padx=9,
            height=24,
            radius=12,
            bg_surface=t.bg_cell,
        ).pack(side="left", padx=(0, 6))

    divider(preset_card.body, bg=t.bg_cell, padx=0)

    dash._presets_container = tk.Frame(preset_card.body, bg=t.bg_cell)
    dash._presets_container.pack(fill="x", pady=(6, 6))

    divider(preset_card.body, bg=t.bg_cell, padx=0)

    add_p_row = tk.Frame(preset_card.body, bg=t.bg_cell, pady=8)
    add_p_row.pack(fill="x")
    dash._new_preset_lbl_var = tk.StringVar()
    lbl_entry = styled_entry(add_p_row, dash._new_preset_lbl_var, font=FONT_SMALL)
    lbl_entry.configure(width=14)
    lbl_entry.pack(side="left", ipady=5)
    dash._new_preset_instr_var = tk.StringVar()
    styled_entry(add_p_row, dash._new_preset_instr_var, font=FONT_SMALL).pack(side="left", fill="x", expand=True, padx=(8, 8), ipady=5)
    AppleButton(
        add_p_row,
        text="Add Preset",
        command=lambda: dash._add_preset(dash._new_preset_lbl_var.get(), dash._new_preset_instr_var.get(), True),
        variant="secondary",
        font=(UI_FAMILY, 8, "bold"),
        padx=12,
        height=28,
        radius=7,
        bg_surface=t.bg_cell,
    ).pack(side="left")

    foot = tk.Frame(body, bg=t.bg_grouped)
    foot.pack(fill="x", pady=(14, 12))
    AppleButton(
        foot, text="Save Rules & Presets", command=dash._save_all, variant="primary", font=FONT_UI_BOLD, padx=20, height=34, radius=9, bg_surface=t.bg_grouped
    ).pack(side="left")
    AppleButton(
        foot, text="Reset Defaults", command=dash._reset_default_presets, variant="secondary", font=FONT_SMALL_BOLD, padx=14, height=34, radius=9, bg_surface=t.bg_grouped
    ).pack(side="left", padx=(10, 0))
    dash._rules_status = tk.Label(foot, text="", bg=t.bg_grouped, fg=t.ins_fg, font=FONT_SMALL)
    dash._rules_status.pack(side="left", padx=(12, 0))


def build_behavior_page(dash, tab: tk.Frame) -> None:
    """Appearance selector + Writing Automation + Apps & Glossary + Windows Startup."""
    t = get_theme()
    scroll = ScrollableFrame(tab, bg=t.bg_grouped)
    scroll.pack(fill="both", expand=True)
    body = scroll.body

    section_label(body, "Appearance", pady=(0, 6))
    app_theme_card = RoundedCard(body, bg_surface=t.bg_grouped, fill=t.bg_cell, outline=t.border, radius=14, pad_x=18, pad_y=6)
    app_theme_card.pack(fill="x")

    r_theme = tk.Frame(app_theme_card.body, bg=t.bg_cell, pady=8)
    r_theme.pack(fill="x")
    tk.Label(r_theme, text="Theme", bg=t.bg_cell, fg=t.text_primary, font=FONT_UI_BOLD).pack(side="left")
    dash._appearance_var = tk.StringVar(value=dash._cfg.appearance or "system")
    AppleSegmentedControl(
        r_theme,
        options=[("system", "System"), ("light", "Light"), ("dark", "Dark")],
        variable=dash._appearance_var,
        on_change=dash._on_appearance_selected,
        bg_surface=t.bg_cell,
        font=(UI_FAMILY, 8, "bold"),
        padx=13,
        height=28,
    ).pack(side="right")

    section_label(body, "Writing Automation", pady=(14, 6))
    auto_card = RoundedCard(body, bg_surface=t.bg_grouped, fill=t.bg_cell, outline=t.border, radius=14, pad_x=18, pad_y=6)
    auto_card.pack(fill="x")

    r1 = tk.Frame(auto_card.body, bg=t.bg_cell, pady=10)
    r1.pack(fill="x")
    t1 = tk.Frame(r1, bg=t.bg_cell)
    t1.pack(side="left", fill="x", expand=True)
    tk.Label(t1, text="Auto-open Suggestion Card", bg=t.bg_cell, fg=t.text_primary, font=FONT_UI_BOLD, anchor="w").pack(anchor="w")
    tk.Label(t1, text="Show full diff card when issues are found instead of a compact pill.", bg=t.bg_cell, fg=t.text_secondary, font=(UI_FAMILY, 8), anchor="w").pack(anchor="w")
    dash._auto_expand_var = tk.BooleanVar(value=dash._cfg.auto_expand_card)
    AppleSwitch(r1, variable=dash._auto_expand_var, bg_surface=t.bg_cell).pack(side="right", padx=(10, 0))

    divider(auto_card.body, bg=t.bg_cell, padx=0)

    r2 = tk.Frame(auto_card.body, bg=t.bg_cell, pady=10)
    r2.pack(fill="x")
    t2 = tk.Frame(r2, bg=t.bg_cell)
    t2.pack(side="left", fill="x", expand=True)
    tk.Label(t2, text="Smart Sentence-Aware Debounce", bg=t.bg_cell, fg=t.text_primary, font=FONT_UI_BOLD, anchor="w").pack(anchor="w")
    tk.Label(t2, text="Faster after . ? !, waits longer mid-sentence, skips URLs and emails.", bg=t.bg_cell, fg=t.text_secondary, font=(UI_FAMILY, 8), anchor="w").pack(anchor="w")
    dash._smart_deb_var = tk.BooleanVar(value=dash._cfg.smart_debounce)
    AppleSwitch(r2, variable=dash._smart_deb_var, bg_surface=t.bg_cell).pack(side="right", padx=(10, 0))

    divider(auto_card.body, bg=t.bg_cell, padx=0)

    r3 = tk.Frame(auto_card.body, bg=t.bg_cell, pady=10)
    r3.pack(fill="x")
    tk.Label(r3, text="Quiet Writing Mode", bg=t.bg_cell, fg=t.text_primary, font=FONT_UI_BOLD).pack(side="left")
    dash._notif_var = tk.StringVar(value=dash._cfg.notification_mode)
    AppleSegmentedControl(
        r3,
        options=[("silent", "Silent"), ("balanced", "Balanced"), ("verbose", "Verbose")],
        variable=dash._notif_var,
        bg_surface=t.bg_cell,
        font=(UI_FAMILY, 8, "bold"),
        padx=11,
        height=28,
    ).pack(side="right")

    divider(auto_card.body, bg=t.bg_cell, padx=0)

    r4 = tk.Frame(auto_card.body, bg=t.bg_cell, pady=10)
    r4.pack(fill="x")
    tk.Label(r4, text="Popup Position", bg=t.bg_cell, fg=t.text_primary, font=FONT_UI_BOLD).pack(side="left")
    dash._pos_var = tk.StringVar(value=dash._cfg.popup_position)
    AppleSegmentedControl(
        r4,
        options=[("caret", "Near Caret"), ("bottom_right", "Bottom-Right")],
        variable=dash._pos_var,
        bg_surface=t.bg_cell,
        font=(UI_FAMILY, 8, "bold"),
        padx=11,
        height=28,
    ).pack(side="right")

    divider(auto_card.body, bg=t.bg_cell, padx=0)

    r5 = tk.Frame(auto_card.body, bg=t.bg_cell, pady=8)
    r5.pack(fill="x")
    tk.Label(r5, text="Typing Pause Delay (ms)", bg=t.bg_cell, fg=t.text_primary, font=FONT_UI_BOLD).pack(side="left")
    dash._debounce_var = tk.IntVar(value=dash._cfg.debounce_ms)
    tk.Scale(
        r5,
        from_=500,
        to=3000,
        resolution=100,
        orient="horizontal",
        variable=dash._debounce_var,
        bg=t.bg_cell,
        fg=t.text_secondary,
        troughcolor=t.bg_input,
        activebackground=t.accent,
        highlightthickness=0,
        bd=0,
        length=220,
    ).pack(side="right")

    section_label(body, "Apps & Glossary", pady=(14, 6))
    apps_card = RoundedCard(body, bg_surface=t.bg_grouped, fill=t.bg_cell, outline=t.border, radius=14, pad_x=18, pad_y=6)
    apps_card.pack(fill="x")

    e1 = tk.Frame(apps_card.body, bg=t.bg_cell, pady=10)
    e1.pack(fill="x")
    tk.Label(e1, text="Excluded Apps", bg=t.bg_cell, fg=t.text_primary, font=FONT_UI_BOLD, width=16, anchor="w").pack(side="left")
    dash._excluded_var = tk.StringVar()
    styled_entry(e1, dash._excluded_var, font=FONT_SMALL).pack(side="left", fill="x", expand=True, ipady=5)

    divider(apps_card.body, bg=t.bg_cell, padx=0)

    e2 = tk.Frame(apps_card.body, bg=t.bg_cell, pady=10)
    e2.pack(fill="x")
    tk.Label(e2, text="Protected Terms", bg=t.bg_cell, fg=t.text_primary, font=FONT_UI_BOLD, width=16, anchor="w").pack(side="left")
    dash._glossary_var = tk.StringVar()
    styled_entry(e2, dash._glossary_var, font=FONT_SMALL).pack(side="left", fill="x", expand=True, ipady=5)

    divider(apps_card.body, bg=t.bg_cell, padx=0)

    e3 = tk.Frame(apps_card.body, bg=t.bg_cell, pady=10)
    e3.pack(fill="x")
    tk.Label(e3, text="Launch at Windows Startup", bg=t.bg_cell, fg=t.text_primary, font=FONT_UI_BOLD).pack(side="left")
    dash._startup_var = tk.BooleanVar(value=dash._is_startup_on())
    AppleSwitch(e3, variable=dash._startup_var, command=dash._handle_startup_toggle, bg_surface=t.bg_cell).pack(side="right")

    foot = tk.Frame(body, bg=t.bg_grouped)
    foot.pack(fill="x", pady=(14, 12))
    AppleButton(
        foot, text="Save Behavior Settings", command=dash._save_all, variant="primary", font=FONT_UI_BOLD, padx=20, height=34, radius=9, bg_surface=t.bg_grouped
    ).pack(side="left")
    dash._beh_status = tk.Label(foot, text="", bg=t.bg_grouped, fg=t.ins_fg, font=FONT_SMALL)
    dash._beh_status.pack(side="left", padx=(12, 0))
