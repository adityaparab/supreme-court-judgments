-- Document store, v1. Provenance model (ADR-0002): extracted text is versioned by
-- extraction run; derived rows (paragraphs) carry the run they were computed from;
-- documents.active_run_id designates the text version all consumers read via the
-- current_texts view. Re-extraction adds rows and flips the pointer — never destroys.

CREATE TABLE documents (
    id INTEGER PRIMARY KEY,
    path TEXT NOT NULL UNIQUE, -- corpus-relative, e.g. 1973/Kesavananda_..._1.PDF
    year INTEGER,
    sha256 TEXT NOT NULL,
    size INTEGER NOT NULL,
    pages INTEGER,
    text_layer TEXT NOT NULL CHECK (text_layer IN ('digital', 'mixed', 'scanned', 'corrupt')),
    petitioner TEXT,
    respondent TEXT,
    judgment_date TEXT, -- ISO yyyy-mm-dd, parsed from the filename
    filename_suffix INTEGER,
    active_run_id INTEGER REFERENCES extraction_runs (id)
);

CREATE INDEX idx_documents_year ON documents (year);

CREATE INDEX idx_documents_sha256 ON documents (sha256);

CREATE TABLE extraction_runs (
    id INTEGER PRIMARY KEY,
    tool TEXT NOT NULL,
    tool_version TEXT NOT NULL,
    params_json TEXT NOT NULL,
    signature TEXT NOT NULL, -- sha256 over tool + version + canonical params
    started_at TEXT NOT NULL,
    finished_at TEXT,
    docs_processed INTEGER NOT NULL DEFAULT 0,
    docs_flagged INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX idx_extraction_runs_signature ON extraction_runs (signature);

CREATE TABLE doc_texts (
    doc_id INTEGER NOT NULL REFERENCES documents (id),
    run_id INTEGER NOT NULL REFERENCES extraction_runs (id),
    full_text TEXT NOT NULL,
    text_sha256 TEXT NOT NULL, -- golden-set spans anchor to this (schema.json)
    page_offsets_json TEXT NOT NULL, -- char offset of each page start in full_text
    quality_flags_json TEXT NOT NULL DEFAULT '[]',
    PRIMARY KEY (doc_id, run_id)
);

CREATE TABLE paragraphs (
    id INTEGER PRIMARY KEY,
    doc_id INTEGER NOT NULL,
    run_id INTEGER NOT NULL,
    seq INTEGER NOT NULL,
    char_start INTEGER NOT NULL,
    char_end INTEGER NOT NULL,
    kind TEXT NOT NULL DEFAULT 'body' CHECK (kind IN ('headnote', 'body', 'order')),
    UNIQUE (doc_id, run_id, seq),
    -- CASCADE: re-inserting a text version invalidates spans derived from it,
    -- so the stale paragraphs must go with it (and REPLACE must not FK-fail).
    FOREIGN KEY (doc_id, run_id) REFERENCES doc_texts (doc_id, run_id) ON DELETE CASCADE
);

-- The one text version per document everything downstream reads.
CREATE VIEW current_texts AS
SELECT
    d.id AS doc_id,
    d.path,
    d.year,
    dt.run_id,
    dt.full_text,
    dt.text_sha256,
    dt.page_offsets_json,
    dt.quality_flags_json
FROM documents AS d
INNER JOIN doc_texts AS dt ON dt.doc_id = d.id AND dt.run_id = d.active_run_id;
