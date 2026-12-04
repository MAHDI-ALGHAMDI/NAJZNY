import hashlib
import json
import math
import re

import pytest
from langchain_core.embeddings import Embeddings

from najizni import rag
from najizni.documents import Document
from najizni.transcribe import Segment, Transcript


class WordEmbeddings(Embeddings):
    """Stands in for Ollama embeddings: texts sharing words end up close."""

    def __init__(self, dims=128):
        self.dims = dims
        self.calls = 0

    def _vec(self, text):
        v = [0.0] * self.dims
        for w in re.findall(r"\w+", text.lower()):
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % self.dims] += 1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]

    def embed_documents(self, texts):
        self.calls += 1
        return [self._vec(t) for t in texts]

    def embed_query(self, text):
        return self._vec(text)


class FakeChatLLM:
    """Stands in for ChatOllama. Records the prompts."""

    def __init__(self):
        self.prompts = []

    def __call__(self, prompt_value):
        self.prompts.append(prompt_value.to_string())
        return f" Answer {len(self.prompts)} [12:00] "


TOPICS = ["photosynthesis turns light into sugar in the leaves",
          "the french revolution started in 1789 in paris",
          "entropy measures disorder in a closed system",
          "newton wrote three laws of motion"]


def lecture(minutes=60):
    """One sentence every 20 seconds; the topic changes every 15 minutes."""
    segs = []
    for i in range(minutes * 3):
        t = i * 20.0
        segs.append(Segment(t, t + 18, f"{TOPICS[int(t // 900) % 4]} sentence {i}"))
    return Transcript("lecture.mp4", "en", minutes * 60.0, segs)


# ----- pieces -----

def test_transcript_pieces_are_about_a_minute_with_times():
    t = lecture(10)
    chunks = rag.chunks_from_transcript(t)
    assert chunks[0].cite == "0:00"
    # Each piece spans at most CHUNK_SECONDS: 3 lines of 20 s here.
    assert all(c.text.count("sentence") <= 3 for c in chunks)
    assert len(chunks) < len(t.segments)
    assert [c.order for c in chunks] == list(range(len(chunks)))
    assert all(len(c.text) <= rag.CHUNK_CHARS for c in chunks)
    # The last line of a piece is repeated at the start of the next one.
    def lines(c):
        return re.findall(r"sentence (\d+)", c.text)

    assert lines(chunks[1])[0] == lines(chunks[0])[-1]


def test_long_hour_marks():
    chunks = rag.chunks_from_transcript(lecture(70))
    assert chunks[-1].cite.startswith("1:")


def test_document_pieces_cite_pages():
    doc = Document("book.pdf", ["intro " * 50, "", "chapter two " * 300])
    chunks = rag.chunks_from_document(doc)
    assert chunks[0].cite == "p. 1"
    assert {c.cite for c in chunks[1:]} == {"p. 3"}  # long page 3 is split
    assert len(chunks) >= 3


def test_text_file_pieces_are_numbered_parts():
    doc = Document("notes.txt", ["كلمة " * 600])
    chunks = rag.chunks_from_document(doc)
    assert [c.cite for c in chunks] == [f"part {i}" for i in range(1, len(chunks) + 1)]


def test_empty_content_has_no_pieces():
    assert rag.chunks_from_transcript(Transcript("x", "en", 0, [])) == []
    assert rag.chunks_from_document(Document("x.pdf", ["", "  "])) == []


# ----- index -----

def test_index_finds_the_right_place(tmp_path):
    chunks = rag.chunks_from_transcript(lecture(60))
    index = rag.ChatIndex(tmp_path, WordEmbeddings(), "bge-m3")
    assert index.build(chunks)
    hits = index.search("when did the french revolution start in paris", k=3)
    assert all("french revolution" in h.text for h in hits)
    assert all("15:00" <= h.cite <= "29:59" for h in hits)  # minutes 15–30


def test_index_is_built_once(tmp_path):
    chunks = rag.chunks_from_transcript(lecture(20))
    emb = WordEmbeddings()
    assert rag.ChatIndex(tmp_path, emb, "bge-m3").build(chunks)
    calls = emb.calls
    again = rag.ChatIndex(tmp_path, emb, "bge-m3")
    assert again.is_ready(chunks)
    assert again.build(chunks)
    assert emb.calls == calls


def test_index_resumes_after_a_stop(tmp_path):
    chunks = rag.chunks_from_transcript(lecture(60))
    assert len(chunks) > rag.BATCH
    emb = WordEmbeddings()
    asked = []
    stopped = rag.ChatIndex(tmp_path, emb, "bge-m3").build(
        chunks, should_stop=lambda: asked.append(1) or len(asked) > 1)
    assert stopped is False
    assert emb.calls == 1

    progress = []
    index = rag.ChatIndex(tmp_path, emb, "bge-m3")
    assert not index.is_ready(chunks)
    assert index.build(chunks, on_progress=lambda d, t: progress.append(d))
    assert progress[0] == rag.BATCH  # the first batch was kept
    assert index.is_ready(chunks)
    assert len(index._open().get()["ids"]) == len(chunks)


def test_index_rebuilds_for_changed_content_or_model(tmp_path):
    chunks = rag.chunks_from_transcript(lecture(5))
    rag.ChatIndex(tmp_path, WordEmbeddings(), "bge-m3").build(chunks)
    assert not rag.ChatIndex(tmp_path, WordEmbeddings(), "other-model").is_ready(chunks)
    changed = rag.chunks_from_transcript(lecture(6))
    index = rag.ChatIndex(tmp_path, WordEmbeddings(), "bge-m3")
    assert not index.is_ready(changed)
    assert index.build(changed)
    assert len(index._open().get()["ids"]) == len(changed)


# ----- chat -----

@pytest.fixture
def session(tmp_path):
    index = rag.ChatIndex(tmp_path, WordEmbeddings(), "bge-m3")
    index.build(rag.chunks_from_transcript(lecture(60)))
    llm = FakeChatLLM()
    return rag.ChatSession(llm, index, tmp_path), llm


def test_answer_uses_cited_excerpts(session):
    chat, llm = session
    answer = chat.ask("  What does entropy measure in a closed system? ")
    assert answer.text == "Answer 1 [12:00]"
    assert answer.question == "What does entropy measure in a closed system?"
    prompt = llm.prompts[0]
    assert "Answer in English" in prompt
    assert re.search(r"\[3\d:\d\d\] entropy measures disorder", prompt)
    assert [s.cite for s in answer.sources] == sorted(
        (s.cite for s in answer.sources), key=lambda c: tuple(map(int, c.split(":"))))


def test_arabic_question_gets_arabic_answer(session):
    chat, llm = session
    chat.ask("ما هي الإنتروبيا؟")
    assert "Answer in Arabic" in llm.prompts[0]


def test_follow_up_keeps_history_and_context(session, tmp_path):
    chat, llm = session
    chat.ask("When did the french revolution start?")
    follow = chat.ask("and in which city?")
    assert "When did the french revolution start?" in llm.prompts[1]  # history
    assert "Answer 1" in llm.prompts[1]
    assert all("french revolution" in s.text for s in follow.sources)

    saved = json.loads((tmp_path / rag.CHAT_FILE).read_text(encoding="utf-8"))
    assert [t["question"] for t in saved["turns"]] == [
        "When did the french revolution start?", "and in which city?"]
    reopened = rag.ChatSession(FakeChatLLM(), chat.index, tmp_path)
    assert len(reopened.turns) == 2
    reopened.clear()
    assert rag.ChatSession(FakeChatLLM(), chat.index, tmp_path).turns == []


def test_history_is_limited(session):
    chat, llm = session
    for i in range(rag.HISTORY_TURNS + 2):
        chat.ask(f"question number {i} about newton laws of motion")
    last = llm.prompts[-1]
    assert "question number 0" not in last
    assert f"question number {rag.HISTORY_TURNS}" in last
