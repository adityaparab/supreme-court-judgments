"""scj command-line interface.

Subcommand groups mirror the Phase 0 issue map: corpus (profiling), db (store),
ingest (extraction/OCR/structure), eval (golden sets, judge, harness).
"""

from pathlib import Path
from typing import Annotated

import typer

from scj import __version__
from scj.golden import DEFAULT_SCHEMA_PATH, SchemaNotFoundError, validate_golden_file
from scj.log import setup_logging

app = typer.Typer(
    no_args_is_help=True, help="Eval-first RAG over Supreme Court of India judgments."
)

corpus_app = typer.Typer(no_args_is_help=True, help="Corpus inventory and profiling.")
db_app = typer.Typer(no_args_is_help=True, help="Document store operations.")
ingest_app = typer.Typer(no_args_is_help=True, help="Extraction, OCR, and structure pipelines.")
eval_app = typer.Typer(no_args_is_help=True, help="Golden datasets, judge, and eval harness.")

app.add_typer(corpus_app, name="corpus")
app.add_typer(db_app, name="db")
app.add_typer(ingest_app, name="ingest")
app.add_typer(eval_app, name="eval")


@app.callback()
def main(
    verbose: Annotated[bool, typer.Option("--verbose", "-v", help="Debug logging.")] = False,
    json_logs: Annotated[bool, typer.Option(help="JSON log lines (for batch jobs).")] = False,
) -> None:
    setup_logging(level="DEBUG" if verbose else "INFO", json_output=json_logs)


@app.command()
def version() -> None:
    """Print the scj version."""
    typer.echo(__version__)


@eval_app.command("validate-golden")
def eval_validate_golden(
    paths: Annotated[list[Path], typer.Argument(help="Golden .jsonl files to validate.")],
    schema: Annotated[Path, typer.Option(help="Golden schema path.")] = DEFAULT_SCHEMA_PATH,
) -> None:
    """Validate golden-set JSONL files against the shared schema (used by CI)."""
    failures = 0
    for path in paths:
        try:
            errors = validate_golden_file(path, schema_path=schema)
        except SchemaNotFoundError as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(code=1) from exc
        except FileNotFoundError as exc:
            typer.echo(f"{path}: no such file", err=True)
            raise typer.Exit(code=1) from exc
        for line_no, message in errors:
            typer.echo(f"{path}:{line_no}: {message}", err=True)
        failures += len(errors)
        typer.echo(f"{path}: {'OK' if not errors else f'{len(errors)} invalid item(s)'}")
    if failures:
        raise typer.Exit(code=1)


def _placeholder(issue: int) -> None:
    typer.echo(f"Not implemented yet — lands with issue #{issue}.")
    raise typer.Exit(code=2)


@corpus_app.command("profile")
def corpus_profile() -> None:
    """Profile the corpus: era split, text layers, headnote prevalence (issue #3)."""
    _placeholder(3)


@db_app.command("migrate")
def db_migrate() -> None:
    """Create/upgrade the document store schema (issue #4)."""
    _placeholder(4)


@db_app.command("stats")
def db_stats() -> None:
    """Row counts per table (issue #4)."""
    _placeholder(4)


@ingest_app.command("extract")
def ingest_extract() -> None:
    """Extract text from digital PDFs (issue #6)."""
    _placeholder(6)


@ingest_app.command("ocr")
def ingest_ocr() -> None:
    """OCR scanned-era PDFs (issue #7)."""
    _placeholder(7)


@ingest_app.command("structure")
def ingest_structure() -> None:
    """Extract structure/metadata from stored texts (issue #8)."""
    _placeholder(8)


@eval_app.command("run")
def eval_run() -> None:
    """Run the eval harness against a RAG system (issue #14)."""
    _placeholder(14)
