import json

import pytest

from najizni import summarize
from najizni.content import Section
from najizni.schemas import LectureSummary, MeetingSummary
from najizni.summarize import Summarizer


class FakeLLM:
    """Stands in for ChatOllama. Records every prompt it receives."""

    def __init__(self, section_reply="part summary"):
        self.prompts = []
        self.structured_inputs = []
        self.section_reply = section_reply

    def __call__(self, prompt_value):
        text = prompt_value.to_string()
        self.prompts.append(text)
        if "Merge them" in text:
            return "merged summary"
        return f"{self.section_reply} {len(self.prompts)}"

    def with_structured_output(self, schema):
        def answer(prompt_value):
            self.structured_inputs.append(prompt_value.to_string())
            if schema is LectureSummary:
                return LectureSummary(summary="Overall.", key_points=["Point one", "Point two"],
                                      terms=[{"term": "Entropy", "meaning": "Disorder."}])
            return MeetingSummary(summary="Meeting.", key_points=["Budget"],
                                  decisions=["Ship in May"],
                                  action_items=[{"task": "Send report", "owner": "Sara"}])
        return answer


def sections(n=3, size=50):
    return [Section(f"{i * 25}:00", f"text of section {i} " + "x" * size) for i in range(n)]


def test_lecture_summary(tmp_path):
    llm = FakeLLM()
    progress = []
    result = Summarizer(llm).summarize(
        sections(3), "lecture", "ar", tmp_path, on_progress=lambda d, t: progress.append((d, t)))

    assert len(llm.prompts) == 3  # one call per section
    assert "part 2 of 3" in llm.prompts[1]
    assert "Write in Arabic" in llm.prompts[0]
    assert "text of section 1" in llm.prompts[1]
    # The final call sees every section summary, in order.
    final = llm.structured_inputs[0]
    assert final.index("part summary 1") < final.index("part summary 3")
    assert result.overview["terms"][0]["term"] == "Entropy"
    assert [s.label for s in result.sections] == ["0:00", "25:00", "50:00"]
    assert progress[-1] == (4, 4)
    saved = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert saved["overview"]["summary"] == "Overall."
    assert not (tmp_path / summarize.CHECKPOINT_NAME).exists()


def test_meeting_markdown_in_arabic(tmp_path):
    result = Summarizer(FakeLLM()).summarize(sections(2), "meeting", "ar", tmp_path)
    md = result.to_markdown()
    assert md.startswith("# الملخص")
    assert "## القرارات" in md and "- Ship in May" in md
    assert "- Send report (Sara)" in md
    assert "## ملخص الأقسام" in md


def test_english_markdown_single_section(tmp_path):
    result = Summarizer(FakeLLM()).summarize(sections(1), "lecture", "en", tmp_path)
    md = result.to_markdown()
    assert "## Key points" in md and "**Entropy**: Disorder." in md
    assert "Section summaries" not in md  # nothing to list for one section


def test_stop_and_resume(tmp_path):
    first = FakeLLM()
    stopped = Summarizer(first).summarize(
        sections(3), "lecture", "en", tmp_path, should_stop=lambda: len(first.prompts) >= 2)
    assert stopped is None
    assert (tmp_path / summarize.CHECKPOINT_NAME).exists()

    second = FakeLLM()
    result = Summarizer(second).summarize(sections(3), "lecture", "en", tmp_path)
    assert len(second.prompts) == 1  # only the third section was left
    assert [s.text for s in result.sections][:2] == ["part summary 1", "part summary 2"]


def test_different_text_does_not_reuse_progress(tmp_path):
    first = FakeLLM()
    Summarizer(first).summarize(
        sections(3), "lecture", "en", tmp_path, should_stop=lambda: len(first.prompts) >= 2)
    second = FakeLLM()
    changed = sections(3)
    changed[0].text = "a different recording"
    Summarizer(second).summarize(changed, "lecture", "en", tmp_path)
    assert len(second.prompts) == 3


def test_long_recordings_are_merged_before_the_final_summary(tmp_path, monkeypatch):
    monkeypatch.setattr(summarize, "MAX_SECTION_CHARS", 100)
    llm = FakeLLM(section_reply="s" * 40)
    Summarizer(llm).summarize(sections(10), "lecture", "en", tmp_path)
    merges = [p for p in llm.prompts if "Merge them" in p]
    assert merges  # at least one merge round
    assert len(llm.structured_inputs[0]) < 2000


def test_rejects_unknown_kind_and_empty_input(tmp_path):
    with pytest.raises(ValueError):
        Summarizer(FakeLLM()).summarize(sections(1), "podcast", "en", tmp_path)
    with pytest.raises(ValueError):
        Summarizer(FakeLLM()).summarize([], "lecture", "en", tmp_path)
