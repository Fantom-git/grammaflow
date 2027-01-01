"""Persistent SQLite correction history view with live search, preview & export."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import List, Optional

from config import VALID_MODES
from history_store import HistoryEntry
from ui.theme import (
    FONT_DIFF,
    FONT_DIFF_BOLD,
    FONT_SMALL,
    FONT_SMALL_BOLD,
    UI_FAMILY,
    get_theme,
    render_icon,
)
from ui.widgets import (
    AppleButton,
    AppleSegmentedControl,
    AppleSwitch,
    RoundedCard,
    insert_diff_spans,
    styled_entry,
)
from win32_bridge import set_clipboard_text


def build_history_page(dash, tab: tk.Frame) -> None:
    """Build searchable History view with detail diff preview and export actions."""
    t = get_theme()
    dash._hist_entries: List[HistoryEntry] = []
    dash._hist_search_job: Optional[str] = None
    dash._hist_view_mode = "diff"

    # Toolbar: Search + Mode filter
    toolbar = tk.Frame(tab, bg=t.bg_grouped)
    toolbar.pack(fill="x", pady=(0, 10))

    search_card = RoundedCard(toolbar, bg_surface=t.bg_grouped, fill=t.bg_cell, outline=t.border, radius=10, pad_x=10, pad_y=4)
    search_card.pack(side="left", fill="x", expand=True)
    dash._hist_search_icon = render_icon("search", t.text_muted, 14)
    tk.Label(search_card.body, image=dash._hist_search_icon, bg=t.bg_cell).pack(side="left", padx=(0, 6))
    dash._hist_query_var = tk.StringVar()
    s_entry = tk.Entry(
        search_card.body,
        textvariable=dash._hist_query_var,
        bg=t.bg_cell,
        fg=t.text_primary,
        insertbackground=t.text_primary,
        font=FONT_SMALL,
        relief="flat",
        borderwidth=0,
        highlightthickness=0,
    )
    s_entry.pack(side="left", fill="x", expand=True, ipady=4)
    s_entry.bind("<KeyRelease>", lambda _e: schedule_history_search(dash))

    AppleButton(
        search_card.body,
        text="Clear",
        command=lambda: _clear_search(dash),
        variant="ghost",
        font=(UI_FAMILY, 8),
        padx=8,
        height=24,
        radius=6,
        bg_surface=t.bg_cell,
    ).pack(side="right")

    dash._hist_mode_var = tk.StringVar(value="all")
    mode_combo = ttk.Combobox(
        toolbar,
        textvariable=dash._hist_mode_var,
        values=["all", *VALID_MODES],
        state="readonly",
        style="Apple.TCombobox",
        font=FONT_SMALL,
        width=10,
    )
    mode_combo.pack(side="left", padx=(10, 0))
    mode_combo.bind("<<ComboboxSelected>>", lambda _e: refresh_history_list(dash))

    # Footer controls (packed bottom first so they never clip)
    foot = tk.Frame(tab, bg=t.bg_grouped, pady=8)
    foot.pack(side="bottom", fill="x")

    dash._save_hist_var = tk.BooleanVar(value=bool(dash._cfg.save_history))
    AppleSwitch(
        foot,
        variable=dash._save_hist_var,
        command=dash._quick_save_history_toggle,
        bg_surface=t.bg_grouped,
        width=36,
        height=20,
    ).pack(side="left", padx=(0, 8))
    tk.Label(foot, text="Save History", bg=t.bg_grouped, fg=t.text_secondary, font=FONT_SMALL_BOLD).pack(side="left")

    AppleButton(
        foot,
        text="Clear All",
        command=lambda: _clear_all_history(dash),
        variant="destructive",
        font=(UI_FAMILY, 8, "bold"),
        padx=12,
        height=28,
        radius=7,
        bg_surface=t.bg_grouped,
    ).pack(side="right")
    AppleButton(
        foot,
        text="Export CSV",
        command=lambda: _export_history(dash, "csv"),
        variant="secondary",
        font=(UI_FAMILY, 8, "bold"),
        padx=11,
        height=28,
        radius=7,
        bg_surface=t.bg_grouped,
    ).pack(side="right", padx=(0, 8))
    AppleButton(
        foot,
        text="Export JSON",
        command=lambda: _export_history(dash, "json"),
        variant="secondary",
        font=(UI_FAMILY, 8, "bold"),
        padx=11,
        height=28,
        radius=7,
        bg_surface=t.bg_grouped,
    ).pack(side="right", padx=(0, 8))

    dash._hist_status = tk.Label(tab, text="", bg=t.bg_grouped, fg=t.text_secondary, font=FONT_SMALL, anchor="w")
    dash._hist_status.pack(side="bottom", fill="x", padx=(4, 0), pady=(4, 0))

    # Detail preview card
    preview_card = RoundedCard(tab, bg_surface=t.bg_grouped, fill=t.bg_cell, outline=t.border, radius=14, pad_x=14, pad_y=10)
    preview_card.pack(side="bottom", fill="x", pady=(10, 0))

    pv_top = tk.Frame(preview_card.body, bg=t.bg_cell)
    pv_top.pack(fill="x", pady=(0, 6))
    dash._hist_pv_seg = AppleSegmentedControl(
        pv_top,
        options=[("diff", "Changes"), ("clean", "Clean")],
        on_change=lambda m: _set_preview_mode(dash, m),
        bg_surface=t.bg_cell,
        font=(UI_FAMILY, 8, "bold"),
        padx=10,
        height=24,
    )
    dash._hist_pv_seg.pack(side="left")

    AppleButton(
        pv_top,
        text="Delete",
        command=lambda: _delete_selected(dash),
        variant="ghost",
        font=(UI_FAMILY, 8, "bold"),
        padx=10,
        height=24,
        radius=6,
        bg_surface=t.bg_cell,
    ).pack(side="right")
    AppleButton(
        pv_top,
        text="Add to Glossary",
        command=lambda: _promote_glossary(dash),
        variant="secondary",
        font=(UI_FAMILY, 8, "bold"),
        padx=10,
        height=24,
        radius=6,
        bg_surface=t.bg_cell,
    ).pack(side="right", padx=(0, 6))
    AppleButton(
        pv_top,
        text="Copy Corrected",
        command=lambda: copy_selected_history(dash),
        variant="secondary",
        font=(UI_FAMILY, 8, "bold"),
        padx=10,
        height=24,
        radius=6,
        bg_surface=t.bg_cell,
    ).pack(side="right", padx=(0, 6))

    dash._hist_preview = tk.Text(
        preview_card.body,
        height=4,
        wrap="word",
        bg=t.bg_input,
        fg=t.text_primary,
        font=FONT_DIFF,
        relief="flat",
        borderwidth=0,
        highlightthickness=0,
        padx=10,
        pady=6,
        state="disabled",
    )
    dash._hist_preview.pack(fill="x")
    dash._hist_preview.tag_configure("equal", foreground=t.text_primary)
    dash._hist_preview.tag_configure("placeholder", foreground=t.text_muted)
    dash._hist_preview.tag_configure("delete", foreground=t.del_fg, background=t.del_bg, overstrike=True)
    dash._hist_preview.tag_configure("insert", foreground=t.ins_fg, background=t.ins_bg, font=FONT_DIFF_BOLD)

    # Entry list
    list_card = RoundedCard(tab, bg_surface=t.bg_grouped, fill=t.bg_cell, outline=t.border, radius=14, pad_x=12, pad_y=10)
    list_card.pack(fill="both", expand=True)
    dash._hist_list = tk.Listbox(
        list_card.body,
        bg=t.bg_cell,
        fg=t.text_primary,
        selectbackground=t.accent_soft,
        selectforeground=t.accent_text,
        font=FONT_SMALL,
        relief="flat",
        borderwidth=0,
        highlightthickness=0,
        activestyle="none",
    )
    dash._hist_list.pack(fill="both", expand=True)
    dash._hist_list.bind("<<ListboxSelect>>", lambda _e: _render_selected_preview(dash))
    dash._hist_list.bind("<Double-Button-1>", lambda _e: copy_selected_history(dash))

    refresh_history_list(dash)


def schedule_history_search(dash) -> None:
    if dash._hist_search_job is not None:
        try:
            dash.win.after_cancel(dash._hist_search_job)
        except Exception:
            pass
    dash._hist_search_job = dash.win.after(150, lambda: refresh_history_list(dash))


def _clear_search(dash) -> None:
    dash._hist_query_var.set("")
    dash._hist_mode_var.set("all")
    refresh_history_list(dash)


def _set_preview_mode(dash, mode: str) -> None:
    dash._hist_view_mode = mode
    _render_selected_preview(dash)


def refresh_history_list(dash) -> None:
    t = get_theme()
    dash._hist_search_job = None
    query = dash._hist_query_var.get().strip() if hasattr(dash, "_hist_query_var") else ""
    mode = dash._hist_mode_var.get().strip() if hasattr(dash, "_hist_mode_var") else "all"

    if dash._history_store is not None:
        entries = dash._history_store.search(query=query, mode=mode, limit=250)
    else:
        entries = list(dash._session_history)
        if query:
            q_low = query.lower()
            entries = [
                e for e in entries
                if q_low in e.original.lower() or q_low in e.corrected.lower() or q_low in e.process_name.lower()
            ]
        if mode and mode != "all":
            entries = [e for e in entries if e.mode.lower() == mode.lower()]

    dash._hist_entries = entries
    dash._hist_list.delete(0, "end")
    for e in entries:
        ts = e.created_at[5:16] if len(e.created_at) >= 16 else e.created_at
        app = f"  {e.process_name}" if e.process_name else ""
        short_orig = e.original.replace("\n", " ")[:40]
        short_corr = e.corrected.replace("\n", " ")[:48]
        dash._hist_list.insert("end", f"[{ts}]  ({e.mode}){app}   {short_orig}  →  {short_corr}")

    if entries:
        dash._hist_list.selection_set(0)
        dash._hist_status.configure(text=f"{len(entries)} entry(s). Double-click a row to copy.", fg=t.text_secondary)
    else:
        msg = "No matching history entries." if (query or (mode and mode != "all")) else "No corrections recorded yet."
        dash._hist_status.configure(text=msg, fg=t.text_secondary)
    _render_selected_preview(dash)


def _selected_entry(dash) -> Optional[HistoryEntry]:
    sel = dash._hist_list.curselection()
    if not sel:
        return None
    idx = sel[0]
    if 0 <= idx < len(dash._hist_entries):
        return dash._hist_entries[idx]
    return None


def _render_selected_preview(dash) -> None:
    entry = _selected_entry(dash)
    dash._hist_pv_seg.set(dash._hist_view_mode, notify=False)
    dash._hist_preview.configure(state="normal")
    dash._hist_preview.delete("1.0", "end")
    if entry is None:
        dash._hist_preview.insert("end", "Select a history entry to inspect its diff or clean text.", "placeholder")
    elif dash._hist_view_mode == "clean":
        dash._hist_preview.insert("end", entry.corrected, "equal")
    else:
        insert_diff_spans(dash._hist_preview, entry.original, entry.corrected)
    dash._hist_preview.configure(state="disabled")


def copy_selected_history(dash) -> None:
    t = get_theme()
    entry = _selected_entry(dash)
    if entry is None:
        return
    set_clipboard_text(entry.corrected)
    dash._hist_status.configure(text="Copied corrected text to clipboard.", fg=t.ins_fg)


def _delete_selected(dash) -> None:
    t = get_theme()
    entry = _selected_entry(dash)
    if entry is None:
        return
    if dash._history_store is not None:
        dash._history_store.delete(entry.id)
    else:
        dash._session_history = [e for e in dash._session_history if e.id != entry.id]
    refresh_history_list(dash)
    dash._hist_status.configure(text="Deleted entry.", fg=t.text_secondary)


def _clear_all_history(dash) -> None:
    t = get_theme()
    if not dash._hist_entries and (dash._history_store is None or dash._history_store.count() == 0):
        return
    confirmed = messagebox.askyesno(
        "Clear History",
        "Permanently delete all saved correction history?",
        parent=dash.win,
    )
    if not confirmed:
        return
    if dash._history_store is not None:
        dash._history_store.clear()
    dash._session_history.clear()
    refresh_history_list(dash)
    dash._hist_status.configure(text="Cleared all history.", fg=t.text_secondary)


def _promote_glossary(dash) -> None:
    t = get_theme()
    entry = _selected_entry(dash)
    initial = ""
    if entry is not None:
        words = [w.strip(".,;:!?()[]{}\"'") for w in entry.original.split()]
        initial = next((w for w in words if any(ch.isupper() for ch in w[1:]) or any(ch.isdigit() for ch in w)), "")
    term = simpledialog.askstring(
        "Add Protected Term",
        "Enter the exact word or term to protect from future rewrites:",
        initialvalue=initial,
        parent=dash.win,
    )
    if not term or not term.strip():
        return
    clean = term.strip()
    existing = {x.lower() for x in (dash._cfg.protected_terms or [])}
    if clean.lower() not in existing:
        dash._cfg.protected_terms.append(clean)
        if hasattr(dash, "_glossary_var"):
            dash._glossary_var.set(", ".join(dash._cfg.protected_terms))
        dash._on_save_config(dash._cfg)
        dash._hist_status.configure(text=f"Added '{clean}' to protected glossary.", fg=t.ins_fg)
    else:
        dash._hist_status.configure(text=f"'{clean}' is already in protected glossary.", fg=t.text_secondary)


def _export_history(dash, fmt: str) -> None:
    t = get_theme()
    if dash._history_store is None:
        dash._hist_status.configure(text="History store unavailable.", fg=t.err)
        return
    ext = f".{fmt}"
    path_str = filedialog.asksaveasfilename(
        parent=dash.win,
        title=f"Export History ({fmt.upper()})",
        defaultextension=ext,
        filetypes=[(f"{fmt.upper()} files", f"*{ext}"), ("All files", "*.*")],
    )
    if not path_str:
        return
    path = Path(path_str)
    try:
        count = (
            dash._history_store.export_json(path, dash._hist_entries)
            if fmt == "json"
            else dash._history_store.export_csv(path, dash._hist_entries)
        )
        dash._hist_status.configure(text=f"Exported {count} entry(s) to {path.name}.", fg=t.ins_fg)
    except Exception as exc:
        dash._hist_status.configure(text=f"Export failed: {exc}", fg=t.err)
