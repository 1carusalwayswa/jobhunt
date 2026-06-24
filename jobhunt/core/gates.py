from __future__ import annotations

import json
import re


SWEDISH_MARKERS = [
    "söker", "erfaren", "utvecklare", "kunskap", "arbeta", "företag",
    "ansökan", "tjänst", "ansvar", "krav", "erfarenhet", "förmåga",
    "samarbete", "uppdrag", "anställning", "önskar", "behöver",
    "välkommen", "kompetens", "verksamhet",
]

SWEDISH_THRESHOLD = 5


def _is_swedish(text: str) -> bool:
    lower = text.lower()
    hits = sum(1 for marker in SWEDISH_MARKERS if marker in lower)
    return hits >= SWEDISH_THRESHOLD


def _eval_condition(job: dict, field: str, op: str, value: str) -> bool:
    """Returns True if the condition MATCHES (= job should be GATED)."""
    text = str(job.get(field, ""))
    if op == "is_swedish":
        return _is_swedish(text)
    if op == "contains":
        return value.lower() in text.lower()
    if op == "not_contains":
        return value.lower() not in text.lower()
    if op == "equals":
        return text.lower() == value.lower()
    if op == "regex":
        return bool(re.search(value, text, re.IGNORECASE))
    return False


def evaluate_gates(job: dict, rules: list[dict]) -> dict:
    for rule in rules:
        if not rule.get("enabled", 1):
            continue
        config = rule.get("config", "{}")
        if isinstance(config, str):
            config = json.loads(config)
        field = config.get("field", "")
        op = config.get("op", "")
        value = config.get("value", "")
        if _eval_condition(job, field, op, value):
            return {"passed": False, "gated_by": rule["name"]}
    return {"passed": True, "gated_by": None}
