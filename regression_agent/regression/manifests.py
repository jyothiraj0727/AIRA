from __future__ import annotations

from regression_agent.compat import BaseModel, Field


class SelectedTest(BaseModel):
    test_id: str
    test_type: str
    tier: str
    runner: str
    command: str | None = None
    reason: str
    required: bool = True


class SelectedTests(BaseModel):
    run_id: str
    trigger: str
    tests: list[SelectedTest] = Field(default_factory=list)
