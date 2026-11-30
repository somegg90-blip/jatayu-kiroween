"""Tests for Pydantic model contracts."""

import json

from src.types import Evidence, EvidenceSourceType, RepoConfig


def test_evidence_serializes_camel_case_aliases() -> None:
    """Serialized evidence uses the frontend field names."""
    evidence = Evidence(
        id="e1",
        source_type=EvidenceSourceType.COMMIT,
        source_url="https://example.com",
        source_id="abc",
        excerpt="text",
        relevance_score=0.5,
        fetched_at="2026-01-01T00:00:00Z",
    )
    payload = evidence.model_dump(mode="json", by_alias=True)
    assert payload["sourceType"] == "commit"
    assert payload["relevanceScore"] == 0.5
    assert json.loads(evidence.model_dump_json(by_alias=True))["sourceId"] == "abc"


def test_repo_config_validates_full_name() -> None:
    """Repository names must be in owner/repo form."""
    import pytest

    config = RepoConfig(id="r", fullName="acme/widget", url="https://github.com/acme/widget")
    assert config.full_name == "acme/widget"
    with pytest.raises(ValueError):
        RepoConfig(id="r", fullName="widget", url="https://github.com/acme/widget")
