from __future__ import annotations

from typing import Any

from regression_agent.compat import BaseModel, Field


class DependencyEdge(BaseModel):
    from_entity: str
    to_entity: str
    edge_type: str
    protocol: str = "unknown"
    evidence_refs: list[str] = Field(default_factory=list)
    confidence: float = 0.7
    criticality: str = "medium"


class GraphNode(BaseModel):
    id: str
    type: str
    name: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class TestCandidate(BaseModel):
    test_id: str
    reason: str
    tier: str = "standard"


class BlastRadiusResult(BaseModel):
    trigger: str
    changed_files: list[str] = Field(default_factory=list)
    directly_impacted: dict[str, list[str]] = Field(default_factory=dict)
    downstream_impacted: dict[str, list[str]] = Field(default_factory=dict)
    upstream_impacted: dict[str, list[str]] = Field(default_factory=dict)
    impacted_journeys: list[str] = Field(default_factory=list)
    selected_test_candidates: list[TestCandidate] = Field(default_factory=list)
    risk: str = "low"
    confidence: float = 0.7
    gate_action: str = "run_required_tests"
    new_routes: dict[str, list[str]] = Field(default_factory=dict)


class DependencyGraph(BaseModel):
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[DependencyEdge] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
