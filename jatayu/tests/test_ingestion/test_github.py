"""Tests for the async GitHub client."""

import httpx

from src.ingestion.github import GitHubClient


async def test_github_client_lists_commits() -> None:
    """The client decodes GitHub JSON responses."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/commits")
        return httpx.Response(200, json=[{"sha": "abc123"}])

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport, base_url="https://api.github.com") as http:
        async with GitHubClient(client=http) as client:
            commits = await client.list_commits("acme/widget")
    assert commits[0]["sha"] == "abc123"
