import json
from pathlib import Path

import pytest

from conftest import SCHEMA_PATH as SCHEMA
from conftest import make_tier1_item as tier1_item
from conftest import make_unanswerable_item as unanswerable_item
from scj.golden import validate_golden_file, validate_item


class TestValidItems:
    def test_tier1_span_anchored(self):
        assert validate_item(tier1_item(), schema_path=SCHEMA) == []

    def test_tier2_multi_source_doctrinal(self):
        item = tier1_item(
            id="t2-001",
            tier=2,
            question_type="doctrinal_evolution",
            question="How did the amendment power doctrine evolve from Golaknath to Kesavananda?",
            sources=[
                {"doc": "1967/Golaknath_vs_State_Of_Punjab_on_27_February_1967_1.PDF"},
                {"doc": "1973/Kesavananda_Bharati_vs_State_Of_Kerala_on_24_April_1973_1.PDF"},
            ],
            references=["https://en.wikipedia.org/wiki/Basic_structure_doctrine"],
            created_by="human",
        )
        assert validate_item(item, schema_path=SCHEMA) == []

    def test_unanswerable(self):
        assert validate_item(unanswerable_item(), schema_path=SCHEMA) == []


class TestInvalidItems:
    @pytest.mark.parametrize(
        "mutate",
        [
            lambda d: d.pop("question"),
            lambda d: d.pop("sources"),
            lambda d: d.update(tier=4),
            lambda d: d.update(question_type="vibes"),
            lambda d: d.update(unexpected_field=1),
            lambda d: d.update(created_by="chatbot"),
        ],
    )
    def test_schema_violations(self, mutate):
        item = tier1_item()
        mutate(item)
        assert validate_item(item, schema_path=SCHEMA) != []

    def test_answerable_requires_nonempty_answer_and_sources(self):
        assert validate_item(tier1_item(answer=""), schema_path=SCHEMA) != []
        assert validate_item(tier1_item(sources=[]), schema_path=SCHEMA) != []

    def test_unanswerable_requires_expected_behavior(self):
        item = unanswerable_item()
        del item["expected_behavior"]
        assert validate_item(item, schema_path=SCHEMA) != []

    def test_source_field_formats(self):
        bad_sha = tier1_item()
        bad_sha["sources"][0]["text_sha256"] = "ZZ"
        assert validate_item(bad_sha, schema_path=SCHEMA) != []

        bad_span = tier1_item()
        bad_span["sources"][0]["span"] = [100]
        assert validate_item(bad_span, schema_path=SCHEMA) != []

        extra_key = tier1_item()
        extra_key["sources"][0]["page"] = 3
        assert validate_item(extra_key, schema_path=SCHEMA) != []


class TestFileValidation:
    def write_jsonl(self, path: Path, items: list) -> Path:
        path.write_text("\n".join(json.dumps(i) for i in items), encoding="utf-8")
        return path

    def test_valid_file(self, tmp_path):
        f = self.write_jsonl(tmp_path / "ok.jsonl", [tier1_item(), unanswerable_item()])
        assert validate_golden_file(f, schema_path=SCHEMA) == []

    def test_reports_line_numbers(self, tmp_path):
        f = self.write_jsonl(
            tmp_path / "bad.jsonl", [tier1_item(), tier1_item(id="t1-002", tier=9)]
        )
        failures = validate_golden_file(f, schema_path=SCHEMA)
        assert failures and all(line == 2 for line, _ in failures)

    def test_duplicate_ids_rejected(self, tmp_path):
        f = self.write_jsonl(tmp_path / "dup.jsonl", [tier1_item(), tier1_item()])
        failures = validate_golden_file(f, schema_path=SCHEMA)
        assert any("duplicate id" in msg for _, msg in failures)

    def test_malformed_json_line(self, tmp_path):
        f = tmp_path / "broken.jsonl"
        f.write_text(json.dumps(tier1_item()) + "\n{not json\n", encoding="utf-8")
        failures = validate_golden_file(f, schema_path=SCHEMA)
        assert [line for line, _ in failures] == [2]
