from __future__ import annotations

from regression_agent.compat import BaseModel


class RuntimeObservation(BaseModel):
    id: str
    source_backend: str
    timestamp: str
    environment: str
    service_name: str
    service_type: str = "unknown"
    repository: str | None = None
    git_sha: str | None = None
    operation_type: str
    operation_name: str | None = None
    route: str | None = None
    http_method: str | None = None
    http_status: int | None = None
    kafka_topic: str | None = None
    sqs_queue: str | None = None
    sns_topic: str | None = None
    eventbridge_bus: str | None = None
    eventbridge_detail_type: str | None = None
    s3_bucket: str | None = None
    s3_key_pattern: str | None = None
    lambda_function: str | None = None
    external_system: str | None = None
    trace_id: str | None = None
    span_id: str | None = None
    correlation_id: str | None = None
    request_id: str | None = None
    message_id: str | None = None
    payload_shape_hash: str | None = None
    error_type: str | None = None
    error_message: str | None = None
    duration_ms: float | None = None
    retry_count: int | None = None
    dlq_detected: bool = False
    raw_log_reference: str | None = None
    confidence: float = 0.8
    redaction_status: str = "unknown"


class SourceObservation(BaseModel):
    id: str
    repository: str
    branch: str | None = None
    commit_sha: str | None = None
    file_path: str
    line_start: int | None = None
    line_end: int | None = None
    stack: str = "unknown"
    entity_type: str
    entity_name: str
    operation: str | None = None
    declared_dependency: str | None = None
    declared_event: str | None = None
    declared_route: str | None = None
    declared_resource: str | None = None
    payload_type: str | None = None
    confidence: float = 0.7
