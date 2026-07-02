from __future__ import annotations

import json

from pydantic import BaseModel

from jobhunt.db.engine import Database


class Skill(BaseModel):
    name: str
    level: str = "familiar"
    evidence_refs: list[int] = []


class Experience(BaseModel):
    company: str
    role: str
    period: str
    bullets: list[str] = []
    skills_used: list[str] = []


class Education(BaseModel):
    institution: str = ""
    degree: str = ""
    courses: list[str] = []
    gpa: str | None = None


class Narrative(BaseModel):
    career_story: str = ""
    validated_claims: list[str] = []
    skill_depths: dict[str, str] = {}
    career_direction: str = ""
    interview_phase: str = "not_started"


class Profile(BaseModel):
    id: int | None = None
    basics: dict = {}
    experiences: list[Experience] = []
    education: list[dict] = []
    skills: list[Skill] = []
    narrative: Narrative = Narrative()

    @property
    def completeness_score(self) -> int:
        score = 0
        total = 6
        basics_fields = ["name", "email", "location", "work_permit", "years_exp"]
        filled = sum(1 for f in basics_fields if self.basics.get(f))
        if filled == len(basics_fields):
            score += 1
        if self.experiences:
            score += 1
        if self.education:
            score += 1
        if self.skills:
            score += 1
        if self.experiences and all(e.bullets for e in self.experiences):
            score += 1
        if self.narrative.interview_phase == "complete":
            score += 1
        return int(score / total * 100)


class ProfileService:
    def __init__(self, db: Database):
        self._db = db

    def get(self) -> Profile | None:
        row = self._db.fetch_one(
            "SELECT id, data FROM profiles ORDER BY id DESC LIMIT 1"
        )
        if not row:
            return None
        data = json.loads(row["data"])
        return Profile(id=row["id"], **data)

    def save(self, profile: Profile) -> Profile:
        data = profile.model_dump(exclude={"id"})
        data_json = json.dumps(data, ensure_ascii=False)
        existing = self.get()
        if existing:
            self._db.execute(
                "UPDATE profiles SET data = ?, updated_at = datetime('now') WHERE id = ?",
                (data_json, existing.id),
            )
            profile = profile.model_copy(update={"id": existing.id})
        else:
            cur = self._db.execute(
                "INSERT INTO profiles (data) VALUES (?)", (data_json,)
            )
            profile = profile.model_copy(update={"id": cur.lastrowid})
        return profile

    def validate(self, profile: Profile) -> list[str]:
        errors = []
        if not profile.basics.get("name"):
            errors.append("Missing required field: name")
        if not profile.basics.get("email"):
            errors.append("Missing required field: email")
        return errors

    async def import_cv(self, text: str, llm) -> Profile:
        from jobhunt.llm.base import Message

        prompt = (
            "Extract structured profile data from the following CV/resume text. "
            "Return valid JSON with keys: basics (name, email, location, work_permit, years_exp), "
            "experiences (array of {company, role, period, bullets, skills_used}), "
            "education (array of {institution, degree, courses}), "
            "skills (array of {name, level}). "
            "level must be one of: experienced, working_knowledge, familiar. "
            "Return ONLY the JSON, no markdown fences.\n\n"
            f"CV TEXT:\n{text}"
        )
        response = await llm.complete([
            Message(role="system", content="You are a structured data extractor. Output only valid JSON."),
            Message(role="user", content=prompt),
        ])
        cleaned = response.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned[3:]
            if cleaned.endswith("```"):
                cleaned = cleaned[:-3]
            cleaned = cleaned.strip()
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError as e:
            raise ValueError(f"LLM returned invalid JSON: {e}") from e
        return Profile(**data)
