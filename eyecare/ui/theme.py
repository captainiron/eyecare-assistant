"""Windows 11 Warm Frosted Glass palettes (Daylight & Dusk) and typography helpers."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import sys

from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication


@dataclass(frozen=True)
class ThemePalette:
    """Color tokens for the cohesive Warm Frosted Glass visual language."""

    name: str
    is_dark: bool
    glass_tint: QColor
    glass_fallback: QColor
    glow_warm: QColor
    glow_sage: QColor
    sheen_top: QColor
    border_outer: QColor
    border_inner_top: QColor
    border_inner_bottom: QColor
    shadow_color: QColor
    text_primary: QColor
    text_secondary: QColor
    text_muted: QColor
    accent_warm: QColor
    accent_warm_soft: QColor
    accent_sage: QColor
    accent_sage_soft: QColor
    track_bg: QColor
    chip_bg: QColor
    chip_hover: QColor
    chip_border: QColor
    chip_active_bg: QColor
    chip_active_border: QColor
    chip_active_text: QColor
    card_section_bg: QColor
    card_section_border: QColor
    divider: QColor
    primary_btn_start: QColor
    primary_btn_end: QColor
    primary_btn_text: QColor
    badge_working_bg: QColor
    badge_working_text: QColor
    badge_dnd_bg: QColor
    badge_dnd_text: QColor
    badge_paused_bg: QColor
    badge_paused_text: QColor


WARM_LIGHT = ThemePalette(
    name="light",
    is_dark=False,
    glass_tint=QColor(255, 250, 244, 208),
    glass_fallback=QColor(253, 248, 241, 244),
    glow_warm=QColor(246, 184, 128, 56),
    glow_sage=QColor(138, 194, 156, 46),
    sheen_top=QColor(255, 255, 255, 118),
    border_outer=QColor(196, 174, 152, 126),
    border_inner_top=QColor(255, 255, 255, 224),
    border_inner_bottom=QColor(255, 248, 240, 86),
    shadow_color=QColor(68, 48, 32, 34),
    text_primary=QColor(46, 39, 35),
    text_secondary=QColor(118, 105, 95),
    text_muted=QColor(152, 139, 128),
    accent_warm=QColor(232, 144, 78),
    accent_warm_soft=QColor(244, 180, 124),
    accent_sage=QColor(96, 162, 118),
    accent_sage_soft=QColor(134, 192, 152),
    track_bg=QColor(120, 102, 88, 34),
    chip_bg=QColor(255, 255, 255, 142),
    chip_hover=QColor(255, 255, 255, 218),
    chip_border=QColor(196, 176, 158, 96),
    chip_active_bg=QColor(236, 149, 86, 42),
    chip_active_border=QColor(228, 138, 74, 166),
    chip_active_text=QColor(178, 92, 34),
    card_section_bg=QColor(255, 255, 255, 126),
    card_section_border=QColor(214, 196, 178, 96),
    divider=QColor(186, 168, 150, 68),
    primary_btn_start=QColor(240, 160, 96),
    primary_btn_end=QColor(226, 134, 76),
    primary_btn_text=QColor(255, 252, 248),
    badge_working_bg=QColor(96, 162, 118, 36),
    badge_working_text=QColor(62, 124, 84),
    badge_dnd_bg=QColor(232, 144, 78, 38),
    badge_dnd_text=QColor(178, 94, 38),
    badge_paused_bg=QColor(130, 118, 108, 34),
    badge_paused_text=QColor(112, 100, 92),
)

WARM_DARK = ThemePalette(
    name="dark",
    is_dark=True,
    glass_tint=QColor(38, 34, 31, 216),
    glass_fallback=QColor(36, 32, 29, 245),
    glow_warm=QColor(243, 175, 112, 38),
    glow_sage=QColor(126, 190, 146, 30),
    sheen_top=QColor(255, 246, 236, 24),
    border_outer=QColor(255, 232, 210, 34),
    border_inner_top=QColor(255, 244, 232, 58),
    border_inner_bottom=QColor(255, 235, 215, 14),
    shadow_color=QColor(10, 7, 4, 82),
    text_primary=QColor(246, 239, 231),
    text_secondary=QColor(188, 175, 163),
    text_muted=QColor(142, 130, 120),
    accent_warm=QColor(243, 175, 112),
    accent_warm_soft=QColor(248, 200, 152),
    accent_sage=QColor(134, 196, 152),
    accent_sage_soft=QColor(166, 218, 180),
    track_bg=QColor(255, 240, 224, 28),
    chip_bg=QColor(255, 244, 232, 18),
    chip_hover=QColor(255, 244, 232, 38),
    chip_border=QColor(255, 234, 214, 36),
    chip_active_bg=QColor(243, 175, 112, 46),
    chip_active_border=QColor(243, 175, 112, 166),
    chip_active_text=QColor(252, 206, 158),
    card_section_bg=QColor(255, 244, 232, 14),
    card_section_border=QColor(255, 234, 214, 26),
    divider=QColor(255, 234, 214, 24),
    primary_btn_start=QColor(238, 166, 102),
    primary_btn_end=QColor(218, 132, 74),
    primary_btn_text=QColor(34, 24, 18),
    badge_working_bg=QColor(134, 196, 152, 34),
    badge_working_text=QColor(164, 222, 180),
    badge_dnd_bg=QColor(243, 175, 112, 36),
    badge_dnd_text=QColor(250, 198, 146),
    badge_paused_bg=QColor(255, 244, 232, 22),
    badge_paused_text=QColor(186, 174, 162),
)


def resolve_palette(theme_mode: str, system_is_dark: bool) -> ThemePalette:
    """Resolve active palette from user setting ('auto' | 'light' | 'dark')."""
    if theme_mode == "dark":
        return WARM_DARK
    if theme_mode == "light":
        return WARM_LIGHT
    return WARM_DARK if system_is_dark else WARM_LIGHT


def lerp_color(a: QColor, b: QColor, t: float) -> QColor:
    """Linearly interpolate between two QColors for smooth progress transitions."""
    clamped = max(0.0, min(1.0, t))
    return QColor(
        round(a.red() + (b.red() - a.red()) * clamped),
        round(a.green() + (b.green() - a.green()) * clamped),
        round(a.blue() + (b.blue() - a.blue()) * clamped),
        round(a.alpha() + (b.alpha() - a.alpha()) * clamped),
    )


_FALLBACK_FONT_FAMILY = "Microsoft YaHei UI"
_BUNDLED_FONT_FILENAMES = (
    "NotoSansSC-Subset-Regular.ttf",
    "NotoSansSC-Subset-Medium.ttf",
    "NotoSansSC-Subset-Bold.ttf",
)
_fonts_loaded = False
_active_font_family = _FALLBACK_FONT_FAMILY


def bundled_fonts_dir() -> Path:
    """Resolve the bundled fonts folder for both source runs and PyInstaller builds."""
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass) / "eyecare" / "assets" / "fonts"
    return Path(__file__).resolve().parent.parent / "assets" / "fonts"


def load_bundled_fonts() -> str:
    """Register bundled lightweight static Noto Sans SC subset fonts once with Qt."""
    global _fonts_loaded, _active_font_family
    if _fonts_loaded:
        return _active_font_family
    if QGuiApplication.instance() is None:
        return _active_font_family

    _fonts_loaded = True
    fonts_dir = bundled_fonts_dir()
    registered_families: list[str] = []
    for filename in _BUNDLED_FONT_FILENAMES:
        font_path = fonts_dir / filename
        if font_path.exists():
            font_id = QFontDatabase.addApplicationFont(str(font_path))
            if font_id != -1:
                registered_families.extend(QFontDatabase.applicationFontFamilies(font_id))

    if "Noto Sans SC" in registered_families:
        _active_font_family = "Noto Sans SC"
        return _active_font_family
    if registered_families:
        _active_font_family = registered_families[0]
        return _active_font_family

    if "Noto Sans SC" in QFontDatabase.families():
        _active_font_family = "Noto Sans SC"
    else:
        _active_font_family = _FALLBACK_FONT_FAMILY
    return _active_font_family


@lru_cache(maxsize=64)
def _cached_ui_font(family: str, pixel_size: int, weight: QFont.Weight) -> QFont:
    resolved_weight = weight
    if family == "Noto Sans SC" and weight == QFont.Weight.DemiBold:
        resolved_weight = QFont.Weight.Bold

    font = QFont(family)
    font.setFamilies([family, _FALLBACK_FONT_FAMILY])
    font.setPixelSize(pixel_size)
    font.setWeight(resolved_weight)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return font


def ui_font(
    pixel_size: int,
    weight: QFont.Weight = QFont.Weight.Normal,
    numeric: bool = False,
) -> QFont:
    """Return the bundled Noto Sans SC UI font with safe weight mapping and caching."""
    del numeric  # Reserved for future tabular-numeral styling
    family = load_bundled_fonts()
    return QFont(_cached_ui_font(family, pixel_size, weight))
