---
name: rcip-job-search
description: Run the RCIP job-search pipeline — discover jobs at RCIP designated employers via the Python stages, score pending jobs' skills_fit in-session against each user's resume, finalize into the DB, and export shortlists + CSV. Use when the user invokes /rcip-job-search or asks to run the RCIP pipeline. Pass "calibrate" to check scoring judgment against the fixture set instead of running the pipeline.
---

# /rcip-job-search

Orchestrates the pipeline in spec.md. Every fetch, parse, dedup, and DB write happens in
tested Python invoked via Bash — this skill's only in-session job is the `skills_fit`
judgment (resume vs. job description), which replaced the v1 Anthropic API call. Python
entry point: `.venv/Scripts/python.exe run_pipeline.py` from the repo root.

If the argument is `calibrate`, skip to **Calibrate mode** at the bottom.

## Step 1: Run discovery + prepare

```
.venv/Scripts/python.exe run_pipeline.py --stage all
```

Append `--phase N` or `--province XX` only if the user named one. This runs Stages 1–3
(regions, employers, jobs) then Stage 4 prepare, which writes
`data/skills_fit_pending_<user>.json` per user and prints the exact finalize command.

- Read only the printed `[stage N]` summary lines. Never open `stage*_jobs.json`, the
  DB, or the CSV — stdout has everything this skill needs.
- If a stage fails (traceback), surface the error and **stop**. Do not improvise the
  stage's work in-session — that converts a free Python step into token spend.
- If prepare printed "nothing new to score" for every user, skip to Step 4.

## Step 2: Score skills_fit in-session (per user with a pending file)

Read `data/skills_fit_pending_<user>.json` — the only pipeline data file you may open.
It contains the user's resume text once, plus per-job `job_id`, `job_title`,
`employer_name`, and a pre-trimmed `job_description_text`.

- **Cap: score at most 40 jobs per user per invocation** (take them in file order).
  Overflow simply stays pending for the next run — say so in the summary. Exceed the
  cap only if the user explicitly asked for a full sweep.
- For each job, judge how well the resume matches the JD — responsibilities, required
  skills, seniority — as genuine overlap, not keyword count. Produce `skills_fit`
  (0–100 integer) and a 1–2 sentence `rationale` naming specific matched or missing
  skills.
- A job with no usable `job_description_text` gets a conservative score and a rationale
  noting "no job description available" — never skip it silently, never score it
  confidently.
- Work compactly: no per-job narration in your visible response, and never echo resume
  or JD text back into the transcript. The rationale field is the only prose per job.

Write `data/skills_fit_results_<user>.json` (utf-8):

```json
{
  "user": "<user>",
  "results": [
    { "job_id": 12, "skills_fit": 78, "rationale": "Strong overlap on X and Y; missing Z." }
  ]
}
```

One entry per scored job. `job_id` must come from the pending file — never guess a
score for a job you didn't read there.

## Step 3: Finalize (per user)

```
.venv/Scripts/python.exe run_pipeline.py --stage 4 --user <user> --skills-fit-results data/skills_fit_results_<user>.json
```

Finalize validates every record (unknown ids, non-numeric scores, and empty rationales
are rejected per-record), recomputes the deterministic sub-scores, combines with the
configured weights, and writes `data/stage4_scored_<user>.json` +
`data/shortlist_<user>.md`. Read its `N scored, N rejected, N still pending` line — if
anything was rejected, report why rather than treating "it ran" as success.

## Step 4: Export CSV

```
.venv/Scripts/python.exe run_pipeline.py --stage export
```

## Step 5: Run summary

Report, from the stdout you already collected:
- Per-stage counts (regions, employers, jobs found)
- Per user: scored / rejected / still pending (and whether the 40-job cap kicked in)
- The top few shortlist entries — you may read only the first ~20 lines of each
  `data/shortlist_<user>.md` for this, nothing more
- Anything worth flagging: rejected records, `not_implemented` regions, stages that
  found nothing

## Guardrails

- Prepare hard-stops when a resume file is missing or unreadable. **Do not work around
  it** — skills_fit against a missing resume silently produces garbage for every job.
- Never write to the DB or the stage output files directly; every write goes through
  the pipeline commands above.
- All file paths and user names come from the pipeline's stdout — never hardcode a
  user list here; users.yaml is the source of truth and prepare iterates it.

## Calibrate mode (`/rcip-job-search calibrate`)

Sanity-checks in-session scoring judgment after any change to this skill's scoring
instructions. **Writes nothing to the DB and runs no pipeline commands.**

1. Read `tests/calibration/calibration.yaml`: a fixture resume plus ~10 fixture jobs,
   each with an `expected: [lo, hi]` skills_fit range and a `why` note.
2. Score each fixture job against the fixture resume using exactly the Step 2 judgment
   rules (including the no-JD rule).
3. Print a table: job id | title | expected range | your score | PASS/FAIL, then a
   verdict. Any FAIL means the scoring instructions or the ranges need attention —
   ranges are wide on purpose, so a FAIL is signal, not noise. Do not edit the yaml to
   make a run pass; flag the mismatch to the user instead.
