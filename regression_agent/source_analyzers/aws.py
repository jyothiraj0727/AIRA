from __future__ import annotations

import re
from pathlib import Path

from regression_agent.evidence.models import SourceObservation
from regression_agent.source_analyzers.base import SourceAnalyzer, infer_service_from_path, iter_source_files, make_source_observation, normalize_service_name, read_text


LITERAL_RE = r"[\"']([^\"']+)[\"']"


def _line_for(text: str, index: int) -> int:
    return text[:index].count("\n") + 1


def _canonical_lambda_name(name: str) -> str:
    normalized = normalize_service_name(name)
    if normalized.endswith("-lambda-function"):
        return normalized
    return f"{normalized}-lambda-function"


def _microservice_property_to_lambda_name(name: str) -> str:
    base = re.sub(r"(Microservices?|LambdaFunction|Function)$", "", name)
    if base == "order":
        base = "ordering"
    return _canonical_lambda_name(base)


class AWSAnalyzer(SourceAnalyzer):
    def analyze(self, repo: str | Path) -> list[SourceObservation]:
        observations: list[SourceObservation] = []
        suffixes = (".ts", ".js", ".json", ".yml", ".yaml", ".tf", ".properties")
        files = [(path, read_text(path)) for path in iter_source_files(repo, suffixes)]
        all_text = "\n".join(text for _, text in files)
        known_queue_names = sorted(set(re.findall(r"queueName\s*:\s*" + LITERAL_RE, all_text)))
        known_bus_names = sorted(set(re.findall(r"eventBusName\s*:\s*" + LITERAL_RE, all_text)))
        emitted_relationships: set[tuple[str, str, str, str]] = set()

        def emit_resource_relationship(
            *,
            repo_path: Path,
            stack: str,
            entity_type: str,
            entity_name: str,
            operation: str,
            declared_dependency: str,
            confidence: float,
        ) -> None:
            key = (entity_type, entity_name, operation, declared_dependency)
            if key in emitted_relationships:
                return
            emitted_relationships.add(key)
            observations.append(
                make_source_observation(
                    repo=repo,
                    file_path=repo_path,
                    stack=stack,
                    entity_type=entity_type,
                    entity_name=entity_name,
                    operation=operation,
                    declared_resource=entity_name,
                    declared_dependency=declared_dependency,
                    confidence=confidence,
                )
            )

        for path, text in files:
            text = read_text(path)
            service = infer_service_from_path(path, repo)
            declared_queue_names = sorted(set(re.findall(r"queueName\s*:\s*" + LITERAL_RE, text)))
            declared_bus_names = sorted(set(re.findall(r"eventBusName\s*:\s*" + LITERAL_RE, text)))

            patterns = [
                ("sqs_queue", "sqs", r"queueName\s*:\s*" + LITERAL_RE),
                ("sns_topic", "sns", r"topicName\s*:\s*" + LITERAL_RE),
                ("eventbridge_bus", "eventbridge", r"eventBusName\s*:\s*" + LITERAL_RE),
                ("eventbridge_bus", "eventbridge", r"EventBusName\s*:\s*" + LITERAL_RE),
                ("s3_bucket", "s3", r"bucketName\s*:\s*" + LITERAL_RE),
                ("s3_bucket", "s3", r"Bucket\s*\([^)]*" + LITERAL_RE),
            ]
            for entity_type, stack, pattern in patterns:
                for match in re.finditer(pattern, text):
                    name = match.group(1)
                    observations.append(
                        make_source_observation(
                            repo=repo,
                            file_path=path,
                            stack=stack,
                            entity_type=entity_type,
                            entity_name=name,
                            operation="declares",
                            declared_resource=name,
                            line_start=_line_for(text, match.start()),
                            confidence=0.82,
                        )
                    )

            for match in re.finditer(r"new\s+Queue\s*\([^,]+,\s*" + LITERAL_RE, text):
                name = match.group(1)
                observations.append(
                    make_source_observation(
                        repo=repo,
                        file_path=path,
                        stack="aws",
                        entity_type="sqs_queue",
                        entity_name=name,
                        operation="declares",
                        declared_resource=name,
                        line_start=_line_for(text, match.start()),
                        confidence=0.72,
                    )
                )

            for match in re.finditer(r"detailType\s*:\s*\[\s*" + LITERAL_RE, text):
                detail_type = match.group(1)
                observations.append(
                    make_source_observation(
                        repo=repo,
                        file_path=path,
                        stack="eventbridge",
                        entity_type="eventbridge_bus",
                        entity_name="eventbridge-detail-type:" + detail_type,
                        operation="declares_detail_type",
                        declared_event=detail_type,
                        line_start=_line_for(text, match.start()),
                        confidence=0.75,
                    )
                )

            if "SqsEventSource" in text:
                for queue_name in declared_queue_names or ["sqs-event-source"]:
                    observations.append(
                        make_source_observation(
                            repo=repo,
                            file_path=path,
                            stack="aws",
                            entity_type="sqs_queue",
                            entity_name=queue_name,
                            operation="trigger",
                            declared_resource=queue_name,
                            declared_dependency="lambda-sqs-trigger",
                            confidence=0.72,
                        )
                    )

            if "grantPutEventsTo" in text:
                for bus_name in declared_bus_names or ["eventbridge-bus"]:
                    observations.append(
                        make_source_observation(
                            repo=repo,
                            file_path=path,
                            stack="eventbridge",
                            entity_type="eventbridge_bus",
                            entity_name=bus_name,
                            operation="publish",
                            declared_resource=bus_name,
                            confidence=0.7,
                        )
                    )

            if "new SqsQueue" in text:
                for bus_name in declared_bus_names or ["eventbridge-bus"]:
                    observations.append(
                        make_source_observation(
                            repo=repo,
                            file_path=path,
                            stack="eventbridge",
                            entity_type="eventbridge_bus",
                            entity_name=bus_name,
                            operation="trigger",
                            declared_resource=bus_name,
                            declared_dependency="eventbridge-target-queue",
                            confidence=0.68,
                        )
                    )
                for bus_name in declared_bus_names or known_bus_names:
                    for queue_name in known_queue_names:
                        emit_resource_relationship(
                            repo_path=path,
                            stack="eventbridge",
                            entity_type="eventbridge_bus",
                            entity_name=bus_name,
                            operation="triggers_resource",
                            declared_dependency=queue_name,
                            confidence=0.78,
                        )

            for match in re.finditer(r"consumer\s*:\s*microservices\.([A-Za-z0-9_]+)", text):
                lambda_name = _microservice_property_to_lambda_name(match.group(1))
                for queue_name in known_queue_names or declared_queue_names:
                    emit_resource_relationship(
                        repo_path=path,
                        stack="aws",
                        entity_type="sqs_queue",
                        entity_name=queue_name,
                        operation="trigger",
                        declared_dependency=lambda_name,
                        confidence=0.82,
                    )

            props_to_bus: dict[str, str] = {}
            for props_match in re.finditer(r"const\s+([A-Za-z0-9_]+)\s*:\s*NodejsFunctionProps\s*=\s*\{(?P<body>.*?runtime\s*:)", text, re.DOTALL):
                bus_match = re.search(r"EVENT_BUSNAME\s*:\s*" + LITERAL_RE, props_match.group("body"))
                if bus_match:
                    props_to_bus[props_match.group(1)] = bus_match.group(1)

            for props_name, bus_name in props_to_bus.items():
                function_match = re.search(r"new\s+NodejsFunction\s*\([^,]+,\s*" + LITERAL_RE + r"[\s\S]{0,600}\.\.\." + re.escape(props_name), text)
                if function_match:
                    lambda_name = _canonical_lambda_name(function_match.group(1))
                    emit_resource_relationship(
                        repo_path=path,
                        stack="eventbridge",
                        entity_type="eventbridge_bus",
                        entity_name=bus_name,
                        operation="publish",
                        declared_dependency=lambda_name,
                        confidence=0.84,
                    )

            sdk_operations = [
                ("PutEventsCommand", "eventbridge_bus", "publish"),
                ("SendMessageCommand", "sqs_queue", "send"),
                ("PublishCommand", "sns_topic", "publish"),
                ("PutObjectCommand", "s3_bucket", "write"),
                ("GetObjectCommand", "s3_bucket", "read"),
            ]
            for token, entity_type, operation in sdk_operations:
                if token in text:
                    if token == "PutEventsCommand" and "EventBusName: process.env.EVENT_BUSNAME" in text:
                        continue
                    observations.append(
                        make_source_observation(
                            repo=repo,
                            file_path=path,
                            stack="aws",
                            entity_type=entity_type,
                            entity_name=f"{service}:{token}",
                            operation=operation,
                            declared_resource=f"{service}:{token}",
                            confidence=0.58,
                        )
                    )
        return observations
