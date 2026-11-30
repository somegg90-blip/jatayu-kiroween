"""Domain-specific errors raised by the JATAYU pipeline.

Routes translate these into HTTP responses, and background jobs record their
messages in the job status `error` field.
"""

from __future__ import annotations


class JataayuError(Exception):
    """Base class for expected, user-facing pipeline errors."""

    status_code: int = 500
    title: str = "Analysis failed"
    default_detail: str | None = None

    def __init__(self, detail: str | None = None) -> None:
        """Initialize the error with an optional detail message."""
        self.detail = detail or self.default_detail or self.title
        super().__init__(self.detail)


class PrivateRepoError(JataayuError):
    """Repository is private or the caller lacks access."""

    status_code = 404
    title = "Repository not found or not accessible"
    default_detail = (
        "Repository not found or not accessible. Ensure it's public or "
        "provide a token with access."
    )


class RateLimitError(JataayuError):
    """GitHub API rate limit was exceeded."""

    status_code = 429
    title = "GitHub API rate limit exceeded"

    def __init__(self, reset_time: str = "an unknown time") -> None:
        """Initialize with the time at which the limit resets."""
        super().__init__(f"GitHub API rate limit exceeded. Retry after {reset_time}.")


class EmptyRepoError(JataayuError):
    """Repository has no commit history."""

    status_code = 422
    title = "Repository has no commit history"
    default_detail = "Repository has no commit history to analyze."


class NonGitHubRepoError(JataayuError):
    """Only GitHub repositories are supported."""

    status_code = 400
    title = "Unsupported repository URL"
    default_detail = "Only GitHub repositories are supported."


class InvalidRepoError(JataayuError):
    """The repository reference is malformed or unsafe."""

    status_code = 400
    title = "Invalid repository reference"
    default_detail = "Repository must be a GitHub URL or owner/name using only letters, digits, '.', '_' and '-'."


class RepoTooLargeError(JataayuError):
    """Repository exceeds the configured size limit."""

    status_code = 413
    title = "Repository too large"

    def __init__(self, size_kb: int, limit_kb: int) -> None:
        """Initialize with the reported and permitted sizes."""
        super().__init__(f"Repository is {size_kb} KB, which exceeds the {limit_kb} KB limit.")


class UpstreamUnavailableError(JataayuError):
    """GitHub could not be reached."""

    status_code = 502
    title = "GitHub unavailable"
    default_detail = "GitHub could not be reached. Try again later."


class IngestionFailedError(JataayuError):
    """Repository history could not be parsed."""

    status_code = 502
    title = "Ingestion failed"
    default_detail = "The repository history could not be read."


class TooManyJobsError(JataayuError):
    """The server is already running its maximum number of jobs."""

    status_code = 429
    title = "Too many running jobs"
    default_detail = "The server is busy. Retry in a few minutes."
