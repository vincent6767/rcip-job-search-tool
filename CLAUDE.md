# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status

The pipeline is implemented and has run end-to-end (Stages 1–4, CSV export) for both users.
`spec.md` is the source of truth for what to build; read it in full before starting
significant implementation work. This file summarizes the architectural decisions from that
spec so they aren't re-derived (or contradicted) on each build session. When code exists,
prefer what the code actually does over this summary if the two disagree, and update both
files accordingly.

## Execution model: `rcip-job-search` skill, not the Anthropic API

Stages 1–3 (scraping) and the four deterministic Stage 4 sub-scores run as plain, tested
Python (`run_pipeline.py`) — zero tokens, zero API spend. The only fuzzy judgment,
Stage 4's `skills_fit` sub-score (resume vs. job description), is scored **in-session by
Claude Code** via the `.claude/skills/rcip-job-search/SKILL.md` skill, not by an API call.

Stage 4 is split into prepare/finalize around that handoff:
- **Prepare** (`python run_pipeline.py --stage 4 [--user <u>]`, or the tail end of
  `--stage all`) writes `data/skills_fit_pending_<user>.json` (resume text once + per-job
  `job_id`/title/employer/pre-trimmed JD) and prints the exact finalize command.
- **Claude** reads the pending file and writes `data/skills_fit_results_<user>.json`
  (`job_id`, `skills_fit` 0–100, `rationale`), capped at 40 jobs/user/run; overflow stays
  pending for the next invocation.
- **Finalize** (`--stage 4 --user <u> --skills-fit-results <file>`) validates every record,
  recomputes the deterministic sub-scores, combines with configured weights, upserts the DB,
  and writes `data/stage4_scored_<user>.json` + `data/shortlist_<user>.md`.

There is no headless/API fallback for `skills_fit` — `src/rcip/llm_client.py`, the old
`scoring/skills_fit.py` API call, the `anthropic` dependency, and `ANTHROPIC_API_KEY` have
been removed entirely. This guarantees zero surprise API spend; `skills_fit` only gets
scored inside a Claude Code session.

## What this tool does

Automates discovery and scoring of job openings at RCIP (Rural Community Immigration Program)
designated employers, to shortlist LMIA-eligible roles in rural communities for two users
(Vincent and Stany). Output is a reviewable shortlist — the pipeline stops after scoring;
applying and manual verification are explicitly out of scope.

## Architecture: staged pipeline, each stage cached independently

```
stage1_regions.json -> stage2_employers.json -> stage3_jobs.json -> stage4_scored_<user>.json
```

- Each stage reads the previous stage's output plus its own cache, and writes new output.
  Re-running a stage must not re-fetch unchanged data — cache by URL + content hash.
- Each stage logs failures per-item (per region / per employer / per job) without halting
  the whole run — gaps are logged as `not_implemented` / `failed`, never silently dropped.
- Local cache/DB is SQLite (avoids JSON-file race conditions on rerun); the stage JSON files
  are generated as exports/views from the DB for readability.
- CLI entry point: `python run_pipeline.py --stage all`, with `--stage <n>` to rerun a single
  stage and `--force-refresh` to bypass cache for a stage.
- `--phase 1` / `--province BC` scopes a run to a subset of `regions.yaml`. Default (no flag)
  is "all configured phases so far" — never silently run unconfigured Phase 2/3 regions.
- Each run appends to a run log (timestamp, stage, counts: regions processed, employers
  found/new, jobs found/new, jobs scored).

### Stage 1 — Region Registry
Hardcoded, human-maintained `regions.yaml` (not scraped) listing the ~14 RCIP community sites:
`name`, `province`, `phase`, `url`, `employer_list_url`, `intake_status`, `notes`. Scraping
canada.ca for this is considered low-value/brittle — keep it as config.

### Stage 2 — Employer Discovery
**Per-site adapter pattern**: each community site gets its own small parser module
(`adapters/<region_slug>.py`) behind a shared interface `fetch_employers(region_config) ->
list[Employer]`, since layouts differ (HTML tables, PDFs, plain lists). Missing adapters log
`not_implemented` and are skipped, not fatal. Cache by region + content hash; log a diff of
added/removed employers on rerun.

### Stage 3 — Job Discovery
Two sources tried in order with graceful fallback: (1) employer's own careers page (or a
search-engine query if `careers_url` is unknown), (2) Job Bank / Indeed search by employer
name. Build explicit adapters for the 2–3 most common ATS platforms (Workday, iCIMS,
BambooHR, ...) first since they recur across employers; generic HTML scraping is the fallback.
Respect robots.txt, rate-limit per domain (1–2s min delay), use a descriptive User-Agent.
Diff against cache to mark postings `new` vs `seen` by stable ID (URL, else hash of
title+employer).

### Stage 4 — Scoring
Runs once per user (unlike stages 1–3, which are user-agnostic and run once, shared) against
the same `stage3_jobs.json`, since target titles/skills/salary threshold differ per person.
Only `new` and unscored `seen` jobs get (re)scored. Resume text extraction is cached
separately from the per-job scoring. Auto-detect resume file extension per user rather than
hardcoding a format. Split into prepare/Claude/finalize — see "Execution model" above.

Five sub-scores (0–100 each), combined via configurable `weights` (must sum to 1.0, kept in
config, not hardcoded):
- `location` (0.30) — strategic gate: is the job in an RCIP-designated rural region.
- `work_authorization` (0.30) — strategic gate: LMIA/sponsorship signal in the posting; this
  is the entire point of the RCIP angle (LMIA → spouse's MSP extension).
- `title` (0.15) — match against the user's target titles.
- `skills_fit` (0.15) — resume vs. JD overlap, judged in-session by Claude (see "Execution
  model") rather than keyword matching, given low job volume.
- `salary` (0.10) — vs. the user's configured minimum-acceptable salary.

`location` and `work_authorization` outweigh the others because they're eligibility gates for
this strategy, not "nice to have more of" — don't let a strong skills/title/salary match
outweigh a job with no RCIP/LMIA fit.

Per-job output record fields: `title`, `company`, `city`, `remote`, `region`, `job_url`,
`score`, `score_breakdown`, `salary`, `salary_estimated`, `work_authorization`, `rationale`,
`source`. Output is `data/stage4_scored_<user>.json` (sorted descending by `score`) plus a
human-readable `shortlist_<user>.md` — the two users' outputs are kept separate rather than
combined so each gets their own actionable review list.

### F5 — CSV export
Plain format conversion of `stage4_scored_<user>.json` to CSV (all output-record fields,
one row per job) for import into Google Sheets — no new fields or logic. (F4, a web UI for
tracking application status, is explicitly deferred/out of scope.)

## Config files (all human-edited, not generated)

- `regions.yaml` — Stage 1 region registry, includes `phase` for rollout gating.
- `users.yaml` — one entry per user: `resume_path`, `target_titles`, `min_salary`. Adding a
  third user should require only a new entry here, no code changes.
- Scoring `weights` config (see Stage 4).
- `.env` — DB path, rate-limit settings, `RCIP_JD_MAX_CHARS` (JD trim cap for the
  skills_fit handoff file). No API keys — see "Execution model" above.

## Phased rollout

`regions.yaml` entries carry a `phase` so the pipeline can be scoped without code changes:

| Phase | Provinces | Purpose |
|---|---|---|
| 1 | British Columbia | Testbed — validate adapter pattern, caching, scoring end-to-end |
| 2 | Alberta, Manitoba, Saskatchewan | Scale out once Phase 1 is proven |
| 3 | Remaining provinces | Full coverage |

## Suggested build order

1. Region registry config (`regions.yaml` with `phase`/province) + DB schema for all 4
   stages + `users.yaml`.
2. Stage 2 adapters for Phase 1 (BC) regions only.
3. Stage 3 for those same BC employers (careers page + Job Bank fallback).
4. Stage 4 scoring against both users' resumes, with `shortlist_<user>.md` output.
5. Once Phase 1 is proven end-to-end, build Stage 2/3 adapters for Phase 2 (AB, MB, SK),
   then Phase 3 (remaining provinces).
