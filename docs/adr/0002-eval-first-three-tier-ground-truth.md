# ADR-0002: Eval-first development with three-tier ground truth

**Status:** Accepted · 2026-07-27

## Context

Every retrieval/generation change in later phases must ship with a measured delta. That requires
ground truth before any RAG exists. Legal QA punishes weak ground truth: a plausible answer citing
the wrong holding is worse than no answer. We have no budget for legal-expert annotation.

## Decision

The evaluation harness is built in Phase 0, before any retrieval or generation code. Ground truth
is three-tiered, strongest-first:

1. **Tier 1 — headnote-anchored**: Q&A whose answer is quotable from a span of the judgment's own
   headnote. Items carry `span_text`, `text_sha256`, and `extraction_run_id`, anchoring them to a
   specific extracted text version; the harness fails loudly on hash mismatch rather than letting
   re-extraction silently invalidate the benchmark.
2. **Tier 2 — landmark cases**: holdings that are public record, verified against secondary sources.
3. **Tier 3 — LLM-generated breadth**, spot-checked, with the spot-check error rate published.

The LLM-judge used for scoring is validated against tiers 1–2 **including hard negatives**
(negated holdings, same-case/different-question answers, doctrinal near-misses) before it is
trusted, and its per-class confusion is published. Easy-set agreement is reported as an upper
bound, not the headline.

Provenance in the golden schema is a *list* of sources: tier-2 doctrinal-evolution questions span
multiple judgments, and the schema must not need a breaking change after publication.

## Consequences

Phase 0 is the largest phase and produces zero user-facing features. Accepted: every subsequent
claim ("rung N improved faithfulness by X%") inherits its credibility from this foundation.
