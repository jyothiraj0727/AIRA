from __future__ import annotations

from typing import Any

from regression_agent.graph.models import DependencyEdge


def build_dependency_catalog(edges: list[DependencyEdge]) -> dict[str, Any]:
    dependencies: dict[str, list[dict[str, Any]]] = {}
    for edge in edges:
        dependencies.setdefault(edge.from_entity, []).append(edge.model_dump(exclude_none=True))
    return {"dependencies": dependencies}
