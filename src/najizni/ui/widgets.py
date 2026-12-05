"""Small building blocks shared by the screens, styled from the palette."""

from __future__ import annotations

from pathlib import Path

import flet as ft

from ..jobs import DONE, FAILED, PAUSED, RUNNING, STOPPED, WAITING, Job
from ..transcribe import format_time
from .theme import CARD_RADIUS, FONT, RADIUS, TAP, Palette


def card(p: Palette, *controls: ft.Control, padding: int = 20, spacing: int = 12,
         expand: bool | int = False) -> ft.Container:
    return ft.Container(
        ft.Column(list(controls), spacing=spacing, tight=not expand, expand=expand),
        bgcolor=p.surface, border=ft.Border.all(1, p.border), border_radius=CARD_RADIUS,
        padding=padding, expand=expand,
    )


def header(p: Palette, title: str, sub: str, action: ft.Control | None = None) -> ft.Control:
    text = ft.Column([
        ft.Text(title, size=28, weight=ft.FontWeight.BOLD, color=p.text),
        ft.Text(sub, size=15, color=p.muted),
    ], spacing=4, tight=True)
    row = [ft.Container(text, expand=True)]
    if action:
        row.append(action)
    return ft.Row(row, vertical_alignment=ft.CrossAxisAlignment.END, spacing=16)


def primary(p: Palette, label: str, icon=None, on_click=None, disabled: bool = False) -> ft.Control:
    return ft.FilledButton(
        label, icon=icon, on_click=on_click, disabled=disabled, height=TAP,
        style=ft.ButtonStyle(
            bgcolor={ft.ControlState.DEFAULT: p.accent, ft.ControlState.DISABLED: p.border},
            color={ft.ControlState.DEFAULT: p.on_accent, ft.ControlState.DISABLED: p.muted},
            shape=ft.RoundedRectangleBorder(radius=RADIUS),
            padding=ft.Padding.symmetric(horizontal=18),
            text_style=ft.TextStyle(weight=ft.FontWeight.W_600, font_family=FONT),
        ),
    )


def secondary(p: Palette, label: str, icon=None, on_click=None) -> ft.Control:
    return ft.OutlinedButton(
        label, icon=icon, on_click=on_click, height=TAP,
        style=ft.ButtonStyle(
            color=p.text, shape=ft.RoundedRectangleBorder(radius=RADIUS),
            side=ft.BorderSide(1, p.border), padding=ft.Padding.symmetric(horizontal=16),
            text_style=ft.TextStyle(font_family=FONT),
        ),
    )


def icon_button(p: Palette, icon, tooltip: str, on_click=None, color: str | None = None) -> ft.Control:
    return ft.IconButton(
        icon, tooltip=tooltip, on_click=on_click, icon_color=color or p.text, icon_size=20,
        width=TAP, height=TAP,
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=RADIUS),
                             side=ft.BorderSide(1, p.border)),
    )


def pill(p: Palette, text: str, on: bool = False) -> ft.Control:
    return ft.Container(
        ft.Text(text, size=12, weight=ft.FontWeight.W_600, color=p.accent if on else p.muted),
        bgcolor=p.soft if on else None, border=None if on else ft.Border.all(1, p.border),
        border_radius=99, padding=ft.Padding.symmetric(horizontal=10, vertical=2),
    )


def dropdown(p: Palette, label: str, value: str | None, options: list[tuple[str, str]],
             on_select, width: int | None = 220) -> ft.Dropdown:
    return ft.Dropdown(
        label=label, value=value, width=width, on_select=on_select, dense=True,
        options=[ft.DropdownOption(key=k, text=v) for k, v in options],
        text_style=ft.TextStyle(color=p.text),
    )


def segmented(p: Palette, options: list[tuple[str, str]], selected: str, on_change) -> ft.Control:
    return ft.SegmentedButton(
        segments=[ft.Segment(value=k, label=ft.Text(v)) for k, v in options],
        selected=[selected], on_change=on_change, show_selected_icon=False,
        style=ft.ButtonStyle(
            bgcolor={ft.ControlState.SELECTED: p.soft},
            color={ft.ControlState.SELECTED: p.accent, ft.ControlState.DEFAULT: p.text},
            side=ft.BorderSide(1, p.border),
        ),
    )


def title(p: Palette, text: str, size: int = 16) -> ft.Text:
    return ft.Text(text, size=size, weight=ft.FontWeight.W_600, color=p.text)


def muted(p: Palette, text: str, size: int = 13) -> ft.Text:
    return ft.Text(text, size=size, color=p.muted)


def file_tile(p: Palette, ext: str) -> ft.Control:
    return ft.Container(
        ft.Text(ext.upper()[:4] or "—", size=11, weight=ft.FontWeight.BOLD, color=p.accent),
        width=40, height=40, bgcolor=p.soft, border_radius=RADIUS, alignment=ft.Alignment.CENTER,
    )


def job_status(t, job: Job) -> str:
    if job.state == RUNNING:
        text = t("state_running", task=t(job.task), pct=f"{job.fraction:.0%}")
        eta = job.eta_seconds()
        return text + (" · " + t("eta", time=format_time(eta)) if eta else "")
    if job.state == FAILED:
        return t("state_failed", error=job.error)
    return t({WAITING: "state_waiting", PAUSED: "state_paused", DONE: "state_done",
              STOPPED: "state_stopped"}[job.state])


def job_row(app, job: Job) -> ft.Control:
    p, t = app.p, app.t
    if job.state in (RUNNING, WAITING):
        actions = [icon_button(p, ft.Icons.PAUSE, t("pause"), lambda e, j=job: app.jobs.pause(j.id)),
                   icon_button(p, ft.Icons.CLOSE, t("stop"), lambda e, j=job: app.jobs.stop(j.id))]
    elif job.state in (PAUSED, STOPPED, FAILED):
        actions = [icon_button(p, ft.Icons.PLAY_ARROW, t("resume"), lambda e, j=job: app.jobs.resume(j.id)),
                   icon_button(p, ft.Icons.CLOSE, t("remove"), lambda e, j=job: app.jobs.remove(j.id))]
    else:
        actions = [icon_button(p, ft.Icons.CLOSE, t("remove"), lambda e, j=job: app.jobs.remove(j.id))]
    color = p.danger if job.state == FAILED else p.muted
    return ft.Container(
        ft.Row([
            file_tile(p, Path(job.title).suffix.lstrip(".")),
            ft.Column([
                ft.Text(job.title, size=15, weight=ft.FontWeight.W_600, color=p.text,
                        max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                ft.ProgressBar(value=job.fraction if job.state != WAITING else 0, bar_height=6,
                               color=p.accent, bgcolor=p.border, border_radius=99),
                ft.Text(job_status(t, job), size=13, color=color),
            ], spacing=6, expand=True),
            *actions,
        ], spacing=14, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        padding=ft.Padding.symmetric(horizontal=20, vertical=14),
        border=ft.Border.only(top=ft.BorderSide(1, p.border)),
    )


def jobs_card(app, task: str | None = None) -> ft.Control:
    """The job list. With `task`, only that section's jobs."""
    p, t = app.p, app.t
    jobs = [j for j in app.jobs.jobs if task is None or j.task == task]
    running = sum(j.state == RUNNING for j in jobs)
    waiting = sum(j.state == WAITING for j in jobs)
    head = ft.Row([
        title(p, t("jobs")),
        ft.Row([muted(p, t("jobs_count", running=running, waiting=waiting)),
                ft.TextButton(t("clear_done"), on_click=lambda e: app.jobs.clear_finished())
                if any(j.state == DONE for j in jobs) else ft.Container()], spacing=8),
    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
    rows = [job_row(app, j) for j in jobs] or [
        ft.Container(muted(p, t("no_jobs"), 14), padding=20,
                     border=ft.Border.only(top=ft.BorderSide(1, p.border)))]
    return ft.Container(
        ft.Column([ft.Container(head, padding=ft.Padding.symmetric(horizontal=20, vertical=12)),
                   *rows], spacing=0),
        bgcolor=p.surface, border=ft.Border.all(1, p.border), border_radius=CARD_RADIUS,
    )
