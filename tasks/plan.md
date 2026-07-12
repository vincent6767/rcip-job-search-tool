# Implementation Plan: v1 → v2 Migration — API scoring → `rcip-job-search` skill

## Overview

Move the pipeline's only metered-API usage — Stage 4's `skills_fit` sub-score, currently
one Haiku call per (job × user) re-sending the full resume each time (~$1.47 CAD for 3
runs) — into a Claude Code skill that scores in-session on plan usage. Everything else
(Stages 1–3 scraping, the four deterministic sub-scores, DB writes, shortlist, CSV
export) stays in tested Python. Source of truth: `spec.md` sections "Execution model",
"Stage 4", "The rcip-job-search skill", "Token economy", "Testing", "Migration plan".

## Architecture Decisions

- **New module `src/rcip/handoff.py`** owns the pending/results file contract: JD
  trimming (`RCIP_JD_MAX_CHARS`, default 6000), pending-file writing, results-file
  validation (known `job_id`, numeric score clamped 0–100, non-empty rationale,
  per-record rejection). This is the seam where non-deterministic scoring meets
  deterministic code — it gets the airtight contract tests.
- **`stage4_scoring.py` splits into prepare/finalize.** `_score_one_job` is refactored
  to accept `(skills_fit_score, skills_rationale)` as parameters instead of calling the
  API. Deterministic sub-scores are recomputed at finalize — pure, cheap functions over
  DB rows, so no new DB tables and no staleness.
- **CLI:** `--stage 4` alone = prepare (emit `data/skills_fit_pending_<user>.json`);
  with new flag `--skills-fit-results <file>` (requires `--user`) = finalize.
  `--stage all` runs 1–3 + prepare, prints pending counts and the exact finalize
  command, exits 0 — it cannot complete scoring without a Claude session, by design.
- **Reuse, don't rebuild:** `extract_resume` (cached, hard-fails on missing file),
  `combine_scores`/`compose_rationale`, `load_weights`/`load_users`, `log_run`,
  `export_csv`, the `scored_jobs` upsert SQL, and `_jobs_needing_scoring` stay as-is.
- **Deletion set** (Task 4 only, after contract tests are green): `src/rcip/llm_client.py`,
  `src/rcip/scoring/skills_fit.py`, `tests/test_skills_fit.py`, `anthropic` in
  `pyproject.toml`, `ANTHROPIC_API_KEY` + `RCIP_SKILLS_FIT_MODEL` in `.env.example`.
- **Handoff files live in `data/`** — already gitignored (`data/*.json`), which matters
  because pending files embed resume text.
- All handoff file I/O uses explicit `encoding="utf-8"` (Windows default encoding would
  corrupt non-ASCII JD text).

## Dependency Graph

```
T1 prepare (handoff.py write side + stage4 split)
 └─ T2 finalize (handoff.py read side + combine/upsert/outputs)
     └─ T3 CLI wiring (--skills-fit-results; --stage all stops after prepare)
         └─ CHECKPOINT 1 (old + new paths coexist, full pytest green, human review)
             └─ T4 delete API path + rework stage-4 integration tests
                 └─ CHECKPOINT 2 (no anthropic anywhere, pytest green)
                     ├─ T5 SKILL.md          ──┐  (T5 ∥ T6 parallelizable)
                     └─ T6 calibration set   ──┴─ T7 E2E proof run + CLAUDE.md
```

Vertical-slicing note: T1+T2 together form the one real user path ("a pending job gets a
score into the DB and shortlist"). They're split because each is independently testable
at M size, and T1's output (a real pending file) can be hand-fed into T2 during
development.

## Task List

### Phase 1 — The handoff boundary (old API path still intact)

## Task 1: Stage 4 prepare — emit `skills_fit_pending_<user>.json`

**Description:** Create `src/rcip/handoff.py` with `trim_jd(text) -> str` (collapse
whitespace, cap at `RCIP_JD_MAX_CHARS` env var, default 6000 chars) and
`write_pending_file(user, resume_text, job_rows) -> path | None` (None when nothing is
pending). Add a prepare path to `stage4_scoring.py`: per user — extract resume (keep the
existing hard-stop on failure), select jobs via the existing `_jobs_needing_scoring`,
write the pending file; on empty pending, regenerate output files via the existing
`_write_user_output` + `write_shortlist` and say so.

**Acceptance criteria:**
- [ ] Pending file matches the spec schema: `user`, `generated_at`, `resume_text`,
      `jobs[]` with `job_id` / `job_title` / `employer_name` / `job_description_text`
- [ ] Only unscored (job, user) pairs are included; JDs are trimmed and capped
- [ ] Empty pending short-circuits to output regeneration (no file written, message printed)

**Verification:**
- [ ] New `tests/test_stage4_prepare.py` passes: schema, exclusion of already-scored
      pairs, trim cap, resume embedded once, empty short-circuit, resume-failure
      hard-stop (reuse the fixture-seeding pattern from `test_stage4_integration.py`)
- [ ] Full `pytest` stays green

**Dependencies:** None

**Files likely touched:** `src/rcip/handoff.py` (new), `src/rcip/stages/stage4_scoring.py`,
`tests/test_stage4_prepare.py` (new)

**Estimated scope:** M

## Task 2: Stage 4 finalize — validate results, combine, upsert, write outputs

**Description:** Add `read_results_file(path, pending_job_ids) -> (valid, rejected)` to
`handoff.py` with per-record rejection reasons. Add a finalize path to
`stage4_scoring.py`: refactor `_score_one_job` to take `(skills_fit_score,
skills_rationale)` as arguments (API call removed from its body; the legacy callsite
adapts temporarily so the old path still works until Task 4), recompute deterministic
sub-scores, `combine_scores`, upsert `scored_jobs`, write JSON + shortlist, `log_run`
with `scored/rejected/pending` counts, print a summary line.

**Acceptance criteria:**
- [ ] Valid results ingest and re-ingest idempotently (same file twice = no change)
- [ ] Unknown `job_id` / non-numeric score / empty rationale rejected with a per-record
      error line; out-of-range scores clamped to 0–100
- [ ] Partial results leave remaining jobs pending (they reappear in the next prepare)

**Verification:**
- [ ] New `tests/test_stage4_finalize.py` passes (include one non-ASCII JD/rationale case
      to pin utf-8 handling)
- [ ] Manual: hand-write a 2-job results file against a seeded temp DB, run finalize,
      inspect `stage4_scored_<user>.json` and the shortlist

**Dependencies:** Task 1

**Files likely touched:** `src/rcip/handoff.py`, `src/rcip/stages/stage4_scoring.py`,
`tests/test_stage4_finalize.py` (new)

**Estimated scope:** M

## Task 3: CLI wiring and `--stage all` stop-after-prepare

**Description:** In `cli.py`, add `--skills-fit-results <path>` (only valid with
`--stage 4`, requires `--user`); `--stage 4` dispatches prepare vs finalize on the flag;
`--stage all` runs 1–3 + prepare, then prints pending counts and the exact finalize
command to run next, exiting 0.

**Acceptance criteria:**
- [ ] `--stage all` exits 0 without scoring
- [ ] `--skills-fit-results` without `--user`, or with a stage other than 4, errors clearly
- [ ] Help text matches the new behavior

**Verification:**
- [ ] CLI tests for the new flag/dispatch pass
- [ ] Manual: `python run_pipeline.py --stage 4` against the real DB writes a well-formed
      pending file (one-time schema eyeball)

**Dependencies:** Tasks 1, 2

**Files likely touched:** `src/rcip/cli.py`, `src/rcip/stages/stage4_scoring.py`, tests

**Estimated scope:** S

### Checkpoint 1: Contract proven, nothing deleted yet
- [ ] Full `pytest` green with the anthropic path still importable
- [ ] Hand-fed pending → results → finalize round-trip works on a temp DB
- [ ] Human review before proceeding to deletion

### Phase 2 — Cut over

## Task 4: Delete the API path and rework the stage-4 integration tests

**Description:** Delete `src/rcip/llm_client.py`, `src/rcip/scoring/skills_fit.py`,
`tests/test_skills_fit.py`. Drop `anthropic` from `pyproject.toml`. Remove
`ANTHROPIC_API_KEY` / `RCIP_SKILLS_FIT_MODEL` from `.env.example` (leave the user's
`.env` alone, but note it in the task summary). Remove the `get_client` fail-fast from
Stage 4. Rework `tests/test_stage4_integration.py` to drive
prepare → (synthesized results file) → finalize, preserving its behavioral assertions by
name: per-user score divergence, work-auth gate outranking a better title match,
rerun-scores-nothing, `--user` scoping.

**Acceptance criteria:**
- [ ] `grep -ri anthropic src tests pyproject.toml .env.example` → no hits
- [ ] No test monkeypatches a removed symbol
- [ ] The four named behavioral assertions survive in the reworked integration test

**Verification:**
- [ ] `pip uninstall anthropic` in the venv, then full `pytest` green (proves no hidden
      import)

**Dependencies:** Task 3 (Checkpoint 1 passed)

**Files likely touched:** `src/rcip/llm_client.py` (del), `src/rcip/scoring/skills_fit.py`
(del), `tests/test_skills_fit.py` (del), `tests/test_stage4_integration.py`,
`pyproject.toml`, `.env.example`, `src/rcip/stages/stage4_scoring.py`

**Estimated scope:** M

### Checkpoint 2: v2 Python engine is the only engine
- [ ] Full suite green with `anthropic` uninstalled
- [ ] `--stage all` on the real DB ends at prepare with sensible counts

### Phase 3 — The skill

## Task 5: Write `.claude/skills/rcip-job-search/SKILL.md`

**Description:** Per spec's skill section: preflight → Stages 1–3 (pass through
`--phase`/`--province` from the invocation) → prepare → in-session batch scoring per user
(≤40 jobs/user/run cap, overflow stays pending) → finalize per user → CSV export → run
summary. Guardrails verbatim from spec: hard-stop on resume failure, never guess a score
for a job not read from the pending file, never write the DB directly, surface pipeline
failures instead of improvising in-session, read stdout summaries not data files, don't
echo resume/JD text into the transcript. Target under 150 lines — SKILL.md is loaded
into context on every invocation.

**Acceptance criteria:**
- [ ] Every skill step maps to a CLI command that exists as of Task 3
- [ ] No pipeline logic re-implemented in prose
- [ ] Frontmatter description triggers on invoking `rcip-job-search`

**Verification:**
- [ ] Invoke the skill when nothing is pending → it takes the "nothing new to score" path
      and produces a summary without reading any data files

**Dependencies:** Task 4 (parallelizable with Task 6)

**Files likely touched:** `.claude/skills/rcip-job-search/SKILL.md` (new)

**Estimated scope:** S

## Task 6: Calibration set + calibrate mode

**Description:** Create `tests/calibration/calibration.yaml`: ~10 fixture jobs (including
no-JD, off-domain role, near-perfect match) with `expected: [lo, hi]` ranges and an
embedded fixture resume text (no file dependency). Add the `calibrate` section to
SKILL.md: score fixtures in-session, print a pass/fail table, write nothing to the DB.

**Acceptance criteria:**
- [ ] Ranges are wide on purpose — they catch "the prompt broke" (inverted scale,
      everything 100), not two-point drift
- [ ] Calibrate mode touches no DB or data files

**Verification:**
- [ ] Run `rcip-job-search calibrate` once; all fixtures in range (adjust baseline ranges
      on this first run if a judgment is defensibly outside — record why in the yaml)

**Dependencies:** Task 4 (parallelizable with Task 5)

**Files likely touched:** `tests/calibration/calibration.yaml` (new),
`.claude/skills/rcip-job-search/SKILL.md`

**Estimated scope:** S

### Phase 4 — Proof

## Task 7: End-to-end run + docs truth-up

**Description:** One full skill run scoped to Phase 1 (BC). Diff the shortlist against
the last v1 output for sanity; record the run summary. Update `CLAUDE.md`: describe the
v2 execution model and fix the stale "repository currently contains only spec.md" claim.

**Acceptance criteria:**
- [ ] Run completes with 0 rejected records, or each rejection is explained
- [ ] Shortlist ranking is consistent with v1 modulo skills_fit judgment differences
- [ ] CLAUDE.md matches reality

**Verification:**
- [ ] Human reviews the run summary + shortlist diff — this is the acceptance gate for
      the whole migration

**Dependencies:** Tasks 5, 6

**Files likely touched:** `CLAUDE.md`, run outputs under `data/` (gitignored)

**Estimated scope:** S

### Checkpoint: Complete
- [ ] All acceptance criteria met across T1–T7
- [ ] Zero API spend possible: no `anthropic` import, no `ANTHROPIC_API_KEY` reference
- [ ] Ready for merge review

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| T4's integration-test rework subtly weakens assertions | Med | T4's AC pins the four behavioral assertions to keep, by name |
| Pending file resume text committed accidentally | Med | `data/*.json` already gitignored (verified) |
| Windows default encoding corrupts JSON handoff files | Low | `handoff.py` uses explicit `encoding="utf-8"`; T2 includes a non-ASCII contract test |
| Skill scores drift with model/prompt changes | Low | T6 calibration set, rerun on demand |

## Open Questions

None — scope decisions (Claude does skills_fit only; API path removed entirely; contract
tests + calibration set) were settled with Vincent during the spec rewrite on 2026-07-11.
