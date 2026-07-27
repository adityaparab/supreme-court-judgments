# supreme-court-judgments

[![CI](https://github.com/adityaparab/supreme-court-judgments/actions/workflows/ci.yml/badge.svg)](https://github.com/adityaparab/supreme-court-judgments/actions/workflows/ci.yml)

**An eval-first RAG system over 26,688 Supreme Court of India judgments (1950–2025), built and
measured in public.**

Most RAG demos show a happy path. This project does the opposite: it starts by building the
measurement infrastructure (golden datasets, a validated LLM-judge, an eval harness), then ships a
deliberately naive RAG baseline, then improves it one measured rung at a time — every change lands
with a before/after metrics table covering accuracy, faithfulness, hallucinated-citation rate,
abstention behavior, latency, and cost.

The legal domain is chosen on purpose. It has a failure mode generic RAG never confronts: an answer
citing a real case that was later **overruled** is confidently, verifiably wrong. Catching that is
where this project is headed.

## Phase map

| Phase | Deliverable | Status |
|-------|------------|--------|
| 0 | Corpus engineering + evaluation harness ([plan](docs/phase-0-plan.md)) | in progress |
| 1 | Naive RAG baseline, fully measured | — |
| 2+ | Improvement ladder: structure-aware chunking, hybrid retrieval, reranking, metadata filtering, citation safety | — |
| Ship | Live demo, open benchmark on Hugging Face, write-up series | — |

Architecture decisions live in [docs/adr/](docs/adr/). The short version: thin libraries and our
own orchestration (no RAG frameworks), SQLite with run-provenance, three-tier ground truth
([ADR-0002](docs/adr/0002-eval-first-three-tier-ground-truth.md)), and a hybrid compute split —
local models on a GB10 for the zero-marginal-cost eval loop, frontier API for generation
([ADR-0003](docs/adr/0003-hybrid-compute.md)).

## Quickstart

Requires Python ≥ 3.11 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run scj --help
uv run pytest
```

Point `SCJ_CORPUS_DIR` at a directory of judgment PDFs nested by year (see
[docs/phase-0-plan.md](docs/phase-0-plan.md) for corpus details).

## Repository layout

```
src/scj/        library + `scj` CLI (corpus, db, ingest, eval)
evals/golden/   golden eval datasets (JSONL) + the shared schema they validate against
reports/        committed, auto-generated measurement artifacts
docs/adr/       architecture decision records
```
