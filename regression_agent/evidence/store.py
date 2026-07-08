from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import Any, Iterable


STATE_DIRS = [
    "config",
    "checkpoints/newrelic",
    "checkpoints/cloudwatch",
    "evidence-index/runtime",
    "evidence-index/source",
    "evidence-index/normalized",
    "catalog/services",
    "catalog/events",
    "catalog/dependencies",
    "catalog/journeys",
    "graph",
    "indexes",
    "tests/generated",
    "tests/manifests",
    "baselines/accepted",
    "baselines/proposed",
    "baselines/deprecated",
    "baselines/rejected",
    "change-intent",
    "drift/open",
    "drift/resolved",
    "reports/pr",
    "reports/release",
    "reports/drift",
    "reports/ondemand",
    "reports/local",
]


class StateStore:
    def __init__(self, root: str | Path = ".regression-intel"):
        self.root = Path(root)

    def ensure(self) -> None:
        for directory in STATE_DIRS:
            (self.root / directory).mkdir(parents=True, exist_ok=True)

    def reset_bootstrap_outputs(self) -> None:
        for directory in [
            "evidence-index/runtime",
            "evidence-index/source",
            "evidence-index/normalized",
            "catalog/services",
            "catalog/events",
            "catalog/dependencies",
            "catalog/journeys",
            "graph",
            "indexes",
            "baselines/accepted",
        ]:
            path = self.root / directory
            if path.exists():
                shutil.rmtree(path)
        self.ensure()

    def path(self, relative: str | Path) -> Path:
        return self.root / relative

    def write_json(self, relative: str | Path, data: Any) -> Path:
        path = self.path(relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        if hasattr(data, "model_dump"):
            data = data.model_dump(exclude_none=True)
        path.write_text(json.dumps(data, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
        return path

    def read_json(self, relative: str | Path, default: Any = None) -> Any:
        path = self.path(relative)
        if not path.exists():
            return default
        return json.loads(path.read_text(encoding="utf-8"))

    def append_jsonl(self, relative: str | Path, records: Iterable[Any]) -> Path:
        path = self.path(relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            for record in records:
                if hasattr(record, "model_dump"):
                    record = record.model_dump(exclude_none=True)
                handle.write(json.dumps(record, sort_keys=True, default=str) + "\n")
        return path

    def write_jsonl(self, relative: str | Path, records: Iterable[Any]) -> Path:
        path = self.path(relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as handle:
            for record in records:
                if hasattr(record, "model_dump"):
                    record = record.model_dump(exclude_none=True)
                handle.write(json.dumps(record, sort_keys=True, default=str) + "\n")
        return path

    def read_jsonl(self, relative: str | Path) -> list[dict[str, Any]]:
        path = self.path(relative)
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def list_json(self, relative: str | Path) -> list[dict[str, Any]]:
        base = self.path(relative)
        if not base.exists():
            return []
        return [json.loads(path.read_text(encoding="utf-8")) for path in sorted(base.glob("*.json"))]

    def read_checkpoint(self, source: str, name: str = "default") -> dict[str, Any]:
        return self.read_json(Path("checkpoints") / source / f"{name}.json", default={}) or {}

    def write_checkpoint(self, source: str, name: str, data: dict[str, Any]) -> Path:
        return self.write_json(Path("checkpoints") / source / f"{name}.json", data)


def default_state_root() -> Path:
    configured = os.environ.get("REGRESSION_AGENT_STATE_ROOT")
    if configured:
        return Path(configured).expanduser()
    return Path(__file__).resolve().parents[2] / ".regression-agent-state"


def repo_state_name(repo: str | Path) -> str:
    repo_path = Path(repo).expanduser()
    resolved = repo_path.resolve() if repo_path.exists() else repo_path.absolute()
    digest = hashlib.sha1(str(resolved).encode("utf-8")).hexdigest()[:8]
    return f"{repo_path.name or 'repo'}-{digest}"


def state_for_repo(repo: str | Path, state_path: str | Path | None = None) -> StateStore:
    if state_path is not None:
        path = Path(state_path).expanduser()
        if path.is_absolute():
            return StateStore(path)
        return StateStore(default_state_root() / repo_state_name(repo) / path)
    return StateStore(default_state_root() / repo_state_name(repo))
