from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from regression_agent.reports.markdown import write_markdown_report


def publish_github_result(report: dict[str, Any], out: str | Path = "regression-report.md") -> dict[str, Any]:
    markdown_path = write_markdown_report(report, out)
    token = os.environ.get("GITHUB_TOKEN")
    pr_context = os.environ.get("GITHUB_EVENT_NAME") == "pull_request"
    if not token or not pr_context:
        return {"posted": False, "reason": "missing GitHub token or PR context", "markdown_path": str(markdown_path)}
    return {"posted": False, "reason": "GitHub posting is optional in first delivery", "markdown_path": str(markdown_path)}
