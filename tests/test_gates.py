import pytest
from jobhunt.core.gates import evaluate_gates


def _job(jd_text: str, company: str = "TechCo", title: str = "Developer") -> dict:
    return {"title": title, "company": company, "jd_text": jd_text, "location": "Stockholm"}


def test_passes_when_no_gates():
    result = evaluate_gates(_job("Looking for a Python developer"), [])
    assert result["passed"] is True
    assert result["gated_by"] is None


def test_swedish_language_gate():
    rule = {"id": 1, "type": "gate", "name": "lang_gate", "enabled": 1,
            "config": '{"field": "jd_text", "op": "is_swedish", "value": ""}'}
    swedish_jd = "Vi söker en erfaren utvecklare med kunskap inom Python och JavaScript. Du kommer att arbeta i ett agilt team."
    result = evaluate_gates(_job(swedish_jd), [rule])
    assert result["passed"] is False
    assert result["gated_by"] == "lang_gate"


def test_swedish_gate_passes_english():
    rule = {"id": 1, "type": "gate", "name": "lang_gate", "enabled": 1,
            "config": '{"field": "jd_text", "op": "is_swedish", "value": ""}'}
    result = evaluate_gates(_job("We are looking for a Python developer"), [rule])
    assert result["passed"] is True


def test_contains_gate():
    rule = {"id": 2, "type": "gate", "name": "exclude_staffing", "enabled": 1,
            "config": '{"field": "company", "op": "contains", "value": "Randstad"}'}
    result = evaluate_gates(_job("desc", company="Randstad AB"), [rule])
    assert result["passed"] is False
    assert result["gated_by"] == "exclude_staffing"


def test_contains_gate_passes():
    rule = {"id": 2, "type": "gate", "name": "exclude_staffing", "enabled": 1,
            "config": '{"field": "company", "op": "contains", "value": "Randstad"}'}
    result = evaluate_gates(_job("desc", company="Spotify"), [rule])
    assert result["passed"] is True


def test_multiple_gates_first_fail_wins():
    rules = [
        {"id": 1, "type": "gate", "name": "gate_a", "enabled": 1,
         "config": '{"field": "company", "op": "contains", "value": "Randstad"}'},
        {"id": 2, "type": "gate", "name": "gate_b", "enabled": 1,
         "config": '{"field": "jd_text", "op": "contains", "value": "secret"}'},
    ]
    result = evaluate_gates(_job("top secret project", company="Randstad"), rules)
    assert result["passed"] is False
    assert result["gated_by"] == "gate_a"


def test_disabled_gate_skipped():
    rule = {"id": 1, "type": "gate", "name": "lang_gate", "enabled": 0,
            "config": '{"field": "jd_text", "op": "is_swedish", "value": ""}'}
    swedish_jd = "Vi söker en erfaren utvecklare med kunskap inom Python och JavaScript."
    result = evaluate_gates(_job(swedish_jd), [rule])
    assert result["passed"] is True
