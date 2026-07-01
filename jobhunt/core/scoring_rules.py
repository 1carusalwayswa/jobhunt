from __future__ import annotations

import json

from jobhunt.db.engine import Database

BUILTIN_RULES = [
    {
        "type": "gate", "name": "lang_gate",
        "description": "Exclude jobs with JD written entirely in Swedish",
        "config": json.dumps({"field": "jd_text", "op": "is_swedish", "value": ""}),
        "sort_order": 1,
    },
    {
        "type": "gate", "name": "staffing_gate",
        "description": "Exclude staffing/recruitment agency postings",
        "config": json.dumps({"field": "company", "op": "contains", "value": "Randstad"}),
        "sort_order": 2,
    },
    {
        "type": "gate", "name": "swedish_hard_requirement",
        "description": "Exclude jobs requiring fluent Swedish as a hard requirement",
        "config": json.dumps({"field": "jd_text", "op": "swedish_hard_required", "value": ""}),
        "sort_order": 3,
    },
    {
        "type": "gate", "name": "citizenship_gate",
        "description": "Exclude jobs requiring Swedish citizenship or security clearance",
        "config": json.dumps({"field": "jd_text", "op": "citizenship_gate", "value": ""}),
        "sort_order": 4,
    },
    {
        "type": "gate", "name": "occupation_gate",
        "description": "Exclude jobs in blacklisted occupation groups",
        "config": json.dumps({"field": "occupation_group", "op": "occupation_gate", "value": ""}),
        "sort_order": 5,
    },
    {
        "type": "gate", "name": "profile_gap_gate",
        "description": "Cap score for jobs requiring tool stacks not in candidate profile",
        "config": json.dumps({"field": "jd_text", "op": "profile_gap_gate", "value": ""}),
        "sort_order": 6,
    },
    {
        "type": "cap", "name": "senior_exp_cap",
        "description": "Cap score at 50 for senior/lead roles if candidate has <5 years experience",
        "config": json.dumps({"condition_prompt": "The role requires senior/lead experience but the candidate has less than 5 years", "max_score": 50}),
        "sort_order": 10,
    },
    {
        "type": "tier", "name": "core_stack_boost",
        "description": "Boost score for roles heavily matching core tech stack",
        "config": json.dumps({"condition_prompt": "The role's primary tech stack strongly matches the candidate's core skills", "boost": 10}),
        "sort_order": 20,
    },
]


class ScoringRulesService:
    def __init__(self, db: Database):
        self._db = db

    def seed_builtins(self) -> None:
        for rule in BUILTIN_RULES:
            existing = self._db.fetch_one(
                "SELECT id FROM scoring_rules WHERE name = ?", (rule["name"],)
            )
            if not existing:
                self._db.execute(
                    "INSERT INTO scoring_rules (type, name, description, config, is_builtin, sort_order) VALUES (?, ?, ?, ?, 1, ?)",
                    (rule["type"], rule["name"], rule.get("description", ""),
                     rule["config"], rule.get("sort_order", 0)),
                )

    def list_rules(self, rule_type: str | None = None) -> list[dict]:
        if rule_type:
            return self._db.fetch_all(
                "SELECT * FROM scoring_rules WHERE type = ? ORDER BY sort_order",
                (rule_type,),
            )
        return self._db.fetch_all("SELECT * FROM scoring_rules ORDER BY sort_order")

    def get_rule(self, rule_id: int) -> dict | None:
        return self._db.fetch_one("SELECT * FROM scoring_rules WHERE id = ?", (rule_id,))

    def create_rule(self, data: dict) -> dict:
        cur = self._db.execute(
            "INSERT INTO scoring_rules (type, name, description, config, is_builtin, sort_order) VALUES (?, ?, ?, ?, 0, ?)",
            (data["type"], data["name"], data.get("description", ""),
             data.get("config", "{}"), data.get("sort_order", 99)),
        )
        return self.get_rule(cur.lastrowid)

    def update_rule(self, rule_id: int, data: dict) -> dict | None:
        sets = []
        params = []
        for key in ("name", "description", "config", "sort_order"):
            if key in data:
                sets.append(f"{key} = ?")
                params.append(data[key])
        if not sets:
            return self.get_rule(rule_id)
        params.append(rule_id)
        self._db.execute(
            f"UPDATE scoring_rules SET {', '.join(sets)} WHERE id = ?", tuple(params),
        )
        return self.get_rule(rule_id)

    def toggle_rule(self, rule_id: int, enabled: bool) -> None:
        self._db.execute(
            "UPDATE scoring_rules SET enabled = ? WHERE id = ?",
            (1 if enabled else 0, rule_id),
        )

    def delete_rule(self, rule_id: int) -> None:
        rule = self.get_rule(rule_id)
        if rule and rule["is_builtin"]:
            raise ValueError("Cannot delete builtin rule — disable it instead")
        self._db.execute("DELETE FROM scoring_rules WHERE id = ?", (rule_id,))
