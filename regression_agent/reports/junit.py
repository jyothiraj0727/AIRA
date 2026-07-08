from __future__ import annotations

import html
from pathlib import Path
from typing import Any


def write_junit(results: dict[str, Any], out: str | Path = "junit.xml") -> Path:
    tests = results.get("tests", [])
    failures = sum(1 for test in tests if test.get("status") == "failed")
    skipped = sum(1 for test in tests if test.get("status") in {"skipped", "not_runnable", "generated_proposal"})
    lines = [f'<testsuite name="regression-agent" tests="{len(tests)}" failures="{failures}" skipped="{skipped}">']
    for test in tests:
        name = html.escape(test.get("test_id", "unknown"))
        classname = html.escape(test.get("test_type", "regression"))
        lines.append(f'  <testcase classname="{classname}" name="{name}">')
        if test.get("status") == "failed":
            message = html.escape(test.get("stderr") or test.get("reason") or "failed")
            lines.append(f'    <failure message="{message}">{message}</failure>')
        elif test.get("status") in {"skipped", "not_runnable", "generated_proposal"}:
            message = html.escape(test.get("reason") or test.get("status"))
            lines.append(f'    <skipped message="{message}" />')
        lines.append("  </testcase>")
    lines.append("</testsuite>")
    path = Path(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
