"""Tests for the evidence graph."""

from datetime import UTC, datetime

from src.evidence.graph import EvidenceGraph
from src.types import Claim, ClaimCategory


def test_graph_links_and_serializes(sample_evidence: list) -> None:
    """Nodes, links, and serialization work together."""
    graph = EvidenceGraph()
    for item in sample_evidence:
        graph.add(item)
    link = graph.link("ev-001", "ev-002", "supports", weight=0.8)
    assert graph.neighbors("ev-001")[0][0].target_id == "ev-002"
    assert link.relation == "supports"
    payload = graph.to_dict()
    assert len(payload["nodes"]) == 2
    assert len(payload["links"]) == 1


def test_score_claim_uses_relevance(sample_evidence: list) -> None:
    """Claim scoring reflects evidence relevance."""
    graph = EvidenceGraph()
    for item in sample_evidence:
        graph.add(item)
    claim = Claim(
        id="c1",
        repo_id="r1",
        text="claim",
        category=ClaimCategory.TECHNICAL,
        confidence=90,
        evidence=sample_evidence,
        created_at=datetime.now(UTC),
    )
    assert graph.score_claim(claim) > 0
