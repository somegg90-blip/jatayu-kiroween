"""Async GitHub REST API client built on httpx."""

from __future__ import annotations

from typing import Any

import httpx

from src.config import Settings, get_settings


class GitHubClient:
    """Lightweight async client for the endpoints JATAYU consumes."""

    def __init__(self, settings: Settings | None = None, client: httpx.AsyncClient | None = None) -> None:
        """Initialize the client, optionally with an injected httpx client.

        Args:
            settings: Application settings; defaults to cached settings.
            client: Optional pre-configured httpx client, useful for tests.
        """
        self._settings = settings or get_settings()
        self._client = client
        self._owns_client = client is None

    async def __aenter__(self) -> GitHubClient:
        """Open the underlying httpx client if needed."""
        if self._client is None:
            headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
            if self._settings.github_token:
                headers["Authorization"] = f"Bearer {self._settings.github_token}"
            self._client = httpx.AsyncClient(base_url=self._settings.github_api_base, headers=headers, timeout=15.0)
        return self

    async def __aexit__(self, *_exc: object) -> None:
        """Close the httpx client when this wrapper owns it."""
        await self.aclose()

    async def aclose(self) -> None:
        """Close the underlying httpx client."""
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        """Perform a GET request and raise for non-success statuses.

        Args:
            path: API path relative to the configured base URL.
            params: Optional query parameters.

        Returns:
            Decoded JSON body.
        """
        if self._client is None:
            await self.__aenter__()
        assert self._client is not None
        response = await self._client.get(path, params=params)
        response.raise_for_status()
        return response.json()

    async def _get_paged(
        self, path: str, params: dict[str, Any], key: str | None = None, max_pages: int = 3
    ) -> list[dict[str, Any]]:
        """Fetch up to ``max_pages`` pages of 100 items.

        Args:
            path: API path.
            params: Query parameters (``per_page`` and ``page`` are added).
            key: JSON key holding the list when the body is an object
                (for example ``workflow_runs``).
            max_pages: Page limit, to bound API usage.
        """
        items: list[dict[str, Any]] = []
        for page in range(1, max_pages + 1):
            body = await self._get(path, {**params, "per_page": 100, "page": page})
            chunk = body.get(key, []) if isinstance(body, dict) and key else body
            if not isinstance(chunk, list):
                break
            items.extend(chunk)
            if len(chunk) < 100:
                break
        return items

    async def get_repository(self, full_name: str) -> dict[str, Any]:
        """Fetch repository metadata."""
        return await self._get(f"/repos/{full_name}")

    async def list_commits(self, full_name: str, per_page: int = 100) -> list[dict[str, Any]]:
        """Fetch recent commits for a repository."""
        return await self._get(f"/repos/{full_name}/commits", {"per_page": per_page})

    async def list_issues(self, full_name: str, state: str = "open") -> list[dict[str, Any]]:
        """Fetch issues in the given state, across pages."""
        return await self._get_paged(f"/repos/{full_name}/issues", {"state": state})

    async def list_pull_requests(self, full_name: str, state: str = "open") -> list[dict[str, Any]]:
        """Fetch pull requests in the given state, across pages."""
        return await self._get_paged(f"/repos/{full_name}/pulls", {"state": state})

    async def list_workflow_runs(self, full_name: str) -> list[dict[str, Any]]:
        """Fetch recent CI workflow runs.

        GitHub returns ``{"total_count": n, "workflow_runs": [...]}``, not a bare list.
        """
        return await self._get_paged(f"/repos/{full_name}/actions/runs", {}, key="workflow_runs")
