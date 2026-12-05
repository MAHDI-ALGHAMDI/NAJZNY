"""Try Najizni with the real models and save a report.

    python scripts/try_real.py lecture.mp3      # a short recording, 3-5 minutes
    python scripts/try_real.py                  # only the built-in Arabic sample text
    python scripts/try_real.py --help

See docs/testing-on-your-computer.md.
"""

from __future__ import annotations

import sys
from pathlib import Path

try:
    from najizni import trial
except ImportError:  # running from a checkout without `pip install -e .`
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from najizni import trial

if __name__ == "__main__":
    sys.exit(trial.main())
