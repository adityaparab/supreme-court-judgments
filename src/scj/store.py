"""Document store: SQLite with run-provenance (issue #4, ADR-0002).

Design rules:
- Extracted text is versioned per extraction run; re-extraction inserts new rows and
  flips documents.active_run_id. Nothing is destroyed.
- Every derived row carries the run_id it was computed from.
- All downstream consumers read through the current_texts view.
- The FTS index is contentless (no second copy of ~2 GB of text) and rebuilt
  explicitly via rebuild_fts() — never incrementally, so it can't drift silently.
- Writes happen only in the parent process (see scj.batch).
"""

import calendar
import hashlib
import json
import sqlite3
from collections.abc import Iterable
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path

_MONTHS = {name.lower(): i for i, name in enumerate(calendar.month_name) if name}


def run_signature(tool: str, tool_version: str, params: dict) -> str:
    """Stable identity of an extraction configuration — the resume/skip key."""
    canonical = json.dumps(params, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(f"{tool}\x00{tool_version}\x00{canonical}".encode()).hexdigest()


def document_row_from_profile(record: dict) -> dict:
    """Map a corpus-profile.json record (issue #3) to a documents-table row."""
    from scj.corpus import parse_filename

    parsed = parse_filename(Path(record["path"]).name) or {}
    judgment_date = None
    month_no = _MONTHS.get(str(parsed.get("month", "")).lower())
    if parsed and month_no:
        judgment_date = f"{parsed['year']:04d}-{month_no:02d}-{parsed['day']:02d}"
    return {
        "path": record["path"],
        "year": record["year"],
        "sha256": record["sha256"],
        "size": record["size"],
        "pages": record["pages"],
        "text_layer": record["text_layer"],
        "petitioner": parsed.get("petitioner"),
        "respondent": parsed.get("respondent"),
        "judgment_date": judgment_date,
        "filename_suffix": parsed.get("suffix"),
    }


class Store:
    """Thin typed access layer over the SQLite store. No ORM by design."""

    def __init__(self, db_path: Path):
        self.db_path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA synchronous = NORMAL")

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- migrations ---------------------------------------------------------

    def migrate(self) -> list[str]:
        """Apply pending SQL migrations in filename order. Returns those applied.

        Statements are executed individually inside ONE transaction together with
        the schema_migrations record — executescript() would implicitly commit
        first, and a crash between script and record would leave the migration
        applied but unrecorded (re-running it then collides). Constraints this
        buys: full-line comments are stripped before splitting on ';', so
        migration files must not put ';' in string literals or trailing comments.
        """
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(name TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        applied = {row["name"] for row in self.conn.execute("SELECT name FROM schema_migrations")}
        migration_dir = resources.files("scj") / "migrations"
        newly_applied = []
        for entry in sorted(migration_dir.iterdir(), key=lambda e: e.name):
            if not entry.name.endswith(".sql") or entry.name in applied:
                continue
            code = "\n".join(
                line
                for line in entry.read_text(encoding="utf-8").splitlines()
                if not line.lstrip().startswith("--")
            )
            statements = [chunk.strip() for chunk in code.split(";") if chunk.strip()]
            with self.conn:
                for statement in statements:
                    self.conn.execute(statement)
                self.conn.execute(
                    "INSERT INTO schema_migrations (name, applied_at) VALUES (?, ?)",
                    (entry.name, datetime.now(tz=UTC).isoformat(timespec="seconds")),
                )
            newly_applied.append(entry.name)
        return newly_applied

    def stats(self) -> dict[str, int]:
        tables = ["documents", "extraction_runs", "doc_texts", "paragraphs"]
        counts = {}
        for table in tables:
            counts[table] = self.conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]
        counts["documents_with_active_text"] = self.conn.execute(
            "SELECT count(*) AS n FROM documents WHERE active_run_id IS NOT NULL"
        ).fetchone()["n"]
        return counts

    # -- documents ----------------------------------------------------------

    def upsert_documents(self, rows: Iterable[dict]) -> int:
        """Bulk idempotent insert keyed on path; profile re-runs update in place."""
        sql = """
            INSERT INTO documents
                (path, year, sha256, size, pages, text_layer,
                 petitioner, respondent, judgment_date, filename_suffix)
            VALUES
                (:path, :year, :sha256, :size, :pages, :text_layer,
                 :petitioner, :respondent, :judgment_date, :filename_suffix)
            ON CONFLICT (path) DO UPDATE SET
                year = excluded.year, sha256 = excluded.sha256, size = excluded.size,
                pages = excluded.pages, text_layer = excluded.text_layer,
                petitioner = excluded.petitioner, respondent = excluded.respondent,
                judgment_date = excluded.judgment_date,
                filename_suffix = excluded.filename_suffix
        """
        with self.conn:
            cursor = self.conn.executemany(sql, list(rows))
        return cursor.rowcount

    def document_id(self, path: str) -> int | None:
        row = self.conn.execute("SELECT id FROM documents WHERE path = ?", (path,)).fetchone()
        return row["id"] if row else None

    # -- extraction runs ----------------------------------------------------

    def start_run(self, tool: str, tool_version: str, params: dict) -> int:
        signature = run_signature(tool, tool_version, params)
        with self.conn:
            cursor = self.conn.execute(
                "INSERT INTO extraction_runs "
                "(tool, tool_version, params_json, signature, started_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    tool,
                    tool_version,
                    json.dumps(params, sort_keys=True, ensure_ascii=False),
                    signature,
                    datetime.now(tz=UTC).isoformat(timespec="seconds"),
                ),
            )
        return cursor.lastrowid

    def finish_run(self, run_id: int, *, processed: int, flagged: int) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE extraction_runs SET finished_at = ?, docs_processed = ?, "
                "docs_flagged = ? WHERE id = ?",
                (
                    datetime.now(tz=UTC).isoformat(timespec="seconds"),
                    processed,
                    flagged,
                    run_id,
                ),
            )

    def docs_missing_text(self, signature: str) -> list[sqlite3.Row]:
        """Documents with no text under any run of this signature — the resume set."""
        return self.conn.execute(
            """
            SELECT d.id, d.path FROM documents d
            WHERE NOT EXISTS (
                SELECT 1 FROM doc_texts dt
                JOIN extraction_runs r ON r.id = dt.run_id
                WHERE dt.doc_id = d.id AND r.signature = ?
            )
            ORDER BY d.path
            """,
            (signature,),
        ).fetchall()

    # -- texts --------------------------------------------------------------

    def insert_texts(self, run_id: int, rows: Iterable[dict]) -> None:
        """Batched text insert + active-pointer flip. Parent-process only.

        Each row: {doc_id, full_text, page_offsets, quality_flags}.
        """
        prepared = [
            {
                "doc_id": r["doc_id"],
                "run_id": run_id,
                "full_text": r["full_text"],
                "text_sha256": hashlib.sha256(r["full_text"].encode()).hexdigest(),
                "page_offsets_json": json.dumps(r["page_offsets"]),
                "quality_flags_json": json.dumps(sorted(r.get("quality_flags", []))),
            }
            for r in rows
        ]
        with self.conn:
            self.conn.executemany(
                "INSERT OR REPLACE INTO doc_texts "
                "(doc_id, run_id, full_text, text_sha256, page_offsets_json, "
                "quality_flags_json) "
                "VALUES (:doc_id, :run_id, :full_text, :text_sha256, "
                ":page_offsets_json, :quality_flags_json)",
                prepared,
            )
            self.conn.executemany(
                "UPDATE documents SET active_run_id = :run_id WHERE id = :doc_id",
                [{"doc_id": p["doc_id"], "run_id": run_id} for p in prepared],
            )

    def current_text(self, path: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM current_texts WHERE path = ?", (path,)).fetchone()

    # -- FTS ------------------------------------------------------------------

    def rebuild_fts(self) -> int:
        """Drop and rebuild the contentless FTS index from current_texts.

        Contentless FTS5 stores only the index (no ~2 GB text copy); rowid is the
        doc_id, so BM25 hits join straight back to current_texts. Rebuilding from
        scratch is the price of contentless — and the guarantee it never drifts.
        """
        with self.conn:
            self.conn.execute("DROP TABLE IF EXISTS fts_texts")
            self.conn.execute("CREATE VIRTUAL TABLE fts_texts USING fts5(full_text, content='')")
            self.conn.execute(
                "INSERT INTO fts_texts (rowid, full_text) "
                "SELECT doc_id, full_text FROM current_texts"
            )
        row = self.conn.execute("SELECT count(*) AS n FROM fts_texts").fetchone()
        return row["n"]

    def fts_search(self, query: str, *, limit: int = 10) -> list[sqlite3.Row]:
        return self.conn.execute(
            """
            SELECT ct.doc_id, ct.path, bm25(fts_texts) AS score
            FROM fts_texts
            JOIN current_texts ct ON ct.doc_id = fts_texts.rowid
            WHERE fts_texts MATCH ?
            ORDER BY score LIMIT ?
            """,
            (query, limit),
        ).fetchall()
