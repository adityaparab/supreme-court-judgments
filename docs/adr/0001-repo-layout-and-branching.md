# ADR-0001: Repository layout and phase-branch strategy

**Status:** Accepted · 2026-07-27

## Context

This project is built in measured increments (naive RAG → improvement rungs), and the delivery
history itself is a portfolio artifact. The repo needs a layout that separates library code,
eval datasets, and published reports, and a branching model that makes each increment reviewable.

## Decision

- `src/scj/` package with a `scj` Typer CLI (`corpus`, `db`, `ingest`, `eval` groups); thin
  dependencies, no RAG frameworks (we can explain every layer — that is the point).
- `evals/golden/` — versioned golden datasets (JSONL + JSON Schema); published to Hugging Face later.
- `reports/` — committed, auto-generated measurement artifacts; the raw material for write-ups.
- `docs/adr/` — one ADR per load-bearing decision, written when the decision is made, not after.
- Branching: each phase integrates on `phase-N/<name>`; each issue is implemented on its own
  branch (`phase-N/<issue>-<slug>`) and lands via PR into the phase branch. The phase branch
  merges to `main` via PR when the phase's definition of done holds.

## Consequences

Small, reviewable PRs; `main` only ever contains completed phases. Slight ceremony overhead —
accepted, because the visible process is part of the deliverable.
