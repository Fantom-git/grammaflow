"""Modular Apple HIG-inspired UI package for GrammaFlow."""

from __future__ import annotations

from ui.dashboard import DashboardWindow
from ui.floating import FloatingCard, FloatingPill
from ui.theme import (
    DARK_THEME,
    LIGHT_THEME,
    ThemePalette,
    contrast_ratio,
    detect_windows_dark_mode,
    get_appearance,
    get_theme,
    resolve_is_dark,
    set_appearance,
)

__all__ = [
    "DARK_THEME",
    "LIGHT_THEME",
    "DashboardWindow",
    "FloatingCard",
    "FloatingPill",
    "ThemePalette",
    "contrast_ratio",
    "detect_windows_dark_mode",
    "get_appearance",
    "get_theme",
    "resolve_is_dark",
    "set_appearance",
]
