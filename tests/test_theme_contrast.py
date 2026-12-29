"""Foreground/background contrast is validated on every palette and accent.

The light-theme ``TOOL_ACTIVE_BG`` bug blended TEXT into CARD_BG at 86%,
producing 1.5:1 copy on pressed/active tool controls.  These checks pin a
readable floor (WCAG AA 4.5:1 for normal text) for every theme, preset accent
and custom hex accent, including the repaired active-tool pair.
"""
from __future__ import annotations

import litebrowser  # noqa: F401 - activates the Qt compatibility shim

from litebrowser.core import theme_data


PAIRS = (
    ("TEXT", "MAIN_BG", 4.5),
    ("TEXT", "CARD_BG", 4.5),
    ("TEXT", "SURFACE", 4.5),
    ("TEXT", "INPUT_BG", 4.5),
    ("TEXT", "MAIN_BG_ALT", 4.5),
    ("TEXT_MUTED", "MAIN_BG", 4.5),
    ("TEXT_MUTED", "CARD_BG", 4.5),
    ("ACCENT_HOVER", "MAIN_BG", 4.5),
    ("ACCENT_HOVER", "CARD_BG", 4.5),
    ("TEXT_ON_ACCENT", "ACCENT", 4.5),
    ("TOOL_ACTIVE_FG", "TOOL_ACTIVE_BG", 4.5),
    ("CLAY", "MAIN_BG", 4.5),
    ("CLAY", "CARD_BG", 4.5),
)


def test_all_palette_and_accent_combinations_keep_readable_contrast():
    accents = (None, *sorted(theme_data.ACCENTS), "#3366cc")
    failures = []
    minimums = {}
    for mode in sorted(theme_data.PALETTES):
        for accent in accents:
            palette = theme_data._palette(mode, accent)
            for foreground, background, floor in PAIRS:
                ratio = theme_data.contrast_ratio(palette[foreground], palette[background])
                key = (foreground, background)
                if ratio < minimums.get(key, 99.0):
                    minimums[key] = ratio
                if ratio < floor:
                    failures.append((mode, accent, foreground, background, ratio))
    assert not failures, failures[:5]
    # The old light blend produced ~1.54 here; the repaired pair keeps a
    # generous margin above the 4.5 floor across all 47 themes (including the
    # 12 Sanzo Wada colour-study papers added in this release).
    assert minimums[("TOOL_ACTIVE_FG", "TOOL_ACTIVE_BG")] >= 4.5
    assert len(theme_data.PALETTES) == 47
