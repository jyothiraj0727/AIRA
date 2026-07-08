from __future__ import annotations

from pathlib import Path
from typing import Any

from regression_agent.catalog.dependency_catalog import build_dependency_catalog
from regression_agent.catalog.event_catalog import build_event_catalog
from regression_agent.catalog.journey_catalog import build_journey_catalog
from regression_agent.catalog.service_catalog import build_service_catalog
from regression_agent.evidence.models import RuntimeObservation, SourceObservation
from regression_agent.evidence.store import StateStore
from regression_agent.graph.models import DependencyEdge, GraphNode
from regression_agent.source_analyzers.base import infer_service_from_path, normalize_service_name


def node_id(kind: str, name: str) -> str:
    return f"{kind}:{name}"


def _add_node(nodes: dict[str, GraphNode], kind: str, name: str, **metadata: Any) -> str:
    identifier = node_id(kind, name)
    nodes.setdefault(identifier, GraphNode(id=identifier, type=kind, name=name, metadata=metadata))
    return identifier


def _add_edge(edges: list[DependencyEdge], from_entity: str, to_entity: str, edge_type: str, protocol: str, evidence_ref: str, confidence: float = 0.75, criticality: str = "medium") -> None:
    edge = DependencyEdge(
        from_entity=from_entity,
        to_entity=to_entity,
        edge_type=edge_type,
        protocol=protocol,
        evidence_refs=[evidence_ref],
        confidence=confidence,
        criticality=criticality,
    )
    if edge.model_dump(exclude_none=True) not in [existing.model_dump(exclude_none=True) for existing in edges]:
        edges.append(edge)


AWS_RESOURCE_TYPES = {"sqs_queue", "sns_topic", "eventbridge_bus", "s3_bucket"}
AWS_RESOURCE_PROTOCOLS = {
    "sqs_queue": "sqs",
    "sns_topic": "sns",
    "eventbridge_bus": "eventbridge",
    "s3_bucket": "s3",
}


def build_graph(source_observations: list[SourceObservation], runtime_observations: list[RuntimeObservation] | None = None) -> dict[str, Any]:
    runtime_observations = runtime_observations or []
    service_catalog = build_service_catalog(source_observations, runtime_observations)
    event_catalog = build_event_catalog(source_observations, runtime_observations)
    journey_catalog = build_journey_catalog(service_catalog["services"], event_catalog["events"])

    nodes: dict[str, GraphNode] = {}
    edges: list[DependencyEdge] = []

    for service in service_catalog["services"].values():
        _add_node(nodes, "service", service["name"], service_type=service.get("type"))
        for route in service.get("routes", []):
            route_node = _add_node(nodes, "api_endpoint", f"{service['name']}:{route}", route=route)
            _add_edge(edges, node_id("service", service["name"]), route_node, "depends_on", "http", service["name"], 0.8, "medium")
        for dependency in service.get("dependencies", []):
            _add_node(nodes, "service", dependency)
            _add_edge(edges, node_id("service", service["name"]), node_id("service", dependency), "calls", "http", service["name"], 0.7, "medium")
        for boundary in service.get("external_boundaries", []):
            _add_node(nodes, "external_boundary", boundary, first_delivery_handling="boundary_only")
            _add_edge(edges, node_id("service", service["name"]), node_id("external_boundary", boundary), "calls", "external", service["name"], 0.55, "high")

    for event in event_catalog["events"].values():
        kind = "event" if event["type"] == "kafka" else "aws_resource"
        event_node = _add_node(nodes, kind, event["name"], event_type=event["type"])
        protocol = event["type"]
        for producer in event.get("producers", []):
            producer_node = _add_node(nodes, "service", normalize_service_name(producer))
            edge_type = "produces" if event["type"] == "kafka" else {"sqs": "publishes", "sns": "publishes", "eventbridge": "publishes", "s3": "writes_to"}.get(event["type"], "depends_on")
            _add_edge(edges, producer_node, event_node, edge_type, protocol, ",".join(event.get("evidence_refs", [])), 0.76, "high")
        for consumer in event.get("consumers", []):
            consumer_node = _add_node(nodes, "service", normalize_service_name(consumer))
            edge_type = "consumes" if event["type"] == "kafka" else {"sqs": "triggers", "sns": "subscribes", "eventbridge": "triggers", "s3": "reads_from"}.get(event["type"], "depends_on")
            _add_edge(edges, event_node, consumer_node, edge_type, protocol, ",".join(event.get("evidence_refs", [])), 0.76, "high")

    for observation in source_observations:
        if observation.entity_type not in AWS_RESOURCE_TYPES or not observation.declared_dependency:
            continue
        if observation.operation != "triggers_resource":
            continue
        source_resource = _add_node(nodes, "aws_resource", observation.entity_name, event_type=AWS_RESOURCE_PROTOCOLS.get(observation.entity_type, "aws"))
        target_resource = _add_node(nodes, "aws_resource", observation.declared_dependency, event_type="aws")
        _add_edge(
            edges,
            source_resource,
            target_resource,
            "triggers",
            AWS_RESOURCE_PROTOCOLS.get(observation.entity_type, "aws"),
            observation.id,
            observation.confidence,
            "high",
        )

    for journey in journey_catalog["journeys"].values():
        journey_node = _add_node(nodes, "journey", journey["name"])
        for service in journey.get("services", []):
            _add_edge(edges, node_id("service", service), journey_node, "part_of_journey", "unknown", journey["name"], 0.72, "high")
        for event in journey.get("events", []):
            event_kind = "event" if event in event_catalog["events"] and event_catalog["events"][event]["type"] == "kafka" else "aws_resource"
            _add_edge(edges, node_id(event_kind, event), journey_node, "part_of_journey", "unknown", journey["name"], 0.72, "high")

    return {
        "service_catalog": service_catalog,
        "event_catalog": event_catalog,
        "journey_catalog": journey_catalog,
        "dependency_catalog": build_dependency_catalog(edges),
        "dependency_graph": {
            "nodes": [node.model_dump(exclude_none=True) for node in nodes.values()],
            "edges": [edge.model_dump(exclude_none=True) for edge in edges],
            "metadata": {"tests": {}},
        },
    }


def write_graph_state(store: StateStore, graph_data: dict[str, Any]) -> None:
    store.ensure()
    services = graph_data["service_catalog"]["services"]
    events = graph_data["event_catalog"]["events"]
    journeys = graph_data["journey_catalog"]["journeys"]
    for name, service in services.items():
        store.write_json(Path("catalog/services") / f"{name}.json", service)
    for name, event in events.items():
        safe = name.replace("/", "_").replace(":", "_")
        store.write_json(Path("catalog/events") / f"{safe}.json", event)
    for name, journey in journeys.items():
        safe = name.replace("/", "_").replace(":", "_")
        store.write_json(Path("catalog/journeys") / f"{safe}.json", journey)
    store.write_json("catalog/dependencies/dependencies.json", graph_data["dependency_catalog"])
    store.write_json("graph/dependency-graph.json", graph_data["dependency_graph"])
    store.write_json("graph/journey-graph.json", graph_data["journey_catalog"])
    store.write_json("graph/blast-radius-graph.json", graph_data["dependency_graph"])


def observations_from_dicts(records: list[dict[str, Any]]) -> list[SourceObservation]:
    return [SourceObservation.model_validate(record) for record in records]
