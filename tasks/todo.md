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
- [x] `--stage all` on real DB ends at prepare with sensible counts: 14 regions,
      266 employers, 163 jobs, 84 pending skills_fit per user, exit 0. (Required
      fixing a pre-existing stage-3 FK crash first — Vincent chose soft-delete:
      postings gone from their source are marked status='removed', scoring history
      survives, Stage 4 excludes them; commit c9c7ab7 with 5 tests.)

## Phase 3 — The skill (T5 ∥ T6)
- [x] Task 5: `.claude/skills/rcip-job-search/SKILL.md` — orchestration steps, guardrails,
      40-job/user/run cap, 113 lines. (The empty-pending invocation check is deferred to
      Task 7's rerun — 84 real jobs are currently pending, and a new project skill only
      loads in a fresh session.) (S)
- [x] Task 6: `tests/calibration/calibration.yaml` (10 fixtures incl. no-JD, off-domain,
      near-perfect; embedded fixture resume) + calibrate mode in SKILL.md, no DB writes.
      First calibrate run: 10/10 in range, baseline recorded in the yaml (S)

## Phase 4 — Proof
- [ ] Task 7: Full skill run on Phase 1 (BC); shortlist diff vs v1; update CLAUDE.md
      (v2 model + fix stale "no code" claim) (S)

## Checkpoint — complete
- [ ] All acceptance criteria met; zero API spend possible; ready for merge review
