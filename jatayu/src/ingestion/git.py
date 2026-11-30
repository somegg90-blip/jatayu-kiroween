"""Git history ingestion for JATAYU.

Extracts structured commit data from a local git repository and flags
forensic signals as :class:`~src.types.TimelineEvent` objects.

GitPython is the primary library; the git CLI is the fallback.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import warnings
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

# A server process has no TTY: never let git block on a credential prompt.
os.environ.setdefault("GIT_TERMINAL_PROMPT", "0")
os.environ.setdefault("GIT_ASKPASS", "")

try:
    import git as gitpython
    from git import InvalidGitRepositoryError, NoSuchPathError
    from git.exc import GitCommandError
except ImportError:  # pragma: no cover - GitPython is bundled with the project
    gitpython = None  # type: ignore[assignment]
    InvalidGitRepositoryError = Exception  # type: ignore[assignment, misc]
    NoSuchPathError = Exception  # type: ignore[assignment, misc]
    GitCommandError = Exception  # type: ignore[assignment, misc]

from src.types import Severity, TimelineEvent, TimelineEventType

logger = logging.getLogger(__name__)


class IngestionError(Exception):
    """Raised when a repository cannot be ingested."""


#: File-name patterns identifying core files whose deletion is a strong signal.
CORE_FILE_PATTERNS = [
    re.compile(r"^(main|app)\.(py|js|ts|tsx|jsx|cjs|mjs)$", re.IGNORECASE),
    re.compile(r"^src/index\.\w+$", re.IGNORECASE),
    re.compile(r"^package\.json$", re.IGNORECASE),
    re.compile(r"^requirements(-.+)?\.txt$", re.IGNORECASE),
]

#: Repeated deletions of the same core file within this window are collapsed.
CORE_DELETION_WINDOW_DAYS = 90
#: A revert must reference a commit no more than this many commits away.
REVERT_WINDOW_COMMITS = 10
#: An author's contributions must fit within this many commits to be churn.
AUTHOR_CHURN_WINDOW_COMMITS = 5
#: More than this fraction of a file's changed lines being deleted is a signal.
LARGE_DELETION_SHARE = 0.5
#: Large-deletion severity becomes critical above this share.
LARGE_DELETION_CRITICAL_SHARE = 0.8
#: Commit-frequency drop must exceed this fraction of the previous window.
FREQUENCY_DROP_SHARE = 0.8
#: Size of the rolling windows used for commit-frequency analysis.
FREQUENCY_WINDOW_DAYS = 30
#: Maximum commits read from the repository history.
MAX_COMMITS = 10_000

_MERGE_CONFLICT_HINTS = ("merge", "conflict", "resolve")
_REVERT_HASH_RE = re.compile(
    r"\brevert(?:ed|s)?\s+commit\s+([0-9a-fA-F]{7,40})\b", re.IGNORECASE
)


@dataclass(frozen=True)
class CommitData:
    """A single parsed git commit with forensic metadata."""

    full_hash: str
    short_hash: str
    author_name: str
    author_email: str
    timestamp: datetime
    message: str
    files_changed: list[str]
    insertions: int
    deletions: int
    is_merge: bool
    parents: list[str]
    deleted_files: list[str] = field(default_factory=list)
    file_insertions: dict[str, int] = field(default_factory=dict)
    file_deletions: dict[str, int] = field(default_factory=dict)


def _is_core_file(path: str) -> bool:
    """Return True if *path* matches one of the core-file patterns."""
    return any(pattern.search(path) for pattern in CORE_FILE_PATTERNS)


def _deletion_share(commit: CommitData, path: str) -> float:
    """Return the fraction of a file's changed lines that were deletions."""
    deletions = commit.file_deletions.get(path, 0)
    insertions = commit.file_insertions.get(path, 0)
    total = deletions + insertions
    if total == 0:
        total = commit.insertions + commit.deletions
        deletions = commit.deletions
    if total == 0:
        return 0.0
    return deletions / total


def _make_event(
    *,
    event_type: TimelineEventType,
    commit: CommitData,
    description: str,
    severity: Severity,
    actor: str | None = None,
    source_ref: str | None = None,
    extra_metadata: dict[str, Any] | None = None,
    sequence: int = 0,
) -> TimelineEvent:
    """Build a :class:`TimelineEvent` describing a commit-derived signal."""
    metadata: dict[str, Any] = {
        "commit": commit.full_hash,
        "short_hash": commit.short_hash,
        "message": commit.message,
        "author_name": commit.author_name,
        "author_email": commit.author_email,
        "files_changed": list(commit.files_changed),
        "insertions": commit.insertions,
        "deletions": commit.deletions,
        "is_merge": commit.is_merge,
        "parents": list(commit.parents),
    }
    if extra_metadata:
        metadata.update(extra_metadata)
    return TimelineEvent(
        id=f"git-{event_type.value.lower()}-{commit.short_hash}-{sequence:04d}",
        type=event_type,
        timestamp=commit.timestamp,
        severity=severity,
        actor=actor or commit.author_name or "unknown",
        description=description,
        source_ref=source_ref or f"commit:{commit.short_hash}",
        event_metadata=metadata,
    )


def _run_git(repo_path: Path | str, *args: str) -> str:
    """Run a git command in *repo_path* and return its stdout.

    Raises:
        IngestionError: if git exits with a non-zero status.
    """
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": ""}
    result = subprocess.run(
        ["git", *args],
        cwd=str(repo_path),
        capture_output=True,
        text=True,
        errors="replace",
        env=env,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or "unknown error"
        raise IngestionError(f"git {' '.join(args)} failed: {detail}")
    return result.stdout


def _extract_commits_gitpython(repo: Any) -> list[CommitData]:
    """Extract every reachable commit using GitPython, newest first."""
    commits: list[CommitData] = []
    for commit in repo.iter_commits():
        parents = [parent.hexsha for parent in commit.parents]
        insertions = deletions = 0
        file_insertions: dict[str, int] = {}
        file_deletions: dict[str, int] = {}
        files_changed: list[str] = []
        try:
            total = commit.stats.total or {}
            insertions = int(total.get("insertions", 0))
            deletions = int(total.get("deletions", 0))
            for path, file_stat in (commit.stats.files or {}).items():
                files_changed.append(path)
                file_insertions[path] = int(file_stat.get("insertions", 0))
                file_deletions[path] = int(file_stat.get("deletions", 0))
        except Exception:  # noqa: BLE001 - stats are best effort
            logger.debug("could not read diff stats for commit %s", commit.hexsha)
        try:
            author_name = commit.author.name or ""  # type: ignore[union-attr]
        except ValueError:
            author_name = ""
        try:
            author_email = commit.author.email or ""  # type: ignore[union-attr]
        except ValueError:
            author_email = ""
        deleted_files = [
            path
            for path in files_changed
            if file_insertions.get(path, 0) == 0 and file_deletions.get(path, 0) > 0
        ]
        commits.append(
            CommitData(
                full_hash=commit.hexsha,
                short_hash=commit.hexsha[:7],
                author_name=author_name,
                author_email=author_email,
                timestamp=datetime.fromtimestamp(commit.authored_date, tz=UTC),
                message=commit.message,
                files_changed=files_changed,
                insertions=insertions,
                deletions=deletions,
                is_merge=len(parents) > 1,
                parents=parents,
                deleted_files=deleted_files,
                file_insertions=file_insertions,
                file_deletions=file_deletions,
            )
        )
    return commits


def _extract_commits_subprocess(repo_path: Path | str) -> list[CommitData]:
    """Extract every reachable commit using the git CLI, newest first."""
    try:
        raw = _run_git(
            repo_path,
            "log",
            f"--max-count={MAX_COMMITS}",
            "--pretty=format:%H%x1f%an%x1f%ae%x1f%at%x1f%P%x1f%s",
        )
    except IngestionError as exc:
        if "bad revision" not in str(exc).lower() and "unknown revision" not in str(
            exc
        ).lower():
            raise
        return []
    if not raw.strip():
        return []
    commits: list[CommitData] = []
    for line in raw.splitlines():
        parts = line.split("\x1f")
        if len(parts) != 6:
            logger.warning("skipping malformed git log line: %r", line[:80])
            continue
        full_hash, author_name, author_email, epoch, parents_text, message = parts
        try:
            timestamp = datetime.fromtimestamp(int(epoch), tz=UTC)
        except (ValueError, OverflowError):
            logger.warning("skipping commit %s with invalid timestamp", full_hash[:8])
            continue
        parents = [parent for parent in parents_text.split() if parent]
        file_insertions: dict[str, int] = {}
        file_deletions: dict[str, int] = {}
        files_changed: list[str] = []
        insertions = deletions = 0
        try:
            stats_raw = _run_git(repo_path, "show", "--format=", "--numstat", full_hash)
        except IngestionError:
            logger.debug("could not read stats for commit %s", full_hash)
            stats_raw = ""
        for stats_line in stats_raw.splitlines():
            fields = stats_line.split("\t", 2)
            if len(fields) != 3:
                continue
            add_raw, del_raw, path = fields
            try:
                add = int(add_raw) if add_raw != "-" else 0
                delete = int(del_raw) if del_raw != "-" else 0
            except ValueError:
                continue
            files_changed.append(path)
            insertions += add
            deletions += delete
            file_insertions[path] = add
            file_deletions[path] = delete
        deleted_files = [
            path
            for path in files_changed
            if file_insertions.get(path, 0) == 0 and file_deletions.get(path, 0) > 0
        ]
        commits.append(
            CommitData(
                full_hash=full_hash,
                short_hash=full_hash[:7],
                author_name=author_name,
                author_email=author_email,
                timestamp=timestamp,
                message=message,
                files_changed=files_changed,
                insertions=insertions,
                deletions=deletions,
                is_merge=len(parents) > 1,
                parents=parents,
                deleted_files=deleted_files,
                file_insertions=file_insertions,
                file_deletions=file_deletions,
            )
        )
    return commits


def _detect_core_file_deletions(commits: list[CommitData]) -> list[TimelineEvent]:
    """Flag deletions of core files, collapsing rapid repeats of the same path.

    A monorepo migration can delete and recreate a root ``package.json`` many
    times in a few weeks. Emitting one event per deletion buries the signal, so
    repeats of the same path within ``CORE_DELETION_WINDOW_DAYS`` are folded
    into the first event and counted in its metadata.
    """
    events: list[TimelineEvent] = []
    sequence = 0
    last_seen: dict[str, datetime] = {}
    occurrences: dict[str, int] = {}
    for commit in commits:
        removed_core = [path for path in commit.deleted_files if _is_core_file(path)]
        for path in removed_core:
            previous = last_seen.get(path)
            if previous is not None and abs((commit.timestamp - previous).days) <= CORE_DELETION_WINDOW_DAYS:
                occurrences[path] = occurrences.get(path, 1) + 1
                continue
            last_seen[path] = commit.timestamp
            occurrences[path] = 1
            events.append(
                _make_event(
                    event_type=TimelineEventType.CORE_FILE_DELETED,
                    commit=commit,
                    description=f"Core file deleted: {path}",
                    severity=Severity.CRITICAL,
                    extra_metadata={
                        "file": path,
                        "files_removed": len(removed_core),
                        "occurrences": 1,
                    },
                    sequence=sequence,
                )
            )
            sequence += 1
    for event in events:
        path = event.event_metadata["file"]
        if occurrences.get(path, 1) > 1:
            event.event_metadata["occurrences"] = occurrences[path]
            event.description += f" ({occurrences[path]} times)"
    return events


def _detect_large_deletions(commits: list[CommitData]) -> list[TimelineEvent]:
    """Flag commits deleting more than half of a file's changed lines."""
    events: list[TimelineEvent] = []
    sequence = 0
    for commit in commits:
        for path in commit.files_changed:
            share = _deletion_share(commit, path)
            if share <= LARGE_DELETION_SHARE:
                continue
            deletions = commit.file_deletions.get(path, commit.deletions)
            severity = (
                Severity.CRITICAL
                if share > LARGE_DELETION_CRITICAL_SHARE
                else Severity.WARNING
            )
            events.append(
                _make_event(
                    event_type=TimelineEventType.LARGE_DELETION,
                    commit=commit,
                    description=(
                        f"Large deletion in {path}: {deletions} line(s) removed "
                        f"({share:.0%} of the file's changed lines in this commit)"
                    ),
                    severity=severity,
                    extra_metadata={
                        "file": path,
                        "deletions": deletions,
                        "deletion_share": round(share, 4),
                    },
                    sequence=sequence,
                )
            )
            sequence += 1
    return events


def _detect_author_churn(commits: list[CommitData]) -> list[TimelineEvent]:
    """Flag authors whose contributions appear and disappear within a few commits."""
    events: list[TimelineEvent] = []
    sequence = 0
    positions_by_author: dict[str, list[int]] = {}
    for index, commit in enumerate(commits):
        positions_by_author.setdefault(commit.author_name, []).append(index)
    for author, positions in positions_by_author.items():
        span = positions[-1] - positions[0]
        if span > AUTHOR_CHURN_WINDOW_COMMITS - 1:
            continue
        if positions[0] == 0:
            # Still contributing at the tip of history; not churned yet.
            continue
        commit = commits[positions[0]]
        events.append(
            _make_event(
                event_type=TimelineEventType.AUTHOR_CHURN,
                commit=commit,
                description=(
                    f"Author '{author}' contributed {len(positions)} commit(s) "
                    f"within a span of {span} commit(s) and then stopped"
                ),
                severity=Severity.WARNING,
                actor="inquest-agent",
                source_ref="analysis:authors",
                extra_metadata={
                    "author": author,
                    "commit_count": len(positions),
                    "span_commits": span,
                    "first_commit": commits[positions[-1]].full_hash,
                    "last_commit": commits[positions[0]].full_hash,
                },
                sequence=sequence,
            )
        )
        sequence += 1
    return events


def _detect_revert_chains(commits: list[CommitData]) -> list[TimelineEvent]:
    """Flag reverts of commits within the revert window."""
    events: list[TimelineEvent] = []
    sequence = 0
    hash_to_index = {commit.full_hash: index for index, commit in enumerate(commits)}
    short_to_index = {
        commit.short_hash: index for index, commit in enumerate(commits)
    }
    for index, commit in enumerate(commits):
        if "revert" not in commit.message.lower():
            continue
        match = _REVERT_HASH_RE.search(commit.message)
        if not match:
            continue
        reverted_hash = match.group(1)
        distance: int | None = None
        if reverted_hash in hash_to_index:
            distance = abs(hash_to_index[reverted_hash] - index)
        elif reverted_hash in short_to_index:
            distance = abs(short_to_index[reverted_hash] - index)
        if distance is None or distance > REVERT_WINDOW_COMMITS:
            continue
        events.append(
            _make_event(
                event_type=TimelineEventType.REVERT_CHAIN,
                commit=commit,
                description=(
                    f"Commit reverts {reverted_hash} ({distance} commit(s) away)"
                ),
                severity=Severity.WARNING,
                extra_metadata={
                    "reverted_commit": reverted_hash,
                    "distance_commits": distance,
                },
                sequence=sequence,
            )
        )
        sequence += 1
    return events


def _detect_merge_conflicts(commits: list[CommitData]) -> list[TimelineEvent]:
    """Flag commits whose messages reference merge/conflict/resolution."""
    events: list[TimelineEvent] = []
    sequence = 0
    for index, commit in enumerate(commits):
        lowered = commit.message.lower()
        if not any(hint in lowered for hint in _MERGE_CONFLICT_HINTS):
            continue
        subject = commit.message.splitlines()[0] if commit.message else ""
        events.append(
            _make_event(
                event_type=TimelineEventType.MERGE_CONFLICT,
                commit=commit,
                description=f"Merge-related commit: {subject}",
                severity=Severity.WARNING,
                sequence=sequence,
            )
        )
        sequence += 1
    return events


def _detect_commit_frequency_drop(commits: list[CommitData]) -> list[TimelineEvent]:
    """Flag an over-80% commit-frequency drop versus the previous 30-day window."""
    events: list[TimelineEvent] = []
    if len(commits) < 2:
        return events
    timestamps = sorted(commit.timestamp for commit in commits)
    latest = timestamps[-1]
    recent_start = latest - timedelta(days=FREQUENCY_WINDOW_DAYS)
    previous_end = recent_start
    previous_start = previous_end - timedelta(days=FREQUENCY_WINDOW_DAYS)
    recent_count = sum(1 for stamp in timestamps if recent_start < stamp <= latest)
    previous_count = sum(
        1 for stamp in timestamps if previous_start < stamp <= previous_end
    )
    if not previous_count:
        return events
    if recent_count >= previous_count * (1 - FREQUENCY_DROP_SHARE):
        return events
    drop_share = 1 - recent_count / previous_count
    events.append(
        _make_event(
            event_type=TimelineEventType.COMMIT_FREQUENCY_DROP,
            commit=commits[0],
            description=(
                f"Commit frequency dropped {drop_share:.0%} compared with the "
                f"previous {FREQUENCY_WINDOW_DAYS}-day window "
                f"({previous_count} -> {recent_count} commits)"
            ),
            severity=Severity.CRITICAL,
            actor="inquest-agent",
            source_ref="analysis:cadence",
            extra_metadata={
                "previous_commit_count": previous_count,
                "recent_commit_count": recent_count,
                "drop_share": round(drop_share, 4),
                "window_days": FREQUENCY_WINDOW_DAYS,
            },
            sequence=0,
        )
    )
    return events


def detect_signals(commits: list[CommitData]) -> list[TimelineEvent]:
    """Detect forensic signals in a sequence of commits.

    Args:
        commits: Commits ordered newest first, as produced by the extractors.

    Returns:
        Timeline events for every detected signal, newest first.
    """
    events: list[TimelineEvent] = []
    events.extend(_detect_core_file_deletions(commits))
    events.extend(_detect_large_deletions(commits))
    events.extend(_detect_author_churn(commits))
    events.extend(_detect_revert_chains(commits))
    events.extend(_detect_merge_conflicts(commits))
    events.extend(_detect_commit_frequency_drop(commits))
    return events


def ingest_git_history(repo_path: Path | str, max_commits: int = MAX_COMMITS) -> list[TimelineEvent]:
    """Ingest the git history of a local repository into timeline events.

    The repository is opened with GitPython. If GitPython is unavailable or
    fails while reading history, the git CLI is used as a fallback. One
    :class:`~src.types.TimelineEvent` is emitted for every forensic signal
    detected in the history.

    Args:
        repo_path: Path to a local git repository.
        max_commits: Newest commits to analyze (the rest are ignored).

    Returns:
        Timeline events for detected signals, newest first. Returns an empty
        list for an empty repository.

    Raises:
        IngestionError: if git is not installed, the path is not a readable
            git repository, or the history cannot be extracted.
    """
    path = Path(repo_path)

    if shutil.which("git") is None:
        raise IngestionError(
            "git binary is not installed or not on PATH; "
            "install git before ingesting repositories"
        )

    try:
        if _run_git(path, "rev-list", "--all", "--count").strip() == "0":
            warnings.warn(
                f"Repository at {path} is empty: no commits to ingest", stacklevel=2
            )
            return []
    except IngestionError:
        pass

    repo: Any = None
    if gitpython is not None:
        try:
            repo = gitpython.Repo(path)
        except (InvalidGitRepositoryError, NoSuchPathError) as exc:
            raise IngestionError(
                f"Repository at {path} is not a valid git repository: {exc}"
            ) from exc
        try:
            inside = repo.git.rev_parse("--is-inside-work-tree").strip() == "true"
        except GitCommandError as exc:
            stderr = exc.stderr.strip() if exc.stderr else str(exc)
            raise IngestionError(f"Repository at {path} is not readable: {stderr}") from exc
        if not inside:
            raise IngestionError(f"Repository at {path} is not inside a git work tree")
        try:
            shallow = repo.git.rev_parse("--is-shallow-repository").strip() == "true"
        except GitCommandError:
            shallow = False
        if shallow:
            warnings.warn(
                f"Repository at {path} is a shallow clone; "
                f"history and signals may be incomplete",
                stacklevel=2,
            )

    commits: list[CommitData] = []
    gitpython_error: Exception | None = None
    if repo is not None:
        try:
            commits = _extract_commits_gitpython(repo)
        except Exception as exc:  # noqa: BLE001 - fall back to the git CLI
            gitpython_error = exc
            logger.warning(
                "GitPython extraction failed for %s: %s; falling back to the git CLI",
                path,
                exc,
            )
    if commits:
        return detect_signals(commits[:max_commits])
    if repo is not None and gitpython_error is None:
        warnings.warn(
            f"Repository at {path} is empty: no commits to ingest", stacklevel=2
        )
        return []
    try:
        commits = _extract_commits_subprocess(path)
    except Exception as exc:  # noqa: BLE001 - report a single ingestion error
        detail = str(exc)
        if gitpython_error is not None:
            detail += f"; GitPython extraction failed earlier: {gitpython_error}"
        raise IngestionError(f"Failed to ingest history from {path}: {detail}") from exc
    if not commits:
        warnings.warn(
            f"Repository at {path} is empty: no commits to ingest", stacklevel=2
        )
        return []
    return detect_signals(commits[:max_commits])


def commit_times(repo_path: Path | str, limit: int = MAX_COMMITS) -> list[datetime]:
    """Return the committer timestamps of the newest ``limit`` commits, oldest first.

    Used to measure commit activity around candidate times of death. Returns an empty list
    when history cannot be read, so callers can degrade instead of failing.
    """
    try:
        raw = _run_git(repo_path, "log", f"--max-count={max(1, limit)}", "--format=%ct")
    except (IngestionError, OSError):
        return []
    return sorted(datetime.fromtimestamp(int(line), UTC) for line in raw.split() if line.isdigit())


def clone_repo(
    url: str,
    dest: Path,
    shallow: bool = False,
    branch: str | None = None,
    timeout: int | None = 300,
) -> Path:
    """Clone a remote repository into *dest* with the git CLI.

    The CLI is used (not GitPython) so the clone can be bounded by a timeout and
    the URL can be separated from options with ``--``.

    Args:
        url: Remote repository URL (or a local path to clone from).
        dest: Target directory for the clone.
        shallow: Perform a shallow clone (depth 1).
        branch: Branch to check out after cloning.
        timeout: Seconds before the clone is killed; None disables the limit.

    Returns:
        The destination path.

    Raises:
        IngestionError: if the URL looks like an option, the clone times out,
            or git exits with an error.
    """
    if url.startswith("-") or (branch is not None and branch.startswith("-")):
        raise IngestionError("Refusing to clone: value looks like a git option")
    destination = Path(dest)
    if destination.exists() and not destination.is_dir():
        raise IngestionError(
            f"Clone destination {destination} exists and is not a directory"
        )
    destination.parent.mkdir(parents=True, exist_ok=True)

    clone_url = url
    if shallow and Path(url).exists():
        # git ignores --depth for plain local paths; file:// forces a real
        # shallow clone so --is-shallow-repository reports true.
        clone_url = Path(url).resolve().as_uri()

    if shallow:
        warnings.warn(
            f"Shallow clone of {url}; only the most recent commit will be fetched",
            stacklevel=2,
        )

    args = ["git", "clone", "--quiet"]
    if shallow:
        args.extend(["--depth", "1"])
    if branch is not None:
        args.extend(["--branch", branch])
    args.extend(["--", clone_url, str(destination)])
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        result = subprocess.run(
            args, capture_output=True, text=True, errors="replace", timeout=timeout, env=env
        )
    except subprocess.TimeoutExpired as exc:
        raise IngestionError(f"Clone of {url} timed out after {timeout}s") from exc
    if result.returncode != 0:
        detail = result.stderr.strip() or "unknown error"
        raise IngestionError(f"Failed to clone {url}: {detail}")
    return destination



def last_commit_time(repo_path: Path | str) -> datetime | None:
    """Return the author-independent commit time of HEAD, or None if unreadable."""
    try:
        raw = _run_git(repo_path, "log", "-1", "--format=%ct").strip()
    except (IngestionError, OSError):
        return None
    return datetime.fromtimestamp(int(raw), UTC) if raw.isdigit() else None
