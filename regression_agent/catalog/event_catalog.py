from __future__ import annotations

from typing import Any

from regression_agent.evidence.models import RuntimeObservation, SourceObservation
from regression_agent.source_analyzers.base import infer_runtime_owner_from_path, infer_service_from_path, normalize_service_name


AWS_RESOURCE_TYPES = {"sqs_queue", "sns_topic", "eventbridge_bus", "s3_bucket"}
AWS_STACKS = {"aws", "aws_lambda", "sqs", "sns", "eventbridge", "s3"}


def _ensure(catalog: dict[str, dict[str, Any]], name: str, event_type: str) -> dict[str, Any]:
    return catalog.setdefault(
        name,
        {
            "name": name,
            "type": event_type,
            "producers": [],
            "consumers": [],
            "journeys": [],
            "tests": [],
            "evidence_refs": [],
        },
    )


def build_event_catalog(source_observations: list[SourceObservation], runtime_observations: list[RuntimeObservation] | None = None) -> dict[str, Any]:
    events: dict[str, dict[str, Any]] = {}

    for observation in source_observations:
        if observation.entity_type not in {"kafka_topic", "sqs_queue", "sns_topic", "eventbridge_bus", "s3_bucket"}:
            continue
        if observation.entity_type in AWS_RESOURCE_TYPES and observation.stack in AWS_STACKS:
            if observation.declared_dependency and observation.declared_dependency.endswith("-lambda-function"):
                service = normalize_service_name(observation.declared_dependency)
            else:
                service = infer_runtime_owner_from_path(observation.file_path)
        else:
            service = normalize_service_name(infer_service_from_path(observation.file_path))
        event_type = {
            "kafka_topic": "kafka",
            "sqs_queue": "sqs",
            "sns_topic": "sns",
            "eventbridge_bus": "eventbridge",
            "s3_bucket": "s3",
        }[observation.entity_type]
        entry = _ensure(events, observation.entity_name, event_type)
        if observation.operation in {"publish", "send", "write"} and service:
            entry["producers"].append(service)
        elif observation.operation in {"consume", "trigger", "read"} and service:
            entry["consumers"].append(service)
        entry["evidence_refs"].append(observation.id)

    for observation in runtime_observations or []:
        runtime_events = [
            ("kafka", observation.kafka_topic),
            ("sqs", observation.sqs_queue),
            ("sns", observation.sns_topic),
            ("eventbridge", observation.eventbridge_bus),
            ("s3", observation.s3_bucket),
        ]
        for event_type, name in runtime_events:
            if not name:
                continue
            entry = _ensure(events, name, event_type)
            if observation.operation_type in {"kafka_publish", "sqs_send", "sns_publish", "eventbridge_publish", "s3_write"}:
                entry["producers"].append(observation.service_name)
            else:
                entry["consumers"].append(observation.service_name)
            entry["evidence_refs"].append(observation.id)

    for name, entry in events.items():
        if "fraud" in name:
            entry["journeys"].append("checkout-fraud-rejected")
        if "checkout" in name:
            entry["journeys"].append("checkout-happy-path")
        for key in ["producers", "consumers", "journeys", "tests", "evidence_refs"]:
            entry[key] = sorted(set(entry[key]))
    return {"events": events}
