from pathlib import Path

import pymupdf
import pytest
from typer.testing import CliRunner

from scj.cli import app
from scj.corpus import (
    HEADNOTE_RE,
    classify_text_layer,
    parse_filename,
    profile_pdf,
    scan_corpus,
)

runner = CliRunner()


class TestFilenameParser:
    def test_standard_name(self):
        parsed = parse_filename(
            "Narain_Das_And_Ors_vs_The_Improvement_Trust_Amritsar_And_on_3_February_1972_1.PDF"
        )
        assert parsed == {
            "petitioner": "Narain Das And Ors",
            "respondent": "The Improvement Trust Amritsar And",
            "day": 3,
            "month": "February",
            "year": 1972,
            "suffix": 1,
        }

    def test_no_suffix_lowercase_ext(self):
        parsed = parse_filename("Turner_Morrison_vs_Hungerford_on_9_March_1972.pdf")
        assert parsed is not None
        assert parsed["suffix"] is None
        assert parsed["year"] == 1972

    def test_no_vs_separator(self):
        parsed = parse_filename("In_Re_Special_Reference_on_1_January_1964.PDF")
        assert parsed is not None
        assert parsed["respondent"] is None

    def test_unparseable(self):
        assert parse_filename("script.py") is None
        assert parse_filename("random_document.PDF") is None


class TestClassification:
    def test_all_texty_is_digital(self):
        assert classify_text_layer([500, 900, 2000]) == "digital"

    def test_no_texty_is_scanned(self):
        assert classify_text_layer([0, 12, 40]) == "scanned"

    def test_partial_is_mixed(self):
        assert classify_text_layer([2000, 0, 0, 2000]) == "mixed"

    def test_empty_is_corrupt(self):
        assert classify_text_layer([]) == "corrupt"

    def test_boundary_exactly_ninety_percent(self):
        pages = [500] * 9 + [0]
        assert classify_text_layer(pages) == "digital"


class TestHeadnoteProbe:
    @pytest.mark.parametrize(
        "text",
        ["HEADNOTE", "headnote:", "It was Held : that", "SYLLABUS of the case"],
    )
    def test_matches(self, text):
        assert HEADNOTE_RE.search(text)

    def test_no_false_positive_on_plain_held(self):
        assert not HEADNOTE_RE.search("the court held that the act was valid")


def make_pdf(path: Path, pages: list[str]) -> None:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text)
    doc.save(str(path))
    doc.close()


@pytest.fixture
def tiny_corpus(tmp_path):
    corpus = tmp_path / "corpus"
    (corpus / "1972").mkdir(parents=True)
    (corpus / "2001").mkdir()
    long_text = "This judgment concerns constitutional questions. " * 20
    make_pdf(
        corpus / "1972" / "A_vs_B_on_3_February_1972_1.PDF",
        ["HEADNOTE\n" + long_text, long_text],
    )
    make_pdf(corpus / "2001" / "C_vs_D_on_9_March_2001.PDF", ["", ""])  # image-only stand-in
    (corpus / "2001" / "broken_vs_none_on_1_April_2001.PDF").write_bytes(b"not a pdf")
    (corpus / "script.py").write_text("print('hi')")
    return corpus


class TestProfilePdf:
    def test_digital_with_headnote(self, tiny_corpus):
        path = tiny_corpus / "1972" / "A_vs_B_on_3_February_1972_1.PDF"
        record = profile_pdf((str(path), "1972/A_vs_B_on_3_February_1972_1.PDF", 1972))
        assert record["text_layer"] == "digital"
        assert record["headnote_marker"] is True
        assert record["pages"] == 2
        assert record["filename_parsed"] is True
        assert len(record["sha256"]) == 64

    def test_corrupt_never_raises(self, tiny_corpus):
        path = tiny_corpus / "2001" / "broken_vs_none_on_1_April_2001.PDF"
        record = profile_pdf((str(path), "2001/broken_vs_none_on_1_April_2001.PDF", 2001))
        assert record["text_layer"] == "corrupt"
        assert record["pages"] == 0

    def test_unreadable_file_never_raises(self):
        record = profile_pdf(("/nonexistent/dir/X_vs_Y_on_1_May_1980.PDF", "x.PDF", 1980))
        assert record["text_layer"] == "corrupt"
        assert record["size"] == 0


class TestScan:
    def test_skips_non_pdf_and_sorts(self, tiny_corpus):
        jobs = scan_corpus(tiny_corpus)
        rels = [rel for _, rel, _ in jobs]
        assert rels == sorted(rels)
        assert len(jobs) == 3
        assert all(rel.lower().endswith(".pdf") for rel in rels)

    def test_year_from_directory(self, tiny_corpus):
        years = {rel: year for _, rel, year in scan_corpus(tiny_corpus)}
        assert years["1972/A_vs_B_on_3_February_1972_1.PDF"] == 1972


class TestEndToEnd:
    def test_cli_produces_deterministic_reports(self, tiny_corpus, tmp_path):
        out = tmp_path / "reports"
        args = [
            "corpus",
            "profile",
            "--corpus-dir",
            str(tiny_corpus),
            "--output-dir",
            str(out),
            "--workers",
            "2",
        ]
        result = runner.invoke(app, args)
        assert result.exit_code == 0, result.output
        first_json = (out / "corpus-profile.json").read_bytes()
        first_md = (out / "corpus-profile.md").read_bytes()

        result = runner.invoke(app, args)
        assert result.exit_code == 0
        assert (out / "corpus-profile.json").read_bytes() == first_json
        assert (out / "corpus-profile.md").read_bytes() == first_md

        md = first_md.decode()
        assert "| 1970s | 1 |" in md
        assert "broken_vs_none_on_1_April_2001.PDF" in md  # corrupt list

    def test_missing_corpus_dir_clean_error(self, tmp_path):
        result = runner.invoke(app, ["corpus", "profile", "--corpus-dir", str(tmp_path / "nope")])
        assert result.exit_code == 1
        assert "not found" in result.output
