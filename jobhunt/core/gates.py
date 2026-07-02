from __future__ import annotations

import json
import re


# --- Swedish language detection (simple marker-count for is_swedish op) ---

SWEDISH_MARKERS = [
    "söker", "erfaren", "utvecklare", "kunskap", "arbeta", "företag",
    "ansökan", "tjänst", "ansvar", "krav", "erfarenhet", "förmåga",
    "samarbete", "uppdrag", "anställning", "önskar", "behöver",
    "välkommen", "kompetens", "verksamhet",
]

SWEDISH_THRESHOLD = 5


def _is_swedish(text: str, markers: list[str] | None = None, threshold: int | None = None) -> bool:
    m = markers or SWEDISH_MARKERS
    t = threshold if threshold is not None else SWEDISH_THRESHOLD
    lower = text.lower()
    hits = sum(lower.count(marker) for marker in m)
    return hits >= t


# --- Swedish language hard-requirement gate (phrase-based, from lang_gate.py) ---

_HARD_PATTERNS = [
    r"flytande\s+(i\s+|på\s+)?svenska",
    r"svenska\s+(flytande|i\s+tal\s+och\s+skrift|i\s+både\s+tal\s+och\s+skrift)",
    r"god\s+kommunikativ\s+förmåga\s+på\s+svenska",
    r"goda\s+kunskaper\s+i\s+svenska\s+(i\s+)?(tal\s+och\s+skrift|både)",
    r"\bsvenska\b[^.\n]{0,35}\btal\s+och\s+skrift\b",
    r"obehindrat\s+på\s+svenska",
    r"(fluent|fluency)\s+in\s+swedish",
    r"(professional|native|excellent)\s+(level\s+of\s+)?swedish",
    r"swedish[^.]{0,45}(in\s+speech\s+and\s+writing|verbally\s+and\s+in\s+writing|"
    r"in\s+writing\s+and\s+speech|spoken\s+and\s+written|both\s+spoken\s+and\s+written)",
    r"(speak|write|communicate)[^.]{0,30}fluently\s+in\s+swedish",
    r"\b(converse|communicate|conversational|proficiency)\s+(in\s+)?swedish\b",
    r"ability\s+to\s+converse[^.]{0,20}swedish",
]

_EXEMPT_NEAR = re.compile(
    r"meriterande|är\s+ett\s+plus|is\s+a\s+plus|önskvärt|fördel|nice\s+to\s+have|"
    r"collective\s+agreement|kollektivavtal|or\s+english|eller\s+engelska|swedish\s+(university|company|market)|"
    r"(additional\s+)?merits?\b",
    re.IGNORECASE,
)

_MERIT_LINE_START = re.compile(
    r"^\s*(?:meriterande|(?:additional\s+)?merits?|nice\s+to\s+have|"
    r"preferred\s+(?:qualif|skill)|desired\s+(?:qualif|skill)|"
    r"bonus\s+(?:if|qualif)|plus\s+if\s+you|önskvärd)",
    re.IGNORECASE,
)

_REQ_HEADER = re.compile(
    r"\b(krav|requirements?|qualifications?|your\s+background|what\s+we\s+(expect|need)|"
    r"vad\s+vi\s+söker|vi\s+söker\s+dig|befattningen\s+kräver|annat\b|"
    r"what\s+you\s+bring|who\s+you\s+are|övrigt|vi\s+erbjuder|what\s+we\s+offer|"
    r"ansökan|om\s+(tjänsten|rollen|uppdraget)|about\s+the\s+(role|position)|"
    r"uppdragsinformation|startdatum)\b",
    re.IGNORECASE,
)

_WINDOW = 60


def _is_in_merit_section(summary: str, pos: int) -> bool:
    window_start = max(0, pos - 400)
    before_text = summary[window_start:pos]
    last_merit_pos = -1
    last_req_pos = -1
    offset = window_start
    for line in before_text.split("\n"):
        stripped = line.strip()
        if stripped and len(stripped) < 60 and _MERIT_LINE_START.match(stripped):
            last_merit_pos = offset
        if _REQ_HEADER.search(line):
            last_req_pos = offset
        offset += len(line) + 1
    return last_merit_pos != -1 and last_merit_pos > last_req_pos


def is_swedish_hard_required(summary: str, patterns: list[str] | None = None):
    if not summary:
        return False, ""
    low = summary.lower()
    for pat in (patterns or _HARD_PATTERNS):
        for m in re.finditer(pat, low):
            start, end = m.start(), m.end()
            ctx_start = max(0, start - _WINDOW)
            ctx_end = min(len(summary), end + _WINDOW)
            nl_before = summary.rfind("\n", ctx_start, start)
            if nl_before != -1:
                ctx_start = nl_before + 1
            nl_after = summary.find("\n", end, ctx_end)
            if nl_after != -1:
                ctx_end = nl_after
            if _EXEMPT_NEAR.search(summary[ctx_start:ctx_end]):
                continue
            if _is_in_merit_section(summary, start):
                continue
            return True, summary[start:end]
    return False, ""


# --- Citizenship / security clearance gate ---

RESTRICTED_EMPLOYERS = [
    "saab", "försvarets radioanstalt", "försvarets materielverk",
    "försvarsmakten", "säkerhetspolisen", "statskontoret",
    "totalförsvarets forskningsinstitut", "fortifikationsverket",
    "försvarshögskolan", "myndigheten för samhällsskydd och beredskap",
]

_RESTRICTED_RE = re.compile(
    r"\b(" + "|".join(re.escape(p) for p in RESTRICTED_EMPLOYERS) + r")\b",
    re.IGNORECASE,
)

_CITIZENSHIP_SIGNAL_PATTERNS = [
    r"säkerhetspröv",
    r"säkerhetsskydd",
    r"säkerhetsklass",
    r"svenskt\s+medborgar(skap|e)",
    r"krav\s+på\s+(svenskt\s+)?medborgarskap",
    r"swedish\s+citizen(ship)?",
    r"security\s+(clearance|vetting)",
]
_CITIZENSHIP_SIGNAL_RE = re.compile("|".join(_CITIZENSHIP_SIGNAL_PATTERNS), re.IGNORECASE)

_CITIZENSHIP_EXEMPT_SAME_LINE = re.compile(
    r"meriterande|is\s+a\s+plus|är\s+ett\s+plus|önskvärt|nice\s+to\s+have|(additional\s+)?merits?\b",
    re.IGNORECASE,
)


def _is_in_merit_context(summary: str, match_start: int, match_end: int) -> bool:
    nl_before = summary.rfind("\n", max(0, match_start - 80), match_start)
    line_start = nl_before + 1 if nl_before != -1 else max(0, match_start - 80)
    nl_after = summary.find("\n", match_end, min(len(summary), match_end + 80))
    line_end = nl_after if nl_after != -1 else min(len(summary), match_end + 80)
    if _CITIZENSHIP_EXEMPT_SAME_LINE.search(summary[line_start:line_end]):
        return True
    return _is_in_merit_section(summary, match_start)


def classify_citizenship(company: str, summary: str):
    m = _RESTRICTED_RE.search(company or "")
    if m:
        return True, f"restricted employer: \"{m.group(0)}\""
    for m in _CITIZENSHIP_SIGNAL_RE.finditer(summary or ""):
        if not _is_in_merit_context(summary, m.start(), m.end()):
            return True, f"security clearance signal: \"{m.group(0)}\""
    return False, ""


# --- Staffing agency gate ---

STAFFING_PATTERNS = [
    "academic work", "academic resource", "ada digital", "adding people",
    "agil arbetskraft", "ants akademiskt", "a hub", "aveki", "avaron",
    "barona", "bemannia", "bravura", "centio consulting", "clevry",
    "2complete", "centric care", "core competence", "deploja",
    "digitalenta", "eccera", "ecrucial", "edza",
    "eiss rekrytering", "emagine", "ework", "experis",
    "followu", "forena", "framtiden i sverige",
    "friday väst", "friday öst", "futuria people",
    "gazella", "gigstep", "hays", "head agent", "humanit", "hybrus",
    "i-ray", "incluso", "jefferson wells", "jerrie", "job solution",
    "jobs europe", "jurek", "justera",
    "kraftsam", "lernia", "logent bemanning", "lynqa",
    "manpower", "maxkompetens", "mission consultancy", "montico",
    "needo", "nexer recruit", "nikita", "nxt interim",
    "oddwork", "onepartner", "poolia", "procruitment",
    "professionals nord", "prowork",
    "qronos", "quattro bemanning",
    "randstad", "riserank", "rubicon", "rsc consulting",
    "sjr in sweden", "skillhuset", "skill kompetenspartner",
    "software skills international",
    "studentconsulting", "sway sourcing",
    "talently", "tavana", "techrytera", "thalamus", "tng group",
    "uniflex", "valora bemanning", "vendion", "veritaz",
    "weskill", "wise it", "wrknest",
]

_STAFFING_RE = re.compile(
    r"\b(" + "|".join(re.escape(p) for p in STAFFING_PATTERNS) + r")\b",
    re.IGNORECASE,
)

STAFFING_SCORE_CAP = 55


def classify_staffing(company: str):
    m = _STAFFING_RE.search(company or "")
    if m:
        return True, m.group(0)
    return False, ""


# --- Occupation group gate ---

DEFAULT_OCCUPATION_BLACKLIST = [
    "drifttekniker", "supporttekniker", "webbmaster",
    "nätverks- och systemtekniker", "chefer inom it", "it-chefer",
]


def classify_occupation_group(occupation_group: str, blacklist: list[str] | None = None):
    bl = blacklist or DEFAULT_OCCUPATION_BLACKLIST
    group_lower = (occupation_group or "").lower()
    if not group_lower:
        return False, ""
    for b in bl:
        if b.lower() in group_lower:
            return True, occupation_group
    return False, ""


# --- Profile gap gate ---

DEFAULT_PROFILE_GAP_GROUPS = [
    {
        "name": "control_systems",
        "gate_key": "control_stack_gate",
        "cap": 50,
        "patterns": [r"\bmatlab\b", r"\bsimulink\b", r"targetlink", r"\bcanoe\b", r"\bcapl\b", r"\bdspace\b", r"\bhil\b", r"\bsil\b"],
    },
    {
        "name": "jvm_stack",
        "gate_key": "jvm_gate",
        "cap": 55,
        "patterns": [r"\bjava\b", r"spring\s*boot", r"\bkotlin\b", r"\bjvm\b"],
    },
    {
        "name": "dotnet_stack",
        "gate_key": "dotnet_gate",
        "cap": 55,
        "patterns": [r"\.net\b", r"\bc#", r"\bcsharp\b", r"\bazure\s+devops\b"],
    },
    {
        "name": "sap_erp",
        "gate_key": "sap_gate",
        "cap": 50,
        "patterns": [r"\bsap\b", r"\babap\b", r"\bfiori\b", r"\bs/4hana\b"],
    },
]


def classify_profile_gap(jd_text: str, gap_groups: list[dict] | None = None) -> tuple[bool, str, int]:
    """Check JD against profile gap groups.

    Returns (triggered, gate_key, cap).
    """
    groups = gap_groups or DEFAULT_PROFILE_GAP_GROUPS
    low = (jd_text or "").lower()
    groups_hit = []
    for group in groups:
        compiled = [re.compile(p, re.IGNORECASE) for p in group["patterns"]]
        hits = [p for p in compiled if p.search(low)]
        if hits:
            groups_hit.append((group, hits))
    if not groups_hit:
        return False, "", 0
    if len(groups_hit) >= 2:
        return True, groups_hit[0][0]["gate_key"], groups_hit[0][0]["cap"]
    group, hits = groups_hit[0]
    if len(hits) >= 2:
        return True, group["gate_key"], group["cap"]
    return False, "", 0


# --- Generic condition evaluator (existing interface) ---

def _eval_condition(job: dict, config: dict) -> bool:
    field = config.get("field", "")
    op = config.get("op", "")
    value = config.get("value", "")
    text = str(job.get(field, ""))
    if op == "is_swedish":
        return _is_swedish(
            text, markers=config.get("markers"), threshold=config.get("threshold"),
        )
    if op == "swedish_hard_required":
        hit, _ = is_swedish_hard_required(text, patterns=config.get("patterns"))
        return hit
    if op == "citizenship_gate":
        hit, _ = classify_citizenship(
            job.get("company", ""), job.get("jd_text", "")
        )
        return hit
    if op == "staffing_gate":
        hit, _ = classify_staffing(job.get("company", ""))
        return hit
    if op == "occupation_gate":
        hit, _ = classify_occupation_group(job.get("occupation_group", ""))
        return hit
    if op == "profile_gap_gate":
        hit, _, _ = classify_profile_gap(job.get("jd_text", ""))
        return hit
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
        if _eval_condition(job, config):
            return {"passed": False, "gated_by": rule["name"]}
    return {"passed": True, "gated_by": None}


_GATE_SCORE_DEFAULTS = {
    "swedish_hard_requirement": 8,
    "citizenship_gate": 8,
    "staffing_gate": STAFFING_SCORE_CAP,
    "occupation_gate": 18,
    "lang_gate": 8,
}


def run_deterministic_gates(job: dict, rules: list[dict]) -> dict | None:
    """Run enabled DB gate rules against a job. Returns gate info or None.

    Used by the auto-scan and fetch pipelines; rules come from
    ScoringRulesService.list_rules(rule_type="gate"), loaded once per batch.
    """
    gate_rules = sorted(
        (r for r in rules if r.get("type", "gate") == "gate" and r.get("enabled", 1)),
        key=lambda r: r.get("sort_order", 0),
    )
    for rule in gate_rules:
        config = rule.get("config") or {}
        if isinstance(config, str):
            config = json.loads(config)
        result = _run_gate_op(job, rule["name"], config)
        if result:
            return result
    return None


def _run_gate_op(job: dict, name: str, config: dict) -> dict | None:
    op = config.get("op", "")
    jd = job.get("jd_text", "")
    company = job.get("company", "")
    score = config.get("score", _GATE_SCORE_DEFAULTS.get(name, 8))

    if op == "swedish_hard_required":
        hit, frag = is_swedish_hard_required(jd, patterns=config.get("patterns"))
        if not hit:
            must_have = job.get("must_have_languages")
            if isinstance(must_have, str):
                try:
                    must_have = json.loads(must_have)
                except (json.JSONDecodeError, TypeError):
                    must_have = []
            for lang in must_have or []:
                if "svensk" in lang.lower():
                    hit, frag = True, f"must_have.languages: {lang}"
                    break
        if hit:
            return {"gated_by": name, "score": score,
                    "reason": f"Swedish language gate: hard requirement detected (\"{frag}\")"}
    elif op == "citizenship_gate":
        hit, frag = classify_citizenship(company, jd)
        if hit:
            return {"gated_by": name, "score": score,
                    "reason": f"Citizenship/security gate: {frag}"}
    elif op == "staffing_gate":
        hit, matched = classify_staffing(company)
        if hit:
            return {"gated_by": name, "score": score,
                    "reason": f"Staffing agency gate: \"{matched}\" matched staffing list"}
    elif op == "occupation_gate":
        hit, matched = classify_occupation_group(job.get("occupation_group", ""))
        if hit:
            return {"gated_by": name, "score": score,
                    "reason": f"Occupation group gate: \"{matched}\" is in exclusion list"}
    elif op == "profile_gap_gate":
        hit, gate_key, cap = classify_profile_gap(jd)
        if hit:
            return {"gated_by": gate_key, "score": cap,
                    "reason": f"Profile gap gate: tool stack mismatch ({gate_key})"}
    elif op == "is_swedish":
        if _is_swedish(jd, markers=config.get("markers"), threshold=config.get("threshold")):
            return {"gated_by": name, "score": score,
                    "reason": "Swedish language gate: JD written entirely in Swedish"}
    elif op in ("contains", "not_contains", "equals", "regex"):
        if _eval_condition(job, config):
            return {"gated_by": name, "score": score,
                    "reason": f"Gate rule '{name}' matched"}
    return None
