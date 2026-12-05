"""The Najizni desktop app (Flet).

    najizni-app              # open the app
    najizni-app --web        # open it in the browser instead (for development)
    najizni-app --demo       # sample files and running jobs, to try the interface
    najizni-app --setup      # the first-run setup screen again
    najizni-app --self-test  # check the installed app's parts, without a window

The screen is rebuilt from the app's state after every action. While jobs
run, only the sidebar (logo ring, badges) and the visible screen are
refreshed, at most a few times per second.
"""

from __future__ import annotations

import argparse
import logging
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import flet as ft

from .. import config, doctor, llm, media, runtime, tasks
from ..jobs import Job, JobManager
from ..library import Library, LibraryError
from ..prefs import load_prefs, save_prefs
from . import screens
from .i18n import Text
from .logo import mark
from .theme import FONT, FONT_FILES, palette

ASSETS = Path(__file__).parent / "assets"
VIEWS = ("transcribe", "summarize", "chat", "exam")
ICONS = {
    "transcribe": ft.Icons.MIC_NONE_OUTLINED, "summarize": ft.Icons.NOTES,
    "chat": ft.Icons.CHAT_BUBBLE_OUTLINE, "exam": ft.Icons.ASSIGNMENT_TURNED_IN_OUTLINED,
    "library": ft.Icons.FOLDER_OUTLINED, "settings": ft.Icons.TUNE,
}
REFRESH_SECONDS = 0.3
OLLAMA_DOWNLOAD = "https://ollama.com/download"
log = logging.getLogger(__name__)


class NajizniApp:
    def __init__(self, page: ft.Page, settings: config.Settings | None = None):
        self.page = page
        # Background threads redraw too; one at a time, so a redraw built from
        # older state can't land after a newer one.
        self._render_lock = threading.RLock()
        self.settings = settings or config.load_settings()
        self.prefs = load_prefs(self.settings.data_dir)
        self.library = Library(self.settings.data_dir / "library")
        self.jobs = JobManager(self.prefs.parallel_jobs, on_change=self._jobs_changed,
                               on_done=self._job_done)
        # The first-run screen until it is finished or skipped once.
        self.view = "transcribe" if self.prefs.setup_done else "setup"
        self.selected: dict[str, str] = {}  # section -> item id
        self.library_subject: str | None = None
        self.library_item: str | None = None
        self.add_options = {"language": "auto", "subject": "Unsorted"}
        self.exam_options = {"count": 10, "types": "mixed", "level": "medium"}
        self.exam_answers: dict[str, dict] = {}
        self.pending_question: dict[str, str] = {}
        self.follow_ups: dict[int, list[str]] = {}
        self.checks: list[doctor.Check] = []
        self.checking = False
        self.installed_models: list[str] | None = None  # from the model program, at the last check
        self.whisper_ready = False
        self._chats: dict[str, object] = {}
        self._dirty = False
        self._job_states: tuple = ()
        self.chat_input = ft.TextField(expand=True, multiline=False, border_radius=10)
        # Settings › AI models
        self._hardware: config.Hardware | None = None
        self.model_list: list[str] | None = None  # None until Connect is pressed
        self.model_status: tuple[str, dict] = ("", {})  # (i18n key, values)
        self.custom_url = False
        self.show_advanced = False
        self.url_input = ft.TextField(value=self.settings.llm_url, dense=True, expand=True,
                                      border_radius=10, on_submit=self._url_entered,
                                      on_blur=self._url_entered)
        self.picker = ft.FilePicker()
        self.sidebar_slot = ft.Container()
        self.main_slot = ft.Container(expand=True)
        page.fonts = FONT_FILES
        page.title = "Najizni"
        if sys.platform == "win32" and (ASSETS / "najizni.ico").is_file():
            # The window program is Flet's own (signed) one, so the taskbar
            # icon comes from here, not from its .exe.
            page.window.icon = str(ASSETS / "najizni.ico")
        page.padding = 0
        page.on_platform_brightness_change = lambda e: self.render()
        threading.Thread(target=self._refresher, daemon=True, name="ui-refresh").start()
        self.render()
        if self.view == "setup":
            self.run_setup_check()

    # ----- look -----

    @property
    def dark(self) -> bool:
        if self.prefs.theme == "system":
            return self.page.platform_brightness == ft.Brightness.DARK
        return self.prefs.theme == "dark"

    def _apply_look(self) -> None:
        self.t = Text(self.prefs.language)
        self.p = palette(self.prefs.accent, self.dark)
        page = self.page
        page.rtl = self.t.rtl  # Arabic mirrors the whole layout: sidebar on the right
        page.theme_mode = ft.ThemeMode.DARK if self.dark else ft.ThemeMode.LIGHT
        theme = ft.Theme(font_family=FONT, color_scheme_seed=self.p.accent)
        page.theme = page.dark_theme = theme
        page.bgcolor = self.p.bg

    # ----- drawing -----

    def render(self) -> None:
        with self._render_lock:
            self._apply_look()
            self.sidebar_slot.visible = self.view != "setup"  # the first-run screen stands alone
            self.sidebar_slot.content = self._sidebar()
            self.main_slot.content = self._screen()
            if not self.page.controls:
                self.page.add(ft.Row([self.sidebar_slot, self.main_slot], spacing=0, expand=True,
                                     vertical_alignment=ft.CrossAxisAlignment.STRETCH))
            self.page.update()

    def _screen(self) -> ft.Control:
        build = getattr(screens, self.view)
        body = ft.Container(build(self), padding=ft.Padding.symmetric(horizontal=40, vertical=32),
                            expand=True, alignment=ft.Alignment.TOP_CENTER)
        m = self.settings.models
        footer = ft.Container(
            ft.Row([ft.Row([ft.Icon(ft.Icons.LOCK_OUTLINE, size=16, color=self.p.muted),
                            ft.Text(self.t("local_badge"), size=13, color=self.p.muted)], spacing=8),
                    ft.Text(f"Whisper {m.whisper_model} · {m.llm_model or self.t('first_loaded')}", size=13, color=self.p.muted)],
                   alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            padding=ft.Padding.symmetric(horizontal=40, vertical=12),
            border=ft.Border.only(top=ft.BorderSide(1, self.p.border)))
        return ft.Column([ft.Container(body, expand=True), footer], spacing=0, expand=True)

    def _sidebar(self) -> ft.Control:
        p, t = self.p, self.t

        def nav(view: str) -> ft.Control:
            on = view == self.view
            count = len(self.jobs.active(view)) if view in VIEWS else 0
            badge = ft.Container(
                ft.Text(str(count), size=12, color=p.on_accent if on else p.muted),
                bgcolor=p.accent if on else None, border=None if on else ft.Border.all(1, p.border),
                border_radius=99, padding=ft.Padding.symmetric(horizontal=8, vertical=1),
            ) if count else ft.Container()
            return ft.Container(
                ft.Row([ft.Icon(ICONS[view], size=20, color=p.accent if on else p.text),
                        ft.Text(t(view), expand=True, color=p.accent if on else p.text,
                                weight=ft.FontWeight.W_600 if on else None), badge], spacing=12),
                padding=ft.Padding.symmetric(horizontal=12, vertical=10), border_radius=10,
                bgcolor=p.soft if on else None, ink=True, on_click=lambda e: self.go(view),
            )

        other = "ar" if self.prefs.language == "en" else "en"
        bottom = ft.Row([
            ft.OutlinedButton("EN · ع", icon=ft.Icons.LANGUAGE, height=44, expand=True,
                              on_click=lambda e: self.set_pref("language", other),
                              style=ft.ButtonStyle(color=p.text, side=ft.BorderSide(1, p.border),
                                                   shape=ft.RoundedRectangleBorder(radius=10))),
            ft.IconButton(ft.Icons.LIGHT_MODE_OUTLINED if self.dark else ft.Icons.DARK_MODE_OUTLINED,
                          icon_color=p.text, width=44, height=44,
                          on_click=lambda e: self.set_pref("theme", "light" if self.dark else "dark"),
                          style=ft.ButtonStyle(side=ft.BorderSide(1, p.border),
                                               shape=ft.RoundedRectangleBorder(radius=10))),
        ], spacing=8)
        side = ft.BorderSide(1, p.border)
        return ft.Container(
            ft.Column([
                ft.Row([mark(p.accent, p.on_accent, self.jobs.overall_progress()),
                        ft.Text(t("app"), size=19, weight=ft.FontWeight.BOLD, color=p.text)],
                       spacing=10),
                ft.Container(height=12),
                ft.Text(t("tools").upper(), size=12, weight=ft.FontWeight.W_600, color=p.muted),
                *[nav(v) for v in VIEWS],
                ft.Divider(color=p.border),
                nav("library"),
                ft.Container(expand=True),
                bottom,
                nav("settings"),
            ], spacing=4),
            width=248, padding=ft.Padding.symmetric(horizontal=14, vertical=20), bgcolor=p.side,
            # The line sits between the sidebar and the screen, in either direction.
            border=ft.Border.only(left=side) if self.t.rtl else ft.Border.only(right=side),
        )

    # ----- background refresh -----

    def _jobs_changed(self) -> None:
        self._dirty = True

    def _refresher(self) -> None:
        while True:
            time.sleep(REFRESH_SECONDS)
            if not self._dirty:
                continue
            self._dirty = False
            states = tuple((j.id, j.state) for j in self.jobs.jobs)
            try:
                if states != self._job_states:
                    self._job_states = states
                    self.render()  # a job started or ended: results may have changed
                else:
                    with self._render_lock:
                        self.sidebar_slot.content = self._sidebar()
                        self.main_slot.content = self._screen()
                        self.page.update()
            except Exception:  # noqa: BLE001 - the window may be closing
                return

    # ----- navigation and choices -----

    def go(self, view: str, item_id: str | None = None) -> None:
        self.view = view
        if item_id:
            self.selected[view] = item_id
        self.render()

    def selected_item(self, view: str):
        wanted = self.selected.get(view)
        items = self.library.items()
        return next((i for i in items if i.id == wanted), items[0] if items else None)

    def select(self, view: str, item_id: str) -> None:
        self.selected[view] = item_id
        self.render()

    def set_pref(self, name: str, value) -> None:
        setattr(self.prefs, name, value)
        save_prefs(self.prefs, self.settings.data_dir)
        if name == "parallel_jobs":
            self.jobs.set_max_parallel(value)
        self.render()

    # ----- models -----

    def hardware(self) -> config.Hardware:
        if self._hardware is None:
            self._hardware = config.detect_hardware()
        return self._hardware

    def _reload_settings(self) -> None:
        """Apply the model choices. Jobs already running keep the models they started with."""
        new = config.load_settings(self.hardware(), prefs=self.prefs)
        self.settings = replace(new, data_dir=self.settings.data_dir)
        self.url_input.value = self.settings.llm_url
        self._chats.clear()  # the next question opens a chat with the new model

    def set_model_pref(self, name: str, value: str) -> None:
        if name == "llm_url":
            value = value.strip().rstrip("/")
            if value == self.settings.llm_url:
                return
            if value and not config.is_local_url(value):
                self.model_status = ("not_local", {})
                self.render()
                return
        setattr(self.prefs, name, value)
        if name in ("llm_engine", "llm_url"):
            # Model names belong to one program: start again with automatic ones.
            self.prefs.llm_model = self.prefs.embed_model = ""
            if name == "llm_engine":
                self.prefs.llm_url = ""
                self.custom_url = False
            self.model_list = None
            self.model_status = ("", {})
        save_prefs(self.prefs, self.settings.data_dir)
        self._reload_settings()
        self.render()

    def _url_entered(self, e) -> None:
        self.set_model_pref("llm_url", self.url_input.value or "")

    def choose_app(self, key: str) -> None:
        if key == "custom":
            self.custom_url = True
            self.render()
            return
        self.custom_url = False
        self.set_model_pref("llm_url", config.LOCAL_APPS[key][1])

    def connect_models(self) -> None:
        """List the program's models in the background, then fill the dropdowns."""
        self.model_status = ("connecting", {})
        self.render()
        settings = self.settings

        def work():
            found = llm.list_models(settings)
            if self.settings is not settings:
                return  # the choice changed while connecting
            self.model_list = found
            if found is None:
                self.model_status = ("not_running", {"name": settings.engine_name,
                                                     "url": settings.llm_url})
            else:
                self.model_status = ("connected", {"name": settings.engine_name,
                                                   "count": len(found)})
            self.render()

        self.page.run_thread(work)

    def toggle_advanced(self) -> None:
        self.show_advanced = not self.show_advanced
        self.render()

    def toggle_step(self, step: str, on: bool) -> None:
        steps = set(self.prefs.auto_steps)
        steps.add(step) if on else steps.discard(step)
        self.set_pref("auto_steps", [s for s in tasks.STEPS if s in steps])

    def set_add_option(self, name: str, value: str) -> None:
        self.add_options[name] = value

    def set_exam_option(self, name: str, value) -> None:
        self.exam_options[name] = value
        self.render()

    def toast(self, message: str) -> None:
        self.page.show_dialog(ft.SnackBar(ft.Text(message)))

    async def copy(self, text: str) -> None:
        await ft.Clipboard().set(text)
        self.toast(self.t("copied"))

    # ----- adding files and starting work -----

    async def add_files(self, e=None) -> None:
        exts = sorted(e.lstrip(".") for e in media.AUDIO_VIDEO_EXTS | media.DOCUMENT_EXTS)
        files = await self.picker.pick_files(allow_multiple=True, allowed_extensions=exts)
        paths = [Path(f.path) for f in files or [] if f.path]
        self.add_paths(paths)

    def add_paths(self, paths: list[Path]) -> None:
        subject = self.add_options["subject"] if self.view == "transcribe" else (
            self.library_subject if self.view == "library" else None)
        added = 0
        for path in paths:
            kind = media.kind_of(path)
            if kind == "unsupported":
                self.toast(self.t("unsupported", name=path.name))
                continue
            item = self.library.add(path, kind, subject=subject)
            added += 1
            if self.prefs.workflow == "automatic":
                steps = [s for s in self.prefs.auto_steps if not (s == "transcribe" and kind == "document")]
                if steps:
                    self.start(steps[0], item, then=steps[1:])
            elif kind == "media":
                self.start("transcribe", item)
        if added:
            self.toast(self.t("added", n=added, subject=screens.subject_name(self, subject or "Unsorted")))
        self.render()

    def start(self, step: str, item, then: list[str] | None = None, new: bool = False) -> Job:
        """Queue `step` for `item`, transcribing first when it needs a transcript."""
        then = list(then or [])
        if step != "transcribe" and tasks.needs_transcript(item):
            then.insert(0, step)
            step = "transcribe"
        language = self.add_options["language"]
        run = {
            "transcribe": lambda: tasks.transcribe(self.settings, item,
                                                   None if language == "auto" else language),
            "summarize": lambda: tasks.summarize(self.settings, item, self.prefs.kind),
            "chat": lambda: tasks.prepare_chat(self.settings, item),
            "exam": lambda: tasks.make_exam(self.settings, item, kind=self.prefs.kind,
                                            **self.exam_options),
        }[step]()
        if step == "exam" and new:
            self.exam_answers.pop(item.id, None)
            (item.path / "exam.json").unlink(missing_ok=True)
        suffix = Path(item.source).suffix
        job = self.jobs.submit(f"{item.title}{suffix}", step, item.id, run)
        if then:
            self.follow_ups[job.id] = then
        self.render()
        return job

    def _job_done(self, job: Job) -> None:
        if job.task == "download":
            self.run_setup_check()  # show the new models as ready
        then = self.follow_ups.pop(job.id, None)
        if then:
            self.start(then[0], self.library.get(job.item_id), then=then[1:])

    # ----- chat -----

    def chat_for(self, item):
        if item.id not in self._chats:
            self._chats[item.id] = tasks.open_chat(self.settings, item, self.prefs.kind)
        return self._chats[item.id]

    def ask(self, item) -> None:
        question = (self.chat_input.value or "").strip()
        if not question or self.pending_question.get(item.id):
            return
        self.chat_input.value = ""
        self.pending_question[item.id] = question
        self.render()

        def work():
            try:
                self.chat_for(item).ask(question)
            except Exception as exc:  # noqa: BLE001 - shown to the user
                self.toast(self.t("error", error=exc))
            finally:
                self.pending_question.pop(item.id, None)
                self.render()
        self.page.run_thread(work)

    def new_chat(self, item) -> None:
        self.chat_for(item).clear()
        self.render()

    # ----- exam -----

    def answer(self, item, n: int, choice: int) -> None:
        self.exam_answers.setdefault(item.id, {"answers": {}, "self": {}, "checked": False})
        self.exam_answers[item.id]["answers"][n] = choice

    def self_check(self, item, n: int, ok: bool) -> None:
        self.exam_answers[item.id]["self"][n] = ok
        self.render()

    def check_exam(self, item) -> None:
        self.exam_answers.setdefault(item.id, {"answers": {}, "self": {}, "checked": False})
        self.exam_answers[item.id]["checked"] = True
        self.render()

    # ----- library -----

    def open_subject(self, subject: str) -> None:
        self.library_subject, self.library_item = subject, None
        self.render()

    def open_item(self, item_id: str) -> None:
        self.library_item = item_id
        self.render()

    def move_item(self, item, subject: str) -> None:
        self.library.move(item.id, subject)
        self.render()

    def remove_item(self, item) -> None:
        def confirm(e):
            self.page.pop_dialog()
            self.library.remove(item.id)
            self.library_item = None
            self.render()
        self.page.show_dialog(ft.AlertDialog(
            title=ft.Text(f"{self.t('remove')}: {item.title}"),
            content=ft.Text(self.t("remove_note")),
            actions=[ft.TextButton(self.t("cancel"), on_click=lambda e: self.page.pop_dialog()),
                     ft.FilledButton(self.t("remove"), on_click=confirm)]))

    def subject_dialog(self, old: str | None = None) -> None:
        field = ft.TextField(label=self.t("subject_name"), value=old or "", autofocus=True)

        def save(e):
            try:
                if old:
                    self.library_subject = self.library.rename_subject(old, field.value or "")
                else:
                    self.library_subject = self.library.add_subject(field.value or "")
            except LibraryError as exc:
                field.error = str(exc)
                field.update()
                return
            self.page.pop_dialog()
            self.render()
        field.on_submit = save
        self.page.show_dialog(ft.AlertDialog(
            title=ft.Text(self.t("rename") if old else self.t("new_subject")), content=field,
            actions=[ft.TextButton(self.t("cancel"), on_click=lambda e: self.page.pop_dialog()),
                     ft.FilledButton(self.t("save"), on_click=save)]))

    def delete_subject(self, name: str) -> None:
        try:
            self.library.delete_subject(name)
            self.library_subject = None
        except LibraryError as exc:
            self.toast(str(exc))
        self.render()

    def show_result(self, item, step: str) -> None:
        text = screens.read_transcript_text(item) if step == "transcript" else ""
        self.page.show_dialog(ft.AlertDialog(
            title=ft.Text(f"{self.t(step)} — {item.title}"),
            content=ft.Container(ft.Column([ft.Text(text, selectable=True)], scroll=ft.ScrollMode.AUTO),
                                 width=700, height=500),
            actions=[ft.TextButton(self.t("copy"), on_click=lambda e: self.page.run_task(self.copy, text)),
                     ft.TextButton("OK", on_click=lambda e: self.page.pop_dialog())]))

    # ----- settings -----

    def run_setup_check(self) -> None:
        """Check the setup and the models in the background, then redraw."""
        if self.checking:
            return
        self.checking = True
        self.render()
        settings = self.settings

        def work():
            try:
                self.checks = doctor.run_checks(settings, self.hardware())
                self.installed_models = llm.list_models(settings)
                self.whisper_ready = doctor.whisper_downloaded(
                    settings.models.whisper_model, settings.data_dir / "models")
            finally:
                self.checking = False
            self.render()

        self.page.run_thread(work)

    # ----- first-run setup -----

    def open_setup(self) -> None:
        self.go("setup")
        self.run_setup_check()

    def download_models(self) -> Job:
        job = self.jobs.submit(self.t("najizni_models"), "download", "setup",
                               tasks.download_models(self.settings))
        self.render()
        return job

    async def get_ollama(self) -> None:
        """Open Ollama's download page; Check again notices it once it runs."""
        await ft.UrlLauncher().launch_url(OLLAMA_DOWNLOAD)

    def finish_setup(self) -> None:
        self.prefs.setup_done = True
        save_prefs(self.prefs, self.settings.data_dir)
        self.go("transcribe")


# ----- demo data, to try the interface without models -----

def _demo(app: NajizniApp, folder: Path) -> None:
    """Sample subjects and files, and jobs that move slowly, for screenshots and trying the UI."""
    lib = app.library
    folder.mkdir(parents=True, exist_ok=True)
    samples = [("Physics – Lecture 7.mp4", "Physics"), ("Team sync – Sep 12.m4a", "Unsorted"),
               ("Chapter 4 slides.pdf", "History"), ("الثورة الفرنسية.mp3", "History")]
    for subject in ("History", "Physics"):
        if not lib.find_subject(subject):
            lib.add_subject(subject)
    for name, subject in samples:
        path = folder / name
        path.write_bytes(b"demo")
        lib.add(path, media.kind_of(path), subject=subject)

    def slow(seconds: float):
        def run(job: Job):
            steps = 200
            for i in range(steps):
                if job.should_stop():
                    return None
                time.sleep(seconds / steps)
                job.progress(i + 1, steps)
            return "demo"
        return run

    items = {i.title: i for i in lib.items()}
    _demo_results(items["الثورة الفرنسية"])
    for (title, task, seconds) in (("Physics – Lecture 7", "transcribe", 400),
                                   ("Team sync – Sep 12", "summarize", 120),
                                   ("Chapter 4 slides", "exam", 60)):
        it = items[title]
        app.jobs.submit(f"{title}{Path(it.source).suffix}", task, it.id, slow(seconds))
    for view in ("summarize", "chat", "exam"):
        app.selected[view] = items["الثورة الفرنسية"].id


def _demo_results(item) -> None:
    """A finished Arabic lecture: transcript, summary, exam and a short chat."""
    from ..exam import Exam, Question
    from ..rag import CHAT_FILE, INDEX_DIR
    from ..storage import write_json_atomic
    from ..summarize import SectionSummary, SummaryResult

    segs = [[0.0, 6.0, "بدأت الثورة الفرنسية عام 1789 في باريس."],
            [760.0, 768.0, "من أسبابها الأزمة المالية وغياب العدالة في الضرائب."]]
    write_json_atomic(item.path / "transcript.json", {
        "source": item.title, "language": "ar", "duration": 3600.0,
        "segments": [{"start": a, "end": b, "text": c} for a, b, c in segs],
        "model": "medium"})
    summary = SummaryResult("lecture", "ar", {
        "summary": "تشرح المحاضرة أسباب الثورة الفرنسية ومراحلها ونتائجها على أوروبا.",
        "key_points": ["بدأت الثورة عام 1789 في باريس.",
                       "الأزمة المالية من أهم أسبابها.", "انتهت بصعود نابليون."],
        "terms": [{"term": "الطبقة الثالثة", "meaning": "عامة الشعب خارج النبلاء ورجال الدين."}]},
        [SectionSummary("0:00 – 25:00", "الأسباب"), SectionSummary("25:00 – 50:00", "المراحل")])
    write_json_atomic(item.path / "summary.json", summary.to_dict())
    (item.path / "summary.md").write_text(summary.to_markdown(), encoding="utf-8")
    exam = Exam("ar", "medium", [
        Question("mcq", "متى بدأت الثورة الفرنسية؟", "1789", "ذُكر ذلك في بداية المحاضرة.",
                 "0:00 – 25:00", ["1776", "1789", "1815", "1848"], 1),
        Question("short", "اذكر سببًا من أسباب الثورة.", "الأزمة المالية وغياب العدالة في الضرائب.",
                 "ذُكر في القسم الأول.", "0:00 – 25:00"),
    ])
    write_json_atomic(item.path / "exam.json", exam.to_dict())
    (item.path / INDEX_DIR).mkdir(exist_ok=True)
    write_json_atomic(item.path / INDEX_DIR / "index.json", {"complete": True, "fingerprint": "demo"})
    write_json_atomic(item.path / CHAT_FILE, {"turns": [{
        "question": "ما أسباب الثورة الفرنسية؟",
        "text": "من أهم أسبابها الأزمة المالية [12:40] وغياب العدالة في الضرائب [12:40].",
        "sources": [{"cite": "12:40", "text": segs[1][2]}]}]})


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="najizni-app", description="Najizni desktop app")
    parser.add_argument("--web", action="store_true", help="open in the browser")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--demo", action="store_true", help="sample files and jobs")
    parser.add_argument("--setup", action="store_true", help="open the first-run setup screen")
    parser.add_argument("--self-test", nargs="?", const="", metavar="REPORT", type=str,
                        help="check that the app's parts load, write the result to REPORT, "
                        "and exit without opening a window")
    args = parser.parse_args(argv)

    if args.self_test is not None:
        raise SystemExit(runtime.write_self_test(Path(args.self_test) if args.self_test else None))
    runtime.setup_logging()  # only in the installed app, which has no terminal

    def start(page: ft.Page) -> None:
        app = NajizniApp(page)
        if args.demo:
            _demo(app, app.settings.data_dir / "demo-files")
            if app.view == "setup" and not args.setup:
                app.view = "transcribe"  # the demo is for looking around
            app.render()
        if args.setup and app.view != "setup":
            app.open_setup()

    try:
        ft.run(start, assets_dir=str(ASSETS), no_cdn=True, port=args.port,
               view=ft.AppView.WEB_BROWSER if args.web else ft.AppView.FLET_APP)
    except Exception as exc:
        log.exception("Najizni stopped with an error")
        if runtime.blocked_by_windows(exc) and runtime.show_blocked_message():
            raise SystemExit(1) from None
        raise


if __name__ == "__main__":
    main()
