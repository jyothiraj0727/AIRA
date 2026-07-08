from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


DEFAULT_RULES = [
    {"name": "email", "regex": r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"},
    {"name": "phone", "regex": r"\+?[0-9][0-9\s\-()]{7,}"},
    {"name": "credit_card_like", "regex": r"\b(?:\d[ -]*?){13,16}\b"},
    {"name": "bearer_token", "regex": r"Bearer\s+[A-Za-z0-9._\-]+"},
]


@dataclass
class RedactionResult:
    value: Any
    matched_rules: list[str]

    @property
    def status(self) -> str:
        return "redacted" if self.matched_rules else "not_required"


class Redactor:
    def __init__(self, rules: list[dict[str, str]] | None = None, replacement: str = "[REDACTED]"):
        self.rules = rules or DEFAULT_RULES
        self.replacement = replacement
        self._compiled = [(rule["name"], re.compile(rule["regex"])) for rule in self.rules]

    def redact(self, value: Any) -> RedactionResult:
        matched: list[str] = []

        def apply(item: Any) -> Any:
            if isinstance(item, str):
                redacted = item
                for name, pattern in self._compiled:
                    redacted, count = pattern.subn(self.replacement, redacted)
                    if count:
                        matched.append(name)
                return redacted
            if isinstance(item, list):
                return [apply(child) for child in item]
            if isinstance(item, dict):
                return {key: apply(child) for key, child in item.items()}
            return item

        return RedactionResult(apply(value), sorted(set(matched)))
