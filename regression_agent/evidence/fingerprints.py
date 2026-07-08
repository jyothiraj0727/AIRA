from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def stable_fingerprint(value: Any, prefix: str = "fp") -> str:
    digest = hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()[:24]
    return f"{prefix}-{digest}"


def payload_shape(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: payload_shape(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return [payload_shape(value[0])] if value else []
    if value is None:
        return "null"
    return type(value).__name__


def payload_shape_hash(value: Any) -> str:
    return stable_fingerprint(payload_shape(value), prefix="shape")
