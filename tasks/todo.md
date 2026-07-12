# Todo: Add 3 Communities (North Okanagan-Shuswap, Peace Liard, Claresholm)

See `tasks/plan.md` for full task descriptions, acceptance criteria, and verification.

## Phase 1 — Adapters (one vertical slice per community)
- [ ] Task 1: Fix North Okanagan-Shuswap — `employer_list_url` →
      `/resources-and-policies/` in `regions.yaml`; adapter fetches
      `employer_list_url or url`; rebuild `nos_index.html` fixture from the real
      resources page (employer-list PDF must win over ~25 other PDF links); retune
      PDF fixture only if the June-2026 layout drifted (S)
- [ ] Task 2: Peace Liard adapter — discover the hash-named Wix PDF from
      `/candidates`; pdfplumber parse with row-number anchoring (wrapped rows merge);
      employer_name = Operating-As else legal name; real-PDF + candidates-page
      fixtures; `tests/test_peace_liard_adapter.py` (M)
- [ ] Task 3: Claresholm adapter — parse the "Designated Employers" accordion `<ul>`
      on the homepage; normalize entities/dashes/`�`; split name/sector/status; keep
      HIRING only (drop count logged — open question if Vincent wants keep-all);
      real-homepage fixture; `tests/test_claresholm_adapter.py` (M; ∥ Task 2)

## Checkpoint 1 — all three adapters proven
- [ ] Full pytest green
- [ ] Live `--stage 2`: run log `ok: 4, failed: 0, not_implemented: 10`; employer diff
      shows NOS + ~280 Peace Liard + Claresholm HIRING adds, 0 West Kootenay removals
- [ ] Human review before the volume-heavy Stage 3/4 run

## Phase 2 — Prove it end-to-end
- [ ] Task 4: Full `rcip-job-search` skill run (~550+ employers in Stage 3, longer
      runtime; 40-cap/user skills_fit overflow stays pending → repeat runs, don't
      raise the cap) + docs truth-up: `regions.yaml` header/notes, CLAUDE.md
      phased-rollout framing (Phase 2 has begun with Claresholm) (S)

## Checkpoint — complete
- [ ] All acceptance criteria met across T1–T4; Stages 3–4 untouched
- [ ] Ready for merge review on `add-3-communities`
