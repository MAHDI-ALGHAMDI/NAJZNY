"""Colors and sizes of the "calm study desk" look (see docs/ui-design.md)."""

from __future__ import annotations

from dataclasses import dataclass

FONT = "Plex"
FONT_FILES = {
    "Plex": "fonts/IBMPlexSansArabic-Regular.ttf",
    "Plex Medium": "fonts/IBMPlexSansArabic-Medium.ttf",
    "Plex SemiBold": "fonts/IBMPlexSansArabic-SemiBold.ttf",
    "Plex Bold": "fonts/IBMPlexSansArabic-Bold.ttf",
}

# accent: (light, dark, soft light, soft dark). Every light accent reaches 4.5:1 on white.
ACCENTS = {
    "green": ("#15803D", "#86EFAC", "#E6F4EA", "#163923"),
    "teal": ("#0F766E", "#5EEAD4", "#E3F2EF", "#123A37"),
    "indigo": ("#4338CA", "#A5B4FC", "#ECEEFD", "#262B52"),
    "orange": ("#C2410C", "#FDBA74", "#FBEDE6", "#43261A"),
    "violet": ("#6D28D9", "#C4B5FD", "#F0EAFC", "#2E2150"),
}

RADIUS = 10  # buttons and inputs
CARD_RADIUS = 16
TAP = 44  # smallest button size


@dataclass(frozen=True)
class Palette:
    dark: bool
    bg: str
    side: str
    surface: str
    text: str
    muted: str
    border: str
    accent: str
    on_accent: str
    soft: str
    danger: str


def palette(accent: str = "green", dark: bool = False) -> Palette:
    a = ACCENTS.get(accent, ACCENTS["green"])
    if dark:
        return Palette(True, "#0F1115", "#14171D", "#1A1E26", "#E7E9EE", "#A0A8B6", "#2A2F3A",
                       a[1], "#0F1115", a[3], "#FCA5A5")
    return Palette(False, "#F6F7F9", "#FFFFFF", "#FFFFFF", "#14171D", "#596273", "#E1E4EA",
                   a[0], "#FFFFFF", a[2], "#B91C1C")
