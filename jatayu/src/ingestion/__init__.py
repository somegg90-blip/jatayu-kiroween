"""Repository ingestion: git history, GitHub API, and CI logs."""

from src.ingestion.ci import CILogResult, parse_ci_log, parse_ci_logs, to_health_snapshot
from src.ingestion.git import (
    CommitData,
    IngestionError,
    clone_repo,
    detect_signals,
    ingest_git_history,
)
from src.ingestion.github import GitHubClient

__all__ = [
    "CILogResult",
    "CommitData",
    "GitHubClient",
    "IngestionError",
    "clone_repo",
    "detect_signals",
    "ingest_git_history",
    "parse_ci_log",
    "parse_ci_logs",
    "to_health_snapshot",
]
