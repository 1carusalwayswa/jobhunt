# Skill Alignment Repair — Design Spec

Repair the jobhunt platform to align with the core experience of its three source skills (profile-grill, job-scan, apply). One-shot full repair addressing all 6 identified deviations.

## Background

JobHunt integrates three independent Claude Code skills into a unified web platform:

| Skill | Platform Module | Status |
|-------|----------------|--------|
| profile-grill | Profile | Major deviation — form-first instead of guided interview |
| job-scan | Scanner | Aligned — minor gaps |
| apply | Apply | Major deviation — missing strategy preview, HR gate, generation rules |

### Boundary Decisions (from grill session)

1. Scope: profile-grill + job-scan + apply (interview-prep excluded)
2. UX: unified UI style + preserve core interactions per module
3. Profile: guided interview as primary entry, form as secondary
4. Apply: strategy preview + HR gate required
5. Scanner: no explicit Backlog/Fresh mode split needed
6. Apply feedback: new `lessons` table
7. Generalization: configurable defaults (not multi-region)
8. Manual JD entry: belongs to Scanner
9. Profile data: structured data + narrative layer

## 1. Data Model Changes

### 1.1 Profile Narrative Layer

Add `narrative` field to the Profile JSON stored in the `profiles` table. No schema migration — the JSON blob simply gains a new top-level key.

```python
class Profile(BaseModel):
    basics: dict = {}
    experiences: list[Experience] = []
    education: list[dict] = []
    skills: list[Skill] = []
    narrative: Narrative = Narrative()

class Narrative(BaseModel):
    career_story: str = ""
    validated_claims: list[str] = []
    skill_depths: dict[str, str] = {}
    career_direction: str = ""
    interview_phase: str = "not_started"
    # Phases: not_started → macro → deep_dive → cross_validation → direction → complete
```

The `interview_phase` field enables cross-session resume of the guided interview.

### 1.2 New `lessons` Table

```sql
CREATE TABLE IF NOT EXISTS lessons (
    id INTEGER PRIMARY KEY,
    scope TEXT NOT NULL DEFAULT 'apply',
    rule TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'user',
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
```

- `scope`: `'apply'` | `'resume'` | `'cover_letter'` — which generation step this lesson applies to
- `source`: `'user'` (manually added) | `'hr_gate'` (auto-captured from HR gate findings) | `'builtin'` (seeded defaults)
- Builtin lessons seeded on first access (same pattern as `scoring_rules`):
  - `"Never use: leveraged, spearheaded, synergy, cutting-edge, passionate, dynamic, results-driven"` (scope: apply)
  - `"Never use em dashes (—)"` (scope: apply)
  - `"Use plain, factual lagom tone — specific numbers and outcomes, not adjectives"` (scope: apply)
  - `"Only list skills explicitly present in the candidate profile — never infer or add unlisted skills"` (scope: apply)
  - `"Resume must fit on exactly one page"` (scope: resume)

## 2. Profile Module Rewrite

### 2.1 Frontend: ProfilePage

Replace the current form-first layout with a full-screen conversation interface.

**Primary view — conversation:**
- Full-width chat flow: LLM messages left-aligned, user messages right-aligned
- Fixed bottom input bar with send button
- Fixed bottom status bar showing completeness score (0-100) as progress indicator
- Top-right toggle button: `[Form View]` to switch to the secondary view
- On first open (empty profile or `interview_phase != 'complete'`): LLM auto-sends the first guided question
- On open with complete profile: free-form conversation mode ("challenge my claims", "add new experience")

**Secondary view — form:**
- Same structure as current ProfilePage (basics fields, experiences, skills matrix)
- Import CV button retained
- Save button merges manual edits back into the profile
- Top-right toggle: `[Chat View]` to switch back

**Conversation persistence:**
- Chat messages stored client-side (localStorage keyed by profile ID) — they are a UI affordance, not domain data
- The domain state is the Profile itself (structured + narrative), not the chat transcript

### 2.2 Backend: Profile Chat API

Replace the current stateless `/api/profile/chat` with a guided interview endpoint.

**`POST /api/profile/chat`**

Request:
```json
{
  "messages": [
    {"role": "user", "content": "I'm a backend engineer at..."}
  ]
}
```

Response:
```json
{
  "reply": "How many years have you been writing Go specifically?",
  "profile_updates": {
    "basics": {"role_summary": "backend engineer"},
    "experiences": [],
    "narrative": {"interview_phase": "macro"}
  }
}
```

- System prompt includes: profile-grill phase rules, current profile data, current phase, phase transition criteria
- `profile_updates` is a partial merge — only non-null fields are updated
- Backend auto-applies profile_updates to the stored profile after each exchange
- Support SSE streaming for the reply text (same pattern as existing LLM streaming)

**Phase progression logic (in system prompt):**
- `macro`: Ask about role, experience level, location, education, career goals. Transition when basics are filled.
- `deep_dive`: For each experience, probe 7 dimensions: skill depth, quantified outcomes, role boundaries, time decay, expandability, attribution accuracy, cross-experience consistency. Transition when all experiences have been deep-dived.
- `cross_validation`: Global skill consistency audit, growth narrative, gap identification, over-claim detection. Transition when no more contradictions found.
- `direction`: Based on validated profile, output career direction analysis. Transition to `complete`.
- `complete`: Free-form mode — user can ask for challenges, add experiences, or refine existing data.

## 3. Apply Module Overhaul

### 3.1 Generator Prompt Hardening (`generator.py`)

**`_profile_context()` changes:**
- Include narrative layer alongside structured data: career_story, validated_claims, skill_depths
- This gives the LLM richer material to draw from

**`_lessons_context()` (new helper):**
- Load all enabled lessons from DB
- Format as numbered rules in the prompt
- Inject into both resume and cover letter generation prompts

**Resume generation prompt additions:**
- Skill verification: `ONLY list skills explicitly present in the candidate profile below. NEVER infer or add skills not listed.`
- Anti-AI writing rules (from lessons)
- Lagom tone directive (from lessons)
- Fixed LaTeX template structure: provide section order, font, margins — LLM fills content only
- One-page hard constraint (from lessons)
- All user/builtin lessons injected as numbered generation rules

**Cover letter generation prompt additions:**
- Same anti-AI and lagom rules
- Impact formula: each paragraph uses situation → action → result
- Dual-reader scannability: HR quick-scan friendly + hiring manager depth
- All relevant lessons injected

### 3.2 Strategy Preview

New API endpoint and frontend step.

**`POST /api/apply/applications/{id}/strategy`**

Request: empty body (derives context from application's linked job + profile)

Response:
```json
{
  "resume_strategy": {
    "skills_to_emphasize": ["Go", "Kubernetes", "distributed systems"],
    "experiences_to_highlight": [
      {"index": 0, "reason": "Direct Kubernetes platform experience"},
      {"index": 2, "reason": "Go microservices at scale"}
    ],
    "positioning": "Senior backend engineer with infrastructure focus",
    "gaps_to_address": ["No explicit cloud-native certification"]
  },
  "cover_letter_strategy": {
    "opening_hook": "Connection between candidate's DMS optimization work and company's real-time processing needs",
    "selling_points": [
      "5 years Go in production microservices",
      "Led migration from monolith to K8s"
    ],
    "company_connection": "Their focus on developer tooling aligns with candidate's platform engineering experience"
  }
}
```

- Strategy result is stored in the `applications` table as a `strategy` JSON column (nullable)
- Frontend displays the strategy in a readable card layout
- User can edit any field before confirming
- On confirm, the edited strategy is saved back to the `strategy` column
- The generate endpoint reads the saved strategy from the application record

**`POST /api/apply/applications/{id}/generate/{doc_type}`** (modified)

Request gains optional `strategy` field:
```json
{
  "strategy": { ... }  // the confirmed strategy object
}
```

If strategy is provided, it's injected into the generation prompt as explicit directives.

### 3.3 HR Gate Review

New API endpoint for post-generation quality check.

**`POST /api/apply/applications/{id}/hr-review/{doc_id}`**

Request: empty body (reads the document's latex_source from DB)

Response:
```json
{
  "verdict": "yellow",
  "issues": [
    {
      "severity": "red",
      "category": "skill_verification",
      "description": "Listed 'Terraform' as key skill, but profile only has it at 'familiar' level",
      "suggestion": "Remove or downgrade to 'familiar with Terraform'"
    },
    {
      "severity": "yellow",
      "category": "tone",
      "description": "Opening paragraph uses 'passionate' — flagged by anti-AI writing rules",
      "suggestion": "Replace with specific interest statement"
    }
  ]
}
```

- Overall `verdict` = worst severity among issues (red > yellow > green)
- Categories: `skill_verification`, `ats_compliance`, `anti_ai_writing`, `tone`, `page_limit`, `template_adherence`
- LLM prompt references the profile data, lessons, and the generated document
- Red issues can optionally auto-create lessons (`source='hr_gate'`) for future prevention
- HR review result is stored in the `documents` table as an `hr_review` JSON column (nullable) — verdict + issues list

### 3.4 Frontend: ApplyPage Rewrite

Replace the current "click generate → see result" with a 3-step flow.

**Step 1 — Strategy Preview:**
- On selecting an application, show a "Prepare Strategy" button
- Clicking calls the strategy endpoint
- Display strategy as editable cards (skills to emphasize, experiences, positioning)
- "Confirm & Generate" button proceeds to step 2

**Step 2 — Generate & HR Review:**
- Shows generation progress (streaming LaTeX output)
- On completion, auto-triggers HR Gate review
- Displays verdict badge (🔴/🟡/🟢) and issue list
- 🔴: "Issues found — must fix" with option to regenerate or edit manually
- 🟡: "Review suggested" with option to accept or edit
- 🟢: "Ready for export"
- LaTeX editor available for manual fixes at any point
- "Save as Lesson" button next to each issue — saves the rule to the lessons table

**Step 3 — Export:**
- Same as current: PDF export via pdflatex
- Shows both resume and cover letter side by side

**Sidebar — Lessons panel:**
- Lists all lessons (builtin + user + hr_gate captured)
- Toggle enabled/disabled per lesson
- Add new lesson manually
- Visible across all steps

### 3.5 Apply Flow State

Frontend tracks flow state in component state (derived from application data — has strategy? has documents? has HR review?). No new DB column needed:

```
strategy_pending → strategy_confirmed → generating → hr_review → approved → exported
```

Frontend uses this to determine which step to show for each application.

## 4. Configurability

### 4.1 Swedish Gate → Configurable Language Gate

Extract hardcoded Swedish markers from `gates.py` into scoring rule config.

Current: `SWEDISH_MARKERS` list and `_HARD_PATTERNS` regex array hardcoded in Python.

Target: Two builtin scoring rules (already in `scoring_rules` table):
- `swedish_full_text` (gate): config contains `{"markers": [...], "threshold": 5}`
- `swedish_hard_requirement` (gate): config contains `{"patterns": [...]}`

`evaluate_gates()` reads rule config from DB instead of Python constants. Users can disable these rules or modify the marker list/patterns via the Scoring Rules UI.

The `run_deterministic_gates()` function in `gates.py` currently hardcodes Swedish checks. Refactor to load gate rules from DB and evaluate dynamically based on rule type and config.

### 4.2 Default Data Source Constants

- `JOBTECH_API_URL`: keep as default in `fetcher.py` constants, not configurable via UI (users who need a different API would modify config.toml)
- `occupation_field`: already configurable via `search_config` table — no change needed
- Career page scrapers: already configurable via `target_companies` table — no change needed

### 4.3 Builtin Rules Seed Audit

Ensure `seed_builtins()` in `scoring_rules.py` covers all rules currently hardcoded in `gates.py`. Any hardcoded logic without a corresponding DB rule should be extracted into a new builtin rule.

## 5. Files Changed

### Backend (Python)

| File | Change |
|------|--------|
| `jobhunt/db/schema.sql` | Add `lessons` table, add `strategy` JSON column to `applications`, add `hr_review` JSON column to `documents` |
| `jobhunt/core/profile.py` | Add `Narrative` model, update `Profile` |
| `jobhunt/api/profile.py` | Rewrite chat endpoint with guided interview logic |
| `jobhunt/core/generator.py` | Harden prompts, add `_lessons_context()`, inject narrative |
| `jobhunt/core/apply.py` | Add strategy preview, HR gate review logic |
| `jobhunt/api/apply.py` | Add `/strategy`, `/hr-review` endpoints, modify `/generate` |
| `jobhunt/core/gates.py` | Extract hardcoded rules to DB-driven evaluation |
| `jobhunt/core/scoring_rules.py` | Audit and expand `seed_builtins()` |
| `jobhunt/core/lessons.py` | New: LessonsService (CRUD + seed builtins) |
| `jobhunt/api/scanner.py` | Minor: use new gate evaluation path |

### Frontend (React/TypeScript)

| File | Change |
|------|--------|
| `frontend/src/pages/ProfilePage.tsx` | Full rewrite: conversation-first UI with form toggle |
| `frontend/src/components/LLMChat.tsx` | Remove (functionality absorbed into ProfilePage) |
| `frontend/src/pages/ApplyPage.tsx` | Full rewrite: 3-step flow (strategy → generate+review → export) |
| `frontend/src/components/JobDetail.tsx` | Minor: Apply button wording adjustment |
| `frontend/src/components/LessonsPanel.tsx` | New: lessons sidebar component |

### No change needed

| File | Reason |
|------|--------|
| `frontend/src/pages/ScannerPage.tsx` | Already aligned |
| `frontend/src/components/SearchConfig.tsx` | Already configurable |
| `frontend/src/components/ScoringRules.tsx` | Already configurable |
| `jobhunt/core/fetcher.py` | Already configurable via DB |
| `jobhunt/core/scanner_service.py` | Already aligned |
| `jobhunt/core/scheduler.py` | Already aligned |

## 6. Out of Scope

- interview-prep integration (separate skill, not part of this platform)
- Multi-region API support (beyond configurable defaults)
- Real-time collaboration / multi-user
- Mobile responsive layout
- LaTeX template editor UI (users edit LaTeX source directly)
