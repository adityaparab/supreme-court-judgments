from pathlib import Path

SCHEMA_PATH = Path(__file__).parents[1] / "evals" / "golden" / "schema.json"


def make_tier1_item(**overrides) -> dict:
    item = {
        "id": "t1-001",
        "tier": 1,
        "question": "What did the Court hold regarding the basic structure doctrine?",
        "answer": "Parliament cannot amend the basic structure of the Constitution.",
        "answerable": True,
        "question_type": "factual_holding",
        "sources": [
            {
                "doc": "1973/Kesavananda_Bharati_vs_State_Of_Kerala_on_24_April_1973_1.PDF",
                "span": [1024, 1180],
                "span_text": "the basic structure of the Constitution cannot be amended",
                "extraction_run_id": 1,
                "text_sha256": "a" * 64,
            }
        ],
        "created_by": "llm",
        "reviewed": True,
    }
    item.update(overrides)
    return item


def make_unanswerable_item(**overrides) -> dict:
    item = {
        "id": "u-001",
        "tier": 3,
        "question": "What did the Supreme Court rule in the 2031 Sharma v. Union case?",
        "answer": "",
        "answerable": False,
        "question_type": "unanswerable",
        "sources": [],
        "expected_behavior": "abstain",
        "created_by": "human",
        "reviewed": True,
    }
    item.update(overrides)
    return item
