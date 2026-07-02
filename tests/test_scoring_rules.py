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


def test_seed_merges_marker_config(db):
    import json
    from jobhunt.core.scoring_rules import ScoringRulesService
    from jobhunt.core.gates import SWEDISH_MARKERS, SWEDISH_THRESHOLD

    svc = ScoringRulesService(db)
    svc.seed_builtins()
    lang = db.fetch_one("SELECT * FROM scoring_rules WHERE name = 'lang_gate'")
    config = json.loads(lang["config"])
    assert config["markers"] == SWEDISH_MARKERS
    assert config["threshold"] == SWEDISH_THRESHOLD
    hard = db.fetch_one("SELECT * FROM scoring_rules WHERE name = 'swedish_hard_requirement'")
    assert json.loads(hard["config"])["patterns"]


def test_seed_merge_preserves_user_edits(db):
    import json
    from jobhunt.core.scoring_rules import ScoringRulesService

    svc = ScoringRulesService(db)
    svc.seed_builtins()
    lang = db.fetch_one("SELECT * FROM scoring_rules WHERE name = 'lang_gate'")
    config = json.loads(lang["config"])
    config["threshold"] = 99  # user edit
    svc.update_rule(lang["id"], {"config": json.dumps(config)})
    svc.seed_builtins()
    after = json.loads(db.fetch_one(
        "SELECT config FROM scoring_rules WHERE name = 'lang_gate'")["config"])
    assert after["threshold"] == 99


def test_seed_corrects_default_staffing_op(db):
    import json
    from jobhunt.core.scoring_rules import ScoringRulesService

    # simulate legacy seed row
    db.execute(
        "INSERT INTO scoring_rules (type, name, description, config, is_builtin, sort_order) "
        "VALUES ('gate', 'staffing_gate', '', ?, 1, 2)",
        (json.dumps({"field": "company", "op": "contains", "value": "Randstad"}),),
    )
    ScoringRulesService(db).seed_builtins()
    config = json.loads(db.fetch_one(
        "SELECT config FROM scoring_rules WHERE name = 'staffing_gate'")["config"])
    assert config["op"] == "staffing_gate"


def test_seed_canonicalizes_gate_order(db):
    from jobhunt.core.scoring_rules import ScoringRulesService, CANONICAL_GATE_ORDER

    svc = ScoringRulesService(db)
    svc.seed_builtins()
    rules = svc.list_rules(rule_type="gate")
    names_in_order = [r["name"] for r in rules]
    assert names_in_order == CANONICAL_GATE_ORDER


def test_seed_does_not_correct_user_edited_staffing_op(db):
    db.execute(
        "INSERT INTO scoring_rules (type, name, description, config, is_builtin, sort_order) "
        "VALUES ('gate', 'staffing_gate', '', ?, 1, 2)",
        (json.dumps({"field": "company", "op": "contains", "value": "MyOwnStaffingCorp"}),),
    )
    ScoringRulesService(db).seed_builtins()
    config = json.loads(db.fetch_one(
        "SELECT config FROM scoring_rules WHERE name = 'staffing_gate'")["config"])
    assert config["op"] == "contains"
    assert config["value"] == "MyOwnStaffingCorp"


def test_seed_merge_preserves_unknown_user_keys(db):
    svc = ScoringRulesService(db)
    svc.seed_builtins()
    row = db.fetch_one("SELECT id, config FROM scoring_rules WHERE name = 'lang_gate'")
    config = json.loads(row["config"])
    config["note"] = "my custom note"
    svc.update_rule(row["id"], {"config": json.dumps(config)})
    svc.seed_builtins()
    after = json.loads(db.fetch_one(
        "SELECT config FROM scoring_rules WHERE name = 'lang_gate'")["config"])
    assert after["note"] == "my custom note"
