import pytest

from najizni import cli, config, llm
from najizni.library import UNSORTED

from .test_summarize import FakeLLM


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("NAJIZNI_HOME", str(tmp_path / "home"))
    return tmp_path / "home"


def library():
    return cli.open_library(config.load_settings())


def test_summarize_a_document_into_a_subject(home, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(llm, "check_llm", lambda s: None)
    monkeypatch.setattr(llm, "build_chat_model", lambda s: FakeLLM())
    notes = tmp_path / "notes.txt"
    notes.write_text("الذكاء الاصطناعي يغير طريقة التعلم. " * 20, encoding="utf-8")

    assert cli.main(["summarize", str(notes), "--subject", "التاريخ"]) == 0
    out = capsys.readouterr().out
    assert "# الملخص" in out  # Arabic text gives an Arabic summary
    [item] = library().items("التاريخ")
    assert item.results["summary"]
    assert (item.path / "summary.md").exists()


def test_summarize_without_ollama_explains_the_fix(home, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(llm.doctor, "ollama_models", lambda url: None)
    notes = tmp_path / "notes.txt"
    notes.write_text("hello", encoding="utf-8")
    assert cli.main(["summarize", str(notes)]) == 1
    assert "ollama.com/download" in capsys.readouterr().out


def test_rejects_bad_input(home, tmp_path, capsys):
    assert cli.main(["transcribe", str(tmp_path / "missing.mp3")]) == 1
    pdf = tmp_path / "slides.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    assert cli.main(["transcribe", str(pdf)]) == 1
    assert "Unsupported" in capsys.readouterr().out


def test_transcribe_then_reuse(home, tmp_path, monkeypatch, capsys):
    from najizni.transcribe import Transcriber

    from .conftest import write_wav
    from .test_transcribe import FakeWhisper

    fake = FakeWhisper()
    monkeypatch.setattr(Transcriber, "_load_model", lambda self: fake)
    audio = tmp_path / "lecture.wav"
    write_wav(audio, 5)

    assert cli.main(["transcribe", str(audio), "--subject", "History"]) == 0
    [item] = library().items("History")
    assert (item.path / "transcript.srt").read_text(encoding="utf-8").startswith("1\n00:00:01,000")
    assert len(fake.calls) == 1

    assert cli.main(["transcribe", str(audio)]) == 0  # reuses the saved transcript
    assert len(fake.calls) == 1
    assert "Using the saved transcript" in capsys.readouterr().out
    assert library().items("History")  # no --subject: it stays where it was


def test_library_subject_and_move_commands(home, tmp_path, capsys):
    lecture = tmp_path / "Lecture 3.mp4"
    lecture.write_bytes(b"x")
    lib = library()
    lib.add(lecture, "media")

    assert cli.main(["subject", "add", "History"]) == 0
    assert cli.main(["move", str(lecture), "History"]) == 0
    assert cli.main(["library"]) == 0
    out = capsys.readouterr().out
    assert "History  (1 files)" in out and f"{UNSORTED}  (0 files)" in out

    assert cli.main(["library", "History"]) == 0
    assert "Lecture 3  [nothing yet]" in capsys.readouterr().out

    assert cli.main(["subject", "delete", "History"]) == 1  # not empty
    assert "Move them" in capsys.readouterr().out
    assert cli.main(["subject", "rename", "History", "Modern history"]) == 0
    assert [i.subject for i in library().items()] == ["Modern history"]

    assert cli.main(["library", "Chemistry"]) == 1


def test_chat_with_a_document(home, tmp_path, monkeypatch, capsys):
    from .test_rag import FakeChatLLM, WordEmbeddings

    emb = WordEmbeddings()
    monkeypatch.setattr(llm, "check_llm", lambda s, embeddings=False: None)
    monkeypatch.setattr(llm, "build_chat_model", lambda s: FakeChatLLM())
    monkeypatch.setattr(llm, "build_embeddings", lambda s: emb)
    notes = tmp_path / "notes.txt"
    notes.write_text("Entropy measures disorder. " * 100, encoding="utf-8")

    assert cli.main(["chat", str(notes), "-q", "What is entropy?", "-q", "Why?"]) == 0
    out = capsys.readouterr().out
    assert "Preparing the chat" in out
    assert "Najizni: Answer 1 [12:00]" in out and "Najizni: Answer 2" in out
    assert "Sources: [part 1]" in out

    calls = emb.calls
    assert cli.main(["chat", str(notes), "--new", "-q", "Again?"]) == 0
    out = capsys.readouterr().out
    assert "Preparing" not in out and emb.calls == calls  # the index is reused
    [item] = library().items()
    turns = (item.path / "chat.json").read_text(encoding="utf-8")
    assert "Again?" in turns and "Why?" not in turns  # --new forgot the old chat


def test_chat_interactive_ends_on_empty_line(home, tmp_path, monkeypatch, capsys):
    from .test_rag import FakeChatLLM, WordEmbeddings

    monkeypatch.setattr(llm, "check_llm", lambda s, embeddings=False: None)
    monkeypatch.setattr(llm, "build_chat_model", lambda s: FakeChatLLM())
    monkeypatch.setattr(llm, "build_embeddings", lambda s: WordEmbeddings())
    answers = iter(["ما هو الانتروبي؟", ""])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    notes = tmp_path / "notes.txt"
    notes.write_text("الانتروبي مقياس للفوضى. " * 50, encoding="utf-8")
    assert cli.main(["chat", str(notes)]) == 0
    assert "Najizni: Answer 1" in capsys.readouterr().out


def test_chat_explains_missing_models(home, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(llm.doctor, "ollama_models", lambda url: [])
    notes = tmp_path / "notes.txt"
    notes.write_text("hello", encoding="utf-8")
    assert cli.main(["chat", str(notes)]) == 1
    assert "ollama pull" in capsys.readouterr().out
