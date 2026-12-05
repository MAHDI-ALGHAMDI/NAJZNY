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


def test_model_choices_are_saved_and_cleaned(tmp_path):
    p = load_prefs(tmp_path)
    assert (p.llm_engine, p.llm_url, p.llm_model, p.whisper) == ("ollama", "", "", "auto")
    save_prefs(Prefs(llm_engine="local_app", llm_url="http://192.168.1.20:1234/v1",
                     llm_model=" qwen2.5-7b-instruct ", whisper="large-v3-turbo"), tmp_path)
    p = load_prefs(tmp_path)
    assert (p.llm_engine, p.llm_url, p.llm_model, p.whisper) == (
        "local_app", "http://192.168.1.20:1234/v1", "qwen2.5-7b-instruct", "large-v3-turbo")


def test_bad_model_choices_fall_back(tmp_path):
    (tmp_path / "prefs.json").write_text(json.dumps({
        "llm_engine": "cloud", "whisper": "medium.en", "llm_model": 7,
        "llm_url": "https://api.openai.com/v1"}), encoding="utf-8")
    p = load_prefs(tmp_path)
    assert (p.llm_engine, p.whisper, p.llm_model) == ("ollama", "auto", "")
    assert p.llm_url == ""  # online addresses are never kept


def test_setup_done_is_remembered(tmp_path):
    assert load_prefs(tmp_path).setup_done is False
    save_prefs(Prefs(setup_done=True), tmp_path)
    assert load_prefs(tmp_path).setup_done is True
    (tmp_path / "prefs.json").write_text(json.dumps({"setup_done": "yes"}), encoding="utf-8")
    assert load_prefs(tmp_path).setup_done is False
