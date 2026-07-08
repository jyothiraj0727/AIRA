from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any


ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def expand_env(value: Any) -> Any:
    if isinstance(value, str):
        return ENV_PATTERN.sub(lambda match: os.environ.get(match.group(1), ""), value)
    if isinstance(value, list):
        return [expand_env(item) for item in value]
    if isinstance(value, dict):
        return {key: expand_env(item) for key, item in value.items()}
    return value


def _parse_scalar(value: str) -> Any:
    value = value.strip()
    if value in {"true", "false"}:
        return value == "true"
    if value in {"null", "~"}:
        return None
    if (value.startswith('"') and value.endswith('"')) or (value.startswith("'") and value.endswith("'")):
        return value[1:-1]
    try:
        return int(value)
    except ValueError:
        return value


def _parse_simple_yaml(text: str) -> dict[str, Any]:
    root: dict[str, Any] = {}
    stack: list[tuple[int, Any]] = [(-1, root)]

    for raw_line in text.splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        line = raw_line.strip()
        while stack and indent <= stack[-1][0]:
            stack.pop()

        parent = stack[-1][1]
        if line.startswith("- "):
            item_value = _parse_scalar(line[2:])
            if not isinstance(parent, list):
                continue
            parent.append(item_value)
            continue

        if ":" not in line:
            continue
        key, raw_value = line.split(":", 1)
        key = key.strip()
        raw_value = raw_value.strip()

        if raw_value:
            parent[key] = _parse_scalar(raw_value)
            continue

        next_container: Any = {}
        parent[key] = next_container
        stack.append((indent, next_container))

    # Second pass for the common "key:\n  - value" shape.
    lines = text.splitlines()
    for index, raw_line in enumerate(lines[:-1]):
        if raw_line.strip().endswith(":"):
            key = raw_line.strip()[:-1]
            next_line = lines[index + 1]
            if next_line.strip().startswith("- "):
                target = root
                path = []
                indent = len(raw_line) - len(raw_line.lstrip(" "))
                for previous in reversed(lines[: index + 1]):
                    previous_indent = len(previous) - len(previous.lstrip(" "))
                    if previous_indent < indent and previous.strip().endswith(":"):
                        path.insert(0, previous.strip()[:-1])
                        indent = previous_indent
                for part in path:
                    target = target.get(part, {})
                target[key] = []
    return root


def load_config(path: str | Path, default: dict[str, Any] | None = None) -> dict[str, Any]:
    path = Path(path)
    if not path.exists():
        return default or {}
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        return expand_env(json.loads(text))
    try:
        import yaml  # type: ignore

        return expand_env(yaml.safe_load(text) or {})
    except ModuleNotFoundError:
        return expand_env(_parse_simple_yaml(text))


def load_first_existing(paths: list[str | Path], default: dict[str, Any] | None = None) -> dict[str, Any]:
    for path in paths:
        if Path(path).exists():
            return load_config(path, default=default)
    return default or {}
