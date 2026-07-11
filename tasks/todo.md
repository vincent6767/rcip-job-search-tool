# Todo: v1 → v2 Migration (API scoring → rcip-job-search skill)

See `tasks/plan.md` for full task descriptions, acceptance criteria, and verification.

## Phase 1 — Handoff boundary (old API path still intact)
- [x] Task 1: Stage 4 prepare — `handoff.py` (trim_jd, write_pending_file) + prepare path
      in `stage4_scoring.py` + `tests/test_stage4_prepare.py` (M)
- [x] Task 2: Stage 4 finalize — `read_results_file` validation + finalize path
      (recompute deterministic sub-scores, combine, upsert, outputs, run log) +
      `tests/test_stage4_finalize.py` (M)
- [x] Task 3: CLI wiring — `--skills-fit-results` flag; `--stage all` stops after prepare
      with pending counts + finalize instruction (S)

## Checkpoint 1 — contract proven, nothing deleted
- [x] Full pytest: no new failures (25 new tests pass; 6 failures pre-date this branch —
      stage-3 job_bank parsing + west_kootenay adapter fixture mismatch, unrelated to
      Stage 4, flagged for a separate task)
- [x] Manual pending → results → finalize round-trip on a temp DB copy: 1 scored,
      unknown job_id rejected per-record, 1 left pending — matches spec 4c
- [ ] Human review before deletion

## Phase 2 — Cut over
- [x] Task 4: Delete API path (`llm_client.py`, `scoring/skills_fit.py`,
      `tests/test_skills_fit.py`, `anthropic` dep, env vars) + rework
      `test_stage4_integration.py` to prepare→results→finalize, keeping: per-user score
      divergence, work-auth gate, rerun-scores-nothing, `--user` scoping (M)

## Checkpoint 2 — v2 engine only
- [x] Full pytest green with `anthropic` uninstalled (123 passed; same 6 pre-existing
      stage-2/3 parser failures); `grep -ri anthropic` → zero hits
- [ ] `--stage all` on real DB ends at prepare — BLOCKED by a pre-existing stage-3 bug:
      `DELETE FROM jobs` for postings removed at the source violates the
      `scored_jobs.job_id` FK once a scored job disappears (stage3_jobs.py:70-74).
      Needs a product decision: cascade-delete scored history vs soft-delete
      (status='removed'). Stages 1-2 ran clean (14 regions, 266 employers); Stage 4
      prepare verified separately on the real DB (short-circuits, 79 total).

## Phase 3 — The skill (T5 ∥ T6)
- [ ] Task 5: `.claude/skills/rcip-job-search/SKILL.md` — orchestration steps, guardrails,
      40-job/user/run cap, <150 lines (S)
- [ ] Task 6: `tests/calibration/calibration.yaml` (~10 fixtures, wide expected ranges,
      embedded fixture resume) + calibrate mode in SKILL.md, no DB writes (S)

## Phase 4 — Proof
- [ ] Task 7: Full skill run on Phase 1 (BC); shortlist diff vs v1; update CLAUDE.md
      (v2 model + fix stale "no code" claim) (S)

## Checkpoint — complete
- [ ] All acceptance criteria met; zero API spend possible; ready for merge review
