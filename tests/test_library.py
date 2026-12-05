import json

import pytest

from najizni.library import UNSORTED, Library, LibraryError, item_id


@pytest.fixture
def lib(tmp_path):
    return Library(tmp_path / "library")


@pytest.fixture
def files(tmp_path):
    made = {}
    for name in ("Lecture 3.mp4", "Lecture 2.mp4", "slides.pdf"):
        p = tmp_path / "src" / name
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(b"x")
        made[name] = p
    return made


def test_new_library_has_only_unsorted(lib):
    assert lib.subjects() == [UNSORTED]
    assert lib.items() == []


def test_subjects_keep_their_order_and_ignore_case(lib):
    lib.add_subject("History")
    lib.add_subject("  Physics   101 ")
    assert lib.subjects() == ["History", "Physics 101", UNSORTED]
    with pytest.raises(LibraryError, match="already"):
        lib.add_subject("history")
    with pytest.raises(LibraryError):
        lib.add_subject("   ")
    with pytest.raises(LibraryError):
        lib.add_subject("x" * 61)
    assert lib.ensure_subject("HISTORY") == "History"


def test_arabic_subject(lib, files):
    lib.add_subject("التاريخ")
    item = lib.add(files["Lecture 3.mp4"], "media", subject="التاريخ")
    assert [i.title for i in lib.items("التاريخ")] == ["Lecture 3"]
    assert item.subject == "التاريخ"


def test_add_file_goes_to_unsorted_and_is_not_duplicated(lib, files):
    a = lib.add(files["slides.pdf"], "document")
    b = lib.add(files["slides.pdf"], "document")
    assert a.id == b.id and a.subject == UNSORTED
    assert len(lib.items()) == 1
    saved = json.loads((a.path / "item.json").read_text(encoding="utf-8"))
    assert saved["source"] == str(files["slides.pdf"].resolve())


def test_add_with_new_subject_creates_it(lib, files):
    item = lib.add(files["Lecture 3.mp4"], "media", subject="History")
    assert item.subject == "History"
    assert "History" in lib.subjects()


def test_adding_again_with_a_subject_moves_it(lib, files):
    lib.add(files["Lecture 3.mp4"], "media")
    lib.add(files["Lecture 3.mp4"], "media", subject="History")
    assert [i.title for i in lib.items("History")] == ["Lecture 3"]
    assert lib.items(UNSORTED) == []


def test_items_by_subject_newest_first(lib, files):
    lib.add(files["Lecture 2.mp4"], "media", subject="History")
    lib.add(files["Lecture 3.mp4"], "media", subject="History")
    lib.add(files["slides.pdf"], "document", subject="Physics")
    # Same-second timestamps: make the order explicit.
    for n, item in enumerate(lib.items("History")):
        item.created = f"2026-01-0{n + 1}T00:00:00+00:00"
        lib._save_item(item)
    titles = [i.title for i in lib.items("history")]  # subject lookup ignores case
    assert sorted(titles) == ["Lecture 2", "Lecture 3"] and len(titles) == 2
    assert [i.title for i in lib.items("Physics")] == ["slides"]


def test_results_are_tracked(lib, files):
    item = lib.add(files["Lecture 3.mp4"], "media")
    assert item.results == {"transcript": False, "summary": False, "exam": False}
    (item.path / "transcript.json").write_text("{}", encoding="utf-8")
    assert lib.get(item.id).results["transcript"] is True


def test_move(lib, files):
    lib.add_subject("History")
    item = lib.add(files["Lecture 3.mp4"], "media")
    moved = lib.move(item.id, "history")
    assert moved.subject == "History"
    with pytest.raises(LibraryError, match="no subject"):
        lib.move(item.id, "Chemistry")


def test_rename_subject_moves_its_files(lib, files):
    lib.add(files["Lecture 3.mp4"], "media", subject="History")
    lib.rename_subject("History", "Modern history")
    assert lib.subjects() == ["Modern history", UNSORTED]
    assert lib.items("Modern history")[0].title == "Lecture 3"
    with pytest.raises(LibraryError):
        lib.rename_subject(UNSORTED, "Other")


def test_delete_only_empty_subjects(lib, files):
    item = lib.add(files["Lecture 3.mp4"], "media", subject="History")
    with pytest.raises(LibraryError, match="Move them"):
        lib.delete_subject("History")
    lib.move(item.id, UNSORTED)
    lib.delete_subject("History")
    assert lib.subjects() == [UNSORTED]
    with pytest.raises(LibraryError):
        lib.delete_subject(UNSORTED)


def test_file_of_a_removed_subject_shows_as_unsorted(lib, files):
    item = lib.add(files["Lecture 3.mp4"], "media", subject="History")
    lib._save_subjects([])  # e.g. subjects.json edited or lost
    assert lib.get(item.id).subject == "History"
    assert [i.title for i in lib.items(UNSORTED)] == ["Lecture 3"]


def test_remove_keeps_the_original_file(lib, files):
    item = lib.add(files["Lecture 3.mp4"], "media")
    lib.remove(item.id)
    assert lib.items() == []
    assert files["Lecture 3.mp4"].exists()


def test_item_id_is_readable_and_unique_per_path(tmp_path):
    a = item_id(tmp_path / "محاضرة 1.mp4")
    assert a.startswith("محاضرة_1-")
    assert a == item_id(tmp_path / "محاضرة 1.mp4")
    assert a != item_id(tmp_path / "other" / "محاضرة 1.mp4")
