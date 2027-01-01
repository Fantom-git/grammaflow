"""Apple HIG-inspired desktop UI for GrammaFlow (Tkinter + 4x supersampled Pillow)."""

from __future__ import annotations

import copy
import json
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from collections import OrderedDict
from tkinter import ttk
from typing import Callable, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFilter, ImageTk

from ai_engine import GrammarResult, UsageStats, compute_word_diff, discover_provider_models
from config import APP_NAME, APP_VERSION, PROVIDER_DEFAULTS, AppConfig
from make_icon import render_brand_icon
from win32_bridge import (
    TypingSnapshot,
    get_caret_screen_pos,
    get_work_area,
    make_window_noactivate,
    set_clipboard_text,
)


def _detect_windows_dark_mode() -> bool:
    """Follow OS appearance preference (defaults to Dark when unavailable)."""
    if sys.platform != "win32":
        return True
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(value) == 0
    except Exception:
        return True


IS_DARK = _detect_windows_dark_mode()


def _theme(light: str, dark: str) -> str:
    return dark if IS_DARK else light


# --- Refined Apple Graphite / Light Semantic Palette (WCAG >= 4.5:1) ---
BG_GROUPED = _theme("#F5F5F7", "#111113")
BG_SIDEBAR = _theme("#EBEBEF", "#18181B")
BG_CELL = _theme("#FFFFFF", "#1D1D20")
BG_CELL_ALT = _theme("#F8F8FA", "#232327")
BG_INPUT = _theme("#F2F2F5", "#141416")
BG_CARD = BG_CELL
BG_DARK = BG_GROUPED
BORDER = _theme("#DCDCE2", "#2E2E32")
BORDER_STRONG = _theme("#CFCFD6", "#3A3A40")
SEPARATOR = _theme("#E6E6EC", "#2A2A2F")
SIDEBAR_HOVER = _theme("#E0E0E6", "#232327")

ACCENT = _theme("#007AFF", "#0A84FF")
ACCENT_FILL = _theme("#0071EC", "#0974DF")
ACCENT_HOVER = _theme("#005FCC", "#1F85F2")
ACCENT_TEXT = _theme("#0062CE", "#55A8FF")
ACCENT_SOFT = _theme("#E5F1FF", "#122B46")

TEXT_PRIMARY = _theme("#111113", "#F5F5F7")
TEXT_SECONDARY = _theme("#48484E", "#AEAEB4")
TEXT_MUTED = _theme("#5E5E66", "#9898A0")
TEXT_ON_ACCENT = "#FFFFFF"

SEGMENT_TRACK = _theme("#E6E6EC", "#28282C")
SEGMENT_SELECTED = _theme("#FFFFFF", "#3F3F46")
SEGMENT_BORDER = _theme("#D4D4DC", "#4E4E56")

SWITCH_ON = _theme("#34C759", "#30D158")
SWITCH_OFF = _theme("#D1D1D6", "#3A3A3E")
SWITCH_KNOB = "#FFFFFF"

DEL_FG = _theme("#B42318", "#FF8A84")
DEL_BG = _theme("#FEE4E2", "#3A191B")
INS_FG = _theme("#15803D", "#63E686")
INS_BG = _theme("#DCFCE7", "#16331F")
WARN = _theme("#B45309", "#FFD60A")
WARN_BG = _theme("#FEF3C7", "#332908")
ERR = _theme("#C81E1E", "#FF7870")
ERR_FILL = _theme("#DE332A", "#D83B31")

BTN_SEC_BG = _theme("#E8E8EE", "#2A2A2F")
BTN_SEC_HOVER = _theme("#DDDDE5", "#35353C")
BTN_GHOST_HOVER = _theme("#EBEBF0", "#28282D")
KEYCAP_BG = _theme("#FFFFFF", "#232327")
KEYCAP_BORDER = _theme("#CFCFD6", "#3A3A40")

# --- Typography ---
UI_FAMILY = "Segoe UI"
FONT_TITLE_LG = (UI_FAMILY, 20, "bold")
FONT_TITLE = (UI_FAMILY, 12, "bold")
FONT_HEADLINE = (UI_FAMILY, 10, "bold")
FONT_UI = (UI_FAMILY, 10)
FONT_UI_LG = (UI_FAMILY, 11)
FONT_UI_BOLD = (UI_FAMILY, 10, "bold")
FONT_SMALL = (UI_FAMILY, 9)
FONT_SMALL_BOLD = (UI_FAMILY, 9, "bold")
FONT_SECTION = (UI_FAMILY, 8, "bold")
FONT_DIFF = (UI_FAMILY, 11)
FONT_DIFF_BOLD = (UI_FAMILY, 11, "bold")


# --- Cached Anti-Aliased Pillow Helpers (4x Supersampled) ---
_ICON_CACHE: Dict[Tuple[str, str, int], ImageTk.PhotoImage] = {}
_BRAND_CACHE: Dict[Tuple[int, bool], ImageTk.PhotoImage] = {}
_RR_CACHE: "OrderedDict[Tuple, ImageTk.PhotoImage]" = OrderedDict()
_RR_CACHE_MAX = 256


def _hex_to_rgb(color: str) -> Tuple[int, int, int]:
    h = color.lstrip("#")
    if len(h) != 6:
        return (28, 28, 30)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _rr_photo(
    width: int,
    height: int,
    radius: float,
    fill: str,
    outline: str = "",
    outline_w: int = 1,
    bg: str = "",
    top_highlight: bool = False,
) -> ImageTk.PhotoImage:
    """Render a razor-sharp anti-aliased rounded rectangle sprite."""
    w = max(4, int(width))
    h = max(4, int(height))
    r = max(0.0, min(float(radius), w / 2.0, h / 2.0))
    key = (w, h, round(r, 1), fill, outline, outline_w, bg, top_highlight)
    cached = _RR_CACHE.get(key)
    if cached is not None:
        _RR_CACHE.move_to_end(key)
        return cached

    scale = 4 if (w <= 280 and h <= 80) else 2
    sw, sh = w * scale, h * scale
    sr = r * scale
    base_rgba = (*_hex_to_rgb(bg), 255) if bg else (0, 0, 0, 0)
    img = Image.new("RGBA", (sw, sh), base_rgba)
    d = ImageDraw.Draw(img)

    ow = max(1, outline_w * scale) if outline else 0
    inset = (ow / 2.0) if outline else 0.0
    d.rounded_rectangle(
        [inset, inset, sw - 1 - inset, sh - 1 - inset],
        radius=max(0.0, sr - inset),
        fill=(*_hex_to_rgb(fill), 255),
        outline=(*_hex_to_rgb(outline), 255) if outline else None,
        width=ow,
    )
    if top_highlight and h >= 28:
        hl_alpha = 20 if IS_DARK else 180
        y_top = max(scale, int(inset + scale))
        x_pad = int(max(sr * 0.72, 6 * scale))
        if sw - x_pad > x_pad:
            hl = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
            hd = ImageDraw.Draw(hl)
            hd.line([(x_pad, y_top), (sw - x_pad, y_top)], fill=(255, 255, 255, hl_alpha), width=max(1, scale // 2))
            img = Image.alpha_composite(img, hl)

    out = img.resize((w, h), Image.Resampling.LANCZOS)
    photo = ImageTk.PhotoImage(out)
    _RR_CACHE[key] = photo
    while len(_RR_CACHE) > _RR_CACHE_MAX:
        _RR_CACHE.popitem(last=False)
    return photo


def _switch_photo(width: int, height: int, on: bool, focused: bool) -> ImageTk.PhotoImage:
    key = ("switch", width, height, on, focused, IS_DARK)
    cached = _RR_CACHE.get(key)
    if cached is not None:
        _RR_CACHE.move_to_end(key)
        return cached

    scale = 4
    sw, sh = width * scale, height * scale
    img = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    track = SWITCH_ON if on else SWITCH_OFF
    outline = (*_hex_to_rgb(ACCENT), 255) if focused else None
    d.rounded_rectangle(
        [scale, scale, sw - scale - 1, sh - scale - 1],
        radius=(sh - 2 * scale) / 2.0,
        fill=(*_hex_to_rgb(track), 255),
        outline=outline,
        width=max(2, int(1.5 * scale)) if focused else 0,
    )

    pad = 3 * scale
    knob_d = sh - pad * 2
    kx = sw - pad - knob_d if on else pad
    # Soft contact shadow under circular thumb
    sh_layer = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh_layer)
    sd.ellipse([kx, pad + scale, kx + knob_d, pad + knob_d + scale], fill=(0, 0, 0, 72))
    sh_layer = sh_layer.filter(ImageFilter.GaussianBlur(radius=scale * 1.1))
    img = Image.alpha_composite(img, sh_layer)

    kd = ImageDraw.Draw(img)
    kd.ellipse([kx, pad, kx + knob_d, pad + knob_d], fill=(255, 255, 255, 255))

    photo = ImageTk.PhotoImage(img.resize((width, height), Image.Resampling.LANCZOS))
    _RR_CACHE[key] = photo
    while len(_RR_CACHE) > _RR_CACHE_MAX:
        _RR_CACHE.popitem(last=False)
    return photo


def _get_brand_photo(size: int, active: bool = True) -> ImageTk.PhotoImage:
    key = (size, active)
    cached = _BRAND_CACHE.get(key)
    if cached is not None:
        return cached
    photo = ImageTk.PhotoImage(render_brand_icon(size=size, active=active, supersample=4))
    _BRAND_CACHE[key] = photo
    return photo


def _render_icon(name: str, color: str, size: int = 16) -> ImageTk.PhotoImage:
    key = (name, color, size)
    cached = _ICON_CACHE.get(key)
    if cached is not None:
        return cached

    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    w = max(4, int(1.6 * scale))
    pad = int(2.2 * scale)
    mid = s // 2

    if name == "play":
        d.rounded_rectangle([pad, pad + scale, s - pad, s - pad - scale], radius=int(2.2 * scale), outline=color, width=w)
        tri = [(int(6.2 * scale), int(5.4 * scale)), (int(6.2 * scale), int(10.6 * scale)), (int(10.8 * scale), mid)]
        d.polygon(tri, fill=color)
    elif name == "key":
        d.ellipse([pad, int(4.5 * scale), int(8.8 * scale), int(11.5 * scale)], outline=color, width=w)
        d.line([(int(8.8 * scale), mid), (s - pad, mid)], fill=color, width=w)
        d.line([(s - pad - int(1.8 * scale), mid), (s - pad - int(1.8 * scale), int(10.8 * scale))], fill=color, width=w)
        d.line([(s - pad, mid), (s - pad, int(10.5 * scale))], fill=color, width=w)
    elif name == "sliders":
        for i, x_knob in enumerate((0.36, 0.68, 0.45)):
            y = int((4.0 + i * 4.0) * scale)
            d.line([(pad, y), (s - pad, y)], fill=color, width=w)
            kx = int(pad + (s - 2 * pad) * x_knob)
            r = int(1.65 * scale)
            d.ellipse([kx - r, y - r, kx + r, y + r], fill=color)
    elif name == "clock":
        d.ellipse([pad, pad, s - pad, s - pad], outline=color, width=w)
        d.line([(mid, int(4.5 * scale)), (mid, mid)], fill=color, width=w)
        d.line([(mid, mid), (int(10.8 * scale), int(9.8 * scale))], fill=color, width=w)
    elif name == "close":
        p = int(4.2 * scale)
        d.line([(p, p), (s - p, s - p)], fill=color, width=w)
        d.line([(s - p, p), (p, s - p)], fill=color, width=w)
    elif name == "gear":
        r_out = int(5.4 * scale)
        r_in = int(2.6 * scale)
        d.ellipse([mid - r_out + scale, mid - r_out + scale, mid + r_out - scale, mid + r_out - scale], outline=color, width=w)
        d.ellipse([mid - r_in, mid - r_in, mid + r_in, mid + r_in], outline=color, width=max(3, w - scale))
        for ang_dx, ang_dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            x0 = mid + int(ang_dx * (r_out - scale))
            y0 = mid + int(ang_dy * (r_out - scale))
            x1 = mid + int(ang_dx * (s // 2 - pad + scale // 2))
            y1 = mid + int(ang_dy * (s // 2 - pad + scale // 2))
            d.line([(x0, y0), (x1, y1)], fill=color, width=w)
    elif name == "alert":
        d.polygon([(mid, pad), (s - pad, s - pad), (pad, s - pad)], outline=color, width=w)
        d.line([(mid, int(6.2 * scale)), (mid, int(9.8 * scale))], fill=color, width=w)
        r = int(0.85 * scale)
        d.ellipse([mid - r, int(11.3 * scale) - r, mid + r, int(11.3 * scale) + r], fill=color)
    elif name == "dot":
        r = int(4.2 * scale)
        d.ellipse([mid - r, mid - r, mid + r, mid + r], fill=color)

    photo = ImageTk.PhotoImage(img.resize((size, size), Image.Resampling.LANCZOS))
    _ICON_CACHE[key] = photo
    return photo


def _insert_diff_spans(widget: tk.Text, original: str, corrected: str) -> None:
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


def _anchor_position(popup_position: str, target_hwnd: int, width: int, height: int) -> Tuple[int, int]:
    if popup_position == "caret":
        caret = get_caret_screen_pos(target_hwnd)
        if caret is not None:
            return _clamp_geometry(caret[0] + 12, caret[1] + 14, width, height, hwnd=target_hwnd, pt=caret)
    left, top, right, bottom = get_work_area(hwnd=target_hwnd)
    return _clamp_geometry(right - width - 24, bottom - height - 24, width, height, hwnd=target_hwnd)


# --- Anti-Aliased Apple Primitives ---
class RoundedCard(tk.Canvas):
    """True anti-aliased rounded inset card container with hairline border & subtle sheen."""

    def __init__(
        self,
        parent: tk.Widget,
        bg_surface: str = BG_GROUPED,
        fill: str = BG_CELL,
        outline: str = BORDER,
        radius: int = 13,
        pad_x: int = 0,
        pad_y: int = 0,
        initial_height: int = 40,
    ) -> None:
        super().__init__(parent, bg=bg_surface, height=initial_height, highlightthickness=0, bd=0)
        self._bg_surface = bg_surface
        self._card_fill = fill
        self._card_outline = outline
        self._card_radius = radius
        self._pad_x = pad_x
        self._pad_y = pad_y
        self._cur_req_h = initial_height
        self._bg_photo: Optional[ImageTk.PhotoImage] = None
        self.body = tk.Frame(self, bg=fill)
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
            self._bg_photo = _rr_photo(
                w, h, self._card_radius, self._card_fill, outline=self._card_outline, outline_w=1, bg=self._bg_surface, top_highlight=True
            )
            self.delete("bg")
            self.create_image(0, 0, anchor="nw", image=self._bg_photo, tags="bg")
            self.tag_lower("bg")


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
        bg_surface: str = BG_GROUPED,
        state: str = "normal",
    ) -> None:
        self._btn_text = text
        self._btn_cmd = command
        self._variant = variant
        self._btn_font = font
        self._btn_padx = padx
        self._btn_h = height
        self._btn_r = radius
        self._bg_surface = bg_surface
        self._btn_state = state
        self._hover = False
        self._focused = False
        self._fnt = tkfont.Font(font=font)
        self._photo: Optional[ImageTk.PhotoImage] = None

        super().__init__(
            parent,
            width=self._compute_w(),
            height=height,
            bg=bg_surface,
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
        disabled = self._btn_state == "disabled"
        if self._variant == "primary":
            fill = ACCENT_HOVER if (self._hover and not disabled) else ACCENT_FILL
            fg = TEXT_ON_ACCENT
            outline = ACCENT if self._focused else ""
        elif self._variant == "destructive":
            fill = ERR_FILL if not disabled else BTN_SEC_BG
            fg = TEXT_ON_ACCENT if not disabled else TEXT_MUTED
            outline = ERR if self._focused else ""
        elif self._variant == "ghost":
            fill = BTN_GHOST_HOVER if (self._hover and not disabled) else self._bg_surface
            fg = TEXT_PRIMARY if (self._hover and not disabled) else TEXT_SECONDARY
            outline = ACCENT if self._focused else ""
        elif self._variant == "chip":
            fill = ACCENT_SOFT if (self._hover and not disabled) else BG_CELL_ALT
            fg = ACCENT_TEXT if (self._hover and not disabled) else TEXT_SECONDARY
            outline = ACCENT if self._hover and not disabled else BORDER
        else:
            fill = BTN_SEC_HOVER if (self._hover and not disabled) else BTN_SEC_BG
            fg = TEXT_PRIMARY
            outline = ACCENT if self._focused else BORDER_STRONG
        if disabled:
            fill = _theme("#D1D1D6", "#2A2A2F") if self._variant == "primary" else (self._bg_surface if self._variant == "ghost" else BTN_SEC_BG)
            fg = TEXT_MUTED
            outline = ""
        return fill, fg, outline

    def _draw(self) -> None:
        self.delete("all")
        w = max(self._compute_w(), int(float(self.cget("width") or 44)))
        h = self._btn_h
        fill, fg, outline = self._palette()
        if self._variant != "ghost" or self._hover or self._focused:
            self._photo = _rr_photo(
                w, h, self._btn_r, fill, outline=outline, outline_w=2 if self._focused else 1, bg=self._bg_surface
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
        bg_surface: str = BG_CELL,
        width: int = 42,
        height: int = 24,
    ) -> None:
        self._var = variable
        self._sw_cmd = command
        self._sw_w = width
        self._sw_h = height
        self._focused = False
        self._photo: Optional[ImageTk.PhotoImage] = None
        super().__init__(
            parent, width=width, height=height, bg=bg_surface, highlightthickness=0, bd=0, takefocus=1, cursor="hand2"
        )
        self.bind("<Button-1>", self._toggle)
        self.bind("<space>", self._toggle)
        self.bind("<Return>", self._toggle)
        self.bind("<FocusIn>", lambda _e: self._set_focus(True))
        self.bind("<FocusOut>", lambda _e: self._set_focus(False))
        self._var.trace_add("write", lambda *_: self._draw())
        self._draw()

    def _set_focus(self, focused: bool) -> None:
        self._focused = focused
        self._draw()

    def _toggle(self, _e=None) -> None:
        self._var.set(not self._var.get())
        if self._sw_cmd:
            self._sw_cmd()

    def _draw(self) -> None:
        self.delete("all")
        self._photo = _switch_photo(self._sw_w, self._sw_h, bool(self._var.get()), self._focused)
        self.create_image(0, 0, anchor="nw", image=self._photo)


class AppleSegmentedControl(tk.Canvas):
    """Anti-aliased macOS NSSegmentedControl with smooth rounded track & lifted thumb."""

    def __init__(
        self,
        parent: tk.Widget,
        options: List[Tuple[str, str]],
        variable: Optional[tk.StringVar] = None,
        on_change: Optional[Callable[[str], None]] = None,
        bg_surface: str = BG_CELL,
        font: Tuple = FONT_SMALL_BOLD,
        padx: int = 12,
        height: int = 30,
    ) -> None:
        self._choices = options
        self._var = variable
        self._on_change = on_change
        self._value = variable.get() if variable else (options[0][0] if options else "")
        self._bg_surface = bg_surface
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
            parent, width=total_w, height=height, bg=bg_surface, highlightthickness=0, bd=0, cursor="hand2"
        )
        self._total_w = total_w
        self.bind("<Button-1>", self._on_click)
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", self._on_leave)
        if self._var is not None:
            self._var.trace_add("write", lambda *_: self.set(self._var.get(), notify=False))
        self._draw()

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
        self.delete("all")
        h = self._seg_h
        self._track_photo = _rr_photo(self._total_w, h, 9, SEGMENT_TRACK, outline=BORDER, outline_w=1, bg=self._bg_surface)
        self.create_image(0, 0, anchor="nw", image=self._track_photo)

        for i, (x0, x1, oid, lbl) in enumerate(self._spans):
            active = oid == self._value
            if active:
                tw = x1 - x0
                th = h - self._pad * 2
                self._thumb_photo = _rr_photo(
                    tw, th, 7, SEGMENT_SELECTED, outline=SEGMENT_BORDER, outline_w=1, bg=SEGMENT_TRACK, top_highlight=True
                )
                self.create_image(x0, self._pad, anchor="nw", image=self._thumb_photo)
                fg = TEXT_PRIMARY
            else:
                fg = TEXT_PRIMARY if i == self._hover_idx else TEXT_SECONDARY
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
        super().__init__(parent, width=width, height=height, bg=BG_SIDEBAR, highlightthickness=0, bd=0, cursor="hand2")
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
        self.delete("all")
        if self._active:
            self._bg_photo = _rr_photo(self._nav_w, self._nav_h, 8, ACCENT_FILL, bg=BG_SIDEBAR)
            self.create_image(0, 0, anchor="nw", image=self._bg_photo)
            fg = TEXT_ON_ACCENT
            ico_color = TEXT_ON_ACCENT
            fnt = FONT_UI_BOLD
        elif self._hover:
            self._bg_photo = _rr_photo(self._nav_w, self._nav_h, 8, SIDEBAR_HOVER, bg=BG_SIDEBAR)
            self.create_image(0, 0, anchor="nw", image=self._bg_photo)
            fg = TEXT_PRIMARY
            ico_color = TEXT_PRIMARY
            fnt = FONT_UI
        else:
            fg = TEXT_PRIMARY
            ico_color = TEXT_SECONDARY
            fnt = FONT_UI
        self._ico_photo = _render_icon(self._icon_name, ico_color, 15)
        self.create_image(12, self._nav_h / 2, anchor="w", image=self._ico_photo)
        self.create_text(36, self._nav_h / 2, anchor="w", text=self._nav_label, fill=fg, font=fnt)


class KeycapBadge(tk.Canvas):
    """Quiet rounded keyboard shortcut keycap badge."""

    def __init__(self, parent: tk.Widget, keys: str, bg_surface: str = BG_GROUPED) -> None:
        fnt = tkfont.Font(font=(UI_FAMILY, 8, "bold"))
        w = max(24, fnt.measure(keys) + 12)
        h = 20
        super().__init__(parent, width=w, height=h, bg=bg_surface, highlightthickness=0, bd=0)
        self._photo = _rr_photo(w, h, 5, KEYCAP_BG, outline=KEYCAP_BORDER, outline_w=1, bg=bg_surface)
        self.create_image(0, 0, anchor="nw", image=self._photo)
        self.create_text(w / 2, h / 2, text=keys, fill=TEXT_SECONDARY, font=(UI_FAMILY, 8, "bold"))


def _section_label(parent: tk.Widget, text: str, bg: str = BG_GROUPED, pady=(12, 5)) -> tk.Label:
    lbl = tk.Label(parent, text=text.upper(), bg=bg, fg=TEXT_MUTED, font=FONT_SECTION, anchor="w")
    lbl.pack(fill="x", pady=pady, padx=(4, 0))
    return lbl


def _divider(parent: tk.Widget, bg: str = BG_CELL, padx: int = 16) -> None:
    wrap = tk.Frame(parent, bg=bg, padx=padx)
    wrap.pack(fill="x")
    tk.Frame(wrap, bg=SEPARATOR, height=1).pack(fill="x")


def _styled_entry(parent: tk.Widget, textvariable: tk.StringVar, show: str = "", font: Tuple = FONT_UI) -> tk.Entry:
    return tk.Entry(
        parent,
        textvariable=textvariable,
        show=show,
        bg=BG_INPUT,
        fg=TEXT_PRIMARY,
        insertbackground=TEXT_PRIMARY,
        font=font,
        relief="flat",
        borderwidth=0,
        highlightthickness=1,
        highlightbackground=BORDER_STRONG,
        highlightcolor=ACCENT,
    )


# --- Floating Pill & Suggestion Card ---
class FloatingPill:
    """Sleek non-activating macOS capsule status pill."""

    def __init__(self, root: tk.Tk, on_click: Callable[[], None]) -> None:
        self._root = root
        self._default_on_click = on_click
        self._action_on_click: Optional[Callable[[], None]] = None
        self._hide_job: Optional[str] = None
        self._bg_photo: Optional[ImageTk.PhotoImage] = None
        self.is_visible = False

        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.configure(bg=BORDER_STRONG)
        self.win.attributes("-topmost", True)

        inner = tk.Frame(self.win, bg=BG_CELL, padx=12, pady=7, cursor="hand2")
        inner.pack(padx=1, pady=1)

        self._dot_icon = _render_icon("dot", ACCENT, 10)
        self._dot = tk.Label(inner, image=self._dot_icon, bg=BG_CELL, cursor="hand2")
        self._dot.pack(side="left", padx=(0, 7))

        self._label = tk.Label(inner, text=APP_NAME, bg=BG_CELL, fg=TEXT_PRIMARY, font=FONT_SMALL_BOLD, cursor="hand2")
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
        self._dot_icon = _render_icon("dot", color, 10)
        self._dot.configure(image=self._dot_icon)
        self._label.configure(text=text)
        self.win.update_idletasks()
        w = max(136, self.win.winfo_reqwidth())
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
        self._view_mode = "diff"
        self.is_visible = False

        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.configure(bg=BORDER_STRONG)
        self.win.attributes("-topmost", True)

        container = tk.Frame(self.win, bg=BG_CELL)
        container.pack(fill="both", expand=True, padx=1, pady=1)

        # Header (draggable)
        header = tk.Frame(container, bg=BG_CELL, padx=16, pady=11)
        header.pack(fill="x")
        for w in (header,):
            w.bind("<Button-1>", self._start_drag)
            w.bind("<B1-Motion>", self._do_drag)

        self._brand_icon = _get_brand_photo(22, active=True)
        brand_ico = tk.Label(header, image=self._brand_icon, bg=BG_CELL)
        brand_ico.pack(side="left", padx=(0, 8))
        brand_ico.bind("<Button-1>", self._start_drag)
        brand_ico.bind("<B1-Motion>", self._do_drag)

        brand = tk.Label(header, text=APP_NAME, bg=BG_CELL, fg=TEXT_PRIMARY, font=FONT_HEADLINE)
        brand.pack(side="left")
        brand.bind("<Button-1>", self._start_drag)
        brand.bind("<B1-Motion>", self._do_drag)

        self._close_icon = _render_icon("close", TEXT_SECONDARY, 13)
        close_btn = tk.Label(header, image=self._close_icon, bg=BG_CELL, cursor="hand2", padx=4)
        close_btn.pack(side="right")
        close_btn.bind("<Button-1>", lambda _e: self._dismiss())

        self._gear_icon = _render_icon("gear", TEXT_SECONDARY, 14)
        gear_btn = tk.Label(header, image=self._gear_icon, bg=BG_CELL, cursor="hand2", padx=6)
        gear_btn.pack(side="right")
        gear_btn.bind("<Button-1>", lambda _e: self._on_open_settings())

        self._mode_seg = AppleSegmentedControl(
            header,
            options=[("fix", "Fix"), ("formal", "Formal"), ("concise", "Concise"), ("academic", "Academic"), ("th_en", "TH→EN")],
            on_change=self._on_mode_change,
            bg_surface=BG_CELL,
            font=(UI_FAMILY, 8, "bold"),
            padx=9,
            height=26,
        )
        self._mode_seg.pack(side="right", padx=(0, 10))

        _divider(container, bg=BG_CELL, padx=0)

        # Body
        body = tk.Frame(container, bg=BG_CELL, padx=16, pady=12)
        body.pack(fill="both", expand=True)

        view_bar = tk.Frame(body, bg=BG_CELL)
        view_bar.pack(fill="x", pady=(0, 8))

        self._view_seg = AppleSegmentedControl(
            view_bar,
            options=[("diff", "Changes"), ("clean", "Clean")],
            on_change=self._set_view_mode,
            bg_surface=BG_CELL,
            font=(UI_FAMILY, 8, "bold"),
            padx=10,
            height=24,
        )
        self._view_seg.pack(side="left")

        tk.Label(view_bar, text="Esc to dismiss", bg=BG_CELL, fg=TEXT_MUTED, font=(UI_FAMILY, 8)).pack(side="right")

        self._text_well = RoundedCard(body, bg_surface=BG_CELL, fill=BG_INPUT, outline=BORDER, radius=10, pad_x=12, pad_y=8)
        self._text_well.pack(fill="both", expand=True)
        self._diff_text = tk.Text(
            self._text_well.body,
            wrap="word",
            height=3,
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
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
        self._diff_text.tag_configure("equal", foreground=TEXT_PRIMARY)
        self._diff_text.tag_configure("delete", foreground=DEL_FG, background=DEL_BG, overstrike=True)
        self._diff_text.tag_configure("insert", foreground=INS_FG, background=INS_BG, font=FONT_DIFF_BOLD)
        self._diff_text.tag_configure("error", foreground=ERR)
        self._diff_text.configure(state="disabled")

        # Refinement chips
        chip_bar = tk.Frame(body, bg=BG_CELL)
        chip_bar.pack(fill="x", pady=(10, 0))
        tk.Label(chip_bar, text="Refine", bg=BG_CELL, fg=TEXT_MUTED, font=(UI_FAMILY, 8, "bold")).pack(side="left", padx=(0, 8))
        for chip_lbl, chip_instr in (
            ("Shorter", "Make this noticeably shorter and punchier without losing meaning."),
            ("Warmer", "Make the tone warmer, friendlier, and more polite."),
            ("Plain", "Rewrite into simple, clear, patient-friendly plain English."),
            ("Bullets", "Convert the key points into crisp bullet points."),
        ):
            AppleButton(
                chip_bar,
                text=chip_lbl,
                command=lambda ins=chip_instr: self._on_custom_instruction(ins),
                variant="chip",
                font=(UI_FAMILY, 8, "bold"),
                padx=10,
                height=24,
                radius=12,
                bg_surface=BG_CELL,
            ).pack(side="left", padx=(0, 6))

        # Safety warning banner
        self._warn_frame = tk.Frame(body, bg=WARN_BG, padx=10, pady=6)
        self._alert_icon = _render_icon("alert", WARN, 13)
        tk.Label(self._warn_frame, image=self._alert_icon, bg=WARN_BG).pack(side="left", padx=(0, 6))
        self._warn_lbl = tk.Label(
            self._warn_frame, text="", bg=WARN_BG, fg=WARN, font=(UI_FAMILY, 8, "bold"), anchor="w", justify="left", wraplength=540
        )
        self._warn_lbl.pack(side="left", fill="x", expand=True)

        # Summary + meta
        self._meta_row = tk.Frame(body, bg=BG_CELL)
        self._meta_row.pack(fill="x", pady=(10, 0))
        self._summary_lbl = tk.Label(
            self._meta_row, text="", bg=BG_CELL, fg=TEXT_SECONDARY, font=FONT_SMALL, anchor="w", justify="left", wraplength=580
        )
        self._summary_lbl.pack(fill="x")
        self._meta_lbl = tk.Label(self._meta_row, text="", bg=BG_CELL, fg=TEXT_MUTED, font=(UI_FAMILY, 8), anchor="w")
        self._meta_lbl.pack(fill="x", pady=(2, 0))

        _divider(container, bg=BG_CELL, padx=0)

        # Footer
        footer = tk.Frame(container, bg=BG_SIDEBAR, padx=16, pady=10)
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
            bg_surface=BG_SIDEBAR,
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
            bg_surface=BG_SIDEBAR,
        )
        self._copy_btn.pack(side="left", padx=(8, 0))

        self._ignore_btn = AppleButton(
            footer, text="Ignore", command=self._dismiss, variant="ghost", font=FONT_SMALL, padx=8, height=28, radius=7, bg_surface=BG_SIDEBAR
        )
        self._ignore_btn.pack(side="right")

        self._pause_btn = AppleButton(
            footer, text="Off", command=self._pause, variant="ghost", font=FONT_SMALL_BOLD, padx=8, height=28, radius=7, bg_surface=BG_SIDEBAR
        )
        self._pause_btn.pack(side="right", padx=(0, 2))

        self._snooze_btn = AppleButton(
            footer, text="Snooze 30m", command=self._snooze, variant="ghost", font=FONT_SMALL, padx=8, height=28, radius=7, bg_surface=BG_SIDEBAR
        )
        self._snooze_btn.pack(side="right", padx=(0, 2))

        self._mute_app_btn = AppleButton(
            footer, text="Mute App", command=self._mute_app, variant="ghost", font=FONT_SMALL, padx=8, height=28, radius=7, bg_surface=BG_SIDEBAR
        )
        self._mute_app_btn.pack(side="right", padx=(0, 2))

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
            _insert_diff_spans(self._diff_text, res.original, res.corrected)
        self._diff_text.configure(state="disabled")

    def show_result(self, result: GrammarResult, snapshot: TypingSnapshot, popup_position: str = "caret") -> None:
        self._result = result
        self._snapshot = snapshot
        self._view_mode = "clean" if result.mode == "th_en" else "diff"
        self._mode_seg.set("" if result.custom_instruction else result.mode, notify=False)

        if result.warning:
            self._warn_lbl.configure(text=result.warning.lstrip("⚠ ").strip())
            self._warn_frame.pack(fill="x", pady=(8, 0), before=self._meta_row)
        else:
            self._warn_frame.pack_forget()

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
            self._summary_lbl.configure(text=result.summary or "Looks great — no grammar issues found.", fg=INS_FG)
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
                self._summary_lbl.configure(text=result.summary or "Suggested improvement ready.", fg=TEXT_SECONDARY)
                self._accept_btn.configure(state="normal")
            self._copy_btn.configure(state="normal")

        est_lines = max(3, min(8, (len(result.corrected) // 60) + 2))
        self._diff_text.configure(height=est_lines)

        cache_tag = " · cached" if result.cached else f" · {result.latency_ms} ms"
        tok_tag = f" · {result.tokens_used} tok" if result.tokens_used else ""
        provider_label = PROVIDER_DEFAULTS.get(result.provider, {}).get("label", result.provider)
        self._meta_lbl.configure(text=f"{provider_label} ({result.model}){cache_tag}{tok_tag}")

        self.win.update_idletasks()
        self._text_well.body.update_idletasks()
        self._text_well._sync_req_height()
        self.win.update_idletasks()
        w = max(self.CARD_WIDTH, self.win.winfo_reqwidth())
        h = max(250, self.win.winfo_reqheight())
        x, y = _anchor_position(popup_position, snapshot.hwnd, w, h)
        self.win.geometry(f"{w}x{h}+{x}+{y}")
        self.win.deiconify()
        self.win.lift()
        make_window_noactivate(self.win)
        self.is_visible = True

    def show_loading(self, mode: str) -> None:
        self._mode_seg.set(mode, notify=False)
        self._accept_btn.configure(state="disabled")
        self._summary_lbl.configure(text="Re-checking with AI...", fg=WARN)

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


# --- Main Dashboard Window ---
class DashboardWindow:
    """macOS System Settings-style sidebar dashboard with Writing Tools studio."""

    _PAGE_META = (
        ("play", "Playground", "play", "Draft, rewrite, and preview diffs live"),
        ("provider", "AI Provider", "key", "Backends, keys, endpoints, and headers"),
        ("behavior", "Behavior", "sliders", "Automation, glossary, and startup"),
        ("history", "History", "clock", "Recent corrections this session"),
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
        self._pages: Dict[str, tk.Frame] = {}
        self._nav_items: Dict[str, SidebarNavItem] = {}
        self._active_page = "play"
        self._last_play_result: Optional[GrammarResult] = None
        self._last_play_corrected = ""
        self._play_view_mode = "diff"
        self._show_key = False
        self.is_visible = False

        self.win = root
        self.win.title(f"{APP_NAME} v{APP_VERSION}")
        self.win.geometry("1000x700")
        self.win.minsize(860, 620)
        self.win.configure(bg=BG_GROUPED)
        self.win.protocol("WM_DELETE_WINDOW", self.hide)
        try:
            self._win_icon_lg = _get_brand_photo(32, active=True)
            self._win_icon_sm = _get_brand_photo(16, active=True)
            self.win.iconphoto(True, self._win_icon_lg, self._win_icon_sm)
        except Exception:
            pass

        self._setup_styles()
        self._build_layout()
        self._load_config_into_ui()
        self._select_page("provider" if cfg.provider == "custom" else "play")

    def _setup_styles(self) -> None:
        style = ttk.Style(self.win)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure(
            "Apple.TCombobox",
            fieldbackground=BG_INPUT,
            background=BG_INPUT,
            foreground=TEXT_PRIMARY,
            bordercolor=BORDER_STRONG,
            lightcolor=BORDER_STRONG,
            darkcolor=BORDER_STRONG,
            arrowcolor=TEXT_SECONDARY,
            padding=6,
        )
        style.map(
            "Apple.TCombobox",
            fieldbackground=[("readonly", BG_INPUT)],
            foreground=[("readonly", TEXT_PRIMARY)],
            selectbackground=[("readonly", BG_INPUT)],
            selectforeground=[("readonly", TEXT_PRIMARY)],
        )
        self.win.option_add("*TCombobox*Listbox.background", BG_CELL)
        self.win.option_add("*TCombobox*Listbox.foreground", TEXT_PRIMARY)
        self.win.option_add("*TCombobox*Listbox.selectBackground", ACCENT_FILL)
        self.win.option_add("*TCombobox*Listbox.selectForeground", TEXT_ON_ACCENT)

    def _build_layout(self) -> None:
        shell = tk.Frame(self.win, bg=BG_GROUPED)
        shell.pack(fill="both", expand=True)

        # Left macOS-style sidebar
        sidebar = tk.Frame(shell, bg=BG_SIDEBAR, width=220)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        tk.Frame(shell, bg=BORDER, width=1).pack(side="left", fill="y")

        brand_box = tk.Frame(sidebar, bg=BG_SIDEBAR, padx=16, pady=20)
        brand_box.pack(fill="x")
        self._sidebar_logo = _get_brand_photo(34, active=True)
        tk.Label(brand_box, image=self._sidebar_logo, bg=BG_SIDEBAR).pack(side="left", padx=(0, 10))
        brand_txt = tk.Frame(brand_box, bg=BG_SIDEBAR)
        brand_txt.pack(side="left")
        tk.Label(brand_txt, text=APP_NAME, bg=BG_SIDEBAR, fg=TEXT_PRIMARY, font=FONT_TITLE, anchor="w").pack(anchor="w")
        tk.Label(brand_txt, text=f"Version {APP_VERSION}", bg=BG_SIDEBAR, fg=TEXT_MUTED, font=(UI_FAMILY, 8), anchor="w").pack(anchor="w")

        nav_wrap = tk.Frame(sidebar, bg=BG_SIDEBAR, padx=12, pady=2)
        nav_wrap.pack(fill="x")
        for pid, plabel, icon_name, _desc in self._PAGE_META:
            item = SidebarNavItem(nav_wrap, plabel, icon_name, on_click=lambda p=pid: self._select_page(p), width=196, height=36)
            item.pack(fill="x", pady=2)
            self._nav_items[pid] = item

        sb_foot = tk.Frame(sidebar, bg=BG_SIDEBAR, padx=16, pady=16)
        sb_foot.pack(side="bottom", fill="x")
        tk.Frame(sb_foot, bg=BORDER, height=1).pack(fill="x", pady=(0, 12))
        tk.Label(sb_foot, text="ACTIVE BACKEND", bg=BG_SIDEBAR, fg=TEXT_MUTED, font=FONT_SECTION, anchor="w").pack(fill="x")
        self._sb_provider_lbl = tk.Label(
            sb_foot, text="", bg=BG_SIDEBAR, fg=TEXT_PRIMARY, font=FONT_SMALL_BOLD, anchor="w", wraplength=188, justify="left"
        )
        self._sb_provider_lbl.pack(fill="x", pady=(3, 4))
        self._sb_stats_lbl = tk.Label(sb_foot, text="0 checks · 0 tok", bg=BG_SIDEBAR, fg=TEXT_SECONDARY, font=(UI_FAMILY, 8), anchor="w")
        self._sb_stats_lbl.pack(fill="x")

        # Right content area
        right = tk.Frame(shell, bg=BG_GROUPED)
        right.pack(side="left", fill="both", expand=True)

        header = tk.Frame(right, bg=BG_GROUPED, padx=28, pady=18)
        header.pack(fill="x")

        hdr_left = tk.Frame(header, bg=BG_GROUPED)
        hdr_left.pack(side="left", fill="x", expand=True)
        self._page_title_lbl = tk.Label(hdr_left, text="Playground", bg=BG_GROUPED, fg=TEXT_PRIMARY, font=FONT_TITLE_LG, anchor="w")
        self._page_title_lbl.pack(anchor="w")
        self._activity_lbl = tk.Label(hdr_left, text="Ready — type in any app or press Ctrl+Shift+G", bg=BG_GROUPED, fg=TEXT_SECONDARY, font=FONT_SMALL, anchor="w")
        self._activity_lbl.pack(anchor="w", pady=(2, 0))

        hdr_right = tk.Frame(header, bg=BG_GROUPED)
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
            bg_surface=BG_GROUPED,
        ).pack(side="left", padx=(0, 14))

        self._realtime_var = tk.BooleanVar(value=self._cfg.realtime_enabled)
        self._status_lbl = tk.Label(hdr_right, text="Realtime", bg=BG_GROUPED, fg=INS_FG, font=FONT_SMALL_BOLD)
        self._status_lbl.pack(side="left", padx=(0, 8))
        self._status_switch = AppleSwitch(hdr_right, variable=self._realtime_var, command=self._quick_save_toggle, bg_surface=BG_GROUPED)
        self._status_switch.pack(side="left")

        tk.Frame(right, bg=SEPARATOR, height=1).pack(fill="x", padx=28)

        self._content = tk.Frame(right, bg=BG_GROUPED, padx=28, pady=18)
        self._content.pack(fill="both", expand=True)

        for pid, *_ in self._PAGE_META:
            frame = tk.Frame(self._content, bg=BG_GROUPED)
            self._pages[pid] = frame

        self._build_playground_page(self._pages["play"])
        self._build_provider_page(self._pages["provider"])
        self._build_behavior_page(self._pages["behavior"])
        self._build_history_page(self._pages["history"])

    def _select_page(self, page_id: str) -> None:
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

    # --- Page 1: Unified Apple Writing Tools Playground ---
    def _build_playground_page(self, tab: tk.Frame) -> None:
        # Card 1: Input Studio Card
        input_card = RoundedCard(tab, bg_surface=BG_GROUPED, fill=BG_CELL, outline=BORDER, radius=14, pad_x=18, pad_y=14)
        input_card.pack(fill="x")

        in_top = tk.Frame(input_card.body, bg=BG_CELL)
        in_top.pack(fill="x", pady=(0, 8))
        tk.Label(in_top, text="YOUR TEXT", bg=BG_CELL, fg=TEXT_MUTED, font=FONT_SECTION).pack(side="left")
        self._play_count_lbl = tk.Label(in_top, text="0 words", bg=BG_CELL, fg=TEXT_MUTED, font=(UI_FAMILY, 8))
        self._play_count_lbl.pack(side="right")

        self._play_input = tk.Text(
            input_card.body,
            height=4,
            wrap="word",
            bg=BG_CELL,
            fg=TEXT_PRIMARY,
            insertbackground=ACCENT,
            font=FONT_UI_LG,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            spacing1=2,
            spacing2=5,
            spacing3=2,
        )
        self._play_input.pack(fill="x")
        self._play_input.insert(
            "1.0",
            "She dont know where they was going yesterday, and I thinks we should tells them soon.",
        )
        self._play_input.bind("<KeyRelease>", self._update_word_count)
        self._update_word_count()

        _divider(input_card.body, bg=BG_CELL, padx=0)

        in_bar = tk.Frame(input_card.body, bg=BG_CELL, pady=10)
        in_bar.pack(fill="x")
        self._play_mode = tk.StringVar(value=self._cfg.default_mode)
        AppleSegmentedControl(
            in_bar,
            options=[("fix", "Fix"), ("formal", "Formal"), ("concise", "Concise"), ("academic", "Academic"), ("th_en", "TH→EN")],
            variable=self._play_mode,
            bg_surface=BG_CELL,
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
            bg_surface=BG_CELL,
        )
        self._play_btn.pack(side="right")

        # Quiet bottom Keycap strip (pack before expanding card so it is always visible)
        hk_bar = tk.Frame(tab, bg=BG_GROUPED, pady=10)
        hk_bar.pack(side="bottom", fill="x")
        for keys, desc in (
            ("Ctrl+Shift+G", "Check"),
            ("Ctrl+Alt+Enter", "Accept"),
            ("Ctrl+Alt+Z", "Undo"),
            ("Ctrl+Alt+G", "Quick-Fix"),
            ("Esc", "Dismiss"),
        ):
            KeycapBadge(hk_bar, keys, bg_surface=BG_GROUPED).pack(side="left", padx=(0, 5))
            tk.Label(hk_bar, text=desc, bg=BG_GROUPED, fg=TEXT_MUTED, font=(UI_FAMILY, 8)).pack(side="left", padx=(0, 14))

        # Spacer
        tk.Frame(tab, bg=BG_GROUPED, height=12).pack()

        # Card 2: Unified Result Studio Card (Changes | Clean toggle — no duplicate boxes!)
        res_card = RoundedCard(tab, bg_surface=BG_GROUPED, fill=BG_CELL, outline=BORDER, radius=14, pad_x=18, pad_y=12)
        res_card.pack(fill="both", expand=True)

        res_top = tk.Frame(res_card.body, bg=BG_CELL)
        res_top.pack(fill="x", pady=(0, 8))
        self._play_view_seg = AppleSegmentedControl(
            res_top,
            options=[("diff", "Changes"), ("clean", "Clean Text")],
            on_change=self._set_play_view_mode,
            bg_surface=BG_CELL,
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
            bg_surface=BG_CELL,
            state="disabled",
        )
        self._play_copy_btn.pack(side="right")

        self._play_out = tk.Text(
            res_card.body,
            height=3,
            wrap="word",
            bg=BG_CELL,
            fg=TEXT_PRIMARY,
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
        self._play_out.tag_configure("equal", foreground=TEXT_PRIMARY)
        self._play_out.tag_configure("clean", foreground=TEXT_PRIMARY)
        self._play_out.tag_configure("placeholder", foreground=TEXT_MUTED)
        self._play_out.tag_configure("delete", foreground=DEL_FG, background=DEL_BG, overstrike=True)
        self._play_out.tag_configure("insert", foreground=INS_FG, background=INS_BG, font=FONT_DIFF_BOLD)
        self._play_out.tag_configure("error", foreground=ERR)

        # Compatibility mirror (not packed visually) for scripts reading _play_clean
        self._play_clean = tk.Text(res_card.body, height=1)

        # Real working Refine chips inside Result Card
        refine_row = tk.Frame(res_card.body, bg=BG_CELL)
        refine_row.pack(fill="x", pady=(8, 8))
        tk.Label(refine_row, text="Refine", bg=BG_CELL, fg=TEXT_MUTED, font=(UI_FAMILY, 8, "bold")).pack(side="left", padx=(0, 8))
        for chip_lbl, chip_instr in (
            ("Shorter", "Make this noticeably shorter and punchier without losing meaning."),
            ("Warmer", "Make the tone warmer, friendlier, and more polite."),
            ("Plain", "Rewrite into simple, clear, patient-friendly plain English."),
            ("Bullets", "Convert the key points into crisp bullet points."),
        ):
            AppleButton(
                refine_row,
                text=chip_lbl,
                command=lambda ins=chip_instr: self._run_playground(custom_instruction=ins),
                variant="chip",
                font=(UI_FAMILY, 8, "bold"),
                padx=11,
                height=24,
                radius=12,
                bg_surface=BG_CELL,
            ).pack(side="left", padx=(0, 6))

        _divider(res_card.body, bg=BG_CELL, padx=0)

        res_foot = tk.Frame(res_card.body, bg=BG_CELL, pady=8)
        res_foot.pack(fill="x")
        self._play_meta = tk.Label(
            res_foot,
            text="Click Check Now to review your text.",
            bg=BG_CELL,
            fg=TEXT_SECONDARY,
            font=FONT_SMALL,
            anchor="w",
        )
        self._play_meta.pack(side="left", fill="x", expand=True)
        self._play_stats_badge = tk.Label(res_foot, text="", bg=BG_CELL, fg=TEXT_MUTED, font=(UI_FAMILY, 8), anchor="e")
        self._play_stats_badge.pack(side="right")

        self._render_play_result()

    def _update_word_count(self, _event=None) -> None:
        raw = self._play_input.get("1.0", "end").strip()
        words = len(raw.split()) if raw else 0
        label = "1 word" if words == 1 else f"{words} words"
        self._play_count_lbl.configure(text=label)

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
                _insert_diff_spans(self._play_out, res.original, res.corrected)
            self._play_clean.insert("end", res.corrected)
            self._play_copy_btn.configure(state="normal")
        self._play_out.configure(state="disabled")
        self._play_clean.configure(state="disabled")

    # --- Page 2: AI Provider ---
    def _build_provider_page(self, tab: tk.Frame) -> None:
        _section_label(tab, "Backend Configuration", pady=(0, 6))
        card = RoundedCard(tab, bg_surface=BG_GROUPED, fill=BG_CELL, outline=BORDER, radius=14, pad_x=18, pad_y=8)
        card.pack(fill="x")

        def _row(label: str) -> tk.Frame:
            f = tk.Frame(card.body, bg=BG_CELL, pady=10)
            f.pack(fill="x")
            tk.Label(f, text=label, bg=BG_CELL, fg=TEXT_PRIMARY, font=FONT_UI_BOLD, width=16, anchor="w").pack(side="left")
            body = tk.Frame(f, bg=BG_CELL)
            body.pack(side="left", fill="x", expand=True)
            return body

        p_body = _row("Provider")
        self._provider_var = tk.StringVar(value=self._cfg.provider)
        provider_labels = [f"{k} — {v['label']}" for k, v in PROVIDER_DEFAULTS.items()]
        self._provider_combo = ttk.Combobox(p_body, values=provider_labels, state="readonly", style="Apple.TCombobox", font=FONT_UI)
        self._provider_combo.pack(fill="x")
        self._provider_combo.bind("<<ComboboxSelected>>", self._on_provider_selected)

        self._provider_docs = tk.Label(card.body, text="", bg=BG_CELL, fg=ACCENT_TEXT, font=(UI_FAMILY, 8), anchor="w", wraplength=640, justify="left")
        self._provider_docs.pack(fill="x", pady=(0, 8))

        _divider(card.body, bg=BG_CELL, padx=0)

        k_body = _row("API Key")
        self._api_key_var = tk.StringVar()
        self._api_key_entry = _styled_entry(k_body, self._api_key_var, show="•")
        self._api_key_entry.pack(side="left", fill="x", expand=True, ipady=6)
        self._show_key_btn = AppleButton(
            k_body, text="Show", command=self._toggle_show_key, variant="secondary", font=(UI_FAMILY, 8, "bold"), padx=12, height=28, radius=7, bg_surface=BG_CELL
        )
        self._show_key_btn.pack(side="left", padx=(10, 0))

        _divider(card.body, bg=BG_CELL, padx=0)

        m_body = _row("Model Name")
        self._model_var = tk.StringVar()
        self._model_combo = ttk.Combobox(m_body, textvariable=self._model_var, style="Apple.TCombobox", font=FONT_UI)
        self._model_combo.pack(side="left", fill="x", expand=True)
        self._detect_models_btn = AppleButton(
            m_body, text="Detect Models", command=self._detect_models, variant="secondary", font=(UI_FAMILY, 8, "bold"), padx=12, height=28, radius=7, bg_surface=BG_CELL
        )
        self._detect_models_btn.pack(side="left", padx=(10, 0))

        _divider(card.body, bg=BG_CELL, padx=0)

        u_body = _row("Endpoint URL")
        self._url_var = tk.StringVar()
        _styled_entry(u_body, self._url_var).pack(fill="x", ipady=6)

        _divider(card.body, bg=BG_CELL, padx=0)

        h_body = _row("Custom Headers")
        self._headers_var = tk.StringVar()
        _styled_entry(h_body, self._headers_var, font=FONT_SMALL).pack(fill="x", ipady=6)

        tk.Label(
            tab,
            text="Base URLs automatically resolve to /v1/chat/completions. OpenCode Go auto-attaches x-opencode-session. Custom headers accept JSON.",
            bg=BG_GROUPED,
            fg=TEXT_MUTED,
            font=(UI_FAMILY, 8),
            anchor="w",
            wraplength=680,
            justify="left",
        ).pack(fill="x", pady=(10, 14), padx=(4, 0))

        btn_row = tk.Frame(tab, bg=BG_GROUPED)
        btn_row.pack(fill="x")
        AppleButton(
            btn_row, text="Save Changes", command=self._save_all, variant="primary", font=FONT_UI_BOLD, padx=20, height=34, radius=9, bg_surface=BG_GROUPED
        ).pack(side="left")
        AppleButton(
            btn_row, text="Test Connection", command=self._test_connection, variant="secondary", font=FONT_UI, padx=18, height=34, radius=9, bg_surface=BG_GROUPED
        ).pack(side="left", padx=(10, 0))

        self._conn_status = tk.Label(tab, text="", bg=BG_GROUPED, fg=TEXT_SECONDARY, font=FONT_SMALL, wraplength=680, justify="left", anchor="w")
        self._conn_status.pack(fill="x", pady=(12, 0), padx=(4, 0))

    # --- Page 3: Behavior ---
    def _build_behavior_page(self, tab: tk.Frame) -> None:
        _section_label(tab, "Writing Automation", pady=(0, 6))
        auto_card = RoundedCard(tab, bg_surface=BG_GROUPED, fill=BG_CELL, outline=BORDER, radius=14, pad_x=18, pad_y=6)
        auto_card.pack(fill="x")

        r1 = tk.Frame(auto_card.body, bg=BG_CELL, pady=10)
        r1.pack(fill="x")
        t1 = tk.Frame(r1, bg=BG_CELL)
        t1.pack(side="left", fill="x", expand=True)
        tk.Label(t1, text="Auto-open Suggestion Card", bg=BG_CELL, fg=TEXT_PRIMARY, font=FONT_UI_BOLD, anchor="w").pack(anchor="w")
        tk.Label(t1, text="Show full diff card when issues are found instead of a compact pill.", bg=BG_CELL, fg=TEXT_SECONDARY, font=(UI_FAMILY, 8), anchor="w").pack(anchor="w")
        self._auto_expand_var = tk.BooleanVar(value=self._cfg.auto_expand_card)
        AppleSwitch(r1, variable=self._auto_expand_var, bg_surface=BG_CELL).pack(side="right", padx=(10, 0))

        _divider(auto_card.body, bg=BG_CELL, padx=0)

        r2 = tk.Frame(auto_card.body, bg=BG_CELL, pady=10)
        r2.pack(fill="x")
        t2 = tk.Frame(r2, bg=BG_CELL)
        t2.pack(side="left", fill="x", expand=True)
        tk.Label(t2, text="Smart Sentence-Aware Debounce", bg=BG_CELL, fg=TEXT_PRIMARY, font=FONT_UI_BOLD, anchor="w").pack(anchor="w")
        tk.Label(t2, text="Faster after . ? !, waits longer mid-sentence, skips URLs and emails.", bg=BG_CELL, fg=TEXT_SECONDARY, font=(UI_FAMILY, 8), anchor="w").pack(anchor="w")
        self._smart_deb_var = tk.BooleanVar(value=self._cfg.smart_debounce)
        AppleSwitch(r2, variable=self._smart_deb_var, bg_surface=BG_CELL).pack(side="right", padx=(10, 0))

        _divider(auto_card.body, bg=BG_CELL, padx=0)

        r3 = tk.Frame(auto_card.body, bg=BG_CELL, pady=10)
        r3.pack(fill="x")
        tk.Label(r3, text="Quiet Writing Mode", bg=BG_CELL, fg=TEXT_PRIMARY, font=FONT_UI_BOLD).pack(side="left")
        self._notif_var = tk.StringVar(value=self._cfg.notification_mode)
        AppleSegmentedControl(
            r3,
            options=[("silent", "Silent"), ("balanced", "Balanced"), ("verbose", "Verbose")],
            variable=self._notif_var,
            bg_surface=BG_CELL,
            font=(UI_FAMILY, 8, "bold"),
            padx=11,
            height=28,
        ).pack(side="right")

        _divider(auto_card.body, bg=BG_CELL, padx=0)

        r4 = tk.Frame(auto_card.body, bg=BG_CELL, pady=10)
        r4.pack(fill="x")
        tk.Label(r4, text="Popup Position", bg=BG_CELL, fg=TEXT_PRIMARY, font=FONT_UI_BOLD).pack(side="left")
        self._pos_var = tk.StringVar(value=self._cfg.popup_position)
        AppleSegmentedControl(
            r4,
            options=[("caret", "Near Caret"), ("bottom_right", "Bottom-Right")],
            variable=self._pos_var,
            bg_surface=BG_CELL,
            font=(UI_FAMILY, 8, "bold"),
            padx=11,
            height=28,
        ).pack(side="right")

        _divider(auto_card.body, bg=BG_CELL, padx=0)

        r5 = tk.Frame(auto_card.body, bg=BG_CELL, pady=8)
        r5.pack(fill="x")
        tk.Label(r5, text="Typing Pause Delay (ms)", bg=BG_CELL, fg=TEXT_PRIMARY, font=FONT_UI_BOLD).pack(side="left")
        self._debounce_var = tk.IntVar(value=self._cfg.debounce_ms)
        tk.Scale(
            r5,
            from_=500,
            to=3000,
            resolution=100,
            orient="horizontal",
            variable=self._debounce_var,
            bg=BG_CELL,
            fg=TEXT_SECONDARY,
            troughcolor=BG_INPUT,
            activebackground=ACCENT,
            highlightthickness=0,
            bd=0,
            length=220,
        ).pack(side="right")

        _section_label(tab, "Apps & Glossary")
        apps_card = RoundedCard(tab, bg_surface=BG_GROUPED, fill=BG_CELL, outline=BORDER, radius=14, pad_x=18, pad_y=6)
        apps_card.pack(fill="x")

        e1 = tk.Frame(apps_card.body, bg=BG_CELL, pady=10)
        e1.pack(fill="x")
        tk.Label(e1, text="Excluded Apps", bg=BG_CELL, fg=TEXT_PRIMARY, font=FONT_UI_BOLD, width=16, anchor="w").pack(side="left")
        self._excluded_var = tk.StringVar()
        _styled_entry(e1, self._excluded_var, font=FONT_SMALL).pack(side="left", fill="x", expand=True, ipady=5)

        _divider(apps_card.body, bg=BG_CELL, padx=0)

        e2 = tk.Frame(apps_card.body, bg=BG_CELL, pady=10)
        e2.pack(fill="x")
        tk.Label(e2, text="Protected Terms", bg=BG_CELL, fg=TEXT_PRIMARY, font=FONT_UI_BOLD, width=16, anchor="w").pack(side="left")
        self._glossary_var = tk.StringVar()
        _styled_entry(e2, self._glossary_var, font=FONT_SMALL).pack(side="left", fill="x", expand=True, ipady=5)

        _divider(apps_card.body, bg=BG_CELL, padx=0)

        e3 = tk.Frame(apps_card.body, bg=BG_CELL, pady=10)
        e3.pack(fill="x")
        tk.Label(e3, text="Launch at Windows Startup", bg=BG_CELL, fg=TEXT_PRIMARY, font=FONT_UI_BOLD).pack(side="left")
        self._startup_var = tk.BooleanVar(value=self._is_startup_on())
        AppleSwitch(e3, variable=self._startup_var, command=self._handle_startup_toggle, bg_surface=BG_CELL).pack(side="right")

        foot = tk.Frame(tab, bg=BG_GROUPED)
        foot.pack(fill="x", pady=(14, 0))
        AppleButton(
            foot, text="Save Behavior Settings", command=self._save_all, variant="primary", font=FONT_UI_BOLD, padx=20, height=34, radius=9, bg_surface=BG_GROUPED
        ).pack(side="left")
        self._beh_status = tk.Label(foot, text="", bg=BG_GROUPED, fg=INS_FG, font=FONT_SMALL)
        self._beh_status.pack(side="left", padx=(12, 0))

    # --- Page 4: History ---
    def _build_history_page(self, tab: tk.Frame) -> None:
        hdr = tk.Frame(tab, bg=BG_GROUPED)
        hdr.pack(fill="x", pady=(0, 8))
        tk.Label(hdr, text="SESSION CORRECTIONS", bg=BG_GROUPED, fg=TEXT_MUTED, font=FONT_SECTION).pack(side="left", padx=(4, 0))
        AppleButton(
            hdr, text="Copy Selected", command=self._copy_selected_history, variant="secondary", font=(UI_FAMILY, 8, "bold"), padx=12, height=28, radius=7, bg_surface=BG_GROUPED
        ).pack(side="right")

        card = RoundedCard(tab, bg_surface=BG_GROUPED, fill=BG_CELL, outline=BORDER, radius=14, pad_x=12, pad_y=10)
        card.pack(fill="both", expand=True)
        self._hist_list = tk.Listbox(
            card.body,
            bg=BG_CELL,
            fg=TEXT_PRIMARY,
            selectbackground=ACCENT_SOFT,
            selectforeground=ACCENT_TEXT,
            font=FONT_SMALL,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            activestyle="none",
        )
        self._hist_list.pack(fill="both", expand=True)
        self._hist_list.bind("<Double-Button-1>", lambda _e: self._copy_selected_history())

        self._hist_status = tk.Label(tab, text="No corrections recorded yet this session.", bg=BG_GROUPED, fg=TEXT_SECONDARY, font=FONT_SMALL, anchor="w")
        self._hist_status.pack(fill="x", pady=(10, 0), padx=(4, 0))

    # --- Public & Action Methods ---
    def add_history_entry(self, result: GrammarResult) -> None:
        if result.error or not result.has_issues:
            return
        self._history.insert(0, result)
        if len(self._history) > 50:
            self._history.pop()
        ts = time.strftime("%H:%M:%S")
        short_orig = result.original.replace("\n", " ")[:48]
        short_corr = result.corrected.replace("\n", " ")[:60]
        self._hist_list.insert(0, f"[{ts}]  ({result.mode})   {short_orig}   →   {short_corr}")
        if self._hist_list.size() > 50:
            self._hist_list.delete(50, "end")
        self._hist_status.configure(
            text=f"{len(self._history)} correction(s) this session. Double-click a row to copy.", fg=TEXT_SECONDARY
        )

    def _copy_selected_history(self) -> None:
        sel = self._hist_list.curselection()
        if not sel:
            return
        idx = sel[0]
        if 0 <= idx < len(self._history):
            set_clipboard_text(self._history[idx].corrected)
            self._hist_status.configure(text="Copied corrected text to clipboard.", fg=INS_FG)

    def _detect_models(self) -> None:
        try:
            cfg = self._build_draft_config()
        except ValueError as exc:
            self._conn_status.configure(text=str(exc), fg=ERR)
            return
        provider = cfg.provider
        self._conn_status.configure(text=f"Discovering models for {provider}...", fg=WARN)

        def _worker() -> None:
            try:
                models = discover_provider_models(cfg, provider)
            except Exception as exc:
                self.win.after(0, lambda e=str(exc): self._conn_status.configure(text=f"Could not fetch models: {e}", fg=ERR))
                return

            def _apply() -> None:
                if not models:
                    hint = " Run: ollama pull qwen2.5:3b" if provider == "ollama" else ""
                    self._conn_status.configure(text=f"Connected, but no chat models were returned.{hint}", fg=WARN)
                    return
                self._model_combo["values"] = models
                if self._model_var.get().strip() not in models:
                    self._model_var.set(models[0])
                preview = ", ".join(models[:6]) + ("..." if len(models) > 6 else "")
                self._conn_status.configure(text=f"Found {len(models)} model(s): {preview}", fg=INS_FG)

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
        return target

    def _quick_save_toggle(self) -> None:
        self._cfg.realtime_enabled = bool(self._realtime_var.get())
        self._status_lbl.configure(
            text="Realtime" if self._cfg.realtime_enabled else "Paused",
            fg=INS_FG if self._cfg.realtime_enabled else TEXT_SECONDARY,
        )
        self._on_save_config(self._cfg)

    def _save_all(self) -> None:
        try:
            cfg = self._build_draft_config(mutate_live=True)
        except ValueError as exc:
            self._conn_status.configure(text=str(exc), fg=ERR)
            return
        self._on_save_config(cfg)
        self._conn_status.configure(text="Settings saved.", fg=INS_FG)
        self._beh_status.configure(text="Behavior settings saved.", fg=INS_FG)

    def _handle_startup_toggle(self) -> None:
        ok = self._on_toggle_startup(bool(self._startup_var.get()))
        if ok:
            state = "enabled" if self._startup_var.get() else "disabled"
            self._beh_status.configure(text=f"Windows Startup {state}.", fg=INS_FG)
        else:
            self._beh_status.configure(text="Could not update Windows Startup registry.", fg=ERR)

    def _test_connection(self) -> None:
        try:
            cfg = self._build_draft_config()
        except ValueError as exc:
            self._conn_status.configure(text=str(exc), fg=ERR)
            return
        self._conn_status.configure(text="Testing connection...", fg=WARN)

        def _done(res: GrammarResult) -> None:
            if res.error:
                self._conn_status.configure(text=f"Failed: {res.error}", fg=ERR)
            else:
                self._conn_status.configure(text=f"Connected ({res.latency_ms} ms) — Output: {res.corrected}", fg=INS_FG)
            self.refresh_stats()

        self._on_test_check("He go to school yesterday.", "fix", cfg, _done)

    def _run_playground(self, custom_instruction: str = "") -> None:
        text = self._play_input.get("1.0", "end").strip()
        if not text:
            return
        try:
            cfg = self._build_draft_config()
        except ValueError as exc:
            self._play_meta.configure(text=f"Invalid settings: {exc}", fg=ERR)
            return
        mode = self._play_mode.get()
        self._play_btn.configure(state="disabled", text="Checking...")
        self._play_meta.configure(text="Applying refinement..." if custom_instruction else "Checking with AI...", fg=WARN)
        self._play_stats_badge.configure(text="")

        def _done(res: GrammarResult) -> None:
            self._play_btn.configure(state="normal", text="Check Now")
            self._last_play_result = res
            if res.error:
                self._last_play_corrected = ""
                self._play_meta.configure(text="Error during check.", fg=ERR)
                self._play_stats_badge.configure(text=res.provider)
            else:
                self._last_play_corrected = res.corrected
                self._play_view_mode = "clean" if res.mode == "th_en" else "diff"
                self._play_meta.configure(text=res.summary or "Ready.", fg=TEXT_SECONDARY)
                cache_str = "cached" if res.cached else f"{res.latency_ms} ms"
                tok_str = f" · {res.tokens_used} tok" if res.tokens_used else ""
                self._play_stats_badge.configure(text=f"{res.provider} · {cache_str}{tok_str}")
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
        if self._active_page == "play":
            self._activity_lbl.configure(text=text)

    def refresh_stats(self, snooze_mins_left: int = 0) -> None:
        st = self._get_stats()
        self._sb_provider_lbl.configure(text=PROVIDER_DEFAULTS.get(self._cfg.provider, {}).get("label", self._cfg.provider))
        self._sb_stats_lbl.configure(text=f"{st.total_requests} checks · {st.cache_hits} cached · {st.total_tokens} tok")
        if snooze_mins_left > 0:
            self._realtime_var.set(False)
            self._status_lbl.configure(text=f"Snoozed ({snooze_mins_left}m)", fg=WARN)
        else:
            self._realtime_var.set(self._cfg.realtime_enabled)
            self._status_lbl.configure(
                text="Realtime" if self._cfg.realtime_enabled else "Paused",
                fg=INS_FG if self._cfg.realtime_enabled else TEXT_SECONDARY,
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
