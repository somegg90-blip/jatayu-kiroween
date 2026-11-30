"""PreToolUse guard for shell commands. Used by .kiro/hooks/guard-destructive-shell.json.

Reads the hook's JSON payload on stdin, finds the shell command the agent wants to run, and
asks the user to confirm it when it matches a destructive or isolation-breaking pattern.
Everything else passes silently.

Output on a match (exit 0):
    {"hookSpecificOutput": {"permissionDecision": "ask", "permissionDecisionReason": "..."}}

The payload format is read defensively: any string field named "command" anywhere in the
JSON is checked. If the payload cannot be parsed the hook stays silent rather than blocking.
"""

from __future__ import annotations

import json
import re
import sys
from typing import Any

# (pattern, reason). Patterns are case-insensitive.
RULES: list[tuple[str, str]] = [
    (r"\brm\s+-[a-z]*r[a-z]*f|\brm\s+-[a-z]*f[a-z]*r", "recursive force delete"),
    (r"Remove-Item\b[^|;]*-Recurse[^|;]*-Force|Remove-Item\b[^|;]*-Force[^|;]*-Recurse", "recursive force delete"),
    (r"\bgit\s+push\b[^|;]*(--force\b|-f\b|--force-with-lease)", "force push rewrites shared history"),
    (r"\bgit\s+reset\s+--hard\b", "discards uncommitted work"),
    (r"\bgit\s+clean\s+-[a-z]*f", "deletes untracked files"),
    (r"\bgit\s+branch\s+-D\b", "deletes a branch without merge check"),
    (r"--privileged\b", "privileged container defeats the JATAYU sandbox"),
    (r"docker\.sock", "mounting the Docker socket defeats the JATAYU sandbox"),
    (r"--network[ =]host\b", "host networking defeats the JATAYU sandbox"),
    (r"--cap-add\b", "adding capabilities weakens the JATAYU sandbox"),
    (r"\bnpm\s+audit\s+fix\b[^|;]*--force\b", "npm audit fix --force applies unreviewed major upgrades (see .kiro/steering/nodejs.md)"),
    (r"\b(drop\s+table|drop\s+database|truncate\s+table)\b", "destroys database data"),
    (r"\bdel\s+[^|;]*jatayu\.db\b|jatayu\.db[^|;]*\bRemove-Item\b|\bRemove-Item\b[^|;]*jatayu\.db", "deletes the local case database"),
]


def _commands(node: Any) -> list[str]:
    """Collect every string stored under a key named 'command'."""
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "command" and isinstance(value, str):
                found.append(value)
            else:
                found += _commands(value)
    elif isinstance(node, list):
        for item in node:
            found += _commands(item)
    return found


def main() -> int:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except ValueError:
        return 0
    for command in _commands(payload):
        for pattern, reason in RULES:
            if re.search(pattern, command, re.IGNORECASE):
                decision = {
                    "hookSpecificOutput": {
                        "permissionDecision": "ask",
                        "permissionDecisionReason": f"JATAYU guard: {reason}. Command: {command[:200]}",
                    }
                }
                print(json.dumps(decision))
                return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
