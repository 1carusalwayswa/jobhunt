import json as _json

import pytest
from jobhunt.core.gates import (
    classify_citizenship,
    classify_occupation_group,
    classify_staffing,
    evaluate_gates,
    is_swedish_hard_required,
    run_deterministic_gates,
)
from jobhunt.core.scoring_rules import BUILTIN_RULES


def _job(jd_text: str, company: str = "TechCo", title: str = "Developer", **kwargs) -> dict:
    result = {"title": title, "company": company, "jd_text": jd_text, "location": "Stockholm"}
    result.update(kwargs)
    return result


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


# --- Swedish hard requirement (phrase-based) ---

def test_swedish_hard_required_fluent():
    hit, frag = is_swedish_hard_required("Vi kräver flytande svenska i tal och skrift.")
    assert hit is True
    assert "flytande" in frag or "svenska" in frag


def test_swedish_hard_required_english():
    hit, _ = is_swedish_hard_required("Fluent in Swedish is required for this role.")
    assert hit is True


def test_swedish_hard_required_merit_exempt():
    text = "Meriterande\n- Flytande svenska"
    hit, _ = is_swedish_hard_required(text)
    assert hit is False


def test_swedish_hard_required_nice_to_have_exempt():
    text = "Flytande svenska är ett plus"
    hit, _ = is_swedish_hard_required(text)
    assert hit is False


def test_swedish_hard_required_no_match():
    hit, _ = is_swedish_hard_required("We are looking for a Python developer.")
    assert hit is False


# --- Citizenship gate ---

def test_citizenship_restricted_employer():
    hit, frag = classify_citizenship("Saab AB", "We build aircraft")
    assert hit is True
    assert "restricted employer" in frag


def test_citizenship_signal_word():
    hit, frag = classify_citizenship("TechCo", "Krav: svenskt medborgarskap krävs.")
    assert hit is True
    assert "security clearance" in frag or "medborgar" in frag


def test_citizenship_signal_in_merit_exempt():
    text = "Meriterande\n- Swedish citizenship is a plus"
    hit, _ = classify_citizenship("TechCo", text)
    assert hit is False


def test_citizenship_clean():
    hit, _ = classify_citizenship("Spotify", "We love Python and music.")
    assert hit is False


# --- Staffing gate ---

def test_staffing_gate_match():
    hit, matched = classify_staffing("Randstad AB")
    assert hit is True
    assert "randstad" in matched.lower()


def test_staffing_gate_clean():
    hit, _ = classify_staffing("Spotify AB")
    assert hit is False


def test_staffing_gate_manpower():
    hit, _ = classify_staffing("Manpower Group")
    assert hit is True


# --- Occupation group gate ---

def test_occupation_group_gate_match():
    hit, matched = classify_occupation_group("Supporttekniker, IT")
    assert hit is True


def test_occupation_group_gate_clean():
    hit, _ = classify_occupation_group("Systemutvecklare och programmerare")
    assert hit is False


# --- run_deterministic_gates ---

def test_deterministic_gates_swedish_hard():
    job = _job("Krav: flytande svenska i tal och skrift")
    result = run_deterministic_gates(job, _gate_rules())
    assert result is not None
    assert result["gated_by"] == "swedish_hard_requirement"
    assert result["score"] == 8


def test_deterministic_gates_citizenship():
    job = _job("Build things", company="Försvarsmakten")
    result = run_deterministic_gates(job, _gate_rules())
    assert result is not None
    assert result["gated_by"] == "citizenship_gate"


def test_deterministic_gates_staffing():
    job = _job("Build things", company="Randstad AB")
    result = run_deterministic_gates(job, _gate_rules())
    assert result is not None
    assert result["gated_by"] == "staffing_gate"
    assert result["score"] == 55


def test_deterministic_gates_occupation():
    job = _job("Build things", occupation_group="Supporttekniker, IT")
    result = run_deterministic_gates(job, _gate_rules())
    assert result is not None
    assert result["gated_by"] == "occupation_gate"


def test_deterministic_gates_pass():
    job = _job("We are looking for a Python developer")
    result = run_deterministic_gates(job, _gate_rules())
    assert result is None


def test_deterministic_gates_must_have_languages():
    job = _job("desc", must_have_languages='["Svenska"]')
    result = run_deterministic_gates(job, _gate_rules())
    assert result is not None
    assert result["gated_by"] == "swedish_hard_requirement"


def test_is_swedish_with_custom_markers():
    from jobhunt.core.gates import _is_swedish
    custom_markers = ["hej", "tack"]
    assert _is_swedish("hej tack hej tack hej", markers=custom_markers, threshold=3) is True
    assert _is_swedish("hello world", markers=custom_markers, threshold=3) is False


# --- DB-driven gate rules (quick path uses rules, not hardcoded builtins) ---

def _gate_rules(**overrides):
    """Builtin gate rules in DB row shape; overrides: name -> dict of row fields."""
    rows = []
    for r in BUILTIN_RULES:
        if r["type"] != "gate":
            continue
        row = {"name": r["name"], "type": "gate", "enabled": 1,
               "sort_order": r["sort_order"], "config": r["config"]}
        row.update(overrides.get(r["name"], {}))
        rows.append(row)
    return rows


def test_quick_path_respects_disabled_rule():
    from jobhunt.core.gates import run_deterministic_gates

    job = {"jd_text": "vi söker erfaren utvecklare med kunskap om ansökan krav "
                      "erfarenhet förmåga samarbete uppdrag", "company": "X"}
    assert run_deterministic_gates(job, _gate_rules())["gated_by"] == "lang_gate"
    assert run_deterministic_gates(
        job, _gate_rules(lang_gate={"enabled": 0})
    ) is None


def test_quick_path_respects_custom_threshold():
    from jobhunt.core.gates import run_deterministic_gates

    job = {"jd_text": "söker erfaren utvecklare", "company": "X"}
    rules = _gate_rules()
    # lower the threshold via config so 3 marker hits gate the job
    for r in rules:
        if r["name"] == "lang_gate":
            config = _json.loads(r["config"])
            config["threshold"] = 2
            r["config"] = _json.dumps(config)
    assert run_deterministic_gates(job, rules)["gated_by"] == "lang_gate"


def test_quick_path_staffing_uses_full_list():
    from jobhunt.core.gates import run_deterministic_gates

    job = {"jd_text": "great job", "company": "Academic Work Sweden AB"}
    result = run_deterministic_gates(job, _gate_rules())
    assert result["gated_by"] == "staffing_gate"


def test_quick_path_parity_with_evaluate_gates():
    from jobhunt.core.gates import evaluate_gates, run_deterministic_gates

    rules = _gate_rules()
    jobs = [
        {"jd_text": "requires fluent in swedish for daily work", "company": "Plain AB"},
        {"jd_text": "python developer wanted", "company": "Randstad"},
        {"jd_text": "säkerhetsprövning krävs", "company": "Plain AB"},
        {"jd_text": "python developer wanted", "company": "Nice Co"},
    ]
    for job in jobs:
        quick = run_deterministic_gates(job, rules)
        full = evaluate_gates(job, rules)
        if quick is None:
            assert full["passed"], f"parity broke for {job}"
        else:
            assert not full["passed"] and full["gated_by"] == quick["gated_by"], \
                f"parity broke for {job}: {quick} vs {full}"
