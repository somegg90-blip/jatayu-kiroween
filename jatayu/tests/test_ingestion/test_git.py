"""Tests for git history ingestion."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import git
import pytest
from git import Actor

from src.ingestion.git import (
    CommitData,
    IngestionError,
    clone_repo,
    detect_signals,
    ingest_git_history,
)
from src.types import Severity, TimelineEvent, TimelineEventType

BASE_EPOCH = 1704067200  # 2024-01-01T00:00:00Z


def _init_repo(path: Path) -> git.Repo:
    """Initialize a git repository with a default user identity."""
    repo = git.Repo.init(path)
    os.environ.setdefault("GIT_AUTHOR_NAME", "JATAYU Tester")
    os.environ.setdefault("GIT_AUTHOR_EMAIL", "tester@jatayu.local")
    os.environ.setdefault("GIT_COMMITTER_NAME", "JATAYU Tester")
    os.environ.setdefault("GIT_COMMITTER_EMAIL", "tester@jatayu.local")



    return repo


def _commit(
    repo: git.Repo,
    message: str,
    day_offset: int,
    author_name: str = "Dev One",
    author_email: str = "dev@example.com",
    files: dict[str, str] | None = None,
) -> str:
    """Commit *files* with a fixed author date and return the new SHA."""
    actor = Actor(author_name, author_email)
    epoch = BASE_EPOCH + 86400 * day_offset
    if files:
        for name, content in files.items():
            (Path(repo.working_tree_dir) / name).write_text(content, encoding="utf-8")
        repo.index.add(list(files))
    previous_author = os.environ.get("GIT_AUTHOR_DATE")
    previous_committer = os.environ.get("GIT_COMMITTER_DATE")
    os.environ["GIT_AUTHOR_DATE"] = f"@{epoch} +0000"
    os.environ["GIT_COMMITTER_DATE"] = f"@{epoch} +0000"
    try:
        commit = repo.index.commit(message, author=actor)
    finally:
        if previous_author is None:
            os.environ.pop("GIT_AUTHOR_DATE", None)
        else:
            os.environ["GIT_AUTHOR_DATE"] = previous_author
        if previous_committer is None:
            os.environ.pop("GIT_COMMITTER_DATE", None)
        else:
            os.environ["GIT_COMMITTER_DATE"] = previous_committer
    return commit.hexsha


def _make_commit_data(index: int, **overrides: object) -> CommitData:
    """Build a CommitData with sensible defaults for unit tests."""
    defaults: dict[str, object] = {
        "full_hash": f"{index:040x}",
        "short_hash": f"{index:07x}",
        "author_name": "Dev One",
        "author_email": "dev@example.com",
        "timestamp": datetime(2024, 1, 1, tzinfo=UTC) + timedelta(days=index),
        "message": "chore: commit",
        "files_changed": [],
        "insertions": 0,
        "deletions": 0,
        "is_merge": False,
        "parents": [],
    }
    defaults.update(overrides)
    return CommitData(**defaults)  # type: ignore[arg-type]


def test_ingest_git_history_normal_repo_with_20_commits(tmp_path: Path) -> None:
    """A clean linear history produces no forensic signals."""
    repo = _init_repo(tmp_path)
    for index in range(20):
        _commit(
            repo,
            message=f"chore: regular commit {index}",
            day_offset=index,
            author_name="Dev One" if index % 2 == 0 else "Dev Two",
            files={f"module_{index % 5}.py": f"module {index % 5}\n"},
        )
    events = ingest_git_history(tmp_path)
    assert isinstance(events, list)
    assert all(isinstance(event, TimelineEvent) for event in events)
    assert len(events) == 0


def test_ingest_git_history_core_file_deletion(tmp_path: Path) -> None:
    """Deleting a core file flags a CRITICAL CORE_FILE_DELETED event."""
    repo = _init_repo(tmp_path)
    _commit(repo, "feat: add main module", 0, files={"main.py": "print('hi')\n", "README.md": "readme\n"})
    (tmp_path / "main.py").unlink()
    repo.index.remove(["main.py"])
    deletion_sha = _commit(repo, "refactor: remove main module", 1)
    short_sha = deletion_sha[:7]

    events = ingest_git_history(tmp_path)
    core_events = [event for event in events if event.type == TimelineEventType.CORE_FILE_DELETED]
    assert len(core_events) == 1
    event = core_events[0]
    assert event.severity == Severity.CRITICAL
    assert event.actor == "Dev One"
    assert event.source_ref == f"commit:{short_sha}"
    assert "main.py" in event.description
    assert event.event_metadata["file"] == "main.py"
    assert event.event_metadata["files_removed"] == 1
    large_events = [event for event in events if event.type == TimelineEventType.LARGE_DELETION]
    assert len(large_events) == 1


def test_ingest_git_history_revert_chain(tmp_path: Path) -> None:
    """Reverting a recent commit flags a REVERT_CHAIN event."""
    repo = _init_repo(tmp_path)
    original_sha = _commit(repo, "feat: add scheduler", 0, files={"scheduler.py": "def schedule(): pass\n"})
    revert_message = f'Revert "feat: add scheduler"\n\nThis reverts commit {original_sha}.'
    _commit(repo, revert_message, 1)

    events = ingest_git_history(tmp_path)
    reverts = [event for event in events if event.type == TimelineEventType.REVERT_CHAIN]
    assert len(reverts) == 1
    event = reverts[0]
    assert event.severity == Severity.WARNING
    assert event.event_metadata["reverted_commit"] == original_sha
    assert event.event_metadata["distance_commits"] == 1
    assert event.source_ref.startswith("commit:")


def test_ingest_git_history_empty_repo(tmp_path: Path) -> None:
    """An empty repository warns and returns an empty list."""
    empty = tmp_path / "empty"
    git.Repo.init(empty)
    with pytest.warns(UserWarning, match="empty"):
        events = ingest_git_history(empty)
    assert events == []


def test_ingest_git_history_missing_git_binary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A missing git binary raises IngestionError with a clear message."""
    _init_repo(tmp_path)
    monkeypatch.setattr("src.ingestion.git.shutil.which", lambda command: None)
    with pytest.raises(IngestionError, match="git binary"):
        ingest_git_history(tmp_path)


def test_ingest_git_history_shallow_clone_warns_but_continues(tmp_path: Path) -> None:
    """Shallow repositories warn but still ingest their available history."""
    source = tmp_path / "source"
    repo = _init_repo(source)
    _commit(repo, "first commit", 0, files={"a.py": "a\n"})
    _commit(repo, "second commit", 1, files={"b.py": "b\n"})
    shallow_dir = tmp_path / "shallow"
    clone_repo(str(source), shallow_dir, shallow=True)

    with pytest.warns(UserWarning, match="shallow"):
        events = ingest_git_history(shallow_dir)
    assert isinstance(events, list)


def test_ingest_git_history_subprocess_fallback_parity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """When GitPython is disabled, the git CLI fallback still detects signals."""
    repo = _init_repo(tmp_path)
    _commit(repo, "feat: add main module", 0, files={"main.py": "print('hi')\n"})
    (tmp_path / "main.py").unlink()
    repo.index.remove(["main.py"])
    _commit(repo, "refactor: remove main module", 1)

    monkeypatch.setattr("src.ingestion.git.gitpython", None)
    events = ingest_git_history(tmp_path)
    assert any(event.type == TimelineEventType.CORE_FILE_DELETED for event in events)
    assert any(event.type == TimelineEventType.LARGE_DELETION for event in events)


def test_ingest_git_history_corrupted_repo(tmp_path: Path) -> None:
    """A corrupted repository raises IngestionError with details."""
    broken = tmp_path / "broken"
    broken_repo = _init_repo(broken)
    _commit(broken_repo, "only commit", 0, files={"a.py": "a\n"})
    (broken / ".git" / "HEAD").unlink()
    with pytest.raises(IngestionError, match="Repository at"):
        ingest_git_history(broken)


def test_clone_repo_shallow(tmp_path: Path) -> None:
    """Shallow clones truncate history and warn."""
    source = tmp_path / "source"
    repo = _init_repo(source)
    _commit(repo, "first commit", 0, files={"a.py": "a\n"})
    _commit(repo, "second commit", 1, files={"b.py": "b\n"})
    dest = tmp_path / "clone"
    with pytest.warns(UserWarning, match="shallow"):
        result = clone_repo(str(source), dest, shallow=True)
    assert result == dest
    assert dest.is_dir()
    cloned = git.Repo(dest)
    assert cloned.git.rev_parse("--is-shallow-repository").strip() == "true"
    assert len(list(cloned.iter_commits())) == 1


def test_clone_repo_full_history(tmp_path: Path) -> None:
    """Non-shallow clones preserve all history."""
    source = tmp_path / "source"
    repo = _init_repo(source)
    _commit(repo, "first commit", 0, files={"a.py": "a\n"})
    _commit(repo, "second commit", 1, files={"b.py": "b\n"})
    dest = tmp_path / "clone"
    clone_repo(str(source), dest, shallow=False)
    cloned = git.Repo(dest)
    assert len(list(cloned.iter_commits())) == 2


def test_clone_repo_branch(tmp_path: Path) -> None:
    """The branch argument checks out the requested branch."""
    source = tmp_path / "source"
    repo = _init_repo(source)
    _commit(repo, "on master", 0, files={"a.py": "a\n"})
    repo.create_head("develop")
    repo.git.checkout("develop")
    _commit(repo, "on develop", 1)
    dest = tmp_path / "clone"
    clone_repo(str(source), dest, branch="develop")
    cloned = git.Repo(dest)
    assert (Path(cloned.working_tree_dir) / "a.py").exists()
    assert not (Path(cloned.working_tree_dir) / "b.py").exists()
    assert "on develop" in cloned.head.commit.message


def test_detect_signals_large_deletion() -> None:
    """Deleting most of a file flags LARGE_DELETION; balanced edits do not."""
    commits = [
        _make_commit_data(
            0,
            message="delete most of big.txt",
            files_changed=["big.txt"],
            insertions=0,
            deletions=100,
            file_insertions={"big.txt": 0},
            file_deletions={"big.txt": 100},
        ),
        _make_commit_data(
            1,
            message="balanced edit",
            files_changed=["small.txt"],
            insertions=10,
            deletions=3,
            file_insertions={"small.txt": 10},
            file_deletions={"small.txt": 3},
        ),
    ]
    events = detect_signals(commits)
    large = [event for event in events if event.type == TimelineEventType.LARGE_DELETION]
    assert len(large) == 1
    assert large[0].severity == Severity.CRITICAL
    assert large[0].event_metadata["file"] == "big.txt"


def test_detect_signals_author_churn() -> None:
    """An author contributing within a few commits and then stopping is churn."""
    commits = [
        _make_commit_data(0, author_name="Dev Two"),
        _make_commit_data(1, author_name="Dev Two"),
        _make_commit_data(2, author_name="Dev Two"),
        _make_commit_data(3, author_name="Dev Three"),
        _make_commit_data(4, author_name="Dev Two"),
    ]
    events = detect_signals(commits)
    churn = [event for event in events if event.type == TimelineEventType.AUTHOR_CHURN]
    assert len(churn) == 1
    assert churn[0].severity == Severity.WARNING
    assert churn[0].actor == "inquest-agent"
    assert churn[0].source_ref == "analysis:authors"
    assert churn[0].event_metadata["author"] == "Dev Three"
    assert churn[0].event_metadata["commit_count"] == 1


def test_detect_signals_merge_conflict() -> None:
    """Commit messages referencing merge/conflict/resolution are flagged."""
    commits = [
        _make_commit_data(0, message="fix: resolve merge conflict in api.py"),
        _make_commit_data(1, message="chore: bump dependencies"),
    ]
    events = detect_signals(commits)
    conflicts = [event for event in events if event.type == TimelineEventType.MERGE_CONFLICT]
    assert len(conflicts) == 1
    assert "merge conflict" in conflicts[0].description


def test_detect_signals_revert_chain() -> None:
    """A revert referencing a commit within ten commits is flagged."""
    original = "0123456789abcdef0123456789abcdef01234567"
    commits = [
        _make_commit_data(0, full_hash=original, message="feat: original work"),
        _make_commit_data(
            1,
            message=f'Revert "feat: original work"\n\nThis reverts commit {original}',
        ),
    ]
    events = detect_signals(commits)
    reverts = [event for event in events if event.type == TimelineEventType.REVERT_CHAIN]
    assert len(reverts) == 1
    assert reverts[0].severity == Severity.WARNING
    assert reverts[0].event_metadata["reverted_commit"] == original
    assert reverts[0].event_metadata["distance_commits"] == 1


def test_detect_signals_commit_frequency_drop() -> None:
    """An over-80% commit-frequency drop versus the previous 30 days is flagged."""
    now = datetime(2024, 6, 1, tzinfo=UTC)
    commits = [
        _make_commit_data(0, timestamp=now - timedelta(days=5), message="recent commit"),
        *[
            _make_commit_data(i + 1, timestamp=now - timedelta(days=64 - i), message=f"old commit {i}")
            for i in range(30)
        ],
    ]
    events = detect_signals(commits)
    drops = [event for event in events if event.type == TimelineEventType.COMMIT_FREQUENCY_DROP]
    assert len(drops) == 1
    assert drops[0].severity == Severity.CRITICAL
    assert drops[0].actor == "inquest-agent"
    assert drops[0].source_ref == "analysis:cadence"
    assert drops[0].event_metadata["previous_commit_count"] == 30
    assert drops[0].event_metadata["recent_commit_count"] == 1


def test_detect_signals_clean_history() -> None:
    """A normal history with edits produces no signals."""
    commits = [
        _make_commit_data(0, message="feat: add feature"),
        _make_commit_data(
            1, message="fix: correct bug", files_changed=["main.py"], insertions=5, deletions=1
        ),
    ]
    assert detect_signals(commits) == []
