# Deferred Items Cleanup — Design Spec

Close every remaining gap between the platform and the skill-alignment-repair spec
(`2026-07-01-skill-alignment-repair-design.md`). Covers the items deferred by that
project's final review plus the findings from the 2026-07-01 runtime verification.

## Background

Runtime verification (server driven end-to-end, real LLM calls) confirmed the Apply
chain works but left these gaps open:

| # | Gap | Origin |
|---|-----|--------|
| 1 | HR review must be triggered manually; spec 3.4 says auto-trigger after generation | deferred item |
| 2 | Strategy preview is read-only; spec 3.2 says every field is editable (API already supports PUT of edited strategy) | deferred item |
| 3 | No SSE streaming for chat (spec 2.2) or document generation (spec 3.4). Provider-level `stream()` and `stream_resume`/`stream_cover_letter` exist but nothing calls them; the claude proxy fake-streams | deferred item |
| 4 | `run_deterministic_gates()` hardcodes gate logic; seeded `lang_gate`/`swedish_hard_requirement` configs lack `markers`/`threshold`/`patterns`, so Scoring Rules UI edits cannot affect the quick-scan path | deferred item |
| 5 | Generator bypassed the em-dash lesson with LaTeX `---` (HR gate caught it); lesson text needs to name the variant, which requires a builtin-seed update mechanism | verification finding |
| 6 | Strategy generation fabricated a claim ("EU citizen") not present in the profile | verification finding |
| 7 | `completeness_score` ignores the narrative layer (1 experience + 1 skill + empty narrative scored 80) | verification finding |
| 8 | `PUT /lessons/{id}/toggle` requires a body (it is "set", not "toggle") and does not 404 on missing lesson | verification finding |
| 9 | LessonsPanel add button has no pending guard; ProfilePage has an unused `inputRef` | deferred item |

### Decisions (from grill session)

1. Scope: all of the above in one batch — no new subsystems.
2. HR review: always auto-trigger after generation (no config switch).
3. Strategy editing: structured inline editing on the preview cards.
4. Streaming: both chat and document generation; proxy upgraded to real streaming.
5. Builtin seeds: stable-key upsert, never touching user `enabled` state; scoring-rule
   configs merged additively (existing keys, including user edits, are never overwritten).
6. Quick-scan gate path must read the same DB rules as `evaluate_gates()` — shipping
   editable markers without this would be a lie.

## 1. Proxy Real Streaming

`scripts/claude_proxy.py` (86 lines) currently runs `claude -p` to completion and, when
`stream: true`, chunks the finished text into fake SSE.

**Target:** spawn `claude -p --output-format stream-json --include-partial-messages`
(supported by CLI 2.1.198, verified), parse the line-delimited event stream, and re-emit
text deltas as a standard Claude Messages API SSE sequence:
`message_start` → `content_block_start` → `content_block_delta` (text_delta) →
`content_block_stop` → `message_delta` → `message_stop`.

Because the emitted shape is API-compliant, the existing anthropic-SDK streaming client
in `jobhunt/llm/claude.py` (`stream()`) works unchanged.

**Fallback:** if the subprocess fails to start or the first line does not parse as
stream-json (older CLI), fall back to the current blocking call + fake chunking. The
fallback must be covered by a unit test.

Non-streaming proxy requests keep the current code path.

## 2. Chat Streaming + Delimiter Protocol

The interview response format changes from a single JSON object to:

```
<reply text, free-form>
<<<PROFILE_UPDATES>>>
{"basics": ..., "narrative": ...}     ← or the literal NONE
```

**`_parse_interview_response(text) -> (reply, updates)`** in `jobhunt/api/profile.py`:

- Primary: split on `<<<PROFILE_UPDATES>>>`; the tail is fence-stripped and parsed as
  JSON (`NONE`/empty → no updates).
- Fallback: no delimiter present → treat the whole text as the legacy JSON format
  (`_clean_json` + `json.loads`); if that fails too, the text is the reply and there
  are no updates.
- Both the streaming and non-streaming paths use this one parser.

**`POST /api/profile/chat`** gains a `"stream": true` request field:

- Streaming: `StreamingResponse` (text/event-stream). `delta` events carry reply text
  chunks; the emitter buffers the last `len(delimiter)-1` characters so a delimiter
  split across chunks is never leaked to the client. After the LLM stream ends the
  parser runs, updates are applied (existing `VALID_INTERVIEW_PHASES` guard unchanged),
  and a final `done` event carries `{reply, profile_updates}`. Mid-stream failures emit
  an `error` event.
- Non-streaming (default): behavior identical to today, via the shared parser.

The interview system prompt is rewritten to describe the delimiter format (keeping the
phase rules, the phase enum, and the profile-updates schema).

**Frontend (`ProfilePage.tsx`):** send `stream: true`, render deltas incrementally
(typewriter), apply `done` payload to local state. Also: remove the unused `inputRef`.

## 3. Generation Streaming + HR Auto-Trigger

**`POST /api/apply/applications/{id}/generate/{doc_type}`** gains `"stream": true`:

- Streaming: wire up the currently-unused `stream_resume` / `stream_cover_letter` in
  `jobhunt/core/generator.py`. First bring their signatures to parity with
  `generate_resume`/`generate_cover_letter` (`lessons=`, `strategy=` — prompts must be
  identical to the non-streaming versions). `delta` events carry LaTeX chunks; on
  completion the document is saved exactly as today and the `done` event carries the
  saved document row.
- Non-streaming: unchanged.

**HR auto-trigger is frontend-orchestrated** (`ApplyPage.tsx`): when the generation
`done` event arrives, the page immediately calls
`POST /applications/{id}/hr-review/{doc_id}`. The step indicator shows
`generating → reviewing → verdict`. A review failure shows a retry button for the
review step only — the generated document is never rolled back. No backend change to
the hr-review endpoint.

## 4. Builtin Seed Migration

### 4.1 Lessons: stable keys

- Schema: `ALTER TABLE lessons ADD COLUMN key TEXT` — applied idempotently at startup
  by checking `PRAGMA table_info(lessons)` (pattern lives next to `init_schema` in
  `jobhunt/db/engine.py`); `schema.sql` gains the column for fresh databases.
- `BUILTIN_LESSONS` entries in `jobhunt/core/lessons.py` gain stable keys:
  `no-ai-buzzwords`, `no-em-dash`, `lagom-tone`, `no-skill-inflation`, `one-page`.
- One-time backfill inside `seed_builtins()`: builtin rows with `key IS NULL` are
  matched to their entry by current rule text and given the key.
- Upsert: for each builtin entry, insert if the key is absent; update `rule`/`scope`
  if the text changed; **never touch `enabled`**. User/hr_gate lessons (key NULL) are
  never modified.
- The em-dash lesson text becomes:
  `"Never use em dashes (— or the LaTeX --- sequence)"`.

### 4.2 Scoring rules: additive config merge

`seed_builtins()` in `jobhunt/core/scoring_rules.py`: for each builtin rule (located by
`name`), merge default config keys into the stored config — **only keys that are
missing are added; existing keys are never overwritten**, so user edits survive every
restart.

- `lang_gate.config` gains `markers` (current `SWEDISH_MARKERS` list) and `threshold`
  (current `SWEDISH_THRESHOLD`).
- `swedish_hard_requirement.config` gains `patterns` (current `_HARD_PATTERNS` source
  strings).

### 4.3 Quick-scan path reads DB rules

`run_deterministic_gates(job)` becomes `run_deterministic_gates(job, rules)` where
`rules` is the enabled gate-rule list from `ScoringRulesService`. Callers
(`jobhunt/core/scheduler.py`, `jobhunt/api/scanner.py` fetch endpoint) load the rules
once per batch, not per job.

- Each rule's `op` maps to the existing classifier function; `markers`/`threshold`/
  `patterns` and an optional `score` come from config, with the current Python
  constants as defaults for missing keys.
- Disabled rules are skipped — disabling a gate in the Scoring Rules UI now genuinely
  disables it in auto-scan and fetch.
- Evaluation order: the quick path's current hardcoded order (swedish_hard_requirement →
  citizenship → staffing → occupation → profile_gap → lang_gate) is the canonical one —
  it decides which gate is reported when several hit. The seeded `sort_order` values
  currently disagree (lang_gate is first); the seed migration updates builtin rows'
  `sort_order` to the canonical order (`sort_order` is not user-editable, so overwriting
  is safe), and both paths evaluate in `sort_order`.
- Parity requirement: for any job and rule set, `run_deterministic_gates` and
  `evaluate_gates` must reach the same gate verdict (tested).

## 5. Strategy: Inline Editing + Anti-Fabrication

### 5.1 Editing (frontend)

`ApplyPage.tsx` (747 lines) is split; step 1 renders a new
`frontend/src/components/StrategyEditor.tsx`:

- Text fields (`positioning`, `opening_hook`, `company_connection`) → click-to-edit
  inputs.
- List fields (`skills_to_emphasize`, `gaps_to_address`, `selling_points`) → item-level
  edit/delete plus an add row.
- `experiences_to_highlight` items expose editable `reason` (the `index` stays bound to
  the profile experience).
- "Confirm & Generate" PUTs the edited object to the existing
  `PUT /applications/{id}/strategy`, then advances to step 2. No new backend endpoint.

The HR verdict/issue display in step 2 moves to
`frontend/src/components/HrReviewPanel.tsx` as part of the same split.

### 5.2 Anti-fabrication (backend)

`generate_strategy()` in `jobhunt/core/apply.py` injects into its prompt:

- all enabled apply-scope lessons (same `_lessons_context` formatting as the
  generators), and
- an explicit rule: *"Never claim facts absent from the profile — citizenship, work
  permits, certifications, availability, or any biographical detail. If the profile
  does not state it, do not assert it."*

## 6. Small Fixes

| Item | Change |
|------|--------|
| Completeness | `Profile.completeness_score` goes from 5 to 6 equal parts; part 6 is `narrative.interview_phase == "complete"`. A fully-filled profile with no validated narrative now caps at 83 |
| Lessons toggle | Body optional: with `{"enabled": bool}` set that value; with no/empty body, flip the current value. Unknown lesson id → 404 |
| LessonsPanel | Add button disabled while the create request is pending |
| ProfilePage | Remove unused `inputRef` |

## 7. Testing & Acceptance

Backend (pytest):

- `_parse_interview_response`: delimiter, delimiter+fenced JSON tail, `NONE`, missing
  delimiter → legacy JSON fallback, garbage → reply-only.
- SSE endpoints via TestClient: delta/done event framing for chat and generation;
  delimiter never leaks into deltas (chunk-boundary test); non-streaming paths
  unchanged.
- Seed migration: fixture DB in the pre-migration shape (no `key` column, old em-dash
  text, config without `markers`) → after startup: keys backfilled, text updated,
  configs merged, `enabled` flags and user-edited config keys preserved. Second startup
  is a no-op.
- Gates parity: same job + rule set through `run_deterministic_gates` and
  `evaluate_gates` → same verdict; disabled rule respected; custom markers/threshold
  from config respected in the quick path.
- Toggle semantics, completeness parts, strategy prompt contains anti-fabrication rule
  and lessons.

Proxy: unit tests for stream-json → SSE translation and for the blocking fallback.

Acceptance (runtime, same method as the verification session): restart server; `curl -N`
shows true incremental SSE for chat and generation; headless-Chrome screenshots of the
3-step flow with editable strategy; one full live pass of
strategy → edit → confirm → streamed generation → auto HR review → verdict.

Frontend changes require a bundle rebuild into `jobhunt/static/`.

## 8. Out of Scope

- Multi-user, mobile layout, LaTeX template editor UI (unchanged from the original spec).
- Streaming for the ollama/openai providers beyond what their existing `stream()`
  implementations already do.
- Strategy-level HR gate (anti-fabrication is handled at prompt level; the document
  HR gate remains the enforcement point).
