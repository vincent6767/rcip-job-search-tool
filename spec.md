# RCIP Job Search Automation — Spec

## Goal
Automate discovery and scoring of job openings at RCIP (Rural Community Immigration
Program) designated employers that match each user's experience, to shortlist LMIA-eligible
roles in rural communities. Output is a reviewable list — no auto-apply.

Pipeline stops after scoring. Manual review and application remain human steps (out of scope).

## Execution model: Claude Code skill, not the Anthropic API

**This is the v2 change.** v1 called the Anthropic API (Haiku) once per (job × user) for the
`skills_fit` sub-score, re-sending the full resume text on every call with no prompt caching.
Three runs cost ~1.47 CAD. The `job-search-run` skill in the `job-search-ai` project proved
the alternative: Claude Code's own in-session reasoning does the fuzzy judgment, consuming
plan usage instead of metered API spend.

v2 division of labor (decided, not open):

| Concern | Where it runs | Why |
|---|---|---|
| Stages 1–3 (regions, employers, jobs) | Python, unchanged | HTTP scraping costs zero tokens and zero dollars; already built and tested |
| Stage 4 deterministic sub-scores (`location`, `title`, `salary`, `work_authorization`) | Python, unchanged | Pure functions, already tested, free |
| Stage 4 `skills_fit` sub-score | **Claude in-session**, batched, via the `rcip-job-search` skill | The only fuzzy judgment; the only thing that cost money |
| Score combination, DB writes, shortlist, CSV export | Python | Validation, dedup, and idempotency belong in tested code |

The direct API path is **removed entirely**: delete `src/rcip/llm_client.py`, the API call in
`src/rcip/scoring/skills_fit.py`, the `anthropic` dependency, and `ANTHROPIC_API_KEY` from
`.env.example`. There is no headless fallback — `skills_fit` is only scored inside a Claude
Code session. This guarantees zero surprise API spend.

## App workflow (what a run looks like)

1. User invokes the `rcip-job-search` skill in a Claude Code session.
2. The skill runs Stages 1–3 via `python run_pipeline.py` (Bash calls — no page content
   enters Claude's context).
3. Stage 4 *prepare* emits, per user, a pending file of jobs that still need `skills_fit`
   (resume text included once, job descriptions pre-trimmed by Python).
4. Claude reads each pending file and batch-scores `skills_fit` for every job in-session,
   writing a compact results file.
5. Stage 4 *finalize* validates the results, recomputes the four deterministic sub-scores,
   combines with configured weights, upserts the DB, and writes
   `data/stage4_scored_<user>.json` + `data/shortlist_<user>.md`.
6. The skill runs the CSV export (F5) and reports a run summary (counts per stage,
   scored/rejected/still-pending, anything flagged).

## Two users: Vincent and Stany
- Stages 1–3 are user-agnostic — the same job pool applies to both people — so they run
  **once, shared**, regardless of how many users are configured.
- Stage 4 runs **once per user**, since skills, target titles, and salary threshold differ
  per person. One pending file, one in-session scoring pass, and one finalize per user.
- `users.yaml` config, one entry per user:
  ```yaml
  users:
    vincent:
      resume_path: "D:\\Claude Root Folder\\Master Resume\\Vincent Resume - Master.pdf"
      target_titles: ["Technical Program Manager", "Product Manager", "TPM"]
      min_salary: 50000   # CAD/year
    stany:
      resume_path: "D:\\Claude Root Folder\\Master Resume\\Stany Sari Resume - Master.pdf"
      target_titles: ["Administrator", "Assistant", "Line Cook"]
      min_salary: 24000   # CAD/year
  ```
  Resume extension is auto-detected per user (`.pdf`/`.docx`), and extraction is cached by
  file content hash so unchanged resumes aren't re-parsed.
- Output, per user: `data/stage4_scored_<user>.json` and `data/shortlist_<user>.md` — kept
  separate rather than combined, so each person gets their own actionable review list.
- Adding a third user later should just mean adding an entry to `users.yaml`, no code changes.

## Phased rollout (by province)
Regions in `regions.yaml` get a `phase` field so the pipeline can be scoped to a subset
without touching code:

| Phase | Provinces | Purpose |
|---|---|---|
| 1 | British Columbia | Testbed — validate the adapter pattern, caching, and scoring end-to-end |
| 2 | Alberta, Manitoba, Saskatchewan | Scale out once Phase 1 is proven |
| 3 | Remaining provinces | Full coverage |

- CLI supports `--phase 1` (or `--province BC`) to scope a run; default with no flag is
  "all configured phases so far" (never silently run unconfigured Phase 2/3 regions).
- The skill passes these flags through when the user names a phase/province in their
  invocation.

## Architecture: staged pipeline, each stage cached independently

```
stage1_regions.json -> stage2_employers.json -> stage3_jobs.json
                                                     |
                              stage 4 prepare (python) -> skills_fit_pending_<user>.json
                                                     |
                                Claude scores in-session -> skills_fit_results_<user>.json
                                                     |
                             stage 4 finalize (python) -> stage4_scored_<user>.json
                                                        + shortlist_<user>.md + CSV
```

- Each stage reads the previous stage's output and its own cache, writes new output.
- Re-running a stage must not re-fetch unchanged data — cache by URL + content hash.
- Each stage logs failures per-item (per region / per employer / per job) without halting
  the whole run — gaps are logged as `not_implemented` / `failed`, never silently dropped.
- Local cache/DB is SQLite (avoids JSON-file race conditions on rerun); the stage JSON
  files are exports/views from the DB for readability.
- `--stage <n>` reruns one stage; `--force-refresh` bypasses cache for a stage.
- Each run appends to a run log (timestamp, stage, counts).

## Stage 1: Region Registry — unchanged from v1
Hardcoded, human-maintained `regions.yaml` (not scraped) listing the ~14 RCIP community
sites: `name`, `province`, `phase`, `url`, `employer_list_url`, `intake_status`, `notes`.
Output: `data/stage1_regions.json`.

## Stage 2: Employer Discovery — unchanged from v1
- **Per-site adapter pattern**: each community site gets its own small parser module
  (`adapters/<region_slug>.py`) behind `fetch_employers(region_config) -> list[Employer]`,
  since layouts differ (HTML tables, PDFs, plain lists).
- Missing adapters log `not_implemented` and are skipped, not fatal.
- Cache keyed by region + content hash; log a diff of added/removed employers on rerun.
- Output: `data/stage2_employers.json` — `region`, `employer_name`, `sector`,
  `careers_url`, `first_seen`, `last_seen`.

## Stage 3: Job Discovery — unchanged from v1
- Two sources per employer, tried in order with graceful fallback:
  1. Employer's own careers page (or search-engine discovery if `careers_url` unknown)
  2. Job Bank / Indeed search by employer name
- Respect robots.txt; rate-limit per domain (min 1–2s delay); descriptive User-Agent.
- ATS adapters (Workday, iCIMS, BambooHR, …) for the most common platforms first; generic
  HTML scraping as fallback.
- Diff against cache: mark postings `new` vs `seen` by stable ID (URL, else hash of
  title+employer).
- Output: `data/stage3_jobs.json` — `employer_name`, `region`, `job_title`, `job_url`,
  `job_description_text`, `source`, `posted_date`, `first_seen`, `status`.

## Stage 4: Scoring — split into prepare / Claude / finalize

Only jobs with no `scored_jobs` row for the (job, user) pair are (re)scored — the existing
DB semantics. A job whose `skills_fit` wasn't returned this run simply stays pending and is
retried next run; nothing is guessed and nothing halts.

### 4a. Prepare (`python run_pipeline.py --stage 4 [--user <u>]`)
For each configured (or `--user`-scoped) user:
- Extract resume text (cached by file content hash). **Hard-stop the run if extraction
  fails** — scoring against a missing resume silently produces garbage for every job.
- Select jobs needing scoring; write `data/skills_fit_pending_<user>.json`:
  ```json
  {
    "user": "vincent",
    "generated_at": "2026-07-11T12:00:00Z",
    "resume_text": "...full extracted text, once...",
    "jobs": [
      {
        "job_id": 12,
        "job_title": "Project Coordinator",
        "employer_name": "Acme Forestry Ltd",
        "job_description_text": "...trimmed by python, see Token economy..."
      }
    ]
  }
  ```
- If nothing is pending, skip straight to regenerating the output files (4c's write step)
  and say so — an incremental rerun with no new jobs must cost ~0 tokens.
- Deterministic sub-scores are **not** persisted at prepare time; they're recomputed at
  finalize (pure, cheap functions over DB rows — no staleness, no new tables).

### 4b. Claude scores `skills_fit` (in-session, per the skill)
- Input: the pending file. Output: `data/skills_fit_results_<user>.json`:
  ```json
  {
    "user": "vincent",
    "results": [
      { "job_id": 12, "skills_fit": 78, "rationale": "Strong overlap on X and Y; missing Z." }
    ]
  }
  ```
- One entry per pending job; `skills_fit` is 0–100; `rationale` is 1–2 sentences naming
  specific matched/missing skills (it feeds the output record's `rationale`).
- A job with no usable JD text is scored conservatively with the rationale noting "no job
  description available" — never skipped silently, never given a confident score.

### 4c. Finalize (`python run_pipeline.py --stage 4 --user <u> --skills-fit-results <file>`)
- Validate each result record: known `job_id` from the pending set, numeric score
  (clamped 0–100), non-empty rationale. Rejected records get a per-record error line and
  the job stays pending; partial results files are fine.
- Recompute the four deterministic sub-scores, combine all five with `weights`, upsert
  `scored_jobs`, and write `data/stage4_scored_<user>.json` (sorted by `score` desc) +
  `data/shortlist_<user>.md`.
- Print `N scored, N rejected, N still pending` and append to the run log — the skill
  surfaces these numbers instead of treating "it ran" as success.
- `--stage all` runs Stages 1–3 then 4a (prepare) and stops, printing the pending counts
  and the finalize instruction — it cannot complete scoring without a Claude session, by
  design.

### Sub-scores and weights — unchanged from v1
Five sub-scores (0–100 each), combined via configurable `weights` (must sum to 1.0, in
`weights.yaml`, not hardcoded):

```yaml
weights:
  location: 0.30            # strategic gate: in an RCIP-designated rural region?
  work_authorization: 0.30  # strategic gate: LMIA/sponsorship signal — the whole point
  title: 0.15               # match against the user's target titles
  skills_fit: 0.15          # resume vs. JD overlap — Claude in-session (v2 change)
  salary: 0.10              # vs. the user's configured minimum
```

`location` and `work_authorization` outweigh the others because they're eligibility gates
for this strategy — a strong skills/title/salary match with no RCIP/LMIA fit doesn't serve
the goal. `location`, `title`, `salary`, `work_authorization` remain the existing
deterministic Python implementations.

### Output record (per job) — unchanged from v1
`title`, `company`, `city`, `remote`, `region`, `job_url`, `score`, `score_breakdown`,
`salary`, `salary_estimated`, `work_authorization`, `rationale`, `source`.

## The `rcip-job-search` skill

Lives at `.claude/skills/rcip-job-search/SKILL.md` in this repo. It orchestrates; it does
not re-implement pipeline logic — every fetch, parse, dedup, and DB write stays in tested
Python invoked via Bash. Keep SKILL.md lean (target under ~150 lines): it is loaded into
context on every invocation, so rationale and background live here in spec.md, not there.

Skill steps:
1. **Preflight**: confirm venv/deps available; run Stages 1–3
   (`python run_pipeline.py --stage 1|2|3`, passing through any `--phase`/`--province` the
   user named). Read only the printed per-stage count lines — never the stage JSON files.
2. **Prepare**: run Stage 4 prepare. If every user's pending list is empty, regenerate
   outputs, report "nothing new to score", and stop.
3. **Score**: for each user with pending jobs, read the pending file, score all jobs in
   one batched pass (subject to the per-run cap below), and write the results file
   directly. Do not echo resume or JD text back into the visible transcript.
4. **Finalize**: run Stage 4 finalize per user; read its `scored / rejected / pending`
   summary. If anything was rejected, say why.
5. **Export**: run `python run_pipeline.py --stage export` (F5 CSV).
6. **Summary**: report per-stage counts, per-user scored/rejected/still-pending, top few
   new shortlist entries, and any `not_implemented`/`failed` gaps worth flagging.

Guardrails (mirroring lessons from `job-search-run`):
- **Hard-stop on resume failure** — prepare already enforces this; the skill must not
  work around it.
- **Never guess a score for a job it didn't actually read** from the pending file.
- **Never write to the DB directly** — all writes go through finalize's validation.
- If a pipeline command fails, surface the error and stop rather than improvising the
  stage's job in-session (that silently converts a free Python step into a token spend).

## Token economy (the point of v2)

Design rules, in priority order:

1. **Python trims before Claude reads.** Prepare writes `job_description_text` already
   cleaned: whitespace collapsed, boilerplate stripped, capped at `RCIP_JD_MAX_CHARS`
   (default 6000 chars ≈ 1.5K tokens; env-configurable). Claude never pays for content
   Python could have removed.
2. **Resume enters context once per user per run** — embedded once in the pending file,
   not repeated per job. (v1 re-sent it on every API call; this was most of the $1.47.)
3. **Incremental by default.** Only unscored (job, user) pairs appear in pending files, so
   a rerun with no new postings costs approximately zero tokens end-to-end.
4. **Batch, don't loop.** All of a user's pending jobs are scored in one reasoning pass,
   with one compact JSON result line per job — no per-job narration, no re-pasting JD
   excerpts to "show work". The rationale field is the only prose per job.
5. **Per-run cap**: default max 40 jobs scored per user per invocation. Overflow stays
   pending for the next run (the pending/finalize contract makes this free). Exceed only
   if the user explicitly asks for a full sweep. RCIP volume is expected to be low, so the
   cap is insurance against a first-run or `--force-refresh` blowout, not a daily
   constraint.
6. **Skill reads summaries, not data files.** Stage counts come from stdout; the pending
   file is the only pipeline data Claude opens, and the results file the only one it
   writes. `stage3_jobs.json`, the DB, and the CSV are never read into context during a
   normal run.
7. **Model choice**: scoring quality at Haiku level was acceptable in v1, so the skill
   works fine on whatever model the session runs; no special model requirement.

## Testing

Three layers, matching what can and can't be deterministic:

1. **Existing pytest suite — unchanged.** Stages 1–3, adapters, cache, config, resume
   extraction, deterministic sub-scores, combine/weights, CSV export. Tests for the v1 API
   client (`llm_client`, API-based `skills_fit`) are deleted along with the code.
2. **Contract tests (new, pytest)** on the prepare/finalize boundary — this is where a
   non-deterministic scorer meets deterministic code, so the contract is what must be
   airtight:
   - Prepare: pending file schema; only unscored (job, user) pairs included; JD trimming
     and char cap applied; resume embedded; empty-pending short-circuit; hard-stop on
     resume extraction failure.
   - Finalize: valid results ingest and upsert idempotently (re-ingesting the same file
     changes nothing); unknown `job_id` rejected with a per-record error; out-of-range
     scores clamped; non-numeric score / empty rationale rejected; partial results leave
     the rest pending; rejected jobs remain pending for the next run.
   - `--stage all` stops after prepare with the correct message and exit code 0.
3. **Calibration set (new, run on demand — not CI).** `tests/calibration/calibration.yaml`
   holds ~10 fixture jobs (realistic JDs, including edge cases: no JD text, off-domain
   role, near-perfect match) with an expected `skills_fit` range per fixture user (e.g.
   `expected: [60, 85]`). Invoking the skill as `rcip-job-search calibrate` scores the
   fixtures in-session against a fixture resume, compares against the ranges, and prints a
   pass/fail table — **writes nothing to the DB**. Run it after any change to the skill's
   scoring instructions, or when shortlist scores start looking off. Ranges are wide on
   purpose: they catch "the prompt broke" (inverted scale, everything 100), not two-point
   drift.

## Additional features
- **F5: CSV export — unchanged.** `python run_pipeline.py --stage export` converts
  `stage4_scored_<user>.json` to CSV (all output-record fields, one row per job) for
  Google Sheets. The skill runs it as its last pipeline step.
- F4 (web UI for tracking application status) remains deferred/out of scope.

## Runtime & scheduling
- The **skill is the primary entry point** for a full run (it's the only way `skills_fit`
  gets scored).
- The Python CLI remains directly runnable for everything else: stages 1–3 on cron/Task
  Scheduler still make sense (they're free and Claude-independent); a scheduled run leaves
  pending files ready for the next skill invocation to score cheaply.
- SQLite for cache/DB; stage JSON files are exports/views from the DB.
- Every stage (including finalize) appends counts to the run log.

## Config / secrets
- `regions.yaml` — Stage 1 region registry, with `phase` for rollout gating.
- `users.yaml` — per-user `resume_path`, `target_titles`, `min_salary`.
- `weights.yaml` — scoring weights (sum to 1.0).
- `.env` — rate-limit settings, `RCIP_JD_MAX_CHARS`. **`ANTHROPIC_API_KEY` is gone** —
  nothing in v2 needs an API key.

## Explicit non-goals
- No auto-apply, no auto-generated cover letters.
- No guarantee of full coverage — gaps are logged (`not_implemented` / `failed`), never
  silent.
- No judgment on LMIA legal eligibility — `work_authorization` is a heuristic signal only.
- No headless/API scoring path — if that need returns, it's a new decision, not a latent
  code path to maintain.

## Migration plan (v1 → v2, in implementation order)

1. **Split Stage 4** into prepare/finalize in `stage4_scoring.py`: pending-file emission,
   results validation/ingest, deterministic recompute at finalize. CLI:
   `--skills-fit-results <file>` flag; `--stage all` stops after prepare.
2. **Contract tests** for everything in Testing layer 2 — written against the new
   boundary before the old path is deleted, so the cutover is verified.
3. **Delete the API path**: `llm_client.py`, the API call in `scoring/skills_fit.py`
   (keep any pure helpers, e.g. JSON parsing/clamping, if finalize reuses them), the
   `anthropic` dependency in `pyproject.toml`, `ANTHROPIC_API_KEY` in `.env.example`, and
   the v1 tests that covered them.
4. **Write the skill** at `.claude/skills/rcip-job-search/SKILL.md` (checked into this
   repo), including the calibrate mode.
5. **Calibration set** fixtures + a real calibrate run to baseline the ranges.
6. **End-to-end proof**: one full skill run on Phase 1 (BC), compare the shortlist
   against the last v1 output for sanity, and record the run summary.
7. Update `CLAUDE.md` to describe the v2 execution model (it also still says the repo
   contains no code — fix that while in there).
