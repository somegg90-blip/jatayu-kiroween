"""Run the backend checks from any directory. Used by the Kiro hooks in .kiro/hooks.

Usage:  python jatayu/scripts/check.py lint|test
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent

COMMANDS = {
    "lint": [sys.executable, "-m", "ruff", "check", "src", "tests"],
    "test": [sys.executable, "-m", "pytest", "-q", "-p", "no:warnings"],
}


def main() -> int:
    """Run one named check inside the backend directory and return its exit code."""
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        print(__doc__)
        return 2
    return subprocess.run(COMMANDS[sys.argv[1]], cwd=BACKEND, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
