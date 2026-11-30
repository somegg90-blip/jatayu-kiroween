"""Input validation for repository references and identifiers.

Every value that reaches git, the GitHub API, or the filesystem passes through here.
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

# GitHub owners and repository names: letters, digits, '.', '_' and '-'.
_OWNER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}$")
_NAME_RE = re.compile(r"^[A-Za-z0-9_.][A-Za-z0-9_.-]{0,99}$")
# Identifier used for cases, jobs and report directories.
REPO_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$"
_REPO_ID_RE = re.compile(REPO_ID_PATTERN)
_GITHUB_HOSTS = {"github.com", "www.github.com"}


def parse_github_repo(value: str) -> tuple[str, str]:
    """Return a validated ``(owner, name)`` from a GitHub URL or ``owner/name``.

    Rejects non-GitHub hosts, embedded credentials, ports, SSH or scp-style
    references, local paths, option-like values and path traversal.

    Raises:
        NonGitHubRepoError: The URL points at another host.
        InvalidRepoError: Anything else that is not a plain GitHub repository.
    """
    from src.api.exceptions import (  # lazy: avoids an import cycle
        InvalidRepoError,
        NonGitHubRepoError,
    )

    raw = value.strip()
    if not raw or len(raw) > 300 or raw.startswith("-") or any(ch.isspace() for ch in raw):
        raise InvalidRepoError()
    if "://" in raw:
        parsed = urlparse(raw)
        if parsed.scheme not in {"http", "https"}:
            raise InvalidRepoError()
        if parsed.hostname is None or parsed.hostname.lower() not in _GITHUB_HOSTS:
            raise NonGitHubRepoError()
        if parsed.username or parsed.password or parsed.port or parsed.query or parsed.fragment:
            raise InvalidRepoError()
        path = parsed.path
    else:
        if raw.startswith(("/", ".", "~")) or "\\" in raw:
            raise InvalidRepoError()
        path = raw
    parts = [part for part in path.strip("/").split("/") if part]
    if len(parts) < 2 or (("://" not in raw) and len(parts) != 2):
        raise InvalidRepoError()
    owner, name = parts[0], parts[1]
    name = name.removesuffix(".git")
    if not _OWNER_RE.fullmatch(owner) or ".." in name or name == "." or not _NAME_RE.fullmatch(name):
        raise InvalidRepoError()
    return owner, name


def clone_url(owner: str, name: str) -> str:
    """Build the only URL JATAYU ever clones from."""
    return f"https://github.com/{owner}/{name}.git"


def is_valid_repo_id(value: str) -> bool:
    """Return True when ``value`` is a safe case or report identifier."""
    return bool(_REPO_ID_RE.fullmatch(value)) and ".." not in value
