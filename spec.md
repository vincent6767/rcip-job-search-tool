# RCIP Job Search Automation — Spec

## Goal
Automate discovery and scoring of job openings at RCIP (Rural Community Immigration
Program) designated employers that match Vincent's experience, to shortlist LMIA-eligible
roles in rural communities. Output is a reviewable list — no auto-apply.

Pipeline stops after scoring. Manual review and application remain human steps (out of scope).

## Scope: Stages 1–4 only
1. Region Registry — list of RCIP community sites
2. Employer Discovery — designated employers per region
3. Job Discovery — open positions per employer
4. Scoring — match jobs against each user's resume, output a ranked shortlist per user

Out of scope: manual verification, applying, cover letters.

## Two users: Vincent and Stany
- Stages 1–3 (region registry, employer discovery, job discovery) are user-agnostic — the
  same job pool applies to both people — so they run **once, shared**, regardless of how
  many users are configured.
- Stage 4 (scoring) runs **once per user** against the same `stage3_jobs.json`, since
  skills, target titles, and salary threshold differ per person.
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
  (Stany's resume is a `.pdf`; Stage 4 should still auto-detect extension per user rather
  than hardcode a format, since Vincent's resume file type isn't confirmed yet.)
- Output, per user: `data/stage4_scored_<user>.json` and `shortlist_<user>.md` — kept
  separate rather than combined, so each person gets their own actionable review list.
- Adding a third user later should just mean adding an entry to `users.yaml`, no code changes.

## Phased rollout (by province)
Regions in `regions.yaml` get a `phase` field so the pipeline can be scoped to a subset
without touching code:

| Phase | Provinces | Purpose |
|---|---|---|
| 1 | British Columbia | Testbed — validate the adapter pattern, caching, and scoring end-to-end on a small, easy-to-verify set before scaling |
| 2 | Alberta, Manitoba, Saskatchewan | Scale out once Phase 1 is proven |
| 3 | Remaining provinces | Full coverage |

- CLI supports `--phase 1` (or `--province BC`) to scope a run to a subset of regions;
  default with no flag is "all configured phases so far" (i.e. don't silently run
  unconfigured Phase 2/3 regions before they're built).
- Build order updated accordingly (see "Suggested build order" below) — Phase 1 build-out
  now doubles as the pilot mentioned in the original build order, since BC's regions are
  the initial small set to prove the adapter pattern on.

## Architecture: staged pipeline, each stage cached independently

```
stage1_regions.json   -> stage2_employers.json   -> stage3_jobs.json   -> stage4_scored.json
```

- Each stage reads the previous stage's output and its own cache, writes new output.
- Re-running a stage should not re-fetch unchanged data — cache by URL + content hash.
- Each stage logs failures per-item (per region / per employer) without halting the whole run.
- A `--stage` flag lets you rerun just one stage; a `--force-refresh` flag bypasses cache for a stage.

## Stage 1: Region Registry
- Source: the RCIP job-offer page (canada.ca) listing the ~14 community sites, plus each
  community's own website URL.
- Since these community URLs rarely change, hardcode the initial list of regions + URLs +
  intake-window info in a config file (`regions.yaml`), not scraped live. Scraping canada.ca
  for this is low value and brittle — human-maintained config is more reliable here.
- Fields per region: `name`, `province`, `url`, `employer_list_url` (if different),
  `intake_status` (open/closed/unknown), `notes`.
- Output: `data/stage1_regions.json`

## Stage 2: Employer Discovery
- For each region, fetch its designated-employer page and extract employer names
  (+ sector, + careers page URL if listed).
- **Per-site adapter pattern**: each community site gets its own small parser module
  (`adapters/<region_slug>.py`) since layouts differ (some HTML tables, some PDFs, some
  plain lists). A shared interface: `fetch_employers(region_config) -> list[Employer]`.
- If a region's adapter isn't built yet, log it as `not_implemented` and skip — don't
  block the rest of the pipeline.
- Cache keyed by region + content hash of the source page, so unchanged pages are skipped
  on rerun; a diff of added/removed employers should be logged.
- Output: `data/stage2_employers.json`, fields: `region`, `employer_name`, `sector`,
  `careers_url` (if known), `first_seen`, `last_seen`.

## Stage 3: Job Discovery
- For each employer, look for open positions via two sources, tried in order, with
  graceful fallback if one fails or returns nothing:
  1. Employer's own careers page (if `careers_url` known, or discoverable via a
     search-engine query as fallback)
  2. Job Bank / Indeed search filtered by employer name
- Respect robots.txt; rate-limit requests per domain (e.g. min 1–2s delay); set a
  descriptive User-Agent.
- Employer career pages on common ATS platforms (Workday, iCIMS, BambooHR, etc.) are
  higher-value to support explicitly since they recur across employers — build adapters
  for the 2–3 most common ATS platforms encountered first, generic HTML scraping as fallback.
- Diff against cache: mark each posting `new` or `seen` based on a stable ID (URL, or
  hash of title+employer if URL is unstable).
- Output: `data/stage3_jobs.json`, fields: `employer_name`, `region`, `job_title`,
  `job_url`, `job_description_text`, `source` (careers_page/job_bank/indeed), `posted_date`
  (if available), `first_seen`, `status` (new/seen).

## Stage 4: Scoring
- Input: Vincent's master resume (file path provided at run time, e.g.
  `D:\Claude Root Folder\Master Resume`) + `stage3_jobs.json` (only `new` and unscored
  `seen` jobs need scoring — don't rescore unchanged postings).
- Extract structured skills/experience from the resume once (cache this extraction too).

### Sub-scores (each 0–100), combined into an overall `score` via `weights`
- `location`: is the job in an RCIP-designated rural region at all, and how strong is the
  regional fit (e.g. exact designated employer/region match = 100; ambiguous/remote-from-
  region = lower; outside any RCIP region = 0). This is a strategic gate, not a nice-to-have.
- `title`: how closely the job title matches Vincent's target roles (TPM/PM, etc.)
- `skills_fit`: overlap between resume skills/experience and job description requirements —
  an LLM call per job comparing resume summary vs. JD, preferred over pure keyword matching
  given the low job volume.
- `work_authorization`: classification of LMIA/sponsorship signal in the posting, converted
  to a score (e.g. explicitly LMIA-friendly/sponsorship-open = 100, not mentioned = 50,
  explicitly excludes sponsorship = 0). This is also a strategic gate — it's the entire
  point of the RCIP angle (LMIA → spouse's MSP extension).
- `salary`: how the posted/estimated salary compares to a configurable minimum-acceptable
  threshold (set in config, not hardcoded).

### Weights (config, not hardcoded in code)
```yaml
weights:
  location: 0.30
  work_authorization: 0.30
  title: 0.15
  skills_fit: 0.15
  salary: 0.10
```
`location` and `work_authorization` are weighted higher because they're closer to
eligibility gates for this strategy than "nice to have more of" — a strong skills/title/
salary match that isn't in an RCIP region or shows no LMIA signal doesn't serve the actual
goal. Weights must sum to 1.0; kept in a config file so they're easy to retune after seeing
real output.

### Output record (per job), matches the fields below
```python
[
    "title",
    "company",
    "city",
    "remote",
    "region",              # which RCIP community/region this job qualifies under
    "job_url",             # required for the job to be actionable from the shortlist
    "score",               # overall 0-100, weighted combination of sub-scores
    "score_breakdown",     # dict of the 5 sub-scores above
    "salary",
    "salary_estimated",    # bool: whether `salary` is posted or inferred/estimated
    "work_authorization",  # classification string, e.g. "lmia_friendly" / "not_mentioned" / "excludes_sponsorship"
    "rationale",           # 1-2 sentence explanation: matched/missing skills, why the location/auth score is what it is
    "source",              # careers_page / job_bank / indeed
]
```
- Output: `data/stage4_scored.json`, sorted descending by `score`.
- Also emit a human-readable `shortlist.md` (top N or above a score threshold) for Vincent's
  manual review — this is the handoff artifact into steps 5–6.

## Additional Features
- **F5: Export shortlisted jobs to CSV** (for import into Google Sheets).
  - Done when: running the export command produces a CSV file with all Stage 4 output
    record fields (see above) for the currently shortlisted jobs, one row per job.
  - This is a plain export of `stage4_scored_<user>.json` (or the combined shortlist) to
    CSV — no new fields, no new logic beyond format conversion.

(F4 — a Web UI for tracking application status — is deferred for now; it would reopen
part of the "manual review" step currently out of scope, so it's left out of this build.)

## Runtime & scheduling
- CLI script (Python), runnable manually or via cron/Task Scheduler, e.g.:
  `python run_pipeline.py --stage all`
- Local cache/DB: SQLite is enough (avoids JSON-file race conditions on rerun); stage
  JSON outputs can be generated as views/exports from the DB for readability.
- Each run appends to a run log (timestamp, stage, counts: regions processed, employers
  found/new, jobs found/new, jobs scored) so you can see pipeline health over time without
  opening the data files.

## Config / secrets
- `regions.yaml`: hardcoded region list (see Stage 1).
- `.env` or config for: resume file path, rate-limit settings, any API keys (e.g. if using
  Claude API for scoring — reuse ANTHROPIC_API_KEY convention).

## Explicit non-goals (for this spec)
- No auto-apply, no auto-generated cover letters.
- No guarantee of full coverage — some regions/employers will lack adapters initially;
  the system should make gaps visible (logged as `not_implemented` / `failed`), not fail silently.
- No judgment on LMIA legal eligibility — `work_eligibility_flag` is a heuristic signal only.

## Suggested build order for Claude Code
1. Region registry config (with `phase`/province fields) + DB schema for all 4 stages +
   `users.yaml`.
2. Stage 2 adapters for Phase 1 (BC) regions only — validates the adapter pattern on a
   small, known set before scaling.
3. Stage 3 for those same BC employers (careers page + Job Bank fallback).
4. Stage 4 scoring against both users' resumes, with `shortlist_<user>.md` output.
5. Once Phase 1 is proven end-to-end, build Stage 2/3 adapters for Phase 2 (AB, MB, SK),
   then Phase 3 (remaining provinces).