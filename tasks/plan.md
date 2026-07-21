# Implementation Plan: Add 3 Communities — North Okanagan-Shuswap, Peace Liard, Claresholm

## Overview

Bring three more RCIP communities into Stage 2 employer discovery. All three already
exist in `regions.yaml`; none currently contributes employers. Live research
(2026-07-11) established the exact state of each:

- **North Okanagan-Shuswap (BC, phase 1)** — adapter exists and its tests pass, but the
  last real run **failed live** (run log 2026-07-11: `ok: 1, failed: 1`; all 266
  employers in `stage2_employers.json` are West Kootenay). Cause confirmed: the dated
  employer-list PDF is no longer linked from the homepage the adapter scans — it moved to
  `/resources-and-policies/` (current file:
  `RCIP-North-Okanagan-Shuswap-Designated-Employer-List-June-30-2026.pdf`). The existing
  `PDF_LINK_PATTERN` regex and date parser still match that filename; only the page
  being fetched is wrong.
- **Peace Liard (BC, phase 1)** — no adapter. The list is a **9-page PDF, 280 employers**
  (columns: `#`, `Legal Business/Organization Name`, `Operating As Name`; some rows wrap
  to two lines) linked from `https://www.nebcimmigration.ca/candidates` at a hash-named
  Wix URL (`/_files/ugd/c6258b_….pdf`) that will change on re-upload — the adapter must
  discover the link from the candidates page, never hardcode it.
- **Claresholm (AB, phase 2)** — no adapter. The list is **plain HTML** on the homepage
  (`https://claresholm-rcip.ca/`): a `<ul>` inside an accordion toggle whose `<h3>` title
  is "Designated Employers", entries shaped `Name – 9, Manufacturing and Utilities –
  HIRING|NOT HIRING` with inconsistent inner markup (`<span>`, `<div>`, HTML entities,
  stray `�`). This is the **first phase-2 adapter** — the default (unscoped) run already
  processes phase-2 regions and logs them `not_implemented`, so registering the adapter
  is all it takes for Claresholm to start flowing; no CLI/phase-gating changes needed.

Stages 3–4 need **no code changes** — they are employer-driven (careers page → Job Bank
fallback) and user-scoped respectively. The new communities only add volume.

## Architecture Decisions

- **One vertical slice per community** — each task takes one region from "no employers"
  to "live Stage 2 run produces employers, with fixture-backed tests", independently
  shippable. This matches the existing per-site adapter pattern (`adapters/<region>.py` +
  `@register`, `Employer(employer_name, sector, careers_url)`).
- **Adapters fetch `employer_list_url` when set, falling back to `url`.** The NOS fix is
  then mostly config: point `employer_list_url` at `/resources-and-policies/`. Same
  pattern gives Peace Liard the `/candidates` page. Keeps "which page has the list" in
  human-maintained `regions.yaml` where it belongs (Stage 1 is config, not scraping).
- **Peace Liard employer name = "Operating As" name, falling back to legal name.**
  Numbered companies ("0731990 B.C. Ltd.") are useless as Job Bank / careers-page search
  terms; "Rona Fort St John" is what a posting will actually say. No sector column exists
  in this PDF → `sector=None`.
- **Claresholm: keep only `HIRING` employers.** The site says verbatim "Please do not
  contact employers who are listed below as not hiring for job offers" — for a job-search
  tool, NOT-HIRING entries are pure noise and Stage 3 would burn rate-limited requests on
  them. Parse the status token explicitly and drop non-HIRING rows (logged count in the
  adapter so the drop is visible, not silent). Flagged for review in Open Questions.
- **Fixtures are rebuilt from the real pages/PDFs**, per this repo's established
  convention (commits 47734a1, 78b8e1a: "Rebuild fixture from the real page; test real
  content"). Each new fixture is a byte-for-byte capture of the live source at build
  time, trimmed only if huge.
- **No changes to phase gating.** `--phase`/`--province` scoping already works; default
  runs all regions and skips missing adapters as `not_implemented`. Claresholm going
  live simply moves it from the `not_implemented` bucket to `ok`.

## Dependency Graph

```
T1 NOS fix (employer_list_url fallback in adapter contract + config)
 ├─ T2 Peace Liard adapter (reuses the employer_list_url convention from T1)
 ├─ T3 Claresholm adapter (independent of T2; HTML pattern per west_kootenay.py)
 │       (T2 ∥ T3 parallelizable after T1)
 └─ CHECKPOINT 1 (full pytest green + live Stage 2: ok=4, failed=0)
         └─ T4 end-to-end run + docs truth-up
```

T1 goes first because it's the smallest, restores already-built functionality, and
establishes the `employer_list_url or url` fetch convention T2 relies on. T2 is the
riskiest parser (multi-line PDF rows) so it comes before the easier T3 in a serial run,
but the two are independent.

## Task List

### Phase 1 — Adapters (one vertical slice per community)

## Task 1: Fix North Okanagan-Shuswap — PDF discovery moved to /resources-and-policies/

**Description:** Set `employer_list_url:
"https://rcipnorthokanaganshuswap.com/resources-and-policies/"` in `regions.yaml` (and
update the entry's stale `notes`). Change `north_okanagan_shuswap.py::fetch_employers`
to fetch `region_config.employer_list_url or region_config.url`. Download the current
June-30-2026 PDF and check the two-column layout against `COLUMN_SPLIT_X = 250` —
retune/rebuild `tests/fixtures/nos_employer_list.pdf` only if the layout drifted.
Rebuild `tests/fixtures/nos_index.html` from the real `/resources-and-policies/` page so
the fixture exercises the page the adapter actually scans (it now contains ~25 other
PDF links — the test must prove the employer-list one wins).

**Acceptance criteria:**
- [ ] `fetch_employers` fetches the configured `employer_list_url`, not the homepage
- [ ] `find_current_pdf_url` picks the dated employer-list PDF out of the real
      resources-page fixture (which contains many non-employer-list PDFs)
- [ ] Live run: `python run_pipeline.py --stage 2` shows NOS `ok` with a plausible
      employer count (>0), run log `failed: 0`

**Verification:**
- [ ] `pytest tests/test_north_okanagan_adapter.py` green against rebuilt fixtures
- [ ] Full `pytest` green
- [ ] Manual: live Stage 2 run; spot-check 3 NOS employer names against the real PDF

**Dependencies:** None

**Files likely touched:** `regions.yaml`, `src/rcip/adapters/north_okanagan_shuswap.py`,
`tests/fixtures/nos_index.html`, `tests/fixtures/nos_employer_list.pdf` (only if layout
drifted), `tests/test_north_okanagan_adapter.py`

**Estimated scope:** S

## Task 2: Peace Liard adapter — Wix-hosted PDF, legal/operating-as columns

**Description:** New `src/rcip/adapters/peace_liard.py` registered as `peace_liard`.
Set `employer_list_url: "https://www.nebcimmigration.ca/candidates"` in `regions.yaml`
(and rewrite the entry's now-stale "NO Stage 2 adapter in this build" notes). Discovery:
scan the candidates page for the designated-employer PDF link (match on link text
containing "designated employer" case-insensitively, falling back to any `.pdf` href —
the `/_files/ugd/<hash>.pdf` URL itself carries no usable name and changes on
re-upload). Parsing: pdfplumber per page; skip the title block and the repeated
`# Legal Business/Organization Name | Operating As Name` header on every page; rows are
anchored by the leading integer in the `#` column — continuation lines (no leading
integer, e.g. row 19 "Motel 6 Fort Nelson…") merge into the previous row. Column split
by word x-coordinate, tuned against the fixture like NOS's `COLUMN_SPLIT_X`.
`employer_name` = operating-as name, else legal name; `sector=None`,
`careers_url=None`. Fixture: the real current PDF (or its first 2 pages if size
matters — must include at least one wrapped row) + a captured candidates-page HTML.

**Acceptance criteria:**
- [ ] PDF URL is discovered from the candidates page, never hardcoded
- [ ] Wrapped rows merge (fixture asserts the row-19-style entry parses as one employer)
- [ ] Header/title lines never appear as employers; operating-as name preferred over
      numbered-company legal name
- [ ] Live run: Peace Liard `ok` with ~280 employers (±, list is republished)

**Verification:**
- [ ] New `tests/test_peace_liard_adapter.py` green (mirror
      `test_north_okanagan_adapter.py`: link discovery, parse count, specific names,
      wrapped row, empty/garbage PDF failure path)
- [ ] Full `pytest` green
- [ ] Manual: live Stage 2 run; spot-check names incl. one wrapped row against the PDF

**Dependencies:** Task 1 (the `employer_list_url or url` fetch convention)

**Files likely touched:** `src/rcip/adapters/peace_liard.py` (new), `regions.yaml`,
`tests/test_peace_liard_adapter.py` (new), `tests/fixtures/peace_liard_candidates.html`
(new), `tests/fixtures/peace_liard_employer_list.pdf` (new)

**Estimated scope:** M

## Task 3: Claresholm adapter — HTML accordion list with HIRING status

**Description:** New `src/rcip/adapters/claresholm.py` registered as `claresholm`.
Fetch the homepage (`employer_list_url` = site url; leave yaml `employer_list_url` null
or set it equal — decide in-task, homepage is the list page). Locate the accordion
toggle whose `h3.toggle-title` text is "Designated Employers", take the `<ul>` inside
it, and parse each `<li>`'s **text content** (markup inside varies: spans, nested divs)
after entity-decoding and normalizing dashes/whitespace/`�`. Split each entry from
the right on the en/em/hyphen dash separators into `(name, sector, status)` — e.g.
`BRC Aircraft – 9, Manufacturing & Utilities – HIRING`. Keep only rows whose status
contains `HIRING` and not `NOT HIRING`; log how many were dropped. `sector` = the middle
segment as-is. Update the `regions.yaml` claresholm notes (employer list confirmed:
HTML on homepage). Fixture: real homepage HTML capture.

**Acceptance criteria:**
- [ ] Parses the real-homepage fixture into the expected HIRING-only employer set
      (assert exact names, incl. one from a `<span>`-wrapped and one from a
      `<div>`-wrapped `<li>`)
- [ ] NOT HIRING rows dropped and the drop count logged; dash/entity/`�` noise never
      leaks into names or sectors
- [ ] Live run: Claresholm `ok` — first phase-2 region to flow; `--phase 1` runs still
      exclude it (existing scoping test coverage suffices)

**Verification:**
- [ ] New `tests/test_claresholm_adapter.py` green (toggle located among other
      accordion sections; missing-section failure path raises → adapter registry logs
      `failed`)
- [ ] Full `pytest` green
- [ ] Manual: live Stage 2 run; compare parsed HIRING set to the visible site list

**Dependencies:** Task 1 (fetch convention); independent of Task 2 — parallelizable

**Files likely touched:** `src/rcip/adapters/claresholm.py` (new), `regions.yaml`,
`tests/test_claresholm_adapter.py` (new), `tests/fixtures/claresholm_home.html` (new)

**Estimated scope:** M

### Checkpoint 1: All three adapters proven
- [ ] Full `pytest` green
- [ ] Live `python run_pipeline.py --stage 2`: run log shows `ok: 4`, `failed: 0`,
      `not_implemented: 10`; employer diff shows NOS + ~280 Peace Liard + Claresholm
      HIRING adds, 0 removed from West Kootenay
- [ ] `stage2_employers.json` region counter spot-checked (was 266 × west_kootenay only)
- [ ] Human review before the volume-heavy Stage 3/4 run

### Phase 2 — Prove it end-to-end

## Task 4: Full pipeline run + docs truth-up

**Description:** Run the pipeline end-to-end via the `rcip-job-search` skill (Stage 3
will now crawl ~550+ employers — with the 1–2s/domain rate limit expect a materially
longer run; Job Bank fallback dominates since none of the new employers carry
`careers_url`). Score pending `skills_fit` in-session per the 40-jobs/user/run cap —
if the new volume leaves overflow pending, note it in the summary and run the skill
again rather than raising the cap. Truth-up docs: `regions.yaml` header comment ("only
Phase 1 (BC) gets adapters in this build" is now false), the NOS/Peace Liard/Claresholm
`notes`, and CLAUDE.md's phased-rollout framing (Phase 2 has begun: Claresholm).

**Acceptance criteria:**
- [ ] Stage 3 completes with per-employer failures logged, not fatal; jobs discovered
      for at least some new-community employers
- [ ] Stage 4 finalize: 0 rejected records per user (or each rejection explained);
      shortlists regenerate with the new regions represented where jobs exist
- [ ] CLAUDE.md and `regions.yaml` comments/notes match post-change reality

**Verification:**
- [ ] Run log reviewed (stage 2/3/4 counts recorded in `tasks/todo.md` like the v2
      migration did); shortlist diff eyeballed by Vincent — acceptance gate

**Dependencies:** Tasks 1–3 (Checkpoint 1 passed)

**Files likely touched:** `CLAUDE.md`, `regions.yaml` (comments), `tasks/todo.md`,
run outputs under `data/` (gitignored)

**Estimated scope:** S

### Checkpoint: Complete
- [ ] All acceptance criteria met across T1–T4
- [ ] Three new communities contributing employers in a real run; zero code changes to
      Stages 3–4
- [ ] Ready for merge review on `add-3-communities`

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Source pages move again (NOS already moved once; Peace Liard's Wix hash URL changes every re-upload) | Med | Discovery-from-page, never hardcoded file URLs; `employer_list_url` in human-editable yaml; adapter failure is per-region `failed`, never run-fatal |
| Peace Liard wrapped-row merging mis-parses (280 rows, multi-line entries) | Med | Row-number anchoring + fixture test that pins a known wrapped row; spot-check live output against the PDF |
| Claresholm HTML is hand-maintained and messy (`�`, mixed markup, dash variants) | Med | Parse text content not markup; normalize entities/dashes; exact-name fixture assertions catch format drift |
| Stage 3 volume: ~280 new employers ≈ +5–10 min runtime and a multi-run skills_fit backlog (40-cap/user) | Low | Accept longer runs; cap stays — overflow stays pending by design; noted in T4 |
| Known Stage 3 gap amplified: `job_bank.py` captures only "City. $wage" as the JD, so most new jobs score skills_fit title-only | Med | Pre-existing, flagged in v2 todo Task 7 — out of scope here; call it out again in T4's summary so it's not attributed to the new adapters |
| Claresholm HIRING-only filter drops employers that later start hiring | Low | List is re-fetched every run; a flipped status appears as an employer-diff add |

## Open Questions

- **Claresholm HIRING-only filter** (T3): the plan drops NOT-HIRING employers per the
  site's own instruction. If Vincent prefers full coverage (statuses can lag reality),
  flip to keep-all — one-line change, tests adjust. Default: HIRING only.
