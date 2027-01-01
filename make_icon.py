"""Brand mark renderer and multi-resolution icon generator for GrammaFlow.

Single source of truth for the Windows app icon (grammaflow.ico), taskbar/titlebar
iconphoto, System Tray active/paused icons, and in-app UI brand badges.

Design: Preserves GrammaFlow's signature four-point concave sparkle mark while
refining it into a layered Apple-HIG-style continuous squircle app icon with
smooth quadratic Bezier curves, optical centering, subtle radial depth, and a
companion micro-sparkle.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import List, Tuple

from PIL import Image, ImageChops, ImageDraw, ImageFilter


def _squircle_points(
    size: int,
    pad_ratio: float = 0.04,
    power: float = 4.6,
    steps: int = 256,
) -> List[Tuple[float, float]]:
    """Sample a smooth Apple-style continuous superellipse perimeter."""
    cx = cy = (size - 1) / 2.0
    r = size * (0.5 - pad_ratio)
    exp = 2.0 / power
    pts: List[Tuple[float, float]] = []
    for i in range(steps):
        theta = (2.0 * math.pi * i) / steps
        ct = math.cos(theta)
        st = math.sin(theta)
        x = cx + r * math.copysign(abs(ct) ** exp, ct)
        y = cy + r * math.copysign(abs(st) ** exp, st)
        pts.append((x, y))
    return pts


def _make_squircle_mask(size: int, pad_ratio: float = 0.04, power: float = 4.6) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    draw.polygon(_squircle_points(size, pad_ratio=pad_ratio, power=power), fill=255)
    return mask


def _quad_bezier(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    steps: int = 28,
) -> List[Tuple[float, float]]:
    pts: List[Tuple[float, float]] = []
    for i in range(steps):
        t = i / steps
        mt = 1.0 - t
        x = mt * mt * p0[0] + 2.0 * mt * t * p1[0] + t * t * p2[0]
        y = mt * mt * p0[1] + 2.0 * mt * t * p1[1] + t * t * p2[1]
        pts.append((x, y))
    return pts


def _sparkle_points(
    cx: float,
    cy: float,
    radius: float,
    waist_ratio: float = 0.25,
    tip_softness: float = 0.032,
    steps_per_arc: int = 32,
) -> List[Tuple[float, float]]:
    """Build a crisp, optically balanced concave 4-point sparkle polygon.

    Uses four quadratic Bezier arcs with subtle softened tips so the star reads
    smoothly at both 256 px and 16 px without harsh needle artifacts.
    """
    r = radius
    w = radius * waist_ratio
    t_off = radius * tip_softness

    # Slight twin-point chamfer at each cardinal tip keeps highlights tactile
    cardinals = [
        ((cx - t_off, cy - r), (cx + t_off, cy - r)),  # top
        ((cx + r, cy - t_off), (cx + r, cy + t_off)),  # right
        ((cx + t_off, cy + r), (cx - t_off, cy + r)),  # bottom
        ((cx - r, cy + t_off), (cx - r, cy - t_off)),  # left
    ]
    waists = [
        (cx + w, cy - w),  # top-right control
        (cx + w, cy + w),  # bottom-right control
        (cx - w, cy + w),  # bottom-left control
        (cx - w, cy - w),  # top-left control
    ]

    pts: List[Tuple[float, float]] = []
    for i in range(4):
        tip_in, tip_out = cardinals[i]
        next_tip_in, _ = cardinals[(i + 1) % 4]
        pts.append(tip_in)
        pts.append(tip_out)
        pts.extend(_quad_bezier(tip_out, waists[i], next_tip_in, steps=steps_per_arc)[1:])
    return pts


def _vertical_gradient(
    size: int,
    top_rgb: Tuple[int, int, int],
    mid_rgb: Tuple[int, int, int],
    bot_rgb: Tuple[int, int, int],
) -> Image.Image:
    """Smooth 3-stop vertical gradient RGBA canvas."""
    grad = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(grad)
    denom = max(1, size - 1)
    for y in range(size):
        t = y / denom
        if t < 0.5:
            u = t * 2.0
            r = int(top_rgb[0] * (1.0 - u) + mid_rgb[0] * u)
            g = int(top_rgb[1] * (1.0 - u) + mid_rgb[1] * u)
            b = int(top_rgb[2] * (1.0 - u) + mid_rgb[2] * u)
        else:
            u = (t - 0.5) * 2.0
            r = int(mid_rgb[0] * (1.0 - u) + bot_rgb[0] * u)
            g = int(mid_rgb[1] * (1.0 - u) + bot_rgb[1] * u)
            b = int(mid_rgb[2] * (1.0 - u) + bot_rgb[2] * u)
        draw.line([(0, y), (size, y)], fill=(r, g, b, 255))
    return grad


def _make_radial_glow(
    size: int,
    cx_ratio: float,
    cy_ratio: float,
    radius_ratio: float,
    rgb: Tuple[int, int, int],
    max_alpha: int,
) -> Image.Image:
    """Create a soft feathered radial highlight layer."""
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(glow)
    cx = size * cx_ratio
    cy = size * cy_ratio
    r = size * radius_ratio
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(rgb[0], rgb[1], rgb[2], max_alpha))
    return glow.filter(ImageFilter.GaussianBlur(radius=max(1.0, size * 0.16)))


def _make_badge(
    size: int,
    top_rgb: Tuple[int, int, int],
    mid_rgb: Tuple[int, int, int],
    bot_rgb: Tuple[int, int, int],
    glow_rgb: Tuple[int, int, int],
    glow_alpha: int = 86,
    rim_alpha: int = 62,
    rim_rgb: Tuple[int, int, int] = (255, 255, 255),
) -> Tuple[Image.Image, Image.Image]:
    grad = _vertical_gradient(size, top_rgb, mid_rgb, bot_rgb)
    glow = _make_radial_glow(size, cx_ratio=0.5, cy_ratio=0.34, radius_ratio=0.34, rgb=glow_rgb, max_alpha=glow_alpha)
    surface = Image.alpha_composite(grad, glow)

    mask = _make_squircle_mask(size, pad_ratio=0.04, power=4.6)
    empty = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    badge = Image.composite(surface, empty, mask)

    # Subtle top specular sheen for Apple-style tactile depth
    hi_h = int(size * 0.42)
    sheen = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    s_draw = ImageDraw.Draw(sheen)
    for y in range(hi_h):
        alpha = int(44 * (1.0 - y / max(1, hi_h)) ** 1.85)
        s_draw.line([(0, y), (size, y)], fill=(255, 255, 255, alpha))
    badge = Image.alpha_composite(badge, Image.composite(sheen, empty, mask))

    # Crisp inner glass rim highlight
    inner_mask = _make_squircle_mask(size, pad_ratio=0.056, power=4.6)
    rim_mask = ImageChops.subtract(mask, inner_mask)
    rim_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    rim_layer.paste(Image.new("RGBA", (size, size), (*rim_rgb, rim_alpha)), (0, 0), rim_mask)
    return Image.alpha_composite(badge, rim_layer), mask


def _draw_filled_sparkle(
    size: int,
    cx: float,
    cy: float,
    radius: float,
    top_rgba: Tuple[int, int, int, int],
    bot_rgba: Tuple[int, int, int, int],
    waist_ratio: float = 0.25,
    tip_softness: float = 0.032,
) -> Image.Image:
    """Render a smooth vertical-gradient sparkle onto a transparent RGBA layer."""
    mask = Image.new("L", (size, size), 0)
    md = ImageDraw.Draw(mask)
    pts = _sparkle_points(cx, cy, radius, waist_ratio=waist_ratio, tip_softness=tip_softness)
    md.polygon(pts, fill=255)

    fill = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fill)
    y0 = max(0, int(cy - radius))
    y1 = min(size - 1, int(cy + radius))
    span = max(1, y1 - y0)
    for y in range(y0, y1 + 1):
        t = (y - y0) / span
        r = int(top_rgba[0] * (1.0 - t) + bot_rgba[0] * t)
        g = int(top_rgba[1] * (1.0 - t) + bot_rgba[1] * t)
        b = int(top_rgba[2] * (1.0 - t) + bot_rgba[2] * t)
        a = int(top_rgba[3] * (1.0 - t) + bot_rgba[3] * t)
        fd.line([(0, y), (size, y)], fill=(r, g, b, a))

    return Image.composite(fill, Image.new("RGBA", (size, size), (0, 0, 0, 0)), mask)


def render_brand_glyph(
    size: int = 24,
    color: Tuple[int, int, int] = (10, 132, 255),
    with_companion: bool = True,
    supersample: int = 6,
) -> Image.Image:
    """Render the bare transparent-background dual 4-point sparkle glyph."""
    s = max(128, min(1024, size * max(1, supersample)))
    base = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    if with_companion and size >= 18:
        main = _draw_filled_sparkle(
            s, cx=s * 0.44, cy=s * 0.54, radius=s * 0.36,
            top_rgba=(*color, 255), bot_rgba=(*color, 255), waist_ratio=0.26,
        )
        comp = _draw_filled_sparkle(
            s, cx=s * 0.77, cy=s * 0.25, radius=s * 0.145,
            top_rgba=(*color, 235), bot_rgba=(*color, 235), waist_ratio=0.28,
        )
        base = Image.alpha_composite(base, comp)
        base = Image.alpha_composite(base, main)
    else:
        main = _draw_filled_sparkle(
            s, cx=s * 0.5, cy=s * 0.5, radius=s * 0.41,
            top_rgba=(*color, 255), bot_rgba=(*color, 255), waist_ratio=0.27,
        )
        base = Image.alpha_composite(base, main)
    return base.resize((size, size), Image.Resampling.LANCZOS)


def render_brand_icon(
    size: int = 256,
    active: bool = True,
    variant: str = "default",
    supersample: int = 4,
) -> Image.Image:
    """Render the GrammaFlow dual 4-point sparkle squircle mark at exact RGBA size.

    Variants (per Apple app-icon guidelines):
    - ``default``: Luminous Apple blue squircle + white/ice-blue sparkle (gray when paused).
    - ``dark``: Deep graphite squircle + glowing blue rim & crisp blue-white sparkle.
    - ``tinted``: Neutral slate monochrome squircle + clean translucent white sparkle.
    - ``glyph``: Transparent-background crisp sparkle glyph only.
    """
    if variant == "glyph":
        glyph_rgb = (10, 132, 255) if active else (142, 142, 147)
        return render_brand_glyph(size=size, color=glyph_rgb, with_companion=(size >= 18), supersample=max(4, supersample))

    render_size = max(160, min(1024, size * max(1, supersample)))
    s = render_size

    if not active:
        badge, mask = _make_badge(
            s,
            top_rgb=(156, 156, 162),
            mid_rgb=(124, 124, 130),
            bot_rgb=(88, 88, 94),
            glow_rgb=(210, 210, 216),
            glow_alpha=52,
            rim_alpha=52,
        )
        hero_top, hero_bot = (255, 255, 255, 248), (229, 229, 234, 242)
        comp_top, comp_bot = (255, 255, 255, 210), (229, 229, 234, 195)
        shadow_alpha = 46
    elif variant == "dark":
        badge, mask = _make_badge(
            s,
            top_rgb=(44, 44, 48),
            mid_rgb=(28, 28, 30),
            bot_rgb=(16, 16, 18),
            glow_rgb=(10, 132, 255),
            glow_alpha=88,
            rim_alpha=72,
            rim_rgb=(90, 178, 255),
        )
        hero_top, hero_bot = (130, 206, 255, 255), (10, 132, 255, 255)
        comp_top, comp_bot = (195, 232, 255, 245), (56, 182, 255, 235)
        shadow_alpha = 90
    elif variant == "tinted":
        badge, mask = _make_badge(
            s,
            top_rgb=(72, 118, 176),
            mid_rgb=(50, 92, 148),
            bot_rgb=(32, 64, 110),
            glow_rgb=(176, 214, 255),
            glow_alpha=68,
            rim_alpha=60,
        )
        hero_top, hero_bot = (232, 244, 255, 252), (192, 222, 255, 240)
        comp_top, comp_bot = (232, 244, 255, 215), (192, 222, 255, 200)
        shadow_alpha = 52
    else:
        badge, mask = _make_badge(
            s,
            top_rgb=(56, 182, 255),
            mid_rgb=(10, 132, 255),
            bot_rgb=(0, 74, 198),
            glow_rgb=(162, 224, 255),
            glow_alpha=84,
            rim_alpha=52,
        )
        hero_top, hero_bot = (255, 255, 255, 255), (222, 239, 255, 255)
        comp_top, comp_bot = (255, 255, 255, 240), (208, 233, 255, 228)
        shadow_alpha = 68

    # Optical sizing: bold centered single star at <= 18 px; dual sparkle at >= 20 px
    if size <= 18:
        hero_cx, hero_cy, hero_r = s * 0.5, s * 0.5, s * 0.365
        waist = 0.295
        soft = 0.044
        show_companion = False
        comp_cx, comp_cy, comp_r = s * 0.720, s * 0.285, s * 0.106
    else:
        hero_cx, hero_cy, hero_r = s * 0.455, s * 0.542, s * 0.305
        waist = 0.265
        soft = 0.038
        show_companion = True
        comp_cx, comp_cy, comp_r = s * 0.720, s * 0.285, s * 0.106

    hero = _draw_filled_sparkle(
        s, cx=hero_cx, cy=hero_cy, radius=hero_r,
        top_rgba=hero_top, bot_rgba=hero_bot, waist_ratio=waist, tip_softness=soft,
    )

    fg = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    if show_companion:
        comp = _draw_filled_sparkle(
            s, cx=comp_cx, cy=comp_cy, radius=comp_r,
            top_rgba=comp_top, bot_rgba=comp_bot, waist_ratio=0.27, tip_softness=0.036,
        )
        fg = Image.alpha_composite(fg, comp)
    fg = Image.alpha_composite(fg, hero)

    # Soft downward contact shadow for subtle layered elevation inside the squircle
    _, _, _, fg_alpha = fg.split()
    shadow_layer = Image.new("RGBA", (s, s), (0, 18, 60, 0))
    shadow_layer.putalpha(fg_alpha.point(lambda a: int(a * (shadow_alpha / 255.0))))
    shifted = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    dy = max(2, int(s * 0.022))
    shifted.paste(shadow_layer, (0, dy))
    blurred_shadow = shifted.filter(ImageFilter.GaussianBlur(radius=max(2.0, s * 0.028)))
    empty = Image.new("RGBA", (s, s), (0, 0, 0, 0))

    result = Image.alpha_composite(badge, Image.composite(blurred_shadow, empty, mask))
    result = Image.alpha_composite(result, fg)
    if result.size != (size, size):
        result = result.resize((size, size), Image.Resampling.LANCZOS)
    return result


def generate_app_icon(out_path: Path) -> Path:
    """Write a crisp multi-resolution grammaflow.ico for Windows shortcuts and .exe builds."""
    img = render_brand_icon(size=256, active=True, supersample=3)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(
        out_path,
        format="ICO",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
    )
    return out_path


def generate_tray_icon(out_path: Path, active: bool = True) -> Path:
    """Write a crisp active/paused Windows System Tray .ico file."""
    img = render_brand_icon(size=64, active=active, supersample=4)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="ICO", sizes=[(64, 64), (32, 32), (16, 16)])
    return out_path


if __name__ == "__main__":
    target = Path(__file__).resolve().parent / "grammaflow.ico"
    generate_app_icon(target)
    print(f"Generated {target}")
