"""Check that this computer is ready to run Najizni, and optionally download models.

    python scripts/setup.py          # check only
    python scripts/setup.py --pull   # check, then download missing models

Exits with code 0 when everything required is ready, 1 otherwise.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

try:
    from najizni import config, doctor
except ImportError:  # running from a checkout without `pip install -e .`
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from najizni import config, doctor


def _print_checks(checks: list[doctor.Check]) -> None:
    for c in checks:
        mark = "OK  " if c.ok else ("FAIL" if c.required else "WARN")
        print(f"  [{mark}] {c.name}: {c.detail}")
        if not c.ok and c.fix:
            print(f"         -> {c.fix}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check and prepare Najizni's environment.")
    parser.add_argument("--pull", action="store_true", help="download missing models")
    args = parser.parse_args(argv)

    hw = config.detect_hardware()
    settings = config.load_settings(hw)
    m = settings.models

    print("Najizni setup check\n")
    gpu = "NVIDIA GPU" if hw.nvidia_gpu else ("Apple Silicon" if hw.apple_silicon else "CPU only")
    print(f"  System: {hw.os_name} {hw.machine}, {hw.ram_gb} GB RAM, {gpu}")
    print(f"  Data folder: {settings.data_dir}")
    print(f"  Whisper: {m.whisper_model} on {m.whisper_device} ({m.whisper_compute_type})")
    print(f"  Model program: {settings.engine_name} at {settings.llm_url}")
    print(f"  Chat model: {m.llm_model or 'first loaded'}   "
          f"Embedding model: {m.embed_model or 'first loaded'}\n")

    checks = doctor.run_checks(settings, hw)
    _print_checks(checks)

    if args.pull:
        print("\nDownloading models (several GB, this can take a while)...")
        is_ollama = settings.llm_engine == "ollama"
        installed = doctor.ollama_models(settings.llm_url) if is_ollama else None
        if not is_ollama:
            print(f"  Load a chat model and an embedding model in {settings.engine_name}; "
                  "it downloads its own models.")
        elif installed is None:
            print("  Ollama is not running, so its models cannot be downloaded yet.")
        else:
            for model in (m.llm_model, m.embed_model):
                if not doctor.has_model(installed, model):
                    print(f"  ollama pull {model}")
                    if not doctor.pull_ollama_model(model):
                        print(f"  Could not download {model}.")
        print(f"  Whisper model '{m.whisper_model}' from Hugging Face")
        if not doctor.prefetch_whisper(m.whisper_model, settings.data_dir / "models"):
            print("  faster-whisper is not installed; run `pip install -e .` first.")
        checks = doctor.run_checks(settings, hw)
        print()
        _print_checks(checks)

    ready = all(c.ok for c in checks if c.required)
    print("\nReady." if ready else "\nNot ready yet: fix the items marked FAIL above.")
    return 0 if ready else 1


if __name__ == "__main__":
    sys.exit(main())
