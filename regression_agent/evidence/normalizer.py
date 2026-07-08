from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from regression_agent.evidence.fingerprints import payload_shape_hash, stable_fingerprint
from regression_agent.evidence.models import RuntimeObservation


KV_RE = re.compile(r"(?P<key>[A-Za-z][A-Za-z0-9_.-]*)=(?P<value>\"[^\"]+\"|'[^']+'|[^\s,]+)")
ROUTE_RE = re.compile(r"\b(GET|POST|PUT|DELETE|PATCH)\s+(/[A-Za-z0-9_./{}:?-]+)")
LAMBDA_START_RE = re.compile(r"START RequestId:\s*(?P<request_id>[^\s]+)")
LAMBDA_END_RE = re.compile(r"END RequestId:\s*(?P<request_id>[^\s]+)")
LAMBDA_REPORT_RE = re.compile(r"REPORT RequestId:\s*(?P<request_id>[^\s]+).*?Duration:\s*(?P<duration>[0-9.]+)\s*ms")
S3_URI_RE = re.compile(r"s3://(?P<bucket>[A-Za-z0-9.\-_]+)/(?P<key>[^\s]+)")
SQS_URL_RE = re.compile(r"https://sqs\.[^/]+\.amazonaws\.com/[0-9]+/(?P<name>[A-Za-z0-9_-]+)")
SQS_ARN_RE = re.compile(r"arn:aws:sqs:[^:]+:[0-9]+:(?P<name>[A-Za-z0-9_-]+)")


def canonicalize_sqs_queue(value: str | None) -> str | None:
    """Normalize SQS queue identifier to just the queue name.

    Handles both URL form (https://sqs.region.amazonaws.com/account/name)
    and ARN form (arn:aws:sqs:region:account:name).
    """
    if not value:
        return None
    url_match = SQS_URL_RE.search(value)
    if url_match:
        return url_match.group("name")
    arn_match = SQS_ARN_RE.search(value)
    if arn_match:
        return arn_match.group("name")
    return value


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_key_values(message: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for match in KV_RE.finditer(message):
        value = match.group("value").strip("\"'")
        values[match.group("key")] = value
    return values


def _first(record: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in record and record[key] not in {None, ""}:
            return record[key]
    return None


def _coerce_int(value: Any) -> int | None:
    if value in {None, ""}:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _coerce_float(value: Any) -> float | None:
    if value in {None, ""}:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _extract_service(message: str, fallback: str = "unknown-service") -> str:
    service_match = re.search(r"\b([A-Za-z0-9-]+-service)\b", message)
    if service_match:
        return service_match.group(1)
    lambda_match = re.search(r"\bfunction(?:Name)?[=:]\s*([A-Za-z0-9-_]+)", message, re.IGNORECASE)
    if lambda_match:
        return lambda_match.group(1)
    return fallback


def _path_from_route_value(value: Any) -> str | None:
    if value in {None, ""}:
        return None
    route = str(value)
    if route.startswith("http://") or route.startswith("https://"):
        parsed = urlparse(route)
        return parsed.path or "/"
    if "?" in route:
        route = route.split("?", 1)[0]
    return route


def _route_from_transaction_name(name: Any) -> str | None:
    if name in {None, ""}:
        return None
    value = str(name)
    if value.startswith("WebTransaction/Uri/"):
        return "/" + value.split("WebTransaction/Uri/", 1)[1].lstrip("/")
    if value.startswith("WebTransaction/NormalizedUri/"):
        return "/" + value.split("WebTransaction/NormalizedUri/", 1)[1].lstrip("/")
    uri_match = re.search(r"(/api/[A-Za-z0-9_./{}:-]+)", value)
    if uri_match:
        return uri_match.group(1)
    return None


def _extract_route(message: str, fields: dict[str, Any]) -> tuple[str | None, str | None]:
    route = _first(
        fields,
        "route",
        "path",
        "uri",
        "url",
        "http.route",
        "http.target",
        "http.url",
        "request.uri",
        "request.path",
        "request.url",
        "requestUrl",
        "context.http.route",
        "context.url.path",
        "context.http.target",
    )
    method = _first(
        fields,
        "http_method",
        "method",
        "http.method",
        "http.request.method",
        "request.method",
        "requestMethod",
        "context.http.method",
        "context.http.request.method",
        "context.httpMethod",
        "context.httpRequestMethod",
    )
    if not route:
        route = _route_from_transaction_name(_first(fields, "name", "transaction.name"))
    route_match = ROUTE_RE.search(message)
    if route_match:
        method = method or route_match.group(1)
        route = route or route_match.group(2)
    return (_path_from_route_value(route), str(method).upper() if method else None)


def _operation_from_fields(fields: dict[str, Any], message: str) -> str:
    lower = message.lower()
    event_type = str(_first(fields, "eventType", "event.type") or "").lower()
    transaction_name = str(_first(fields, "name", "transaction.name") or "")
    if event_type == "transaction" or transaction_name.startswith("WebTransaction"):
        return "http_api"
    if _first(fields, "topic", "kafka.topic", "kafka_topic"):
        return "kafka_publish" if any(word in lower for word in ["publish", "published", "producer", "sent"]) else "kafka_consume"
    if _first(fields, "queue", "sqs.queue", "sqs_queue"):
        return "sqs_receive" if any(word in lower for word in ["receive", "processing", "consume"]) else "sqs_send"
    if _first(fields, "snsTopic", "sns.topic", "sns_topic"):
        return "sns_publish"
    if _first(fields, "eventBus", "eventbridge.bus", "eventbridge_bus", "EventBusName"):
        return "eventbridge_publish"
    if _first(fields, "bucket", "s3.bucket", "s3_bucket") or S3_URI_RE.search(message):
        return "s3_write" if any(word in lower for word in ["write", "put", "outbound", "upload"]) else "s3_read"
    if _first(
        fields,
        "route",
        "path",
        "uri",
        "http.route",
        "http.url",
        "request.uri",
        "request.path",
        "context.http.route",
        "context.url.path",
        "context.http.target",
    ) or ROUTE_RE.search(message):
        return "http_api"
    if any(token in lower for token in ["exception", "error", "failed"]):
        return "error_path"
    if any(token in lower for token in ["retry", "dlq"]):
        return "dlq_path" if "dlq" in lower else "retry_path"
    if "requestid" in lower or "lambda" in lower:
        return "lambda_invoke"
    return "external_call" if "http" in lower else "http_api"


def normalize_record(record: dict[str, Any] | str, source_backend: str, environment: str = "prod") -> RuntimeObservation:
    if isinstance(record, str):
        message = record
        fields = parse_key_values(message)
        raw: dict[str, Any] = {"message": message, **fields}
    else:
        raw = dict(record)
        message = str(raw.get("message") or raw.get("@message") or json.dumps(raw, sort_keys=True))
        # If @message is a JSON string, parse it and merge into fields
        msg_content = raw.get("message") or raw.get("@message") or ""
        if isinstance(msg_content, str) and msg_content.strip().startswith("{"):
            try:
                parsed_json = json.loads(msg_content)
                if isinstance(parsed_json, dict):
                    raw.update(parsed_json)
            except (json.JSONDecodeError, ValueError):
                pass
        fields = {**parse_key_values(message), **raw}

    s3_match = S3_URI_RE.search(message)
    lambda_start = LAMBDA_START_RE.search(message)
    lambda_end = LAMBDA_END_RE.search(message)
    lambda_report = LAMBDA_REPORT_RE.search(message)
    event_type = str(_first(fields, "eventType", "event.type") or "")

    route, method = _extract_route(message, fields)
    topic = _first(fields, "topic", "kafka.topic", "kafka_topic")
    queue = canonicalize_sqs_queue(_first(fields, "queue", "sqs.queue", "sqs_queue"))
    bucket = _first(fields, "bucket", "s3.bucket", "s3_bucket")
    key_pattern = _first(fields, "key", "s3.key", "s3_key", "s3_key_pattern")
    if s3_match:
        bucket = bucket or s3_match.group("bucket")
        key_pattern = key_pattern or s3_match.group("key")

    request_id = _first(fields, "requestId", "context.requestId", "request.id", "context.request.id", "request_id")
    if lambda_start:
        request_id = request_id or lambda_start.group("request_id")
    if lambda_end:
        request_id = request_id or lambda_end.group("request_id")
    if lambda_report:
        request_id = request_id or lambda_report.group("request_id")

    operation_type = str(_first(fields, "operation_type")) if _first(fields, "operation_type") else _operation_from_fields(fields, message)
    service_name = str(
        _first(
            fields,
            "service_name",
            "service.name",
            "context.service.name",
            "serviceName",
            "context.serviceName",
            "appName",
            "application.name",
            "entity.name",
            "entityName",
            "service",
            "app",
            "application",
        )
        or _extract_service(message)
    )
    service_type = "lambda" if request_id and source_backend == "cloudwatch" else (
        "spring_boot" if service_name.endswith("-service") or (source_backend == "newrelic" and event_type.lower() == "transaction") else "unknown"
    )
    status = _coerce_int(
        _first(
            fields,
            "http_status",
            "http.statusCode",
            "http.status",
            "http.status_code",
            "httpResponseCode",
            "response.status",
            "response.statusCode",
            "context.http.status_code",
            "context.http.response.status_code",
            "context.httpStatusCode",
            "context.httpResponseStatusCode",
            "status",
            "statusCode",
        )
    )
    duration_key = _first(
        fields,
        "duration_ms",
        "durationMs",
        "duration.ms",
        "context.event.duration_ms",
        "context.eventDurationMs",
        "duration",
        "webDuration",
        "totalTime",
    )
    duration = _coerce_float(duration_key)
    if source_backend == "newrelic" and event_type.lower() == "transaction" and duration is not None:
        if not any(key in fields for key in ["duration_ms", "durationMs", "duration.ms", "context.event.duration_ms", "context.eventDurationMs"]):
            duration *= 1000
    if lambda_report:
        duration = _coerce_float(lambda_report.group("duration"))

    observation_data = {
        "source_backend": source_backend,
        "timestamp": str(_first(fields, "timestamp", "@timestamp", "time", "beginTime") or now_iso()),
        "environment": str(_first(fields, "deployment.environment", "context.deployment.environment", "context.deploymentEnvironment", "environment", "env") or environment),
        "service_name": service_name,
        "service_type": service_type,
        "operation_type": operation_type,
        "operation_name": str(_first(fields, "operation", "operation.name", "name", "transaction.name", "request.uri") or operation_type),
        "route": route,
        "http_method": method,
        "http_status": status,
        "kafka_topic": str(topic) if topic else None,
        "sqs_queue": str(queue) if queue else None,
        "sns_topic": str(_first(fields, "snsTopic", "sns.topic", "sns_topic")) if _first(fields, "snsTopic", "sns.topic", "sns_topic") else None,
        "eventbridge_bus": str(_first(fields, "eventBus", "eventbridge.bus", "eventbridge_bus", "EventBusName")) if _first(fields, "eventBus", "eventbridge.bus", "eventbridge_bus", "EventBusName") else None,
        "eventbridge_detail_type": str(_first(fields, "detailType", "eventbridge.detail_type", "DetailType")) if _first(fields, "detailType", "eventbridge.detail_type", "DetailType") else None,
        "s3_bucket": str(bucket) if bucket else None,
        "s3_key_pattern": str(key_pattern) if key_pattern else None,
        "lambda_function": str(_first(fields, "lambda", "function", "functionName")) if _first(fields, "lambda", "function", "functionName") else None,
        "external_system": str(_first(fields, "external", "external_system")) if _first(fields, "external", "external_system") else None,
        "trace_id": str(_first(fields, "trace_id", "trace.id", "context.trace.id", "traceId", "context.traceId")) if _first(fields, "trace_id", "trace.id", "context.trace.id", "traceId", "context.traceId") else None,
        "span_id": str(_first(fields, "span.id", "context.span.id", "spanId", "context.spanId", "span_id")) if _first(fields, "span.id", "context.span.id", "spanId", "context.spanId", "span_id") else None,
        "correlation_id": str(_first(fields, "correlation.id", "context.correlation.id", "correlationId", "context.correlationId", "correlation_id")) if _first(fields, "correlation.id", "context.correlation.id", "correlationId", "context.correlationId", "correlation_id") else None,
        "request_id": str(request_id) if request_id else None,
        "message_id": str(_first(fields, "message.id", "messageId", "message_id")) if _first(fields, "message.id", "messageId", "message_id") else None,
        "payload_shape_hash": payload_shape_hash(raw) if isinstance(raw, dict) else None,
        "error_type": str(_first(fields, "error_type", "error.type", "errorType")) if _first(fields, "error_type", "error.type", "errorType") else ("error" if "error" in message.lower() else None),
        "error_message": str(_first(fields, "error_message", "error.message", "errorMessage")) if _first(fields, "error_message", "error.message", "errorMessage") else None,
        "duration_ms": duration,
        "retry_count": _coerce_int(_first(fields, "retry", "retryCount", "retry_count")),
        "dlq_detected": "dlq" in message.lower(),
        "raw_log_reference": stable_fingerprint(raw, prefix="raw"),
        "confidence": 0.9 if isinstance(record, dict) and (topic or route or queue or bucket or event_type.lower() == "transaction") else 0.65,
        "redaction_status": "unknown",
    }
    observation_data["id"] = stable_fingerprint(observation_data, prefix="obs")
    return RuntimeObservation(**observation_data)


def normalize_records(records: list[dict[str, Any] | str], source_backend: str, environment: str = "prod") -> list[RuntimeObservation]:
    return [normalize_record(record, source_backend=source_backend, environment=environment) for record in records]


def normalize_cloudwatch_text(text: str, environment: str = "prod") -> list[RuntimeObservation]:
    observations: list[RuntimeObservation] = []
    current_request: str | None = None
    current_function = "lambda-function"
    for line in text.splitlines():
        if not line.strip():
            continue
        start = LAMBDA_START_RE.search(line)
        if start:
            current_request = start.group("request_id")
        record = normalize_record(line, source_backend="cloudwatch", environment=environment)
        if current_request and not record.request_id:
            record.request_id = current_request
        if record.service_name == "unknown-service":
            record.service_name = current_function
        if record.source_backend == "cloudwatch":
            record.service_type = "lambda"
        record.id = stable_fingerprint(record.model_dump(exclude_none=True), prefix="obs")
        observations.append(record)
    return observations
