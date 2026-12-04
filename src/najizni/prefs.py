"""The user's choices in Settings, saved in `<data folder>/prefs.json`."""

from __future__ import annotations

import json
import locale
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from .storage import write_json_atomic

LANGUAGES = ("en", "ar")
THEMES = ("system", "light", "dark")
ACCENTS = ("green", "teal", "indigo", "orange", "violet")
WORKFLOWS = ("separate", "automatic")
STEPS = ("transcribe", "summarize", "chat", "exam")
KINDS = ("lecture", "meeting")
MAX_PARALLEL = 3
PREFS_FILE = "prefs.json"


def system_language() -> str:
    """Arabic if the computer is set to Arabic, otherwise English."""
    try:
        code = locale.getlocale()[0] or ""
    except ValueError:
        code = ""
    return "ar" if code.lower().startswith("ar") else "en"


@dataclass
class Prefs:
    language: str = field(default_factory=lambda: system_language())
    theme: str = "system"
    accent: str = "green"
    workflow: str = "separate"  # separate tools, or run the chosen steps automatically
    auto_steps: list[str] = field(default_factory=lambda: ["transcribe", "summarize", "chat"])
    parallel_jobs: int = 2
    kind: str = "lecture"  # what most recordings are: lecture or meeting

    def clean(self) -> Prefs:
        """Replace anything unknown (an old or hand-edited file) with the default."""
        if self.language not in LANGUAGES:
            self.language = system_language()
        for name, allowed, default in (("theme", THEMES, "system"), ("accent", ACCENTS, "green"),
                                       ("workflow", WORKFLOWS, "separate"),
                                       ("kind", KINDS, "lecture")):
            if getattr(self, name) not in allowed:
                setattr(self, name, default)
        steps = self.auto_steps if isinstance(self.auto_steps, list) else []
        self.auto_steps = [s for s in STEPS if s in steps] or ["transcribe", "summarize", "chat"]
        if not isinstance(self.parallel_jobs, int) or isinstance(self.parallel_jobs, bool):
            self.parallel_jobs = 2
        self.parallel_jobs = min(MAX_PARALLEL, max(1, self.parallel_jobs))
        return self


def load_prefs(data_dir: str | Path) -> Prefs:
    try:
        data = json.loads((Path(data_dir) / PREFS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Prefs().clean()
    known = {f.name for f in fields(Prefs)}
    return Prefs(**{k: v for k, v in data.items() if k in known}).clean()


def save_prefs(prefs: Prefs, data_dir: str | Path) -> None:
    Path(data_dir).mkdir(parents=True, exist_ok=True)
    write_json_atomic(Path(data_dir) / PREFS_FILE, asdict(prefs.clean()))
