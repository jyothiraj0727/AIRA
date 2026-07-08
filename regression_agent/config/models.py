from __future__ import annotations

from typing import Any

from regression_agent.compat import BaseModel, Field


class PlatformConfig(BaseModel):
    state_path: str = ".regression-intel"
    github: dict[str, Any] = Field(default_factory=dict)
    runtime_sources: dict[str, Any] = Field(default_factory=dict)
    source: dict[str, Any] = Field(default_factory=dict)
    first_delivery_scope: dict[str, Any] = Field(default_factory=dict)


class GatePolicy(BaseModel):
    pr: dict[str, Any] = Field(default_factory=dict)
    release: dict[str, Any] = Field(default_factory=dict)
    drift: dict[str, Any] = Field(default_factory=dict)


class DeltaScanPolicy(BaseModel):
    default_mode: str = "delta_only"
    bootstrap: dict[str, Any] = Field(default_factory=dict)
    scheduled_delta: dict[str, Any] = Field(default_factory=dict)
    pr: dict[str, Any] = Field(default_factory=dict)
    local_diff: dict[str, Any] = Field(default_factory=dict)
    release: dict[str, Any] = Field(default_factory=dict)
