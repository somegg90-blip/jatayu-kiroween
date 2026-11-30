"""Directed evidence graph used to score claim support."""

from __future__ import annotations

from collections import defaultdict

from src.types import Claim, Evidence, EvidenceLink


class EvidenceGraph:
    """Graph of evidence nodes and their semantic relations."""

    def __init__(self) -> None:
        """Initialize an empty evidence graph."""
        self._nodes: dict[str, Evidence] = {}
        self._links: dict[str, list[EvidenceLink]] = defaultdict(list)

    def add(self, evidence: Evidence) -> None:
        """Add or replace an evidence node.

        Args:
            evidence: Evidence to add.
        """
        self._nodes[evidence.id] = evidence
        self._links.setdefault(evidence.id, [])

    def link(self, source_id: str, target_id: str, relation: str, weight: float = 1.0) -> EvidenceLink:
        """Add a directed relation between two evidence nodes.

        Args:
            source_id: Source evidence identifier.
            target_id: Target evidence identifier.
            relation: Semantic relation label.
            weight: Relation strength from 0 to 1.

        Returns:
            The created EvidenceLink.

        Raises:
            KeyError: If either node is missing.
        """
        if source_id not in self._nodes or target_id not in self._nodes:
            raise KeyError("Both evidence nodes must be added before linking")
        link = EvidenceLink(source_id=source_id, target_id=target_id, relation=relation, weight=weight)
        self._links[source_id].append(link)
        return link

    def neighbors(self, evidence_id: str) -> list[tuple[EvidenceLink, Evidence]]:
        """Return outgoing links and their target evidence.

        Args:
            evidence_id: Source node identifier.

        Returns:
            Pairs of links and target evidence objects.
        """
        result: list[tuple[EvidenceLink, Evidence]] = []
        for link in self._links.get(evidence_id, []):
            target = self._nodes.get(link.target_id)
            if target is not None:
                result.append((link, target))
        return result

    def score_claim(self, claim: Claim) -> float:
        """Score a claim from its evidence relevance and link support.

        Args:
            claim: Claim to score.

        Returns:
            Support score from 0 to 100.
        """
        if not claim.evidence:
            return 0.0
        base = sum(item.relevance_score for item in claim.evidence) / len(claim.evidence)
        support = sum(link.weight for link in self._links.get(claim.evidence[0].id, []))
        bonus = min(0.2, support * 0.05)
        return round(min(1.0, base + bonus) * 100, 2)

    def subgraph(self, evidence_ids: list[str]) -> EvidenceGraph:
        """Build a subgraph containing only the given evidence nodes.

        Args:
            evidence_ids: Identifiers to retain.

        Returns:
            A new EvidenceGraph with the selected nodes.
        """
        result = EvidenceGraph()
        for node_id in evidence_ids:
            if node_id in self._nodes:
                result.add(self._nodes[node_id])
        return result

    def nodes(self) -> list[Evidence]:
        """Return all evidence nodes."""
        return list(self._nodes.values())

    def to_dict(self) -> dict[str, object]:
        """Serialize nodes and links into JSON-friendly primitives."""
        links = [link for group in self._links.values() for link in group]
        return {
            "nodes": [node.model_dump(mode="json", by_alias=True) for node in self._nodes.values()],
            "links": [link.model_dump(mode="json", by_alias=True) for link in links],
        }
