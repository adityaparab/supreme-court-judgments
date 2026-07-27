import json

from typer.testing import CliRunner

from conftest import make_tier1_item
from scj import __version__
from scj.cli import app

runner = CliRunner()


def test_help_lists_subcommand_groups():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for group in ("corpus", "db", "ingest", "eval"):
        assert group in result.output


def test_version():
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_placeholders_exit_with_code_2():
    result = runner.invoke(app, ["ingest", "extract"])
    assert result.exit_code == 2
    assert "issue #6" in result.output


def test_db_migrate_and_stats(tmp_path):
    db = str(tmp_path / "scj.db")
    result = runner.invoke(app, ["db", "migrate", "--db", db])
    assert result.exit_code == 0
    assert "0001_init.sql" in result.output
    result = runner.invoke(app, ["db", "migrate", "--db", db])
    assert "up to date" in result.output
    result = runner.invoke(app, ["db", "stats", "--db", db])
    assert result.exit_code == 0
    assert "documents: 0" in result.output


def test_db_stats_without_db_is_clean_error(tmp_path):
    result = runner.invoke(app, ["db", "stats", "--db", str(tmp_path / "missing.db")])
    assert result.exit_code == 1
    assert "migrate" in result.output


def test_validate_golden_ok(tmp_path):
    item = make_tier1_item(id="t2-001", tier=2, question_type="doctrine_statement")
    f = tmp_path / "tier2.jsonl"
    f.write_text(json.dumps(item), encoding="utf-8")
    result = runner.invoke(app, ["eval", "validate-golden", str(f)])
    assert result.exit_code == 0
    assert "OK" in result.output


def test_validate_golden_fails_on_bad_item(tmp_path):
    f = tmp_path / "bad.jsonl"
    f.write_text('{"id": "x"}', encoding="utf-8")
    result = runner.invoke(app, ["eval", "validate-golden", str(f)])
    assert result.exit_code == 1
