from __future__ import annotations

from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from regression_agent.evidence.store import StateStore
from regression_agent.graph.models import BlastRadiusResult, TestCandidate
from regression_agent.regression.index import candidate_tests_for_impacts
from regression_agent.source_analyzers.base import normalize_service_name


def _empty_direct() -> dict[str, list[str]]:
    return {"services": [], "events": [], "aws_resources": [], "external_boundaries": []}


def _load_graph(store: StateStore) -> dict[str, Any]:
    return store.read_json("graph/dependency-graph.json", default={"nodes": [], "edges": [], "metadata": {}})


def _nodes_by_name(graph: dict[str, Any]) -> dict[str, str]:
    return {node.get("name"): node.get("id") for node in graph.get("nodes", [])}


def _node(graph: dict[str, Any], node_id: str) -> dict[str, Any]:
    return next((node for node in graph.get("nodes", []) if node.get("id") == node_id), {"id": node_id, "type": "unknown", "name": node_id})


def _classify_node(graph: dict[str, Any], node_id: str, buckets: dict[str, set[str]]) -> None:
    node = _node(graph, node_id)
    node_type = node.get("type")
    name = node.get("name") or node_id.split(":", 1)[-1]
    if node_type == "service":
        buckets["services"].add(name)
    elif node_type == "event":
        buckets["events"].add(name)
    elif node_type in {"aws_resource", "lambda"}:
        buckets["aws_resources"].add(name)
    elif node_type == "external_boundary":
        buckets["external_boundaries"].add(name)


def _traverse(graph: dict[str, Any], start: set[str], direction: str, depth: int) -> set[str]:
    adjacency: dict[str, set[str]] = defaultdict(set)
    for edge in graph.get("edges", []):
        source = edge.get("from_entity")
        target = edge.get("to_entity")
        if not source or not target:
            continue
        if direction == "downstream":
            adjacency[source].add(target)
        else:
            adjacency[target].add(source)

    seen = set(start)
    result: set[str] = set()
    queue: deque[tuple[str, int]] = deque((node, 0) for node in start)
    while queue:
        node, current_depth = queue.popleft()
        if current_depth >= depth:
            continue
        for neighbor in adjacency.get(node, set()):
            if neighbor in seen:
                continue
            seen.add(neighbor)
            result.add(neighbor)
            queue.append((neighbor, current_depth + 1))
    return result


def _journeys_for_nodes(graph: dict[str, Any], nodes: set[str]) -> set[str]:
    journeys: set[str] = set()
    for edge in graph.get("edges", []):
        if edge.get("edge_type") == "part_of_journey" and edge.get("from_entity") in nodes:
            target = edge.get("to_entity", "")
            if target.startswith("journey:"):
                journeys.add(target.split(":", 1)[1])
    return journeys


def _risk(impact: dict[str, Any], direct: dict[str, list[str]], downstream: dict[str, list[str]], journeys: list[str]) -> str:
    classifications = {item.get("classification") for item in impact.get("file_impacts", [])}
    if journeys and direct.get("events") and downstream.get("services") and "dto_or_payload_model" in classifications:
        return "critical"
    if direct.get("events") or direct.get("aws_resources") or any(cls in classifications for cls in {"kafka_producer", "kafka_consumer", "lambda_handler", "terraform_or_iac"}):
        return "high"
    if any(cls in classifications for cls in {"spring_boot_controller", "spring_boot_service", "dto_or_payload_model", "application_config"}):
        return "medium"
    return "low"


def _downstream_scope(impact: dict[str, Any], by_name: dict[str, str], direct: dict[str, list[str]], direct_node_ids: set[str], depth: int) -> tuple[set[str], int]:
    classifications = {item.get("classification") for item in impact.get("file_impacts", []) if item.get("classification")}
    if direct.get("events") and classifications and classifications <= {"kafka_producer"}:
        return {by_name.get(event, f"event:{event}") for event in direct.get("events", [])}, 1
    return set(direct_node_ids), depth


def calculate_blast_radius(impact: dict[str, Any], store: StateStore | None = None, downstream_depth: int = 3, upstream_depth: int = 1) -> BlastRadiusResult:
    store = store or StateStore()
    graph = _load_graph(store)
    by_name = _nodes_by_name(graph)

    direct = _empty_direct()
    direct.update({key: list(value) for key, value in (impact.get("directly_impacted") or {}).items()})
    direct_node_ids: set[str] = set()

    for service in direct.get("services", []):
        normalized = normalize_service_name(service)
        direct_node_ids.add(by_name.get(normalized, f"service:{normalized}"))
    for event in direct.get("events", []):
        direct_node_ids.add(by_name.get(event, f"event:{event}"))
    for resource in direct.get("aws_resources", []):
        direct_node_ids.add(by_name.get(resource, f"aws_resource:{resource}"))

    classifications = {item.get("classification") for item in impact.get("file_impacts", [])}
    if "dto_or_payload_model" in classifications:
        for edge in graph.get("edges", []):
            if edge.get("from_entity") in direct_node_ids and edge.get("edge_type") in {"produces", "publishes"}:
                direct_node_ids.add(edge.get("to_entity"))

    for node_id in list(direct_node_ids):
        buckets = {key: set(value) for key, value in direct.items()}
        _classify_node(graph, node_id, buckets)
        direct = {key: sorted(value) for key, value in buckets.items()}

    downstream_start, scoped_downstream_depth = _downstream_scope(impact, by_name, direct, direct_node_ids, downstream_depth)
    downstream_nodes = _traverse(graph, downstream_start, "downstream", scoped_downstream_depth)
    upstream_nodes = _traverse(graph, direct_node_ids, "upstream", upstream_depth)

    downstream_buckets = {"services": set(), "resources": set()}
    for node_id in downstream_nodes:
        node = _node(graph, node_id)
        if node.get("type") == "service":
            downstream_buckets["services"].add(node.get("name"))
        elif node.get("type") in {"event", "aws_resource", "lambda", "external_boundary"}:
            downstream_buckets["resources"].add(node.get("name"))

    upstream_buckets = {"services": set()}
    for node_id in upstream_nodes:
        node = _node(graph, node_id)
        if node.get("type") == "service":
            upstream_buckets["services"].add(node.get("name"))

    impacted_node_ids = direct_node_ids | downstream_nodes | upstream_nodes
    journeys = sorted(_journeys_for_nodes(graph, impacted_node_ids))
    risk = _risk(impact, direct, {key: sorted(value) for key, value in downstream_buckets.items()}, journeys)

    index = store.read_json("indexes/regression-index.json", default={}) or {}
    candidates = [
        TestCandidate(**candidate)
        for candidate in candidate_tests_for_impacts(
            direct,
            {key: sorted(value) for key, value in downstream_buckets.items()},
            journeys,
            index,
            risk,
        )
    ]

    return BlastRadiusResult(
        trigger=impact.get("trigger", "pr"),
        changed_files=impact.get("changed_files", []),
        directly_impacted=direct,
        downstream_impacted={key: sorted(value) for key, value in downstream_buckets.items()},
        upstream_impacted={key: sorted(value) for key, value in upstream_buckets.items()},
        impacted_journeys=journeys,
        selected_test_candidates=candidates,
        risk=risk,
        confidence=0.82 if graph.get("nodes") else 0.42,
        gate_action="required_broader_suite" if risk == "critical" and not candidates else ("manual_review" if risk == "high" and not candidates else "run_required_tests"),
        new_routes=impact.get("new_routes", {}),
    )
