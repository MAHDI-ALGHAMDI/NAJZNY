from najizni.content import (
    detect_language,
    sections_from_document,
    sections_from_transcript,
)
from najizni.documents import Document
from najizni.transcribe import Segment, Transcript


def transcript(minutes: int, words_per_segment: int = 5) -> Transcript:
    segs = [Segment(m * 60.0, m * 60.0 + 50, " ".join(["word"] * words_per_segment))
            for m in range(minutes)]
    return Transcript("lecture.mp3", "en", minutes * 60.0, segs)


def test_transcript_split_by_time():
    sections = sections_from_transcript(transcript(70))
    assert len(sections) == 3  # 0-25, 25-50, 50-70 minutes
    assert sections[0].label == "0:00 – 24:50"
    assert sections[1].start == 25 * 60
    assert sections[2].end == 69 * 60 + 50
    # No segment lost or repeated.
    assert sum(len(s.text.split()) for s in sections) == 70 * 5


def test_transcript_split_by_size_when_speech_is_dense():
    sections = sections_from_transcript(transcript(20, words_per_segment=200), max_chars=3000)
    assert len(sections) > 1
    assert all(len(s.text) <= 3000 for s in sections)


def test_four_hour_lecture_label_uses_hours():
    sections = sections_from_transcript(transcript(240))
    assert len(sections) == 10
    assert sections[-1].label.startswith("3:45:00")


def test_pdf_pages_grouped_with_page_labels():
    doc = Document("slides.pdf", ["a" * 400, "b" * 400, "c" * 400, "", "d" * 400])
    sections = sections_from_document(doc, max_chars=1000)
    assert [s.label for s in sections] == ["pp. 1–2", "pp. 3–5"]


def test_long_text_file_split_into_parts():
    doc = Document("notes.txt", [("word " * 1000).strip()])
    sections = sections_from_document(doc, max_chars=1200)
    assert [s.label for s in sections][:2] == ["part 1", "part 2"]
    assert all(len(s.text) <= 1200 for s in sections)
    assert " ".join(s.text for s in sections).split() == ["word"] * 1000


def test_detect_language():
    assert detect_language("الذكاء الاصطناعي يغير طريقة التعلم") == "ar"
    assert detect_language("Machine learning changes how we study") == "en"
    assert detect_language("محاضرة عن Machine Learning والذكاء الاصطناعي في التعليم") == "ar"
    assert detect_language("12345") == "en"


def test_labels_for_arabic_readers():
    from najizni.content import label_in

    assert label_in("0:00 – 25:00", "en") == "0:00 – 25:00"
    assert label_in("0:00 – 25:00", "ar") == "0:00 إلى 25:00"
    assert label_in("pp. 3–5", "ar") == "ص 3 إلى 5"
    assert label_in("p. 3", "ar") == "ص 3"
    assert label_in("part 2", "ar") == "جزء 2"
