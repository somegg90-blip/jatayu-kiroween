"""Validate the .kiro directory: specs, steering and hooks.

Usage (from any directory):
    python jatayu/scripts/kiro_check.py [specs|steering|hooks|all]

Checks:
    specs     Each folder in .kiro/specs has requirements.md, design.md and tasks.md. Every
              requirement ID cited in tasks.md ("_Requirements: 1.2_") exists in
              requirements.md. Every file referenced with #[[file:...]] exists.
    steering  Every steering file has valid front matter (inclusion: always | fileMatch |
              manual | auto, plus the fields that mode needs). Every file referenced with
              #[[file:...]] exists. Every file the backend loads (src/inquest/steering.py)
              exists.
    hooks     Every .kiro/hooks/*.json parses, uses version v1, a known trigger, and an
              action of type command (with a command) or agent (with a prompt). Every
              "python <path>" script a hook runs exists.

Exit code 0 when everything passes, 1 otherwise. Problems are printed one per line.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KIRO = ROOT / ".kiro"

TRIGGERS = {
    "PreToolUse", "PermissionRequest", "PostToolUse", "SessionStart", "Stop", "UserPromptSubmit",
    "PreTaskExec", "PostTaskExec", "PreCompact", "PostCompact", "PostFileCreate", "PostFileSave",
    "PostFileDelete",
}
INCLUSION_MODES = {"always", "fileMatch", "manual", "auto"}
FILE_REF = re.compile(r"#\[\[file:([^\]]+)\]\]")
REQ_HEADING = re.compile(r"^###\s+Requirement\s+(\d+)", re.MULTILINE)
CRITERION = re.compile(r"^\s*(\d+)\.\s+(?:WHEN|IF|WHILE|WHERE|THE)\b", re.MULTILINE)
TASK_REQS = re.compile(r"_Requirements?:\s*([^_]+)_")


def _front_matter(text: str) -> dict[str, str] | None:
    """Parse a simple ``key: value`` front matter block, or return None if absent."""
    if not text.startswith("---"):
        return None
    end = text.find("\n---", 3)
    if end == -1:
        return None
    fields: dict[str, str] = {}
    for line in text[3:end].strip().splitlines():
        if ":" in line:
            key, _, value = line.partition(":")
            fields[key.strip()] = value.strip().strip("'\"")
    return fields


def _file_refs(path: Path, text: str) -> list[str]:
    return [
        f"{path.relative_to(ROOT)}: referenced file not found: {ref}"
        for ref in FILE_REF.findall(text)
        if not (ROOT / ref.strip()).exists()
    ]


def _requirement_ids(text: str) -> set[str]:
    """Collect IDs like '2' and '2.3' from '### Requirement 2' and numbered EARS criteria."""
    ids: set[str] = set()
    sections = list(REQ_HEADING.finditer(text))
    for index, match in enumerate(sections):
        number = match.group(1)
        ids.add(number)
        end = sections[index + 1].start() if index + 1 < len(sections) else len(text)
        for criterion in CRITERION.finditer(text, match.end(), end):
            ids.add(f"{number}.{criterion.group(1)}")
    return ids


def check_specs() -> list[str]:
    problems: list[str] = []
    specs = KIRO / "specs"
    for folder in sorted(p for p in specs.iterdir() if p.is_dir()) if specs.exists() else []:
        files = {name: folder / name for name in ("requirements.md", "design.md", "tasks.md")}
        missing = [name for name, path in files.items() if not path.exists()]
        if missing:
            problems.append(f"{folder.relative_to(ROOT)}: missing {', '.join(missing)}")
            continue
        requirements = files["requirements.md"].read_text(encoding="utf-8")
        ids = _requirement_ids(requirements)
        if not ids:
            problems.append(f"{files['requirements.md'].relative_to(ROOT)}: no '### Requirement N' sections")
        tasks = files["tasks.md"].read_text(encoding="utf-8")
        for cited in TASK_REQS.findall(tasks):
            for ref in (item.strip() for item in cited.split(",")):
                if ref and ref not in ids:
                    problems.append(f"{files['tasks.md'].relative_to(ROOT)}: cites unknown requirement {ref}")
        if not re.search(r"^- \[[ x]\]", tasks, re.MULTILINE):
            problems.append(f"{files['tasks.md'].relative_to(ROOT)}: no checklist tasks")
        for path in files.values():
            problems += _file_refs(path, path.read_text(encoding="utf-8"))
    return problems


def check_steering() -> list[str]:
    problems: list[str] = []
    for path in sorted((KIRO / "steering").glob("*.md")):
        text = path.read_text(encoding="utf-8")
        meta = _front_matter(text)
        rel = path.relative_to(ROOT)
        if meta is None:
            problems.append(f"{rel}: no front matter (Kiro treats it as always included; add 'inclusion: always' to be explicit)")
        else:
            mode = meta.get("inclusion", "always")
            if mode not in INCLUSION_MODES:
                problems.append(f"{rel}: unknown inclusion '{mode}'")
            if mode == "fileMatch" and not meta.get("fileMatchPattern"):
                problems.append(f"{rel}: inclusion fileMatch needs fileMatchPattern")
            if mode == "auto" and not (meta.get("name") and meta.get("description")):
                problems.append(f"{rel}: inclusion auto needs name and description")
        problems += _file_refs(path, text)
    loader = ROOT / "jatayu" / "src" / "inquest" / "steering.py"
    if loader.exists():
        for name in set(re.findall(r'"([\w.-]+\.md)"', loader.read_text(encoding="utf-8"))):
            if not (KIRO / "steering" / name).exists():
                problems.append(f"jatayu/src/inquest/steering.py loads .kiro/steering/{name}, which does not exist")
    return problems


def check_hooks() -> list[str]:
    problems: list[str] = []
    for path in sorted((KIRO / "hooks").glob("*.json")):
        rel = path.relative_to(ROOT)
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError as exc:
            problems.append(f"{rel}: invalid JSON ({exc})")
            continue
        if data.get("version") != "v1":
            problems.append(f"{rel}: version must be 'v1'")
        for hook in data.get("hooks", []):
            name = hook.get("name", "?")
            if hook.get("trigger") not in TRIGGERS:
                problems.append(f"{rel} [{name}]: unknown trigger {hook.get('trigger')!r}")
            if hook.get("matcher"):
                try:
                    re.compile(hook["matcher"])
                except re.error as exc:
                    problems.append(f"{rel} [{name}]: bad matcher regex ({exc})")
            action = hook.get("action", {})
            kind = action.get("type")
            if kind == "command":
                command = action.get("command", "")
                if not command:
                    problems.append(f"{rel} [{name}]: command action without a command")
                for script in re.findall(r"python\s+(\S+\.py)", command):
                    if not (ROOT / script).exists():
                        problems.append(f"{rel} [{name}]: runs missing script {script}")
            elif kind == "agent":
                if not action.get("prompt"):
                    problems.append(f"{rel} [{name}]: agent action without a prompt")
            else:
                problems.append(f"{rel} [{name}]: action type must be command or agent")
    return problems


CHECKS = {"specs": check_specs, "steering": check_steering, "hooks": check_hooks}


def main() -> int:
    target = sys.argv[1] if len(sys.argv) > 1 else "all"
    if target not in {*CHECKS, "all"}:
        print(__doc__)
        return 2
    problems: list[str] = []
    for name, check in CHECKS.items():
        if target in (name, "all"):
            found = check()
            problems += found
            print(f"{name}: {'ok' if not found else f'{len(found)} problem(s)'}")
    for problem in problems:
        print(f"  - {problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
