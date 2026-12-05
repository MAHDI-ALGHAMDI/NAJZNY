import json
import re

import pytest

from najizni import exam
from najizni.content import Section
from najizni.exam import ExamMaker, allocate, check_question, load_exam
from najizni.schemas import ExamQuestion, QuestionSet


def mcq(text, answer="Paris", options=("Paris", "Rome", "Cairo", "Madrid")):
    return ExamQuestion(type="mcq", question=text, options=list(options), answer=answer,
                        explanation="Because the text says so.")


def short(text):
    return ExamQuestion(type="short", question=text, answer="A model answer.",
                        explanation="From the text.")


class FakeExamLLM:
    """Stands in for ChatOllama. Writes the requested number of questions,
    named after the part, and can add bad ones that must be dropped."""

    def __init__(self, kind="mcq", bad_per_call=0):
        self.prompts = []
        self.bad = bad_per_call
        self.kind = kind

    def with_structured_output(self, schema):
        assert schema is QuestionSet

        def answer(prompt_value):
            text = prompt_value.to_string()
            self.prompts.append(text)
            part = re.search(r"part (\d+) of", text).group(1)
            count = int(re.search(r"Write exactly (\d+) questions", text).group(1))
            make = mcq if self.kind == "mcq" else short
            qs = [make(f"Question {j} about part {part}?") for j in range(count)]
            for j in range(self.bad):
                qs[j] = mcq(f"Broken {j} of part {part}?", answer="London")  # answer not an option
            return QuestionSet(questions=qs)
        return answer


def sections(sizes):
    return [Section(f"{i * 25}:00", f"section {i} " + "x" * n) for i, n in enumerate(sizes)]


# ----- planning -----

def test_allocate_shares_by_length():
    assert allocate(10, [100, 100]) == [5, 5]
    assert allocate(10, [300, 100]) == [8, 2] or allocate(10, [300, 100]) == [7, 3]
    assert sum(allocate(7, [1, 1, 1])) == 7
    assert allocate(2, [10, 10, 10, 10]).count(1) == 2  # more sections than questions
    assert allocate(5, []) == []
    assert allocate(0, [10]) == [0]


# ----- checking -----

def test_good_mcq_is_kept_and_shuffled_the_same_way_each_time():
    q = check_question(mcq("What is the capital of France?"), "mixed", "p. 2")
    assert q.options[q.correct] == "Paris" and q.answer == "Paris"
    assert q.cite == "p. 2"
    again = check_question(mcq("What is the capital of France?"), "mixed", "p. 2")
    assert again.options == q.options


def test_shuffling_moves_answers_around():
    spots = {check_question(mcq(f"Capital question number {i}?"), "mcq", "x").correct
             for i in range(30)}
    assert len(spots) > 1


def test_answer_given_as_a_letter_or_with_other_case():
    assert check_question(mcq("Which city is it?", answer="b"), "mcq", "x").answer == "Rome"
    assert check_question(mcq("Which city is it?", answer=" paris "), "mcq", "x").answer == "Paris"


@pytest.mark.parametrize("bad", [
    mcq("Which city is it?", answer="London"),  # not one of the options
    mcq("Which city is it?", options=("Paris", "Rome", "Cairo")),  # 3 options
    mcq("Which city is it?", options=("Paris", "paris", "Cairo", "Rome")),  # repeated
    mcq("Short?"),  # too short to be a real question
    ExamQuestion(type="short", question="Explain entropy please.", answer=" ", explanation=""),
])
def test_bad_questions_are_dropped(bad):
    assert check_question(bad, "mixed", "x") is None


def test_wrong_type_is_dropped():
    assert check_question(short("Explain entropy please."), "mcq", "x") is None
    assert check_question(mcq("Which city is it?"), "short", "x") is None
    assert check_question(short("Explain entropy please."), "short", "x").type == "short"


def test_arabic_options():
    q = mcq("ما عاصمة فرنسا؟", answer="باريس", options=("باريس", "روما", "القاهرة", "مدريد"))
    assert check_question(q, "mcq", "ص").answer == "باريس"


# ----- making -----

def test_exam_covers_every_section_in_order(tmp_path):
    llm = FakeExamLLM()
    result = ExamMaker(llm).make(sections([1000, 1000, 2000]), "en", tmp_path, count=8)
    assert len(result.questions) == 8
    parts = [int(re.search(r"part (\d+)", q.question).group(1)) for q in result.questions]
    assert parts == sorted(parts) and set(parts) == {1, 2, 3}
    assert parts.count(3) == 4  # the longest section gets the most questions
    assert result.questions[0].cite == "0:00"
    assert json.loads((tmp_path / "exam.json").read_text(encoding="utf-8"))["questions"]
    assert not (tmp_path / exam.CHECKPOINT_NAME).exists()
    assert load_exam(tmp_path).questions == result.questions


def test_dropped_questions_are_replaced_by_spares(tmp_path):
    llm = FakeExamLLM(bad_per_call=1)
    result = ExamMaker(llm).make(sections([1000, 1000]), "en", tmp_path, count=8)
    assert len(result.questions) == 8
    assert not any(q.question.startswith("Broken") for q in result.questions)


def test_fewer_questions_when_too_many_fail(tmp_path):
    llm = FakeExamLLM(bad_per_call=3)
    result = ExamMaker(llm).make(sections([1000]), "en", tmp_path, count=4)
    assert 0 < len(result.questions) < 4


def test_prompt_follows_settings(tmp_path):
    llm = FakeExamLLM("short")
    ExamMaker(llm).make(sections([500]), "ar", tmp_path, count=3, types="short", level="hard")
    prompt = llm.prompts[0]
    assert "Write in Arabic" in prompt
    assert "all short answer" in prompt
    assert "Hard:" in prompt
    assert "Write exactly 4 questions" in prompt  # 3 + one spare


def test_resume_after_stop(tmp_path):
    llm = FakeExamLLM()
    maker = ExamMaker(llm)
    calls = []
    stopped = maker.make(sections([1000, 1000, 1000]), "en", tmp_path, count=6,
                         should_stop=lambda: calls.append(1) or len(calls) > 2)
    assert stopped is None and len(llm.prompts) == 2
    result = maker.make(sections([1000, 1000, 1000]), "en", tmp_path, count=6)
    assert len(llm.prompts) == 3 and len(result.questions) == 6


def test_other_settings_start_over(tmp_path):
    llm = FakeExamLLM()
    maker = ExamMaker(llm)
    calls = []
    maker.make(sections([1000, 1000]), "en", tmp_path, count=6,
               should_stop=lambda: calls.append(1) or len(calls) > 1)
    maker.make(sections([1000, 1000]), "en", tmp_path, count=4)
    assert len(llm.prompts) == 3  # nothing reused from the 6-question exam


def test_rejects_bad_settings(tmp_path):
    maker = ExamMaker(FakeExamLLM())
    with pytest.raises(ValueError):
        maker.make(sections([10]), "en", tmp_path, count=0)
    with pytest.raises(ValueError):
        maker.make(sections([10]), "en", tmp_path, types="essay")
    with pytest.raises(ValueError):
        maker.make([], "en", tmp_path)


# ----- export -----

def test_markdown_has_questions_then_answers(tmp_path):
    result = ExamMaker(FakeExamLLM()).make(sections([1000]), "en", tmp_path, count=2)
    md = result.to_markdown()
    assert md.startswith("# Exam")
    assert md.index("**1. Question") < md.index("## Answers")
    q = result.questions[0]
    assert f"1. **{'ABCD'[q.correct]}) Paris** — Because the text says so. [0:00]" in md
    assert "## Answers" not in result.to_markdown(with_answers=False)


def test_arabic_markdown_uses_arabic_letters(tmp_path):
    result = ExamMaker(FakeExamLLM()).make(sections([1000]), "ar", tmp_path, count=1)
    md = result.to_markdown()
    assert md.startswith("# الاختبار") and "- أ) " in md and "## الإجابات" in md
