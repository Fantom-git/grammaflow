"""Apple HIG semantic color tokens, live appearance switching, and 4x supersampled Pillow helpers."""

from __future__ import annotations

import sys
from collections import OrderedDict
from dataclasses import dataclass
from typing import Dict, Tuple

from PIL import Image, ImageDraw, ImageFilter, ImageTk

from make_icon import render_brand_icon


@dataclass(frozen=True)
class ThemePalette:
    is_dark: bool
    bg_grouped: str
    bg_sidebar: str
    bg_cell: str
    bg_cell_alt: str
    bg_input: str
    border: str
    border_strong: str
    separator: str
    sidebar_hover: str
    accent: str
    accent_fill: str
    accent_hover: str
    accent_text: str
    accent_soft: str
    text_primary: str
    text_secondary: str
    text_muted: str
    text_on_accent: str
    segment_track: str
    segment_selected: str
    segment_border: str
    switch_on: str
    switch_off: str
    del_fg: str
    del_bg: str
    ins_fg: str
    ins_bg: str
    warn: str
    warn_bg: str
    err: str
    err_fill: str
    btn_sec_bg: str
    btn_sec_hover: str
    btn_ghost_hover: str
    btn_disabled_primary: str
    keycap_bg: str
    keycap_border: str


LIGHT_THEME = ThemePalette(
    is_dark=False,
    bg_grouped="#F5F5F7",
    bg_sidebar="#EBEBEF",
    bg_cell="#FFFFFF",
    bg_cell_alt="#F8F8FA",
    bg_input="#F2F2F5",
    border="#DCDCE2",
    border_strong="#CFCFD6",
    separator="#E6E6EC",
    sidebar_hover="#E0E0E6",
    accent="#007AFF",
    accent_fill="#0071EC",
    accent_hover="#005FCC",
    accent_text="#0062CE",
    accent_soft="#E5F1FF",
    text_primary="#111113",
    text_secondary="#48484E",
    text_muted="#5E5E66",
    text_on_accent="#FFFFFF",
    segment_track="#E6E6EC",
    segment_selected="#FFFFFF",
    segment_border="#D4D4DC",
    switch_on="#34C759",
    switch_off="#D1D1D6",
    del_fg="#B42318",
    del_bg="#FEE4E2",
    ins_fg="#15803D",
    ins_bg="#DCFCE7",
    warn="#B45309",
    warn_bg="#FEF3C7",
    err="#C81E1E",
    err_fill="#DE332A",
    btn_sec_bg="#E8E8EE",
    btn_sec_hover="#DDDDE5",
    btn_ghost_hover="#EBEBF0",
    btn_disabled_primary="#D1D1D6",
    keycap_bg="#FFFFFF",
    keycap_border="#CFCFD6",
)

DARK_THEME = ThemePalette(
    is_dark=True,
    bg_grouped="#111113",
    bg_sidebar="#18181B",
    bg_cell="#1D1D20",
    bg_cell_alt="#232327",
    bg_input="#141416",
    border="#2E2E32",
    border_strong="#3A3A40",
    separator="#2A2A2F",
    sidebar_hover="#232327",
    accent="#0A84FF",
    accent_fill="#0974DF",
    accent_hover="#1F85F2",
    accent_text="#55A8FF",
    accent_soft="#122B46",
    text_primary="#F5F5F7",
    text_secondary="#AEAEB4",
    text_muted="#9898A0",
    text_on_accent="#FFFFFF",
    segment_track="#28282C",
    segment_selected="#3F3F46",
    segment_border="#4E4E56",
    switch_on="#30D158",
    switch_off="#3A3A3E",
    del_fg="#FF8A84",
    del_bg="#3A191B",
    ins_fg="#63E686",
    ins_bg="#16331F",
    warn="#FFD60A",
    warn_bg="#332908",
    err="#FF7870",
    err_fill="#D83B31",
    btn_sec_bg="#2A2A2F",
    btn_sec_hover="#35353C",
    btn_ghost_hover="#28282D",
    btn_disabled_primary="#2A2A2F",
    keycap_bg="#232327",
    keycap_border="#3A3A40",
)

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


def detect_windows_dark_mode() -> bool:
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


def resolve_is_dark(appearance: str = "system") -> bool:
    mode = (appearance or "system").strip().lower()
    if mode == "light":
        return False
    if mode == "dark":
        return True
    return detect_windows_dark_mode()


_CURRENT_APPEARANCE: str = "system"
_CURRENT_THEME: ThemePalette = DARK_THEME if resolve_is_dark("system") else LIGHT_THEME

# --- Image Caches ---
_ICON_CACHE: Dict[Tuple[str, str, int], ImageTk.PhotoImage] = {}
_BRAND_CACHE: Dict[Tuple[int, bool], ImageTk.PhotoImage] = {}
_RR_CACHE: "OrderedDict[Tuple, ImageTk.PhotoImage]" = OrderedDict()
_RR_CACHE_MAX = 256


def get_theme() -> ThemePalette:
    return _CURRENT_THEME


def get_appearance() -> str:
    return _CURRENT_APPEARANCE


def clear_render_caches() -> None:
    _ICON_CACHE.clear()
    _BRAND_CACHE.clear()
    _RR_CACHE.clear()


def set_appearance(appearance: str) -> bool:
    """Update active appearance ('system' | 'light' | 'dark'). Returns True if palette changed."""
    global _CURRENT_APPEARANCE, _CURRENT_THEME
    mode = (appearance or "system").strip().lower()
    if mode not in ("system", "light", "dark"):
        mode = "system"
    _CURRENT_APPEARANCE = mode
    want_dark = resolve_is_dark(mode)
    if want_dark == _CURRENT_THEME.is_dark:
        return False
    _CURRENT_THEME = DARK_THEME if want_dark else LIGHT_THEME
    clear_render_caches()
    return True


def hex_to_rgb(color: str) -> Tuple[int, int, int]:
    h = color.lstrip("#")
    if len(h) != 6:
        return (28, 28, 30)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _relative_luminance(hex_color: str) -> float:
    r, g, b = [c / 255.0 for c in hex_to_rgb(hex_color)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    """Compute WCAG 2.1 contrast ratio between two hex colors."""
    l1 = _relative_luminance(fg_hex)
    l2 = _relative_luminance(bg_hex)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def rr_photo(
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
    t = get_theme()
    w = max(4, int(width))
    h = max(4, int(height))
    r = max(0.0, min(float(radius), w / 2.0, h / 2.0))
    key = (w, h, round(r, 1), fill, outline, outline_w, bg, top_highlight, t.is_dark)
    cached = _RR_CACHE.get(key)
    if cached is not None:
        _RR_CACHE.move_to_end(key)
        return cached

    scale = 4 if (w <= 280 and h <= 80) else 2
    sw, sh = w * scale, h * scale
    sr = r * scale
    base_rgba = (*hex_to_rgb(bg), 255) if bg else (0, 0, 0, 0)
    img = Image.new("RGBA", (sw, sh), base_rgba)
    d = ImageDraw.Draw(img)

    ow = max(1, outline_w * scale) if outline else 0
    inset = (ow / 2.0) if outline else 0.0
    d.rounded_rectangle(
        [inset, inset, sw - 1 - inset, sh - 1 - inset],
        radius=max(0.0, sr - inset),
        fill=(*hex_to_rgb(fill), 255),
        outline=(*hex_to_rgb(outline), 255) if outline else None,
        width=ow,
    )
    if top_highlight and h >= 28:
        hl_alpha = 20 if t.is_dark else 180
        y_top = max(scale, int(inset + scale))
        x_pad = int(max(sr * 0.72, 6 * scale))
        if sw - x_pad > x_pad:
            hl = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
            hd = ImageDraw.Draw(hl)
            hd.line(
                [(x_pad, y_top), (sw - x_pad, y_top)],
                fill=(255, 255, 255, hl_alpha),
                width=max(1, scale // 2),
            )
            img = Image.alpha_composite(img, hl)

    out = img.resize((w, h), Image.Resampling.LANCZOS)
    photo = ImageTk.PhotoImage(out)
    _RR_CACHE[key] = photo
    while len(_RR_CACHE) > _RR_CACHE_MAX:
        _RR_CACHE.popitem(last=False)
    return photo


def switch_photo(width: int, height: int, on: bool, focused: bool) -> ImageTk.PhotoImage:
    t = get_theme()
    key = ("switch", width, height, on, focused, t.is_dark)
    cached = _RR_CACHE.get(key)
    if cached is not None:
        _RR_CACHE.move_to_end(key)
        return cached

    scale = 4
    sw, sh = width * scale, height * scale
    img = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    track = t.switch_on if on else t.switch_off
    outline = (*hex_to_rgb(t.accent), 255) if focused else None
    d.rounded_rectangle(
        [scale, scale, sw - scale - 1, sh - scale - 1],
        radius=(sh - 2 * scale) / 2.0,
        fill=(*hex_to_rgb(track), 255),
        outline=outline,
        width=max(2, int(1.5 * scale)) if focused else 0,
    )

    pad = 3 * scale
    knob_d = sh - pad * 2
    kx = sw - pad - knob_d if on else pad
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


def get_brand_photo(size: int, active: bool = True) -> ImageTk.PhotoImage:
    key = (size, active)
    cached = _BRAND_CACHE.get(key)
    if cached is not None:
        return cached
    photo = ImageTk.PhotoImage(render_brand_icon(size=size, active=active, supersample=4))
    _BRAND_CACHE[key] = photo
    return photo


def render_icon(name: str, color: str, size: int = 16) -> ImageTk.PhotoImage:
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
    elif name == "sparkles":
        star = [
            (mid, pad),
            (mid + int(1.5 * scale), mid - int(1.5 * scale)),
            (s - pad, mid),
            (mid + int(1.5 * scale), mid + int(1.5 * scale)),
            (mid, s - pad),
            (mid - int(1.5 * scale), mid + int(1.5 * scale)),
            (pad, mid),
            (mid - int(1.5 * scale), mid - int(1.5 * scale)),
        ]
        d.polygon(star, fill=color)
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
    elif name == "shield":
        pts = [
            (mid, pad),
            (s - pad, pad + int(2.0 * scale)),
            (s - pad, int(8.2 * scale)),
            (mid, s - pad),
            (pad, int(8.2 * scale)),
            (pad, pad + int(2.0 * scale)),
        ]
        d.polygon(pts, outline=color, width=w)
        d.line([(int(5.6 * scale), mid), (int(7.4 * scale), int(9.8 * scale)), (int(10.6 * scale), int(6.2 * scale))], fill=color, width=w)
    elif name == "search":
        r = int(4.0 * scale)
        cx, cy = int(6.8 * scale), int(6.8 * scale)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=color, width=w)
        d.line([(cx + int(2.9 * scale), cy + int(2.9 * scale)), (s - pad, s - pad)], fill=color, width=w)
    elif name == "dot":
        r = int(4.2 * scale)
        d.ellipse([mid - r, mid - r, mid + r, mid + r], fill=color)

    photo = ImageTk.PhotoImage(img.resize((size, size), Image.Resampling.LANCZOS))
    _ICON_CACHE[key] = photo
    return photo
