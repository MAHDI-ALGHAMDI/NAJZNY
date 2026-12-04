import json

from najizni import prefs
from najizni.prefs import Prefs, load_prefs, save_prefs


def test_defaults_when_nothing_saved(tmp_path, monkeypatch):
    monkeypatch.setattr(prefs, "system_language", lambda: "ar")
    p = load_prefs(tmp_path)
    assert p.language == "ar"  # follows the computer's language
    assert (p.theme, p.accent, p.workflow, p.parallel_jobs) == ("system", "green", "separate", 2)


def test_save_and_load(tmp_path):
    save_prefs(Prefs(language="ar", accent="violet", workflow="automatic",
                     auto_steps=["exam", "transcribe"], parallel_jobs=3), tmp_path)
    p = load_prefs(tmp_path)
    assert (p.language, p.accent, p.workflow, p.parallel_jobs) == ("ar", "violet", "automatic", 3)
    assert p.auto_steps == ["transcribe", "exam"]  # always in pipeline order


def test_bad_values_fall_back(tmp_path):
    (tmp_path / "prefs.json").write_text(json.dumps({
        "language": "fr", "theme": "pink", "accent": 5, "parallel_jobs": 99,
        "auto_steps": "all", "unknown": 1}), encoding="utf-8")
    p = load_prefs(tmp_path)
    assert p.language in ("en", "ar") and p.theme == "system" and p.accent == "green"
    assert p.parallel_jobs == 3 and p.auto_steps == ["transcribe", "summarize", "chat"]
    (tmp_path / "prefs.json").write_text("{not json", encoding="utf-8")
    assert load_prefs(tmp_path).accent == "green"
