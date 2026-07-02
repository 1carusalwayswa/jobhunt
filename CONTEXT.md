# JobHunt

A local job hunting automation platform that integrates three independent skills (Profile-Grill, Job-Scan, Apply) into a unified web application with consistent UI and preserved core interactions.

## Language

### Core Entities

**Profile**:
A structured candidate record containing basics, experiences, education, skills, and a narrative layer. The single source of truth for who the candidate is.
_Avoid_: CV, resume (a resume is an output document, not the profile itself)

**Narrative Layer**:
Free-form, LLM-validated content attached to a **Profile** — verified claims, career story, skill depth descriptions. Produced by the guided interview. Consumed by **Apply** alongside structured data to generate higher-quality documents.
_Avoid_: Notes, description

**Job**:
A position discovered by fetching or manually added. Has a title, company, location, JD text, source, and status.
_Avoid_: Listing, posting, position

**Score**:
A 0–100 numeric assessment of how well a **Job** matches a **Profile**. Produced by the Gate → Cap → Tier pipeline.
_Avoid_: Rating, rank

**Gate**:
A hard pass/fail rule evaluated before scoring. If a gate fails, the **Score** is 0 and no LLM call is made.
_Avoid_: Filter, blocker

**Cap**:
A rule that limits the maximum **Score** a **Job** can receive. Applied before the LLM tier scoring.
_Avoid_: Ceiling, limit

**Tier**:
The LLM-based comprehensive scoring step. Receives the **Profile**, **Job**, and active **Cap**/**Tier** rules to produce a final **Score** with rationale.
_Avoid_: LLM score, AI score

**Lane**:
A search category defined by keywords and a score threshold. Used to partition fetched jobs by domain (e.g., "embedded", "backend", "ML").
_Avoid_: Category, track, channel

**Application**:
A record linking a **Job** to generated documents (resume + cover letter). Progresses through statuses: draft → submitted → interview → offered → rejected.
_Avoid_: Submission

**Lesson**:
A persistent generation rule learned from user feedback on **Apply** output. Examples: "never use em dash", "keep lagom tone". Referenced on every subsequent generation.
_Avoid_: Feedback (too vague), calibration (that's for scoring)

**Calibration**:
A user correction to a **Score** — the user provides their expected score and optional feedback. Used to improve future LLM scoring prompts.
_Avoid_: Feedback (ambiguous with **Lesson**)

### Interactions

**Guided Interview**:
The primary way to build a **Profile**. An LLM-driven, multi-phase conversation that actively challenges and validates claims. Replaces passive form-filling as the main entry point.
_Avoid_: Chat, Q&A, profile builder

**Strategy Preview**:
A pre-generation step in **Apply** where the LLM presents its planned approach (which skills to emphasize, which experiences to highlight, tone decisions) and waits for user confirmation before generating documents.
_Avoid_: Plan, outline

**HR Gate**:
A post-generation quality check in **Apply**. The LLM reviews generated documents against hard criteria (ATS compliance, skill verification, anti-AI-writing rules) and assigns 🔴 (must fix) / 🟡 (user decides) / 🟢 (pass).
_Avoid_: Review, quality check (too generic)

### Data Sources

**Fetch**:
The process of pulling **Jobs** from external sources — JobTech API (primary) and target company career pages (supplementary).
_Avoid_: Scan (ambiguous — "scan" historically meant the full fetch+score pipeline)

**Manual Add**:
User-submitted JD text that creates a **Job** entry in the Scanner module. Distinct from **Fetch** — no external source involved.
_Avoid_: Manual scan

## Flagged Ambiguities

**Scan**: Historically overloaded — meant both "fetch new jobs" and "score a manually entered JD." Resolved: "Fetch" for pulling from sources, "Manual Add" for user-entered JDs. The module is still called "Scanner" (established UI label), but the operations within it use precise terms.

**Feedback**: Could mean scoring calibration or apply generation rules. Resolved: **Calibration** for scoring corrections, **Lesson** for generation rules. Never use bare "feedback."

## Example Dialogue

> **Dev**: A user imported their CV. Is their profile complete?
> **Expert**: They have structured data, but no narrative layer yet. They need to go through the guided interview to validate their claims and build the career story. Without that, Apply will only have bare facts to work with — the generated resume will be generic.
>
> **Dev**: What happens when a job gets fetched but the user already applied to it elsewhere?
> **Expert**: The dedup service flags it as "maybe applied" based on the tracker. It still gets a score, but the UI shows the MA badge so the user knows.
>
> **Dev**: The user clicked Apply on a job. What happens next?
> **Expert**: First the strategy preview — the LLM shows what it plans to emphasize. The user confirms or redirects. Then generation happens. After that, the HR gate reviews the output: 🔴 means it auto-failed a hard rule and must be regenerated, 🟡 means the user should look at something, 🟢 means it's ready.
