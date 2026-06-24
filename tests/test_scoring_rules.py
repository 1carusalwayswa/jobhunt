import json
import pytest
from jobhunt.core.scoring_rules import ScoringRulesService


@pytest.fixture
def rules_svc(db):
    return ScoringRulesService(db)


def test_seed_builtins(rules_svc):
    rules_svc.seed_builtins()
    rules = rules_svc.list_rules()
    assert len(rules) >= 3
    gate_rules = [r for r in rules if r["type"] == "gate"]
    cap_rules = [r for r in rules if r["type"] == "cap"]
    assert len(gate_rules) >= 1
    assert len(cap_rules) >= 1
    assert all(r["is_builtin"] == 1 for r in rules)


def test_seed_idempotent(rules_svc):
    rules_svc.seed_builtins()
    rules_svc.seed_builtins()
    rules = rules_svc.list_rules()
    names = [r["name"] for r in rules]
    assert len(names) == len(set(names))


def test_create_custom_rule(rules_svc):
    rule = rules_svc.create_rule({
        "type": "gate",
        "name": "exclude_remote",
        "description": "Exclude remote-only positions",
        "config": json.dumps({"field": "title", "op": "contains", "value": "Remote"}),
    })
    assert rule["id"] is not None
    assert rule["is_builtin"] == 0
    assert rule["enabled"] == 1


def test_toggle_rule(rules_svc):
    rule = rules_svc.create_rule({
        "type": "gate", "name": "test_toggle",
        "config": json.dumps({"field": "title", "op": "contains", "value": "x"}),
    })
    rules_svc.toggle_rule(rule["id"], False)
    updated = rules_svc.get_rule(rule["id"])
    assert updated["enabled"] == 0


def test_delete_custom_rule(rules_svc):
    rule = rules_svc.create_rule({
        "type": "gate", "name": "to_delete",
        "config": json.dumps({"field": "title", "op": "contains", "value": "x"}),
    })
    rules_svc.delete_rule(rule["id"])
    assert rules_svc.get_rule(rule["id"]) is None


def test_cannot_delete_builtin(rules_svc):
    rules_svc.seed_builtins()
    builtins = [r for r in rules_svc.list_rules() if r["is_builtin"] == 1]
    with pytest.raises(ValueError, match="builtin"):
        rules_svc.delete_rule(builtins[0]["id"])


def test_list_by_type(rules_svc):
    rules_svc.seed_builtins()
    gates = rules_svc.list_rules(rule_type="gate")
    assert all(r["type"] == "gate" for r in gates)
