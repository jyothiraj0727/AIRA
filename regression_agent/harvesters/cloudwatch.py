from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from datetime import datetime, timezone
from typing import Any

from regression_agent.evidence.normalizer import normalize_records
from regression_agent.harvesters.base import Harvester
from regression_agent.harvesters.time_window import checkpoint_window, iso_z


DEFAULT_QUERY = """fields @timestamp, @message, @logStream, @log
| filter @message like /service|topic|queue|bucket|RequestId|ERROR|Exception|GET|POST|PUT|DELETE|PATCH/
| sort @timestamp asc
| limit 10000"""


class CloudWatchHarvester(Harvester):
    source_name = "cloudwatch"

    def validate_configuration(self) -> None:
        region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")
        raw_groups = os.environ.get("CLOUDWATCH_LOG_GROUPS")
        if not region or not raw_groups:
            raise RuntimeError("CloudWatch harvesting requires AWS_REGION or AWS_DEFAULT_REGION and CLOUDWATCH_LOG_GROUPS")
        groups = [group.strip() for group in raw_groups.split(",") if group.strip()]
        if not groups:
            raise RuntimeError("CLOUDWATCH_LOG_GROUPS must include at least one log group")
        try:
            import boto3  # type: ignore  # noqa: F401
        except ImportError:
            if not shutil.which("aws"):
                raise RuntimeError("CloudWatch harvesting requires boto3 or the AWS CLI")

    def _settings(self, checkpoint: dict[str, Any] | None) -> tuple[str, list[str], int, int, str]:
        self.validate_configuration()
        region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")
        raw_groups = os.environ.get("CLOUDWATCH_LOG_GROUPS")
        lookback = int(os.environ.get("CLOUDWATCH_LOOKBACK_MINUTES", "30"))
        start, end = checkpoint_window(checkpoint, lookback)
        query = os.environ.get("CLOUDWATCH_LOG_QUERY", DEFAULT_QUERY)
        groups = [group.strip() for group in raw_groups.split(",") if group.strip()]
        return str(region), groups, int(start.timestamp()), int(end.timestamp()), query

    def _record_from_fields(self, fields: list[dict[str, str]]) -> dict[str, Any]:
        record = {item.get("field", ""): item.get("value") for item in fields if item.get("field")}
        if "@message" in record and "message" not in record:
            record["message"] = record["@message"]
        if "@timestamp" in record and "timestamp" not in record:
            record["timestamp"] = record["@timestamp"]
        return record

    def _harvest_with_boto3(self, region: str, groups: list[str], start: int, end: int, query: str) -> list[dict[str, Any]] | None:
        try:
            import boto3  # type: ignore
        except ImportError:
            return None

        client = boto3.client("logs", region_name=region)
        response = client.start_query(logGroupNames=groups, startTime=start, endTime=end, queryString=query)
        query_id = response["queryId"]
        timeout_at = time.monotonic() + int(os.environ.get("CLOUDWATCH_QUERY_TIMEOUT_SECONDS", "120"))
        while time.monotonic() < timeout_at:
            result = client.get_query_results(queryId=query_id)
            status = result.get("status")
            if status == "Complete":
                return [self._record_from_fields(row) for row in result.get("results", [])]
            if status in {"Failed", "Cancelled", "Timeout", "Unknown"}:
                raise RuntimeError(f"CloudWatch Logs Insights query ended with status {status}")
            time.sleep(float(os.environ.get("CLOUDWATCH_QUERY_POLL_SECONDS", "2")))
        raise RuntimeError("CloudWatch Logs Insights query timed out")

    def _harvest_with_cli(self, region: str, groups: list[str], start: int, end: int, query: str) -> list[dict[str, Any]]:
        aws = shutil.which("aws")
        if not aws:
            raise RuntimeError("CloudWatch harvesting requires boto3 or the AWS CLI")

        start_command = [
            aws,
            "logs",
            "start-query",
            "--region",
            region,
            "--start-time",
            str(start),
            "--end-time",
            str(end),
            "--query-string",
            query,
            "--log-group-names",
            *groups,
        ]
        started = subprocess.run(start_command, text=True, capture_output=True)
        if started.returncode != 0:
            raise RuntimeError(f"CloudWatch start-query failed: {started.stderr.strip()}")
        query_id = json.loads(started.stdout)["queryId"]

        timeout_at = time.monotonic() + int(os.environ.get("CLOUDWATCH_QUERY_TIMEOUT_SECONDS", "120"))
        while time.monotonic() < timeout_at:
            poll = subprocess.run(
                [aws, "logs", "get-query-results", "--region", region, "--query-id", query_id],
                text=True,
                capture_output=True,
            )
            if poll.returncode != 0:
                raise RuntimeError(f"CloudWatch get-query-results failed: {poll.stderr.strip()}")
            result = json.loads(poll.stdout)
            status = result.get("status")
            if status == "Complete":
                return [self._record_from_fields(row) for row in result.get("results", [])]
            if status in {"Failed", "Cancelled", "Timeout", "Unknown"}:
                raise RuntimeError(f"CloudWatch Logs Insights query ended with status {status}")
            time.sleep(float(os.environ.get("CLOUDWATCH_QUERY_POLL_SECONDS", "2")))
        raise RuntimeError("CloudWatch Logs Insights query timed out")

    def harvest(self, *, environment: str, checkpoint: dict[str, Any] | None = None):
        region, groups, start, end, query = self._settings(checkpoint)
        records = self._harvest_with_boto3(region, groups, start, end, query)
        if records is None:
            records = self._harvest_with_cli(region, groups, start, end, query)
        for record in records:
            record.setdefault("environment", environment)
            record.setdefault("query.start", iso_z(datetime.fromtimestamp(start, timezone.utc)))
            record.setdefault("query.end", iso_z(datetime.fromtimestamp(end, timezone.utc)))
        return normalize_records(records, source_backend="cloudwatch", environment=environment)
