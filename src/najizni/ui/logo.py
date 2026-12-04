"""The Najizni mark.

* At rest: logo A, "speed ن" (the letter with two speed lines).
* While jobs run: logo D, the ن inside a ring that fills with the progress.
  v1 draws the ring with Flet's ProgressRing; a smooth A↔D morph is v2.
"""

from __future__ import annotations

import flet as ft

LOGO_A = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" fill="none" '
    'stroke="{c}" stroke-width="7" stroke-linecap="round">'
    '<path d="M14 30c0 14 10 20 18 20s18-6 18-20"/>'
    '<circle cx="28" cy="17" r="6" fill="{c}" stroke="none"/>'
    '<path d="M39 13h13M41 21h8" stroke-width="5"/></svg>'
)

# The ن alone, smaller, to sit inside the ring.
LOGO_D_CENTER = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" fill="none" '
    'stroke="{c}" stroke-width="7" stroke-linecap="round">'
    '<path d="M17 30c0 12 8 17 15 17s15-5 15-17"/>'
    '<circle cx="32" cy="18" r="5.5" fill="{c}" stroke="none"/></svg>'
)


def svg(template: str, color: str) -> bytes:
    return template.format(c=color).encode("utf-8")


def mark(accent: str, on_accent: str, progress: float | None, size: int = 36) -> ft.Control:
    """Logo A in an accent tile, or logo D (ring + ن) while work runs."""
    if progress is None:
        return ft.Container(
            ft.Image(src=svg(LOGO_A, on_accent), width=size * 0.66, height=size * 0.66),
            width=size, height=size, bgcolor=accent, border_radius=size * 0.28,
            alignment=ft.Alignment.CENTER,
        )
    return ft.Stack(
        [
            ft.ProgressRing(value=max(0.02, progress), width=size, height=size,
                            stroke_width=3.5, color=accent,
                            bgcolor=ft.Colors.with_opacity(0.2, accent),
                            stroke_cap=ft.StrokeCap.ROUND),
            ft.Container(ft.Image(src=svg(LOGO_D_CENTER, accent), width=size * 0.55,
                                  height=size * 0.55),
                         width=size, height=size, alignment=ft.Alignment.CENTER),
        ],
        width=size, height=size,
    )
