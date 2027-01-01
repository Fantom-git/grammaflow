"""Anti-aliased Apple HIG Tkinter primitives and layout helpers."""

from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
from typing import Callable, List, Optional, Tuple

from PIL import ImageTk

from ai_engine import compute_word_diff
from ui.theme import (
    FONT_SECTION,
    FONT_SMALL_BOLD,
    FONT_UI,
    FONT_UI_BOLD,
    UI_FAMILY,
    get_theme,
    render_icon,
    rr_photo,
    switch_photo,
)
from win32_bridge import get_caret_screen_pos, get_work_area


def insert_diff_spans(widget: tk.Text, original: str, corrected: str) -> None:
    spans = compute_word_diff(original, corrected)
    for i, (tag, chunk) in enumerate(spans):
        if tag == "insert" and i > 0 and spans[i - 1][0] == "delete":
            widget.insert("end", " ", "equal")
        widget.insert("end", chunk, tag)


def clamp_geometry(
    x: int,
    y: int,
    w: int,
    h: int,
    hwnd: int = 0,
    pt: Optional[Tuple[int, int]] = None,
) -> Tuple[int, int]:
    left, top, right, bottom = get_work_area(hwnd=hwnd, point=pt)
    cx = max(left + 12, min(x, right - w - 12))
    cy = max(top + 12, min(y, bottom - h - 12))
    return cx, cy


def anchor_position(popup_position: str, target_hwnd: int, width: int, height: int) -> Tuple[int, int]:
    if popup_position == "caret":
        caret = get_caret_screen_pos(target_hwnd)
        if caret is not None:
            return clamp_geometry(caret[0] + 12, caret[1] + 14, width, height, hwnd=target_hwnd, pt=caret)
    left, top, right, bottom = get_work_area(hwnd=target_hwnd)
    return clamp_geometry(right - width - 24, bottom - height - 24, width, height, hwnd=target_hwnd)


class RoundedCard(tk.Canvas):
    """True anti-aliased rounded inset card container with hairline border & subtle sheen."""

    def __init__(
        self,
        parent: tk.Widget,
        bg_surface: Optional[str] = None,
        fill: Optional[str] = None,
        outline: Optional[str] = None,
        radius: int = 13,
        pad_x: int = 0,
        pad_y: int = 0,
        initial_height: int = 40,
    ) -> None:
        t = get_theme()
        bg_s = bg_surface if bg_surface is not None else t.bg_grouped
        c_fill = fill if fill is not None else t.bg_cell
        c_out = outline if outline is not None else t.border
        super().__init__(parent, bg=bg_s, height=initial_height, highlightthickness=0, bd=0)
        self._bg_surface = bg_s
        self._card_fill = c_fill
        self._card_outline = c_out
        self._card_radius = radius
        self._pad_x = pad_x
        self._pad_y = pad_y
        self._cur_req_h = initial_height
        self._bg_photo: Optional[ImageTk.PhotoImage] = None
        self.body = tk.Frame(self, bg=c_fill)
        self._win_id = self.create_window(pad_x, pad_y, anchor="nw", window=self.body)
        self._last_size = (0, 0)
        self.bind("<Configure>", self._on_resize)
        self.body.bind("<Configure>", self._sync_req_height)

    def _sync_req_height(self, _e=None) -> None:
        req_h = self.body.winfo_reqheight() + self._pad_y * 2 + 2
        if req_h > 4 and req_h != self._cur_req_h:
            self._cur_req_h = req_h
            super().configure(height=req_h)

    def _on_resize(self, event) -> None:
        w, h = event.width, event.height
        if w < 10 or h < 10:
            return
        inner_w = max(4, w - self._pad_x * 2 - 2)
        inner_h = max(4, h - self._pad_y * 2 - 2)
        self.coords(self._win_id, self._pad_x + 1, self._pad_y + 1)
        self.itemconfigure(self._win_id, width=inner_w, height=inner_h)
        if (w, h) != self._last_size:
            self._last_size = (w, h)
            self._bg_photo = rr_photo(
                w,
                h,
                self._card_radius,
                self._card_fill,
                outline=self._card_outline,
                outline_w=1,
                bg=self._bg_surface,
                top_highlight=True,
            )
            self.delete("bg")
            self.create_image(0, 0, anchor="nw", image=self._bg_photo, tags="bg")
            self.tag_lower("bg")


class ScrollableFrame(tk.Frame):
    """Fluid vertical scroll container with smooth mousewheel support for settings pages."""

    def __init__(self, parent: tk.Widget, bg: Optional[str] = None) -> None:
        t = get_theme()
        surface = bg if bg is not None else t.bg_grouped
        super().__init__(parent, bg=surface)
        self._canvas = tk.Canvas(self, bg=surface, highlightthickness=0, bd=0)
        self._vscroll = tk.Scrollbar(self, orient="vertical", command=self._canvas.yview)
        self.body = tk.Frame(self._canvas, bg=surface)
        self._win_id = self._canvas.create_window((0, 0), window=self.body, anchor="nw")
        self._canvas.configure(yscrollcommand=self._vscroll.set)

        self._canvas.pack(side="left", fill="both", expand=True)
        self.body.bind("<Configure>", self._sync_scroll)
        self._canvas.bind("<Configure>", self._sync_width)
        self._canvas.bind("<Enter>", self._bind_wheel)
        self._canvas.bind("<Leave>", self._unbind_wheel)

    def _sync_width(self, event) -> None:
        self._canvas.itemconfigure(self._win_id, width=event.width)
        self._update_scrollbar()

    def _sync_scroll(self, _e=None) -> None:
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))
        self._update_scrollbar()

    def _update_scrollbar(self) -> None:
        try:
            body_h = self.body.winfo_reqheight()
            view_h = self._canvas.winfo_height()
            if view_h > 10 and body_h > view_h + 2:
                if not self._vscroll.winfo_ismapped():
                    self._vscroll.pack(side="right", fill="y", padx=(4, 0))
            else:
                if self._vscroll.winfo_ismapped():
                    self._vscroll.pack_forget()
        except Exception:
            pass

    def _on_wheel(self, event) -> None:
        try:
            if self.body.winfo_reqheight() <= self._canvas.winfo_height():
                return
            delta = int(-1 * (event.delta / 120)) if event.delta else 0
            if delta:
                self._canvas.yview_scroll(delta, "units")
        except Exception:
            pass

    def _bind_wheel(self, _e=None) -> None:
        self._canvas.bind_all("<MouseWheel>", self._on_wheel)

    def _unbind_wheel(self, _e=None) -> None:
        self._canvas.unbind_all("<MouseWheel>")


class AppleButton(tk.Canvas):
    """Razor-sharp anti-aliased rounded button with hover, focus & disabled states."""

    def __init__(
        self,
        parent: tk.Widget,
        text: str,
        command: Optional[Callable[[], None]] = None,
        variant: str = "primary",  # primary | secondary | ghost | destructive | chip
        font: Tuple = FONT_SMALL_BOLD,
        padx: int = 14,
        height: int = 30,
        radius: int = 8,
        bg_surface: Optional[str] = None,
        state: str = "normal",
    ) -> None:
        t = get_theme()
        bg_s = bg_surface if bg_surface is not None else t.bg_grouped
        self._btn_text = text
        self._btn_cmd = command
        self._variant = variant
        self._btn_font = font
        self._btn_padx = padx
        self._btn_h = height
        self._btn_r = radius
        self._bg_surface = bg_s
        self._btn_state = state
        self._hover = False
        self._focused = False
        self._fnt = tkfont.Font(font=font)
        self._photo: Optional[ImageTk.PhotoImage] = None

        super().__init__(
            parent,
            width=self._compute_w(),
            height=height,
            bg=bg_s,
            highlightthickness=0,
            bd=0,
            takefocus=1,
            cursor="hand2" if state == "normal" else "arrow",
        )
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<Button-1>", self._on_click)
        self.bind("<FocusIn>", lambda _e: self._set_focus(True))
        self.bind("<FocusOut>", lambda _e: self._set_focus(False))
        self.bind("<Return>", self._on_click)
        self.bind("<space>", self._on_click)
        self._draw()

    def _compute_w(self) -> int:
        return max(44, self._fnt.measure(self._btn_text) + self._btn_padx * 2 + 2)

    def _set_hover(self, hovering: bool) -> None:
        self._hover = hovering
        self._draw()

    def _set_focus(self, focused: bool) -> None:
        self._focused = focused
        self._draw()

    def _palette(self) -> Tuple[str, str, str]:
        t = get_theme()
        disabled = self._btn_state == "disabled"
        if self._variant == "primary":
            fill = t.accent_hover if (self._hover and not disabled) else t.accent_fill
            fg = t.text_on_accent
            outline = t.accent if self._focused else ""
        elif self._variant == "destructive":
            fill = t.err_fill if not disabled else t.btn_sec_bg
            fg = t.text_on_accent if not disabled else t.text_muted
            outline = t.err if self._focused else ""
        elif self._variant == "ghost":
            fill = t.btn_ghost_hover if (self._hover and not disabled) else self._bg_surface
            fg = t.text_primary if (self._hover and not disabled) else t.text_secondary
            outline = t.accent if self._focused else ""
        elif self._variant == "chip":
            fill = t.accent_soft if (self._hover and not disabled) else t.bg_cell_alt
            fg = t.accent_text if (self._hover and not disabled) else t.text_secondary
            outline = t.accent if self._hover and not disabled else t.border
        else:
            fill = t.btn_sec_hover if (self._hover and not disabled) else t.btn_sec_bg
            fg = t.text_primary
            outline = t.accent if self._focused else t.border_strong
        if disabled:
            fill = (
                t.btn_disabled_primary
                if self._variant == "primary"
                else (self._bg_surface if self._variant == "ghost" else t.btn_sec_bg)
            )
            fg = t.text_muted
            outline = ""
        return fill, fg, outline

    def _draw(self) -> None:
        self.delete("all")
        w = max(self._compute_w(), int(float(self.cget("width") or 44)))
        h = self._btn_h
        fill, fg, outline = self._palette()
        if self._variant != "ghost" or self._hover or self._focused:
            self._photo = rr_photo(
                w,
                h,
                self._btn_r,
                fill,
                outline=outline,
                outline_w=2 if self._focused else 1,
                bg=self._bg_surface,
            )
            self.create_image(0, 0, anchor="nw", image=self._photo)
        self.create_text(w / 2, h / 2, text=self._btn_text, fill=fg, font=self._btn_font)

    def _on_click(self, _e=None) -> None:
        if self._btn_state == "disabled" or self._btn_cmd is None:
            return
        self._btn_cmd()

    def configure(self, cnf=None, **kw):  # type: ignore[override]
        changed = False
        if "text" in kw:
            self._btn_text = str(kw.pop("text"))
            kw["width"] = self._compute_w()
            changed = True
        if "state" in kw:
            self._btn_state = str(kw.pop("state"))
            kw["cursor"] = "hand2" if self._btn_state == "normal" else "arrow"
            changed = True
        if "bg_surface" in kw:
            self._bg_surface = str(kw.pop("bg_surface"))
            kw["bg"] = self._bg_surface
            changed = True
        if kw or cnf:
            super().configure(cnf or {}, **kw)
        if changed:
            self._draw()

    config = configure

    def cget(self, key: str):  # type: ignore[override]
        if key == "state":
            return self._btn_state
        if key == "text":
            return self._btn_text
        return super().cget(key)


class AppleSwitch(tk.Canvas):
    """Anti-aliased iOS/macOS pill switch with shadowed circular thumb."""

    def __init__(
        self,
        parent: tk.Widget,
        variable: tk.BooleanVar,
        command: Optional[Callable[[], None]] = None,
        bg_surface: Optional[str] = None,
        width: int = 42,
        height: int = 24,
    ) -> None:
        t = get_theme()
        bg_s = bg_surface if bg_surface is not None else t.bg_cell
        self._var = variable
        self._sw_cmd = command
        self._sw_w = width
        self._sw_h = height
        self._focused = False
        self._photo: Optional[ImageTk.PhotoImage] = None
        super().__init__(
            parent, width=width, height=height, bg=bg_s, highlightthickness=0, bd=0, takefocus=1, cursor="hand2"
        )
        self.bind("<Button-1>", self._toggle)
        self.bind("<space>", self._toggle)
        self.bind("<Return>", self._toggle)
        self.bind("<FocusIn>", lambda _e: self._set_focus(True))
        self.bind("<FocusOut>", lambda _e: self._set_focus(False))
        self._trace_id = self._var.trace_add("write", lambda *_: self._safe_draw())
        self.bind("<Destroy>", self._on_destroy)
        self._draw()

    def _on_destroy(self, _e=None) -> None:
        try:
            self._var.trace_remove("write", self._trace_id)
        except Exception:
            pass

    def _safe_draw(self) -> None:
        try:
            if self.winfo_exists():
                self._draw()
        except Exception:
            pass

    def _set_focus(self, focused: bool) -> None:
        self._focused = focused
        self._draw()

    def _toggle(self, _e=None) -> None:
        self._var.set(not self._var.get())
        if self._sw_cmd:
            self._sw_cmd()

    def _draw(self) -> None:
        self.delete("all")
        self._photo = switch_photo(self._sw_w, self._sw_h, bool(self._var.get()), self._focused)
        self.create_image(0, 0, anchor="nw", image=self._photo)


class AppleSegmentedControl(tk.Canvas):
    """Anti-aliased macOS NSSegmentedControl with smooth rounded track & lifted thumb."""

    def __init__(
        self,
        parent: tk.Widget,
        options: List[Tuple[str, str]],
        variable: Optional[tk.StringVar] = None,
        on_change: Optional[Callable[[str], None]] = None,
        bg_surface: Optional[str] = None,
        font: Tuple = FONT_SMALL_BOLD,
        padx: int = 12,
        height: int = 30,
    ) -> None:
        t = get_theme()
        bg_s = bg_surface if bg_surface is not None else t.bg_cell
        self._choices = options
        self._var = variable
        self._on_change = on_change
        self._value = variable.get() if variable else (options[0][0] if options else "")
        self._bg_surface = bg_s
        self._seg_font = font
        self._seg_padx = padx
        self._seg_h = height
        self._fnt = tkfont.Font(font=font)
        self._track_photo: Optional[ImageTk.PhotoImage] = None
        self._thumb_photo: Optional[ImageTk.PhotoImage] = None
        self._hover_idx = -1

        self._pad = 3
        self._spans: List[Tuple[int, int, str, str]] = []
        x = self._pad
        for opt_id, opt_lbl in options:
            w = max(46, self._fnt.measure(opt_lbl) + padx * 2)
            self._spans.append((x, x + w, opt_id, opt_lbl))
            x += w
        total_w = x + self._pad

        super().__init__(
            parent, width=total_w, height=height, bg=bg_s, highlightthickness=0, bd=0, cursor="hand2"
        )
        self._total_w = total_w
        self.bind("<Button-1>", self._on_click)
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", self._on_leave)
        self._trace_id: Optional[str] = None
        if self._var is not None:
            self._trace_id = self._var.trace_add("write", lambda *_: self._safe_sync())
        self.bind("<Destroy>", self._on_destroy)
        self._draw()

    def _on_destroy(self, _e=None) -> None:
        if self._var is not None and self._trace_id is not None:
            try:
                self._var.trace_remove("write", self._trace_id)
            except Exception:
                pass

    def _safe_sync(self) -> None:
        try:
            if self.winfo_exists() and self._var is not None:
                self.set(self._var.get(), notify=False)
        except Exception:
            pass

    def _hit(self, px: int) -> int:
        for i, (x0, x1, _oid, _lbl) in enumerate(self._spans):
            if x0 <= px <= x1:
                return i
        return -1

    def _on_motion(self, event) -> None:
        idx = self._hit(event.x)
        if idx != self._hover_idx:
            self._hover_idx = idx
            self._draw()

    def _on_leave(self, _e=None) -> None:
        if self._hover_idx != -1:
            self._hover_idx = -1
            self._draw()

    def _on_click(self, event) -> None:
        idx = self._hit(event.x)
        if idx < 0:
            return
        val = self._spans[idx][2]
        if self._var is not None:
            self._var.set(val)
        else:
            self._value = val
            self._draw()
        if self._on_change:
            self._on_change(val)

    def set(self, value: str, notify: bool = False) -> None:
        self._value = value
        self._draw()
        if notify and self._on_change:
            self._on_change(value)

    def _draw(self) -> None:
        t = get_theme()
        self.delete("all")
        h = self._seg_h
        self._track_photo = rr_photo(
            self._total_w, h, 9, t.segment_track, outline=t.border, outline_w=1, bg=self._bg_surface
        )
        self.create_image(0, 0, anchor="nw", image=self._track_photo)

        for i, (x0, x1, oid, lbl) in enumerate(self._spans):
            active = oid == self._value
            if active:
                tw = x1 - x0
                th = h - self._pad * 2
                self._thumb_photo = rr_photo(
                    tw,
                    th,
                    7,
                    t.segment_selected,
                    outline=t.segment_border,
                    outline_w=1,
                    bg=t.segment_track,
                    top_highlight=True,
                )
                self.create_image(x0, self._pad, anchor="nw", image=self._thumb_photo)
                fg = t.text_primary
            else:
                fg = t.text_primary if i == self._hover_idx else t.text_secondary
            self.create_text((x0 + x1) / 2, h / 2, text=lbl, fill=fg, font=self._seg_font)


class SidebarNavItem(tk.Canvas):
    """macOS System Settings rounded inset navigation pill."""

    def __init__(
        self,
        parent: tk.Widget,
        label: str,
        icon_name: str,
        on_click: Callable[[], None],
        width: int = 196,
        height: int = 36,
    ) -> None:
        t = get_theme()
        super().__init__(parent, width=width, height=height, bg=t.bg_sidebar, highlightthickness=0, bd=0, cursor="hand2")
        self._nav_label = label
        self._icon_name = icon_name
        self._nav_cmd = on_click
        self._nav_w = width
        self._nav_h = height
        self._active = False
        self._hover = False
        self._bg_photo: Optional[ImageTk.PhotoImage] = None
        self._ico_photo: Optional[ImageTk.PhotoImage] = None
        self.bind("<Button-1>", lambda _e: self._nav_cmd())
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self._draw()

    def _set_hover(self, hovering: bool) -> None:
        self._hover = hovering
        self._draw()

    def set_active(self, active: bool) -> None:
        self._active = active
        self._draw()

    def _draw(self) -> None:
        t = get_theme()
        self.delete("all")
        if self._active:
            self._bg_photo = rr_photo(self._nav_w, self._nav_h, 8, t.accent_fill, bg=t.bg_sidebar)
            self.create_image(0, 0, anchor="nw", image=self._bg_photo)
            fg = t.text_on_accent
            ico_color = t.text_on_accent
            fnt = FONT_UI_BOLD
        elif self._hover:
            self._bg_photo = rr_photo(self._nav_w, self._nav_h, 8, t.sidebar_hover, bg=t.bg_sidebar)
            self.create_image(0, 0, anchor="nw", image=self._bg_photo)
            fg = t.text_primary
            ico_color = t.text_primary
            fnt = FONT_UI
        else:
            fg = t.text_primary
            ico_color = t.text_secondary
            fnt = FONT_UI
        self._ico_photo = render_icon(self._icon_name, ico_color, 15)
        self.create_image(12, self._nav_h / 2, anchor="w", image=self._ico_photo)
        self.create_text(36, self._nav_h / 2, anchor="w", text=self._nav_label, fill=fg, font=fnt)


class KeycapBadge(tk.Canvas):
    """Quiet rounded keyboard shortcut keycap badge."""

    def __init__(self, parent: tk.Widget, keys: str, bg_surface: Optional[str] = None) -> None:
        t = get_theme()
        bg_s = bg_surface if bg_surface is not None else t.bg_grouped
        fnt = tkfont.Font(font=(UI_FAMILY, 8, "bold"))
        w = max(24, fnt.measure(keys) + 12)
        h = 20
        super().__init__(parent, width=w, height=h, bg=bg_s, highlightthickness=0, bd=0)
        self._photo = rr_photo(w, h, 5, t.keycap_bg, outline=t.keycap_border, outline_w=1, bg=bg_s)
        self.create_image(0, 0, anchor="nw", image=self._photo)
        self.create_text(w / 2, h / 2, text=keys, fill=t.text_secondary, font=(UI_FAMILY, 8, "bold"))


def section_label(parent: tk.Widget, text: str, bg: Optional[str] = None, pady=(12, 5)) -> tk.Label:
    t = get_theme()
    lbl = tk.Label(parent, text=text.upper(), bg=bg or t.bg_grouped, fg=t.text_muted, font=FONT_SECTION, anchor="w")
    lbl.pack(fill="x", pady=pady, padx=(4, 0))
    return lbl


def divider(parent: tk.Widget, bg: Optional[str] = None, padx: int = 16) -> None:
    t = get_theme()
    wrap = tk.Frame(parent, bg=bg or t.bg_cell, padx=padx)
    wrap.pack(fill="x")
    tk.Frame(wrap, bg=t.separator, height=1).pack(fill="x")


def styled_entry(parent: tk.Widget, textvariable: tk.StringVar, show: str = "", font: Tuple = FONT_UI) -> tk.Entry:
    t = get_theme()
    return tk.Entry(
        parent,
        textvariable=textvariable,
        show=show,
        bg=t.bg_input,
        fg=t.text_primary,
        insertbackground=t.text_primary,
        font=font,
        relief="flat",
        borderwidth=0,
        highlightthickness=1,
        highlightbackground=t.border_strong,
        highlightcolor=t.accent,
    )
