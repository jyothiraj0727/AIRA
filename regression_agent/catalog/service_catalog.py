from __future__ import annotations

from typing import Any

from regression_agent.evidence.models import RuntimeObservation, SourceObservation
from regression_agent.source_analyzers.base import infer_runtime_owner_from_path, infer_service_from_path, normalize_service_name


AWS_RESOURCE_TYPES = {"sqs_queue", "sns_topic", "eventbridge_bus", "s3_bucket"}
AWS_STACKS = {"aws", "aws_lambda", "sqs", "sns", "eventbridge", "s3"}


def build_service_catalog(source_observations: list[SourceObservation], runtime_observations: list[RuntimeObservation] | None = None) -> dict[str, Any]:
    services: dict[str, dict[str, Any]] = {}

    def ensure(name: str, service_type: str = "unknown") -> dict[str, Any]:
        key = normalize_service_name(name)
        return services.setdefault(
            key,
            {
                "name": key,
                "type": service_type,
                "routes": [],
                "events": [],
                "aws_resources": [],
                "dependencies": [],
                "external_boundaries": [],
                "source_refs": [],
                "runtime_refs": [],
            },
        )

    for observation in source_observations:
        if observation.operation == "calls" and observation.declared_dependency:
            service = infer_service_from_path(observation.file_path)
            entry = ensure(service, observation.stack)
            entry["source_refs"].append(observation.id)
            target = normalize_service_name(observation.declared_dependency)
            if observation.entity_type == "service":
                entry["dependencies"].append(target)
            else:
                entry["external_boundaries"].append(target)
            continue

        if observation.entity_type == "lambda_function":
            entry = ensure(observation.entity_name, observation.stack)
        elif observation.entity_type == "service":
            entry = ensure(observation.entity_name, observation.stack)
        elif observation.entity_type in AWS_RESOURCE_TYPES and observation.stack in AWS_STACKS:
            owner = infer_runtime_owner_from_path(observation.file_path)
            if not owner:
                continue
            entry = ensure(owner, "aws_lambda")
        else:
            service = infer_service_from_path(observation.file_path)
            entry = ensure(service, observation.stack)
        entry["source_refs"].append(observation.id)
        if observation.entity_type == "api_endpoint" and observation.declared_route:
            entry["routes"].append(observation.declared_route)
        if observation.entity_type == "kafka_topic":
            entry["events"].append(observation.entity_name)
        if observation.entity_type in {"sqs_queue", "sns_topic", "eventbridge_bus", "s3_bucket"}:
            entry["aws_resources"].append(observation.entity_name)
        if observation.declared_dependency:
            target = normalize_service_name(observation.declared_dependency)
            if observation.entity_type == "service":
                entry["dependencies"].append(target)
            else:
                entry["external_boundaries"].append(target)

    for observation in runtime_observations or []:
        entry = ensure(observation.service_name, observation.service_type)
        entry["runtime_refs"].append(observation.id)
        if observation.route:
            entry["routes"].append(f"{observation.http_method or 'HTTP'} {observation.route}")
        for value in [observation.kafka_topic, observation.sqs_queue, observation.sns_topic, observation.eventbridge_bus, observation.s3_bucket]:
            if value:
                entry["events" if value == observation.kafka_topic else "aws_resources"].append(value)
        if observation.external_system:
            entry["external_boundaries"].append(observation.external_system)

    for entry in services.values():
        for key, value in list(entry.items()):
            if isinstance(value, list):
                entry[key] = sorted(set(value))
    return {"services": services}
