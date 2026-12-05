"""The interface without a window: a stand-in page records what the app draws."""

import time

import pytest

flet = pytest.importorskip("flet")

from najizni import config, doctor, llm, tasks
from najizni.prefs import Prefs, load_prefs, save_prefs
from najizni.ui import app as ui_app
from najizni.ui import screens
from najizni.ui.i18n import STRINGS, Text
from najizni.ui.theme import ACCENTS, palette


class FakePage:
    def __init__(self):
        self.controls = []
        self.updates = 0
        self.dialogs = []
        self.platform_brightness = None

    def add(self, *controls):
        self.controls.extend(controls)

    def update(self, *controls):
        self.updates += 1

    def show_dialog(self, dialog):
        self.dialogs.append(dialog)

    def pop_dialog(self):
        return self.dialogs.pop() if self.dialogs else None

    def run_thread(self, fn, *args):
        fn(*args)

    def run_task(self, fn, *args):
        pass


@pytest.fixture
def fresh(tmp_path, monkeypatch):
    """A first start: nothing saved yet."""
    monkeypatch.setenv("NAJIZNI_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(ui_app.NajizniApp, "_refresher", lambda self: None)
    monkeypatch.setattr(doctor, "run_checks", lambda s, hw: [doctor.Check("Python", True, "3.12")])
    monkeypatch.setattr(llm, "list_models", lambda s: None)  # Ollama not running
    return tmp_path / "home"


@pytest.fixture
def app(fresh):
    save_prefs(Prefs(setup_done=True), fresh)  # past the first-run screen
    return ui_app.NajizniApp(FakePage())


def texts(control) -> str:
    """Every piece of text in a control tree, to look for what the screen shows."""
    found, stack, seen = [], [control], set()
    while stack:
        c = stack.pop()
        if isinstance(c, (list, tuple)):
            stack.extend(c)
            continue
        if not isinstance(c, flet.Control) or id(c) in seen:
            continue
        seen.add(id(c))
        for name in ("value", "text", "label", "tooltip", "content"):
            v = getattr(c, name, None)
            if isinstance(v, str):
                found.append(v)
            elif isinstance(v, flet.Control):
                stack.append(v)
        for name in ("content", "controls", "options", "segments", "actions", "title"):
            v = getattr(c, name, None)
            if v is not None:
                stack.append(v)
    return "\n".join(found)


def contrast(a: str, b: str) -> float:
    def lum(h):
        rgb = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_every_text_exists_in_both_languages():
    assert set(STRINGS["en"]) == set(STRINGS["ar"])
    t = Text("ar")
    assert t.rtl and t("jobs_count", running=1, waiting=2) == "1 قيد العمل · 2 بالانتظار"
    assert Text("fr").language == "en"


@pytest.mark.parametrize("accent", list(ACCENTS))
@pytest.mark.parametrize("dark", [False, True])
def test_colors_are_readable(accent, dark):
    p = palette(accent, dark)
    assert contrast(p.accent, p.surface) >= 4.5  # accent text on cards
    assert contrast(p.on_accent, p.accent) >= 4.5  # text on the main button
    assert contrast(p.muted, p.bg) >= 4.5
    assert contrast(p.text, p.bg) >= 7


@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_every_screen_draws(app, language, theme, tmp_path):
    ui_app._demo(app, tmp_path / "demo")
    app.set_pref("language", language)
    app.set_pref("theme", theme)
    assert app.page.rtl == (language == "ar")
    for view in ("transcribe", "summarize", "chat", "exam", "library", "settings"):
        app.go(view)
        assert app.main_slot.content is not None
    app.run_setup_check()
    assert app.checks
    for job in app.jobs.jobs:
        app.jobs.stop(job.id)


def test_adding_files(app, tmp_path, monkeypatch):
    started = []
    monkeypatch.setattr(app, "start", lambda step, item, then=None, new=False: started.append(
        (step, item.title, then)))
    notes = tmp_path / "notes.pdf"
    notes.write_bytes(b"%PDF")
    lecture = tmp_path / "lecture.mp3"
    lecture.write_bytes(b"x")
    (tmp_path / "photo.png").write_bytes(b"x")

    app.add_options["subject"] = "History"
    app.add_paths([notes, lecture, tmp_path / "photo.png"])
    assert [i.title for i in app.library.items("History")] and "History" in app.library.subjects()
    assert started == [("transcribe", "lecture", None)]  # separate tools: only transcription
    assert any("photo.png" in d.content.value for d in app.page.dialogs)

    started.clear()
    app.prefs.workflow = "automatic"
    app.prefs.auto_steps = ["transcribe", "summarize", "exam"]
    app.add_paths([notes, lecture])
    assert started == [("summarize", "notes", ["exam"]),
                       ("transcribe", "lecture", ["summarize", "exam"])]


def test_steps_wait_for_the_transcript(app, tmp_path, monkeypatch):
    ran = []

    def fake(step):
        def make(settings, item, *a, **k):
            def run(job):
                ran.append(step)
                if step == "transcribe":  # like the real one: the transcript is saved
                    (item.path / "transcript.json").write_text("{}", encoding="utf-8")
                return step
            return run
        return make
    for name in ("transcribe", "summarize", "prepare_chat", "make_exam"):
        monkeypatch.setattr(tasks, name, fake(name))
    lecture = tmp_path / "lecture.mp3"
    lecture.write_bytes(b"x")
    item = app.library.add(lecture, "media")

    job = app.start("exam", item)
    assert job.task == "transcribe"  # no transcript yet: transcribe first
    for _ in range(200):  # the follow-up is queued when the first job ends
        app.jobs.wait()
        if len(ran) == 2:
            break
        time.sleep(0.01)
    app.jobs.wait()
    assert ran == ["transcribe", "make_exam"]


def test_exam_checking(app, tmp_path):
    ui_app._demo(app, tmp_path / "demo")
    for job in app.jobs.jobs:
        app.jobs.stop(job.id)
    item = next(i for i in app.library.items() if i.title == "الثورة الفرنسية")
    app.answer(item, 0, 1)  # the right year
    app.check_exam(item)
    app.self_check(item, 1, True)
    app.go("exam", item.id)
    text = repr(app.main_slot.content)
    assert app.exam_answers[item.id]["checked"]
    assert text  # drawn without errors after checking


def test_subject_dialog_and_moves(app, tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("hello", encoding="utf-8")
    item = app.library.add(f, "document")
    app.subject_dialog()
    dialog = app.page.dialogs[-1]
    dialog.content.value = "Physics"
    dialog.actions[1].on_click(None)
    assert "Physics" in app.library.subjects() and not app.page.dialogs
    app.move_item(item, "Physics")
    assert app.library.get(item.id).subject == "Physics"
    app.delete_subject("Physics")  # not empty: a message, nothing deleted
    assert "Physics" in app.library.subjects()


def test_subject_names_in_arabic(app):
    app.set_pref("language", "ar")
    assert screens.subject_name(app, "Unsorted") == "غير مصنّف"
    assert screens.subject_name(app, "History") == "History"


LM_STUDIO = ["qwen2.5-7b-instruct", "text-embedding-bge-m3", "llama-3.1-8b-instruct"]


@pytest.mark.parametrize("language", ["en", "ar"])
def test_choosing_the_language_model(app, monkeypatch, language):
    app.set_pref("language", language)
    app.go("settings")
    app.set_model_pref("llm_engine", "local_app")
    assert app.settings.llm_engine == "local_app"
    assert app.settings.llm_url == "http://localhost:1234/v1"
    assert app.url_input.value == app.settings.llm_url

    monkeypatch.setattr(llm, "list_models", lambda s: LM_STUDIO)
    app.connect_models()
    assert app.model_list == LM_STUDIO and app.model_status[0] == "connected"
    assert "llama-3.1-8b-instruct" in texts(app.main_slot.content)  # in the model list

    app._chats["x"] = object()
    app.set_model_pref("llm_model", "llama-3.1-8b-instruct")
    assert app.settings.models.llm_model == "llama-3.1-8b-instruct"
    assert app._chats == {}  # the next chat uses the new model

    app.choose_app("llamacpp")
    assert app.settings.llm_url == "http://localhost:8080/v1"
    assert app.prefs.llm_model == "" and app.model_list is None  # names belong to one program

    app.url_input.value = "https://api.openai.com/v1"
    app._url_entered(None)
    assert app.model_status[0] == "not_local"
    assert app.settings.llm_url == "http://localhost:8080/v1"  # unchanged

    app.choose_app("custom")
    app.url_input.value = "http://192.168.1.30:1234/v1"
    app._url_entered(None)
    assert app.settings.llm_url == "http://192.168.1.30:1234/v1"

    app.set_model_pref("llm_engine", "ollama")
    assert app.settings.llm_url == config.DEFAULT_OLLAMA_URL


def test_program_not_running(app, monkeypatch):
    app.go("settings")
    monkeypatch.setattr(llm, "list_models", lambda s: None)
    app.connect_models()
    assert app.model_status == ("not_running", {"name": "Ollama", "url": app.settings.llm_url})


@pytest.mark.parametrize("language", ["en", "ar"])
def test_choosing_the_whisper_size(app, language):
    app.set_pref("language", language)
    app.go("settings")
    app.set_model_pref("whisper", "fast")
    assert app.settings.models.whisper_model == "small"
    app.toggle_advanced()
    app.set_model_pref("whisper", "large-v3-turbo")
    assert app.settings.models.whisper_model == "large-v3-turbo"
    assert "large-v3-turbo" in texts(app.main_slot.content)
    assert load_prefs(app.settings.data_dir).whisper == "large-v3-turbo"  # kept after a restart


def test_library_shows_the_whisper_size(app, tmp_path):
    ui_app._demo(app, tmp_path / "demo")
    for job in app.jobs.jobs:
        app.jobs.stop(job.id)
    item = next(i for i in app.library.items() if i.title == "الثورة الفرنسية")
    app.go("library")
    app.open_item(item.id)
    assert "Transcribed with medium" in texts(app.main_slot.content)


# ----- first-run setup -----

@pytest.mark.parametrize("language", ["en", "ar"])
def test_first_start_shows_setup(fresh, language):
    save_prefs(Prefs(language=language), fresh)
    app = ui_app.NajizniApp(FakePage())
    assert app.view == "setup" and not app.sidebar_slot.visible
    shown = texts(app.main_slot.content)
    assert app.t("welcome") in shown and app.t("download_models") in shown
    assert app.t("ollama_down") in shown  # the checks ran: Ollama is not running
    assert app.checks and not app.checking

    app.finish_setup()
    assert app.view == "transcribe" and app.sidebar_slot.visible
    again = ui_app.NajizniApp(FakePage())
    assert again.view == "transcribe"  # only once


def test_setup_shows_ready_models_and_downloads_the_rest(fresh, monkeypatch):
    # The chosen models depend on the computer's RAM, so report whichever were chosen.
    monkeypatch.setattr(llm, "list_models",
                        lambda s: [s.models.llm_model, f"{s.models.embed_model}:latest"])
    app = ui_app.NajizniApp(FakePage())
    shown = texts(app.main_slot.content)
    assert shown.splitlines().count(app.t("model_ready")) == 2  # Ollama's; Whisper not yet
    assert app.t("download_models") in shown

    ran = []
    monkeypatch.setattr(tasks, "download_models", lambda s: lambda job: ran.append(1) or ["medium"])
    monkeypatch.setattr(doctor, "whisper_downloaded", lambda size, folder: True)
    app.download_models()
    app.jobs.wait()
    assert ran == [1] and app.whisper_ready  # checked again after the download
    shown = texts(app.main_slot.content)
    assert shown.splitlines().count(app.t("model_ready")) == 3
    assert app.t("download_models") not in shown


def test_setup_with_another_local_app(fresh):
    save_prefs(Prefs(llm_engine="local_app"), fresh)
    app = ui_app.NajizniApp(FakePage())
    shown = texts(app.main_slot.content)
    assert "LM Studio downloads its own models" in shown and app.t("connect") in shown


def test_setup_can_be_opened_again_from_settings(app):
    app.go("settings")
    assert app.t("setup_again") in texts(app.main_slot.content)
    app.open_setup()
    assert app.view == "setup"


def _controls(control):
    stack, seen = [control], set()
    while stack:
        c = stack.pop()
        if isinstance(c, (list, tuple)):
            stack.extend(c)
            continue
        if not isinstance(c, flet.Control) or id(c) in seen:
            continue
        seen.add(id(c))
        yield c
        for name in ("content", "controls", "actions", "title"):
            v = getattr(c, name, None)
            if v is not None:
                stack.append(v)


def _button(control, label):
    return next(c for c in _controls(control)
                if getattr(c, "on_click", None) and label in texts(c))


@pytest.mark.parametrize("language", ["en", "ar"])
def test_setup_offers_ollama_when_it_is_missing(fresh, monkeypatch, language):
    save_prefs(Prefs(language=language), fresh)
    app = ui_app.NajizniApp(FakePage())
    tasks_run = []
    app.page.run_task = lambda fn, *args: tasks_run.append(fn)
    _button(app.main_slot.content, app.t("get_ollama")).on_click(None)
    assert tasks_run == [app.get_ollama]

    # Once Ollama is installed and running, Check again notices it.
    monkeypatch.setattr(llm, "list_models", lambda s: [s.models.llm_model, s.models.embed_model])
    buttons = [c for c in _controls(app.main_slot.content)
               if getattr(c, "on_click", None) and app.t("check_again") in texts(c)]
    buttons[-1].on_click(None)
    shown = texts(app.main_slot.content)
    assert app.t("ollama_down") not in shown and app.t("get_ollama") not in shown


def test_get_ollama_opens_the_download_page(app, monkeypatch):
    import asyncio

    opened = []

    class FakeLauncher:
        async def launch_url(self, url):
            opened.append(url)

    monkeypatch.setattr(flet, "UrlLauncher", FakeLauncher)
    asyncio.run(app.get_ollama())
    assert opened == ["https://ollama.com/download"]


def test_settings_show_the_version(app):
    from najizni import __version__

    app.go("settings")
    assert f"Najizni {__version__}" in texts(app.main_slot.content)
