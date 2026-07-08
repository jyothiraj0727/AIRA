from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def parse_iso_time(value: str | None) -> datetime | None:
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def checkpoint_window(checkpoint: dict[str, Any] | None, lookback_minutes: int) -> tuple[datetime, datetime]:
    end = utc_now()
    start = parse_iso_time((checkpoint or {}).get("last_successful_end_time"))
    if start is None:
        start = end - timedelta(minutes=lookback_minutes)
    if start >= end:
        start = end - timedelta(minutes=lookback_minutes)
    return start, end


def iso_z(value: datetime) -> str:
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
