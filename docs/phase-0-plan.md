# Phase 0 — Foundation: Corpus Engineering + Evaluation Harness

> Branch: `phase-0/foundation` → PR into `main` when Phase 0 issues close.
> Budget (honest split): **~16.5 agent-hours + ~8.5 human-hours** over 2.5 calendar days (Days 1–2 + Day 3 morning). Human hours are irreducible review/labelling time agents cannot absorb. Stretch issues excluded from the must total. Cut lines below recover ~4h.

## Why Phase 0 exists

Every later phase (naive RAG, improvement rungs, demo) is measured against infrastructure built here. The portfolio story is *eval-first*: the ruler is built before the thing being measured. Nothing in Phase 0 retrieves or generates answers — it ends with a corpus in a queryable document store and an eval harness proven end-to-end on a mock system.

## Corpus facts (measured 2026-07-27)

- 26,688 PDFs, 6.8 GB, nested by year 1950–2025 (Indian Kanoon-style filenames: `Party_vs_Party_on_D_Month_YYYY_N.PDF`)
- Location: `/home/adi/playground/Datasets/supreme_court_judgments` (configurable via `SCJ_CORPUS_DIR`); `script.py` at corpus root is the original download script — excluded from ingestion
- Digital/scanned split AND headnote prevalence per era are unknown until Issue #3 runs — both are Day 1 questions because the OCR budget and the tier-1 golden set design depend on them

## Architecture decisions (ADRs land in Issue #1)

- **ADR-0001**: Repo layout, phase-branch strategy (`phase-N/<name>` → PR → main), `src/scj/` package, `scj` Typer CLI
- **ADR-0002**: Eval-first; three-tier ground truth (headnote-anchored / landmark / validated LLM-judge); judge agreement measured on hard negatives before the judge is trusted
- **ADR-0003**: Hybrid compute — local models on GB10 (judge, generators, later embeddings/OCR) + frontier API for generation; written fallback: if local serving isn't up within 1h of effort, all Phase 0 LLM calls go to the API and local serving moves to Phase 1
- **Store**: SQLite with run-provenance (re-extraction is versioned, never destructive); a designated *active text* per doc; shared batch helpers (run signature, resume, single-writer) live in the store layer so extraction and OCR both consume them
- **Golden set**: lives in-repo (`evals/golden/*.jsonl`) — becomes the published HF benchmark later. Provenance is a *list* of sources (multi-doc questions exist in tier 2), each with `span_text` + `text_sha256` + `extraction_run_id` so re-extraction can never silently invalidate spans
- **Metrics**: hit_rate@k + MRR (nDCG deliberately omitted while golden items have a single relevant source — it would be a monotone transform of MRR; documented in the interface doc)

## Issue map (creation order = issue number)

| # | Issue | Agent h | Human h | Depends on |
|---|-------|---------|---------|-----------|
| 1 | Scaffolding: package, CLI, config, ADRs, shared golden schema | 1 | 0.25 | — |
| 2 | CI (lite): lint, tests, golden-schema validation | 0.5 | — | 1 |
| 3 | Corpus inventory & profiling (incl. headnote-prevalence probe) | 1 | 0.25 | 1 |
| 4 | Document store: schema, provenance, shared batch helpers | 1.5 | 0.25 | 1 |
| 5 | Local LLM serving on GB10 (judge/generator endpoint) | 0.5 | 0.25 | 1 |
| 6 | Text extraction pipeline (digital) | 1.5 | 0.25 | 3, 4 |
| 7 | OCR pipeline (scanned) — timeboxed engine choice, overnight batch | 1.5 | 0.75 | 3, 4 |
| 8 | Structure extraction core: filename metadata, paragraphs, headnotes | 1.5 | 0.75 | 6 |
| 9 | *Stretch:* bench extraction + per-era coverage report | 0.5 | 0.25 | 8 |
| 10 | Golden tier 1: headnote-anchored Q&A (~50) | 1 | 1.5 | 5, 8 |
| 11 | Golden tier 2: landmark cases (30) | 0.75 | 1.25 | 1 |
| 12 | Golden tier 3 (~30) + unanswerable set (~15) | 0.75 | 1 | 10, 11 |
| 13 | LLM-judge: rubrics + validation with hard negatives | 1 | 0.75 | 5, 10, 11 |
| 14 | Eval harness core: metrics, persistence, MockRagSystem | 2 | 0.5 | 1, 11 (start) · 12, 13 (finish) |
| 15 | Eval report emitter (markdown delta tables) | 0.5 | — | 14 |
| 16 | CI: eval smoke on MockRagSystem | 0.5 | — | 14 |

**Dropped from Phase 0 after review:** citation parser — nothing in Phase 0/1 consumes citation edges; it ships with Phase 2's citation-graph rung where it earns its time.

## Day-1 schedule (the OCR overnight window is the hard constraint)

Must finish Day 1, in order: **#1 → #3 (scan runs while OCR engines install) → #4 → #6 (code) → #7 (command ready) → launch overnight**. In parallel from the morning: #5's model download in the background; #2 lands right after #1; #11 (tier 2) is authored in the gaps — it needs only #1's schema.

Overlap rules: OCR engine install + smoke test happens *during* #3's corpus scan; #6's full digital run and #7's OCR batch both run overnight in parallel. 30-minute evening checkpoint on the OCR batch (throughput + resume test) before stopping for the day.

**If the window is missed:** OCR runs night 2; #8 and #10 proceed digital-only on Day 2 and re-run after OCR lands (provenance makes the re-run cheap); the tier-1 era-spread criterion relaxes to eras-with-text, skew recorded in the dataset README.

## Cut lines (ordered by hours recovered)

1. Skip the OCR bake-off — default to tesseract (clean typed English), record in ADR-0004 as revisit-if-quality-blocks-evals (~1.5h, Day 1)
2. OCR volume cap: if projected wall time > 8h, OCR a stratified per-decade subset + every golden-referenced doc; defer the rest to a background job during Phases 1–2 (protects the whole schedule)
3. Tier 1: 50 → 40 items; tier 3: 30 → 20 with spot-check 10 → 7 (~1.5h human)
4. #8 headnote hand-label sample: 15 → 10 docs (~0.5h human)
5. Defer #9 (already stretch) and #16 to Phase 1

## Explicitly out of Phase 0

Embeddings, vector store, chunking, retrieval, generation, citation parsing, frontend. The React frontend (CSS modules, light/dark, fully responsive) ships in the demo phase; its skills are installed project-wide now.

## Definition of done

- [ ] `scj corpus profile` report committed: era split, headnote prevalence, corrupt list
- [ ] ≥95% of *digital* docs extracted un-flagged; scanned coverage measured and reported (95% only if OCR volume permitted — see cut line 2)
- [ ] Golden set: 3 tiers + unanswerables in `evals/golden/`, schema-valid, provenance-anchored (span_text + text hash)
- [ ] Judge agreement measured on hard negatives, per-class confusion published in `reports/judge-validation.md` (number is what it is — one model swap max)
- [ ] Harness scores MockRagSystem end-to-end; every metric exercised, including abstention both ways
- [ ] CI (lite) green on the phase PR
