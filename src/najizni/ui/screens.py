"""The six screens. Each function builds its screen from the app's state."""

from __future__ import annotations

import json

import flet as ft

from .. import __version__, config, doctor, llm, tasks
from ..content import label_in
from ..exam import load_exam
from ..jobs import RUNNING, WAITING
from ..library import UNSORTED
from ..prefs import STEPS
from .logo import mark
from .theme import ACCENTS
from .widgets import (
    card,
    dropdown,
    file_tile,
    header,
    icon_button,
    jobs_card,
    muted,
    pill,
    primary,
    secondary,
    segmented,
    title,
)


def _page(*controls: ft.Control) -> ft.Control:
    return ft.Column(list(controls), spacing=24, scroll=ft.ScrollMode.AUTO, expand=True,
                     horizontal_alignment=ft.CrossAxisAlignment.STRETCH)


def subject_name(app, name: str) -> str:
    return app.t("unsorted") if name == UNSORTED else name


def file_picker_row(app, view: str, extra: list[ft.Control] | None = None) -> ft.Control:
    """Dropdown of library files, for Summarize, Chat and Exam."""
    p, t = app.p, app.t
    items = app.library.items()
    if not items:
        return card(p, muted(p, t("no_files"), 14))
    current = app.selected_item(view)
    options = [(i.id, f"{subject_name(app, i.subject)} › {i.title}") for i in items]
    pick = dropdown(p, t("pick_file"), current.id if current else None, options,
                    lambda e: app.select(view, e.control.value), width=420)
    return ft.Row([pick, *(extra or [])], wrap=True, spacing=16,
                  vertical_alignment=ft.CrossAxisAlignment.CENTER)


def running_job(app, item, task: str):
    return next((j for j in app.jobs.jobs if j.item_id == item.id and j.task == task
                 and j.state in (RUNNING, WAITING)), None)


def busy_card(app, item, task: str) -> ft.Control | None:
    """Progress of this file's job for this section, if one is queued or running."""
    p = app.p
    job = running_job(app, item, task) or running_job(app, item, "transcribe")
    if job is None:
        return None
    from .widgets import job_status

    return card(p, ft.Row([ft.ProgressRing(value=job.fraction or None, width=22, height=22,
                                           stroke_width=3, color=p.accent),
                           title(p, job.title, 15)], spacing=12),
                muted(p, job_status(app.t, job), 14))


# ----- Transcribe -----

def transcribe(app) -> ft.Control:
    p, t = app.p, app.t
    subjects = [(s, subject_name(app, s)) for s in app.library.subjects()]
    options = ft.Row([
        dropdown(p, t("language"), app.add_options["language"],
                 [("auto", t("auto")), ("ar", t("arabic")), ("en", t("english"))],
                 lambda e: app.set_add_option("language", e.control.value), width=180),
        dropdown(p, t("type"), app.prefs.kind,
                 [("lecture", t("lecture")), ("meeting", t("meeting"))],
                 lambda e: app.set_pref("kind", e.control.value), width=160),
        dropdown(p, t("subject"), app.add_options["subject"], subjects,
                 lambda e: app.set_add_option("subject", e.control.value), width=200),
    ], wrap=True, spacing=16, alignment=ft.MainAxisAlignment.CENTER)
    drop = ft.Container(
        ft.Column([
            ft.Icon(ft.Icons.UPLOAD, size=34, color=p.accent),
            title(p, t("drop_title"), 17),
            muted(p, t("drop_formats"), 14),
            ft.Container(options, padding=ft.Padding.only(top=10)),
        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=10, tight=True),
        padding=28, bgcolor=p.surface, border_radius=16, on_click=app.add_files, ink=True,
        border=ft.Border.all(1.5, p.border),
    )
    return _page(
        header(p, t("transcribe"), t("transcribe_sub"),
               primary(p, t("add_files"), ft.Icons.UPLOAD, app.add_files)),
        drop,
        jobs_card(app),
    )


# ----- Summarize -----

def summarize(app) -> ft.Control:
    p, t = app.p, app.t
    item = app.selected_item("summarize")
    body: list[ft.Control] = []
    action = None
    if item:
        busy = busy_card(app, item, "summarize")
        icon = ft.Icons.REFRESH if item.has("summary") else ft.Icons.NOTES
        action = primary(p, t("summarize"), icon, lambda e: app.start("summarize", item),
                         disabled=busy is not None)
        if busy:
            body.append(busy)
        md = item.path / "summary.md"
        if md.exists():
            text = md.read_text(encoding="utf-8")
            body.append(card(p,
                ft.Row([icon_button(p, ft.Icons.CONTENT_COPY, t("copy"), lambda e: app.copy(text))],
                       alignment=ft.MainAxisAlignment.END),
                ft.Markdown(text, selectable=True,
                            extension_set=ft.MarkdownExtensionSet.GITHUB_WEB)))
        elif not busy:
            body.append(card(p, muted(p, t("no_summary"), 14)))
    kind = segmented(p, [("lecture", t("lecture")), ("meeting", t("meeting"))], app.prefs.kind,
                     lambda e: app.set_pref("kind", e.control.selected[0]))
    return _page(header(p, t("summarize"), t("summarize_sub"), action),
                 file_picker_row(app, "summarize", [kind]), *body)


# ----- Chat -----

def chat(app) -> ft.Control:
    p, t = app.p, app.t
    item = app.selected_item("chat")
    body: list[ft.Control] = []
    action = None
    if item and not tasks.chat_ready(item):
        busy = busy_card(app, item, "chat")
        body.append(busy or card(p,
            muted(p, t("chat_prepare_note"), 14),
            ft.Row([primary(p, t("chat_prepare"), ft.Icons.CHAT_BUBBLE_OUTLINE,
                            lambda e: app.start("chat", item))])))
    elif item:
        session = app.chat_for(item)
        action = secondary(p, t("new_chat"), ft.Icons.REFRESH, lambda e: app.new_chat(item))
        bubbles = [_bubble(app, turn) for turn in session.turns]
        if app.pending_question.get(item.id):
            bubbles.append(_question_bubble(app, app.pending_question[item.id]))
            bubbles.append(ft.Row([ft.ProgressRing(width=16, height=16, stroke_width=2,
                                                   color=p.accent), muted(p, t("thinking"))]))
        if not bubbles:
            bubbles = [muted(p, t("chat_empty"), 14)]
        box = app.chat_input
        box.hint_text = t("chat_hint")
        box.on_submit = lambda e: app.ask(item)
        box.disabled = bool(app.pending_question.get(item.id))
        body.append(card(p, ft.Column(bubbles, spacing=14), padding=20))
        body.append(ft.Row([box, primary(p, t("send"), ft.Icons.SEND, lambda e: app.ask(item),
                                         disabled=box.disabled)], spacing=12))
    return _page(header(p, t("chat"), t("chat_sub"), action), file_picker_row(app, "chat"), *body)


def _question_bubble(app, text: str) -> ft.Control:
    p = app.p
    return ft.Row([ft.Container(ft.Text(text, color=p.on_accent, size=15, selectable=True),
                                bgcolor=p.accent, border_radius=14, padding=12,
                                width=None)],
                  alignment=ft.MainAxisAlignment.END)


def _bubble(app, turn) -> ft.Control:
    p, t = app.p, app.t
    sources = ft.Row([pill(p, f"[{s.cite}]", on=True) for s in turn.sources], wrap=True, spacing=6)
    answer = ft.Container(
        ft.Column([ft.Markdown(turn.text, selectable=True),
                   ft.Row([muted(p, t("sources") + ":", 12), sources], wrap=True, spacing=6)
                   if turn.sources else ft.Container()], spacing=8, tight=True),
        bgcolor=p.bg, border=ft.Border.all(1, p.border), border_radius=14, padding=12)
    return ft.Column([_question_bubble(app, turn.question), answer], spacing=8)


# ----- Exam -----

def exam(app) -> ft.Control:
    p, t = app.p, app.t
    item = app.selected_item("exam")
    o = app.exam_options
    body: list[ft.Control] = []
    action = None
    if item:
        busy = busy_card(app, item, "exam")
        saved = load_exam(item.path) if item.has("exam") else None
        action = primary(p, t("new_exam") if saved else t("make_exam"), ft.Icons.ASSIGNMENT_TURNED_IN_OUTLINED,
                         lambda e: app.start("exam", item, new=True), disabled=busy is not None)
        body.append(ft.Row([
            dropdown(p, t("questions"), str(o["count"]), [(str(n), str(n)) for n in (5, 10, 15, 20, 30)],
                     lambda e: app.set_exam_option("count", int(e.control.value)), width=130),
            segmented(p, [("mixed", t("mixed")), ("mcq", t("mcq")), ("short", t("short"))],
                      o["types"], lambda e: app.set_exam_option("types", e.control.selected[0])),
            segmented(p, [("easy", t("easy")), ("medium", t("medium")), ("hard", t("hard"))],
                      o["level"], lambda e: app.set_exam_option("level", e.control.selected[0])),
        ], wrap=True, spacing=16))
        if busy:
            body.append(busy)
        elif saved:
            body += _exam_questions(app, item, saved)
        else:
            body.append(card(p, muted(p, t("no_exam"), 14)))
    return _page(header(p, t("exam"), t("exam_sub"), action), file_picker_row(app, "exam"), *body)


def _exam_questions(app, item, saved) -> list[ft.Control]:
    p, t = app.p, app.t
    state = app.exam_answers.setdefault(item.id, {"answers": {}, "self": {}, "checked": False})
    letters = saved.letters()
    out: list[ft.Control] = []
    right = 0
    for n, q in enumerate(saved.questions):
        parts: list[ft.Control] = [title(p, f"{n + 1}. {q.question}", 16)]
        if q.type == "mcq":
            chosen = state["answers"].get(n)
            radios = []
            for i, opt in enumerate(q.options):
                color = p.text
                if state["checked"] and i == q.correct:
                    color = p.accent
                elif state["checked"] and i == chosen:
                    color = p.danger
                radios.append(ft.Radio(value=str(i), label=f"{letters[i]}) {opt}",
                                       label_style=ft.TextStyle(color=color, size=15),
                                       disabled=state["checked"]))
            parts.append(ft.RadioGroup(
                ft.Column(radios, spacing=2), value=None if chosen is None else str(chosen),
                on_change=lambda e, n=n: app.answer(item, n, int(e.control.value))))
            ok = chosen is not None and q.is_correct(chosen)
        else:
            parts.append(ft.TextField(
                value=state["answers"].get(n, ""), label=t("your_answer"), multiline=True,
                min_lines=2, disabled=state["checked"],
                on_change=lambda e, n=n: state["answers"].__setitem__(n, e.control.value)))
            ok = state["self"].get(n, False)
            if state["checked"]:
                parts.append(ft.Text(f"{t('model_answer')}: {q.answer}", color=p.accent, size=15))
                parts.append(ft.Checkbox(label=t("got_it"), value=ok,
                                         on_change=lambda e, n=n: app.self_check(item, n, e.control.value)))
        if state["checked"]:
            right += ok
            parts.append(muted(p, f"{q.explanation} [{label_in(q.cite, saved.language)}]", 13))
        out.append(card(p, *parts, spacing=10))
    if state["checked"]:
        out.insert(0, card(p, title(p, t("score", right=right, total=len(saved.questions)), 20)))
    else:
        out.append(ft.Row([primary(p, t("check"), ft.Icons.CHECK, lambda e: app.check_exam(item))]))
    return out


# ----- Library -----

def library(app) -> ft.Control:
    p, t = app.p, app.t
    subjects = app.library.subjects()
    current = app.library_subject if app.library_subject in subjects else subjects[0]
    subject_rows = []
    for s in subjects:
        on = s == current
        subject_rows.append(ft.Container(
            ft.Row([ft.Icon(ft.Icons.FOLDER_OUTLINED, size=18, color=p.accent if on else p.muted),
                    ft.Text(subject_name(app, s), expand=True, color=p.accent if on else p.text,
                            weight=ft.FontWeight.W_600 if on else None),
                    muted(p, str(len(app.library.items(s))), 12)], spacing=10),
            padding=ft.Padding.symmetric(horizontal=12, vertical=10), border_radius=10,
            bgcolor=p.soft if on else None, on_click=lambda e, s=s: app.open_subject(s), ink=True))
    subject_tools = [ft.TextButton(t("new_subject"), icon=ft.Icons.ADD,
                                   on_click=lambda e: app.subject_dialog())]
    if current != UNSORTED:
        subject_tools += [
            ft.IconButton(ft.Icons.EDIT_OUTLINED, tooltip=t("rename"), icon_color=p.muted,
                          on_click=lambda e: app.subject_dialog(current)),
            ft.IconButton(ft.Icons.DELETE_OUTLINE, tooltip=t("delete"), icon_color=p.muted,
                          on_click=lambda e: app.delete_subject(current)),
        ]
    left = card(p, title(p, t("subjects")), *subject_rows, ft.Row(subject_tools, spacing=0),
                padding=12, spacing=4)

    items = app.library.items(current)
    selected = next((i for i in items if i.id == app.library_item), items[0] if items else None)
    file_rows = []
    for it in items:
        on = selected is not None and it.id == selected.id
        file_rows.append(ft.Container(
            ft.Row([file_tile(p, it.source.rsplit(".", 1)[-1]),
                    ft.Column([ft.Text(it.title, weight=ft.FontWeight.W_600, color=p.text,
                                       max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                               ft.Row([pill(p, t(r), on=ok) for r, ok in it.results.items()
                                       if not (r == "transcript" and it.kind == "document")],
                                      spacing=6)], spacing=4, expand=True)], spacing=12),
            padding=10, border_radius=12, bgcolor=p.soft if on else None, ink=True,
            on_click=lambda e, i=it: app.open_item(i.id)))
    middle = card(p, ft.Row([title(p, subject_name(app, current)),
                             secondary(p, t("add_files"), ft.Icons.UPLOAD, app.add_files)],
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                  *(file_rows or [muted(p, t("no_files"), 14)]), padding=12, spacing=6)

    panels = [ft.Container(left, width=240), ft.Container(middle, expand=1)]
    if selected:
        panels.append(ft.Container(_item_detail(app, selected), expand=1))
    return _page(header(p, t("library"), t("library_sub")),
                 ft.Row(panels, spacing=16, vertical_alignment=ft.CrossAxisAlignment.START))


def _item_detail(app, item) -> ft.Control:
    p, t = app.p, app.t
    rows = []
    for step, view in (("transcript", None), ("summary", "summarize"), ("exam", "exam")):
        if step == "transcript" and item.kind == "document":
            continue
        ok = item.has(step)
        btn = (ft.TextButton(t("open"), on_click=lambda e, s=step: app.show_result(item, s))
               if ok and step == "transcript" else
               ft.TextButton(t("open") if ok else t("start"),
                             on_click=lambda e, v=view: app.go(v, item.id))
               if view else ft.TextButton(t("start"), on_click=lambda e: app.start("transcribe", item)))
        rows.append(ft.Row([ft.Icon(ft.Icons.CHECK_CIRCLE if ok else ft.Icons.CANCEL, size=18,
                                    color=p.accent if ok else p.border),
                            ft.Text(t(step), expand=True, color=p.text), btn]))
        if ok and step == "transcript":
            saved = tasks.saved_transcript(item)
            used = saved.model if saved and saved.model else "—"
            rows.append(ft.Row([
                muted(p, t("transcribed_with", model=used), 12),
                ft.TextButton(t("transcribe_again"), icon=ft.Icons.REFRESH,
                              on_click=lambda e: app.start("transcribe", item)),
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN))
    move = dropdown(p, t("move_to"), item.subject,
                    [(s, subject_name(app, s)) for s in app.library.subjects()],
                    lambda e: app.move_item(item, e.control.value), width=260)
    return card(
        p, title(p, item.title, 18), muted(p, item.source, 12), *rows,
        ft.Row([primary(p, t("chat"), ft.Icons.CHAT_BUBBLE_OUTLINE, lambda e: app.go("chat", item.id))]),
        move,
        ft.TextButton(t("remove"), icon=ft.Icons.DELETE_OUTLINE, style=ft.ButtonStyle(color=p.danger),
                      on_click=lambda e: app.remove_item(item), tooltip=t("remove_note")),
        spacing=10,
    )


# ----- Settings -----

def settings(app) -> ft.Control:
    p, t, pr = app.p, app.t, app.prefs
    workflow = card(
        p, title(p, t("workflow")),
        ft.RadioGroup(ft.Column([
            ft.Radio(value="separate", label=f"{t('separate')} — {t('separate_note')}"),
            ft.Radio(value="automatic", label=f"{t('automatic')} — {t('automatic_note')}"),
        ], spacing=4), value=pr.workflow, on_change=lambda e: app.set_pref("workflow", e.control.value)),
        ft.Row([ft.Checkbox(label=t(s), value=s in pr.auto_steps,
                            disabled=pr.workflow != "automatic",
                            on_change=lambda e, s=s: app.toggle_step(s, e.control.value))
                for s in STEPS], wrap=True),
        ft.Divider(color=p.border),
        title(p, t("parallel"), 15),
        segmented(p, [("1", "1"), ("2", "2"), ("3", "3")], str(pr.parallel_jobs),
                  lambda e: app.set_pref("parallel_jobs", int(e.control.selected[0]))),
        muted(p, t("parallel_note")),
    )
    swatches = ft.Row([
        ft.Container(
            ft.Icon(ft.Icons.CHECK, color="#FFFFFF", size=18) if name == pr.accent else None,
            width=36, height=36, border_radius=99, bgcolor=colors[0], tooltip=t(name),
            alignment=ft.Alignment.CENTER, on_click=lambda e, n=name: app.set_pref("accent", n),
            border=ft.Border.all(3, p.text) if name == pr.accent else None)
        for name, colors in ACCENTS.items()
    ], spacing=12)
    appearance = card(
        p, title(p, t("appearance")),
        muted(p, t("theme")),
        segmented(p, [("system", t("system")), ("light", t("light")), ("dark", t("dark"))],
                  pr.theme, lambda e: app.set_pref("theme", e.control.selected[0])),
        muted(p, t("accent")), swatches,
        muted(p, t("interface_language")),
        segmented(p, [("en", "English"), ("ar", "العربية")], pr.language,
                  lambda e: app.set_pref("language", e.control.selected[0])),
    )
    checks = ft.Column([
        ft.Row([ft.Icon(ft.Icons.CHECK_CIRCLE if c.ok else ft.Icons.CANCEL, size=18,
                        color=p.accent if c.ok else p.danger),
                ft.Text(f"{c.name}: {c.detail}" + (f" — {c.fix}" if c.fix and not c.ok else ""),
                        color=p.text, size=14, expand=True, selectable=True)])
        for c in app.checks
    ], spacing=6)
    storage = card(
        p, title(p, t("data_folder")),
        _path_text(app, app.settings.data_dir),
        ft.Row([secondary(p, t("setup_check"), ft.Icons.REFRESH, lambda e: app.run_setup_check()),
                ft.TextButton(t("setup_again"), icon=ft.Icons.RESTART_ALT,
                              on_click=lambda e: app.open_setup())], wrap=True),
        checks,
        muted(p, t("version_line", version=__version__), 13),
    )
    return _page(header(p, t("settings"), t("settings_sub")), _language_model_card(app),
                 _whisper_card(app), workflow, appearance, storage)


AUTO = "__auto__"  # dropdown key for "automatic" (an empty key is not allowed)


def _language_model_card(app) -> ft.Control:
    p, t, pr, st = app.p, app.t, app.prefs, app.settings
    local = pr.llm_engine == "local_app"
    rows: list[ft.Control] = [
        title(p, t("language_model")),
        segmented(p, [("ollama", t("engine_ollama")), ("local_app", t("engine_local_app"))],
                  pr.llm_engine, lambda e: app.set_model_pref("llm_engine", e.control.selected[0])),
        muted(p, t("engine_note")),
    ]
    if local:
        preset = next((k for k, (_, url) in config.LOCAL_APPS.items() if url == st.llm_url), "custom")
        preset = "custom" if app.custom_url else preset
        rows.append(dropdown(p, t("which_app"), preset,
                             [*((k, name) for k, (name, _) in config.LOCAL_APPS.items()),
                              ("custom", t("custom_app"))],
                             lambda e: app.choose_app(e.control.value), width=280))
    app.url_input.label = t("address")
    rows.append(ft.Row([app.url_input,
                        primary(p, t("connect"), ft.Icons.LINK, lambda e: app.connect_models())],
                       spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER))

    key, values = app.model_status
    if key:
        bad = key in ("not_running", "not_local")
        rows.append(ft.Text(t(key, **values), size=14, selectable=True,
                            color=p.danger if bad else p.accent if key == "connected" else p.muted))

    rec = config.recommend_models(app.hardware())
    auto_llm = rec.llm_model if not local else t("first_loaded")
    auto_embed = rec.embed_model if not local else t("first_loaded")
    found = app.model_list or []
    chat = [n for n in found if not llm.is_embedding_model(n)]
    embed = [n for n in found if llm.is_embedding_model(n)]
    for label, pref, auto, names in (("chat_model", "llm_model", auto_llm, chat),
                                     ("embed_model", "embed_model", auto_embed, embed)):
        current = getattr(pr, pref)
        options = [(AUTO, t("automatic_model", name=auto))]
        options += [(n, n) for n in dict.fromkeys([*names, *([current] if current else [])])]
        rows.append(dropdown(
            p, t(label), current or AUTO, options,
            lambda e, n=pref: app.set_model_pref(n, "" if e.control.value == AUTO else e.control.value),
            width=360))
    m = st.models
    rows.append(muted(p, t("model_note", llm=m.llm_model or t("first_loaded"),
                           embed=m.embed_model or t("first_loaded"))))
    return card(p, *rows)


def _download(t, text: str) -> str:
    """"1.6 GB" with the unit in the interface language, so Arabic reads in order."""
    number, _, unit = text.partition(" ")
    return f"{number} {t(f'unit_{unit}')}" if unit else text


def _whisper_card(app) -> ft.Control:
    p, t, pr = app.p, app.t, app.prefs
    size = app.settings.models.whisper_model
    download = _download(t, config.WHISPER_SIZES.get(size, ("?", "", ""))[0])
    simple = ["auto", *config.WHISPER_PRESETS]
    choice = ft.SegmentedButton(
        segments=[ft.Segment(value=k, label=ft.Text(t("automatic") if k == "auto" else t(f"w_{k}")))
                  for k in simple],
        selected=[pr.whisper] if pr.whisper in simple else [],
        allow_empty_selection=True, show_selected_icon=False,
        on_change=lambda e: e.control.selected and app.set_model_pref("whisper", e.control.selected[0]),
        style=ft.ButtonStyle(
            bgcolor={ft.ControlState.SELECTED: p.soft},
            color={ft.ControlState.SELECTED: p.accent, ft.ControlState.DEFAULT: p.text},
            side=ft.BorderSide(1, p.border),
        ),
    )
    rows: list[ft.Control] = [
        title(p, t("whisper_title")), choice,
        ft.Text(t("whisper_uses", size=size, download=download, note=t(f"wnote_{size}")),
                size=14, color=p.text),
        ft.TextButton(t("advanced"), on_click=lambda e: app.toggle_advanced(),
                      icon=ft.Icons.EXPAND_LESS if app.show_advanced else ft.Icons.EXPAND_MORE),
    ]
    if app.show_advanced:
        rows.append(dropdown(
            p, t("whisper_size"), pr.whisper if pr.whisper in config.WHISPER_SIZES else AUTO,
            [(AUTO, t("same_as_above", size=size) if pr.whisper not in config.WHISPER_SIZES
              else t("automatic")),
             *((k, f"{k} · {_download(t, dl)} · {t(f'wnote_{k}')}")
               for k, (dl, _, _) in config.WHISPER_SIZES.items())],
            lambda e: app.set_model_pref("whisper", "auto" if e.control.value == AUTO else e.control.value),
            width=460))
    rows.append(muted(p, t("whisper_note")))
    return card(p, *rows)


def _path_text(app, path, size: int = 14, color: str | None = None) -> ft.Control:
    """A file path, kept left to right inside Arabic text.

    A path starts with "/" on macOS and Linux; in right-to-left text that
    slash would jump to the other end. The left-to-right mark (U+200E) in
    front keeps it in place.
    """
    return ft.Text("\u200e" + str(path), size=size, color=color or app.p.text, selectable=True)


# ----- First-run setup -----

def _check_rows(app) -> list[ft.Control]:
    p, t = app.p, app.t
    if app.checking and not app.checks:
        return [muted(p, t("checking"), 14)]
    return [
        ft.Row([ft.Icon(ft.Icons.CHECK_CIRCLE if c.ok else ft.Icons.ERROR_OUTLINE, size=18,
                        color=p.accent if c.ok else (p.danger if c.required else p.muted)),
                ft.Text(f"{c.name}: {c.detail}" + (f" — {c.fix}" if c.fix and not c.ok else ""),
                        color=p.text, size=14, expand=True, selectable=True)])
        for c in app.checks
    ]


def _model_row(app, label: str, ready: bool) -> ft.Control:
    p, t = app.p, app.t
    return ft.Row([
        ft.Icon(ft.Icons.CHECK_CIRCLE if ready else ft.Icons.DOWNLOAD_OUTLINED, size=18,
                color=p.accent if ready else p.muted),
        ft.Text(label, color=p.text, size=14, expand=True),
        pill(p, t("model_ready") if ready else t("model_missing"), on=ready),
    ], spacing=10)


def setup(app) -> ft.Control:
    """Shown on the first start: this computer, the checks, and the model downloads."""
    p, t, st = app.p, app.t, app.settings
    hw, m = app.hardware(), st.models
    gpu = t("gpu_nvidia") if hw.nvidia_gpu else t("gpu_apple") if hw.apple_silicon else t("gpu_none")
    os_name = {"Darwin": "macOS"}.get(hw.os_name, hw.os_name)
    computer = card(
        p, title(p, t("this_computer")),
        ft.Text(t("computer_line", os=os_name, ram=f"{hw.ram_gb:g} {t('unit_GB')}", gpu=gpu),
                color=p.text, size=15),
        ft.Text(t("chosen_models", whisper=m.whisper_model, llm=m.llm_model or t("first_loaded"),
                  embed=m.embed_model or t("first_loaded")), color=p.text, size=15),
        muted(p, t("change_later")),
    )
    checks = card(
        p, ft.Row([title(p, t("checks")),
                   secondary(p, t("check_again"), ft.Icons.REFRESH, lambda e: app.run_setup_check())],
                  alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
        *_check_rows(app),
    )

    downloading = [j for j in app.jobs.jobs if j.task == "download" and j.state in (RUNNING, WAITING)]
    rows: list[ft.Control] = [title(p, t("models_needed"))]
    size = m.whisper_model
    download = _download(t, config.WHISPER_SIZES.get(size, ("?", "", ""))[0])
    rows.append(_model_row(app, t("whisper_label", size=f"{size} ({download})"), app.whisper_ready))
    missing = not app.whisper_ready
    if st.llm_engine == "ollama":
        installed = app.installed_models
        for key, name in (("llm_label", m.llm_model), ("embed_label", m.embed_model)):
            ready = installed is not None and doctor.has_model(installed, name)
            missing = missing or not ready
            rows.append(_model_row(app, t(key, name=name), ready))
        if installed is None and app.checks and not app.checking:
            rows.append(ft.Text(t("ollama_down"), color=p.danger, size=14))
            rows.append(ft.Row([
                primary(p, t("get_ollama"), ft.Icons.OPEN_IN_NEW,
                        lambda e: app.page.run_task(app.get_ollama)),
                secondary(p, t("check_again"), ft.Icons.REFRESH, lambda e: app.run_setup_check()),
            ], wrap=True))
    else:
        rows.append(muted(p, t("app_models_note", name=st.engine_name), 14))
        rows.append(ft.Row([secondary(p, t("connect"), ft.Icons.LINK, lambda e: app.connect_models())]))
        key, values = app.model_status
        if key:
            rows.append(ft.Text(t(key, **values), size=14,
                                color=p.danger if key in ("not_running", "not_local") else p.muted))
    # The path on its own line: inside Arabic text its slashes would be reordered.
    rows += [muted(p, t("download_note")),
             _path_text(app, st.data_dir / "models", size=13, color=p.muted)]
    if missing and not downloading:
        rows.append(ft.Row([primary(p, t("download_models"), ft.Icons.DOWNLOAD,
                                    lambda e: app.download_models())]))
    models = card(p, *rows)
    jobs = [jobs_card(app, "download")] if any(j.task == "download" for j in app.jobs.jobs) else []

    head = ft.Row([mark(p.accent, p.on_accent, None, size=56),
                   ft.Column([ft.Text(t("welcome"), size=28, weight=ft.FontWeight.BOLD, color=p.text),
                              ft.Text(t("welcome_sub"), size=15, color=p.muted)],
                             spacing=4, tight=True, expand=True)], spacing=18)
    language = segmented(p, [("en", "English"), ("ar", "العربية")], app.prefs.language,
                         lambda e: app.set_pref("language", e.control.selected[0]))
    finish = ft.Row([primary(p, t("continue"), ft.Icons.ARROW_FORWARD, lambda e: app.finish_setup()),
                     ft.Container(muted(p, t("skip_note")), expand=True)], spacing=16)
    column = _page(head, ft.Row([language]), computer, checks, models, *jobs, finish)
    return ft.Row([ft.Container(column, width=820, expand=False)],
                  alignment=ft.MainAxisAlignment.CENTER, expand=True)


def read_transcript_text(item) -> str:
    try:
        data = json.loads((item.path / "transcript.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    from ..transcribe import format_time

    return "\n".join(f"[{format_time(s['start'])}] {s['text']}" for s in data.get("segments", []))


