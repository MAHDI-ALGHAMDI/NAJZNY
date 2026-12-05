"""The library: every processed file, organized by subject.

Layout on disk (inside the Najizni data folder):

    library/
      subjects.json          {"subjects": ["History", "Physics"]}
      items/<id>/item.json   title, source path, kind, subject, created
      items/<id>/transcript.json, summary.json, exam.json ...

Moving a file to another subject only changes `item.json`, so nothing large
is copied. The original recording or document is never moved or deleted.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from .storage import write_json_atomic

UNSORTED = "Unsorted"
MAX_SUBJECT_LEN = 60
RESULTS = ("transcript", "summary", "exam")


class LibraryError(Exception):
    """A library action that cannot be done, with a message for the user."""


@dataclass
class Item:
    id: str
    title: str
    source: str  # absolute path of the original file
    kind: str  # "media" or "document"
    subject: str = UNSORTED
    created: str = ""
    path: Path = field(default=Path(), repr=False, compare=False)

    def has(self, result: str) -> bool:
        """True once `result` ("transcript", "summary", "exam") is finished."""
        return (self.path / f"{result}.json").exists()

    @property
    def results(self) -> dict[str, bool]:
        return {r: self.has(r) for r in RESULTS}

    def to_dict(self) -> dict:
        data = asdict(self)
        data.pop("path")
        return data


def item_id(source: Path) -> str:
    """Readable and stable: the file name plus a short hash of its full path."""
    digest = hashlib.sha1(str(source.resolve()).encode("utf-8")).hexdigest()[:8]
    stem = re.sub(r"[^\w\-]+", "_", source.stem, flags=re.UNICODE).strip("_")[:40] or "file"
    return f"{stem}-{digest}"


def _clean_subject(name: str) -> str:
    name = " ".join(name.split())
    if not name:
        raise LibraryError("A subject needs a name.")
    if len(name) > MAX_SUBJECT_LEN:
        raise LibraryError(f"Subject names can be at most {MAX_SUBJECT_LEN} characters.")
    return name


class Library:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.items_dir = self.root / "items"

    # ----- subjects -----

    def _subjects_file(self) -> Path:
        return self.root / "subjects.json"

    def _saved_subjects(self) -> list[str]:
        try:
            data = json.loads(self._subjects_file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [s for s in data.get("subjects", []) if isinstance(s, str)]

    def _save_subjects(self, names: list[str]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        write_json_atomic(self._subjects_file(), {"subjects": names})

    def subjects(self) -> list[str]:
        """The user's subjects in the order they were made, then Unsorted."""
        return [*self._saved_subjects(), UNSORTED]

    def find_subject(self, name: str) -> str | None:
        """The existing subject matching `name`, ignoring letter case."""
        key = " ".join(name.split()).casefold()
        return next((s for s in self.subjects() if s.casefold() == key), None)

    def add_subject(self, name: str) -> str:
        name = _clean_subject(name)
        if self.find_subject(name):
            raise LibraryError(f"There is already a subject called “{name}”.")
        self._save_subjects([*self._saved_subjects(), name])
        return name

    def ensure_subject(self, name: str | None) -> str:
        """The subject called `name`, created if it does not exist yet."""
        if not name:
            return UNSORTED
        return self.find_subject(name) or self.add_subject(name)

    def rename_subject(self, old: str, new: str) -> str:
        current = self.find_subject(old)
        if current is None:
            raise LibraryError(f"There is no subject called “{old}”.")
        if current == UNSORTED:
            raise LibraryError("Unsorted cannot be renamed.")
        new = _clean_subject(new)
        clash = self.find_subject(new)
        if clash and clash != current:
            raise LibraryError(f"There is already a subject called “{new}”.")
        moving = self.items(current)  # before the old name disappears
        self._save_subjects([new if s == current else s for s in self._saved_subjects()])
        for item in moving:
            item.subject = new
            self._save_item(item)
        return new

    def delete_subject(self, name: str) -> None:
        current = self.find_subject(name)
        if current is None:
            raise LibraryError(f"There is no subject called “{name}”.")
        if current == UNSORTED:
            raise LibraryError("Unsorted cannot be deleted.")
        count = len(self.items(current))
        if count:
            raise LibraryError(
                f"“{current}” still has {count} file(s). Move them to another subject first.")
        self._save_subjects([s for s in self._saved_subjects() if s != current])

    # ----- items -----

    def _save_item(self, item: Item) -> None:
        item.path.mkdir(parents=True, exist_ok=True)
        write_json_atomic(item.path / "item.json", item.to_dict())

    def _load_item(self, folder: Path) -> Item | None:
        try:
            data = json.loads((folder / "item.json").read_text(encoding="utf-8"))
            return Item(**data, path=folder)
        except (OSError, ValueError, TypeError):
            return None

    def add(self, source: str | Path, kind: str, subject: str | None = None,
            title: str | None = None) -> Item:
        """Add a file, or return it if it is already in the library.

        Giving a subject for a file that is already there moves it.
        """
        source = Path(source)
        folder = self.items_dir / item_id(source)
        existing = self._load_item(folder)
        if existing:
            if subject is not None:
                existing.subject = self.ensure_subject(subject)
                self._save_item(existing)
            return existing
        item = Item(
            id=folder.name,
            title=title or source.stem,
            source=str(source.resolve()),
            kind=kind,
            subject=self.ensure_subject(subject),
            created=datetime.now(UTC).isoformat(timespec="seconds"),
            path=folder,
        )
        self._save_item(item)
        return item

    def get(self, item_id_: str) -> Item:
        item = self._load_item(self.items_dir / item_id_)
        if item is None:
            raise LibraryError(f"No file with id “{item_id_}” in the library.")
        return item

    def find(self, source: str | Path) -> Item | None:
        return self._load_item(self.items_dir / item_id(Path(source)))

    def items(self, subject: str | None = None) -> list[Item]:
        """All items, or one subject's, newest first. Items of a deleted subject count as Unsorted."""
        if not self.items_dir.exists():
            return []
        known = set(self.subjects())
        found = []
        for folder in self.items_dir.iterdir():
            item = self._load_item(folder) if folder.is_dir() else None
            if item is None:
                continue
            if item.subject not in known:
                item.subject = UNSORTED
            found.append(item)
        if subject is not None:
            wanted = self.find_subject(subject)
            found = [i for i in found if i.subject == wanted]
        return sorted(found, key=lambda i: i.created, reverse=True)

    def move(self, item_id_: str, subject: str) -> Item:
        item = self.get(item_id_)
        target = self.find_subject(subject)
        if target is None:
            raise LibraryError(f"There is no subject called “{subject}”.")
        item.subject = target
        self._save_item(item)
        return item

    def remove(self, item_id_: str) -> None:
        """Forget a file and its results. The original file is not touched."""
        item = self.get(item_id_)
        shutil.rmtree(item.path)
