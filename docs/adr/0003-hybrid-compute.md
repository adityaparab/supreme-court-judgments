# ADR-0003: Hybrid compute — local GB10 for the eval loop, frontier API for generation

**Status:** Accepted · 2026-07-27

## Context

The eval loop (golden-set drafting, LLM-judge scoring, later embeddings and reranking) runs
thousands of model calls per iteration. Paying API rates per eval run creates pressure to eval
less; evaling less is how RAG projects drift into vibes. Available hardware: a GB10 Grace
Blackwell machine (128 GB coherent memory) that can serve large open-weight models locally.

## Decision

- **Local (GB10, OpenAI-compatible endpoint, `SCJ_LLM_LOCAL_*`)**: judge calls, golden-set
  drafting, OCR if a GPU engine wins the bake-off, embeddings/reranking in later phases.
  Marginal cost of an eval run: zero. Run evals on every change.
- **Frontier API (`SCJ_LLM_API_*`)**: final answer generation, and quality-comparison runs.
- **Fallback rule (binding, decided up front):** if the local endpoint is not serving within
  1 hour of active effort on Day 1 (issue #5), all Phase 0 LLM calls use the frontier API and
  local serving becomes a Phase 1 item. No mid-sprint yak-shaving.

## Consequences

Eval frequency is decoupled from cost. Local judge quality is measured (ADR-0002), not assumed —
if agreement disappoints after one model swap, we publish the number and move on. API spend is
concentrated where quality matters most (generation), and every eval report prices it per query.
