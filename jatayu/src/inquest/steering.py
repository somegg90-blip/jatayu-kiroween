"""Loads Kiro steering documents so the Crew's analysis is guided per tech stack.

The steering files live in ``.kiro/steering`` at the repository root. They are the same
files Kiro loads in the IDE, so there is one source of truth.
"""

from __future__ import annotations

import os
from pathlib import Path

# Primary GitHub language (lowercase) -> steering file.
_STEERING_BY_LANGUAGE: dict[str, str] = {
    "javascript": "nodejs.md",
    "typescript": "nodejs.md",
    "python": "python2to3.md",
}


def steering_dir() -> Path:
    """Return the steering directory, overridable with JATAYU_STEERING_DIR."""
    override = os.getenv("JATAYU_STEERING_DIR")
    if override:
        return Path(override)
    # src/inquest/steering.py -> parents[3] is the repository root.
    return Path(__file__).resolve().parents[3] / ".kiro" / "steering"


def _strip_front_matter(text: str) -> str:
    """Remove a leading ``---`` YAML block."""
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            return text[end + 4 :].lstrip()
    return text


def load_steering(language: str | None) -> tuple[str, str] | None:
    """Return ``(file name, guidance text)`` for a language, or None when none applies."""
    name = _STEERING_BY_LANGUAGE.get((language or "").strip().lower())
    if name is None:
        return None
    path = steering_dir() / name
    try:
        return name, _strip_front_matter(path.read_text(encoding="utf-8"))
    except OSError:
        return None
