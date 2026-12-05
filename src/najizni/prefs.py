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
    # Models. Empty means "automatic": chosen from the hardware.
    llm_engine: str = "ollama"  # "ollama" or "local_app" (LM Studio, llama.cpp, Jan...)
    llm_url: str = ""  # empty: the engine's usual address
    llm_model: str = ""
    embed_model: str = ""
    whisper: str = "auto"  # auto, fast, balanced, best, or an exact size
    setup_done: bool = False  # the first-run screen was finished or skipped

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
        self._clean_models()
        if not isinstance(self.setup_done, bool):
            self.setup_done = False
        return self

    def _clean_models(self) -> None:
        from .config import ENGINES, WHISPER_CHOICES, is_local_url

        if self.llm_engine not in ENGINES:
            self.llm_engine = "ollama"
        if self.whisper not in WHISPER_CHOICES:
            self.whisper = "auto"
        for name in ("llm_url", "llm_model", "embed_model"):
            value = getattr(self, name)
            setattr(self, name, value.strip() if isinstance(value, str) else "")
        if self.llm_url and not is_local_url(self.llm_url):
            self.llm_url = ""  # online addresses are never kept: files stay on this computer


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
