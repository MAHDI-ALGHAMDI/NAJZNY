"""The installed app's logging and self-test (run here from source)."""

import logging
import sys

import pytest

from najizni import runtime


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("NAJIZNI_HOME", str(tmp_path / "home"))
    root = logging.getLogger()
    before = list(root.handlers)
    yield tmp_path / "home"
    for handler in root.handlers[:]:
        if handler not in before:
            root.removeHandler(handler)
            handler.close()


def test_from_source_the_terminal_keeps_its_output(home):
    assert runtime.setup_logging() is None
    assert not (home / "logs").exists()


def test_installed_app_writes_output_to_the_log(home, monkeypatch):
    # A window app on Windows has no stdout or stderr at all.
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    path = runtime.setup_logging()
    assert path == home / "logs" / "najizni.log"
    print("progress 50%")  # what a download progress bar would do
    sys.stderr.write("a warning\n")
    sys.stderr.flush()
    assert not sys.stderr.isatty()
    logging.getLogger("najizni.test").warning("logged")
    for handler in logging.getLogger().handlers:
        handler.flush()
    text = path.read_text(encoding="utf-8")
    assert "starting" in text and "progress 50%" in text and "a warning" in text
    assert "logged" in text


def test_self_test_passes_from_source(home, tmp_path):
    report = tmp_path / "report.txt"
    assert runtime.write_self_test(report) == 0
    text = report.read_text(encoding="utf-8")
    assert "All checks passed." in text and text.count("[OK]") == 7


def test_self_test_reports_a_failure_and_carries_on(home, tmp_path, monkeypatch):
    def broken():
        raise ImportError("No module named 'ctranslate2'")

    monkeypatch.setattr(runtime, "_ctranslate2", broken)
    results = runtime.self_test()
    failed = [(name, detail) for name, ok, detail in results if not ok]
    assert len(results) == 7 and len(failed) == 1
    assert "ctranslate2" in failed[0][1]
    assert runtime.write_self_test(tmp_path / "r.txt") == 1


def test_installed_app_checks_its_window_program(monkeypatch, tmp_path):
    flet_desktop = pytest.importorskip("flet_desktop")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(flet_desktop, "get_package_bin_dir", lambda: str(tmp_path))
    with pytest.raises(RuntimeError, match="download it on first start"):
        runtime._flet_client()
    (tmp_path / flet_desktop.get_artifact_filename()).write_bytes(b"x" * 10)
    assert flet_desktop.get_artifact_filename() in runtime._flet_client()


def test_app_self_test_flag_exits_without_a_window(home, tmp_path):
    from najizni.ui import app

    with pytest.raises(SystemExit) as stop:
        app.main(["--self-test", str(tmp_path / "r.txt")])
    assert stop.value.code == 0
    assert "All checks passed." in (tmp_path / "r.txt").read_text(encoding="utf-8")
